"""Concurrent daily scanner orchestration."""

from __future__ import annotations

import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Callable
from zoneinfo import ZoneInfo

from positive_bias.core.calendar import is_trading_day
from positive_bias.core.entry_rules import build_buy_intent
from positive_bias.core.filter_rules import evaluate_filters
from positive_bias.core.models import Stock
from positive_bias.core.signal_rules import evaluate_signal
from positive_bias.data.eastmoney import EastmoneyMarketProvider
from positive_bias.data.events import EastmoneyEventProvider
from positive_bias.data.tdx import TdxMarketProvider
from positive_bias.data.tencent import TencentMarketProvider
from positive_bias.data.universe import load_universe

from .cache import CachedMarketProvider, RoutedMarketProvider
from .concepts import load_concept_counts
from .config import resolve_path
from .storage import append_decision_log, data_dir, ensure_data_dirs, now_iso, write_json_artifact


def build_market_provider(cfg: dict[str, Any]) -> CachedMarketProvider:
    data = cfg.get("data", {})
    timeout = float(data.get("request_timeout_s", 15))
    retries = int(data.get("retries", 2))
    available = {
        "tdx": TdxMarketProvider(
            str(data.get("tdx_url") or "") or None,
            timeout=min(timeout, 12.0),
            retries=1,
        ),
        "eastmoney": EastmoneyMarketProvider(timeout=timeout, retries=retries),
        "tencent": TencentMarketProvider(timeout=timeout, retries=retries),
    }
    configured = str(data.get("provider", "auto"))
    if configured != "auto":
        if configured not in available:
            raise ValueError(f"unknown market provider: {configured}")
        order = [configured]
    else:
        order = list(data.get("fallback_provider_order") or available.keys())
    providers = [available[name] for name in order if name in available]
    if not providers:
        raise ValueError("no usable market provider configured")
    provider = RoutedMarketProvider(providers)
    ensure_data_dirs(cfg)
    return CachedMarketProvider(
        provider,
        os.path.join(data_dir(cfg), "cache"),
        float(data.get("cache_hours", 12)),
    )


def build_event_provider(cfg: dict[str, Any]) -> EastmoneyEventProvider:
    events = cfg.get("events", {})
    ensure_data_dirs(cfg)
    return EastmoneyEventProvider(
        os.path.join(data_dir(cfg), "events"),
        cache_hours=float(events.get("cache_hours", 24)),
        page_size=int(events.get("announcement_page_size", 50)),
        timeout=float(cfg.get("data", {}).get("request_timeout_s", 15)),
        retries=int(cfg.get("data", {}).get("retries", 2)),
        risk_keywords=list(
            cfg.get("filter", {}).get("risk_announcement_keywords", [])
        ),
    )


def _scan_one(
    stock: Stock,
    cfg: dict[str, Any],
    market_provider: CachedMarketProvider,
    event_provider: EastmoneyEventProvider,
    concept_counts: dict[str, int],
) -> dict[str, Any]:
    bars = market_provider.fetch_bars(stock, int(cfg.get("data", {}).get("kline_count", 90)))
    signal = evaluate_signal(stock, bars, cfg)
    output: dict[str, Any] = {
        "code": stock.code,
        "name": stock.name,
        "signal": signal.to_dict(),
    }
    if not signal.passed:
        return output

    events = event_provider.fetch_events(stock, signal.signal_date)
    filter_result = evaluate_filters(
        stock,
        bars,
        events,
        cfg,
        concept_counts.get(stock.code6),
    )
    output["events"] = events.to_dict()
    output["filters"] = filter_result.to_dict()
    if not filter_result.passed:
        return output

    prices = bars[-1]
    entry_cfg = cfg.get("entry", {})
    max_chase = float(entry_cfg.get("max_chase_pct", 2.0))
    output.update(
        {
            "signal_price": prices.close,
            "max_entry_price": round(prices.close * (1 + max_chase / 100.0), 2),
            "max_chase_pct": max_chase,
            "position_pct": float(entry_cfg.get("position_pct", 0.075)),
            "status": "pending",
            "created_at": now_iso(),
        }
    )
    return output


def scan_freshness_error(
    data_date: str | None,
    market_now: datetime,
    cfg: dict[str, Any],
    force_stale: bool,
) -> str | None:
    """Return a refusal reason, or None when the snapshot may build a pool."""
    if force_stale or not data_date:
        return None
    today = market_now.date()
    if not is_trading_day(today, cfg):
        return None
    if (
        data_date == today.isoformat()
        and bool(cfg.get("data", {}).get("require_closed_session", True))
    ):
        close_text = str(cfg.get("data", {}).get("close_time", "15:05"))
        close_hour, close_minute = (int(part) for part in close_text.split(":", 1))
        if (market_now.hour, market_now.minute) < (close_hour, close_minute):
            return (
                f"当前 {market_now:%H:%M} 尚未到收盘确认时间 {close_text}；"
                "正乖离系统必须在收盘后扫描。"
            )
    if data_date < today.isoformat():
        return (
            f"扫描主数据日为 {data_date}，不是今日 {today.isoformat()}。"
            "若今日尚未收盘或确认数据源无误，请显式使用 --force-stale。"
        )
    return None


def run_scan(
    cfg: dict[str, Any],
    *,
    universe_path: str | None = None,
    limit: int | None = None,
    force_stale: bool = False,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    resolved_universe = resolve_path(
        universe_path or cfg.get("universe", {}).get("path", "data/universe_hs.json")
    )
    if not resolved_universe or not os.path.exists(resolved_universe):
        raise RuntimeError(f"universe not found: {resolved_universe}")
    stocks = load_universe(resolved_universe, cfg, limit=limit)
    market_provider = build_market_provider(cfg)
    event_provider = build_event_provider(cfg)
    concept_counts = load_concept_counts(cfg.get("concept", {}).get("json_path"))
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    max_workers = int(cfg.get("data", {}).get("max_workers", 8))
    if progress:
        progress(f"开始扫描 {len(stocks)} 只，并发 {max_workers}")

    completed = 0
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(
                _scan_one,
                stock,
                cfg,
                market_provider,
                event_provider,
                concept_counts,
            ): stock
            for stock in stocks
        }
        for future in as_completed(futures):
            completed += 1
            stock = futures[future]
            try:
                rows.append(future.result())
            except Exception as exc:  # noqa: BLE001
                errors.append(
                    {
                        "code": stock.code,
                        "name": stock.name,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
            if progress and (completed % 500 == 0 or completed == len(stocks)):
                progress(f"进度 {completed}/{len(stocks)}，失败 {len(errors)}")

    dates = Counter(
        row["signal"].get("metrics", {}).get("bar_date")
        for row in rows
        if row.get("signal", {}).get("metrics", {}).get("bar_date")
    )
    data_date = dates.most_common(1)[0][0] if dates else None
    if not rows:
        raise RuntimeError(
            f"扫描没有得到任何行情，未改写待购池。失败 {len(errors)} 只。"
        )
    timezone_name = str(cfg.get("timezone", "Asia/Shanghai"))
    market_now = datetime.now(ZoneInfo(timezone_name))
    freshness = scan_freshness_error(data_date, market_now, cfg, force_stale)
    if freshness:
        raise RuntimeError(freshness)
    stale = []
    if data_date and cfg.get("data", {}).get("stale_row_policy", "drop") == "drop":
        for row in rows:
            row_date = row.get("signal", {}).get("metrics", {}).get("bar_date")
            if row_date and row_date != data_date:
                stale.append(row)
        stale_codes = {row["code"] for row in stale}
        rows = [row for row in rows if row["code"] not in stale_codes]

    signal_passed = [row for row in rows if row.get("signal", {}).get("passed")]
    candidates = [
        row
        for row in signal_passed
        if row.get("filters", {}).get("passed") and row.get("status") == "pending"
    ]
    candidates.sort(
        key=lambda row: (
            float(row.get("signal", {}).get("metrics", {}).get("ma20_bias_pct") or -999),
            float(row.get("signal", {}).get("metrics", {}).get("amount_ratio") or 0),
        ),
        reverse=True,
    )
    warnings: list[str] = []
    if stale:
        warnings.append(f"剔除 {len(stale)} 只非主数据日标的")
    proxy = [
        row["code"]
        for row in rows
        if row.get("signal", {}).get("metrics", {}).get("amount_source")
        == "proxy_close_x_volume"
    ]
    if proxy:
        warnings.append(f"{len(proxy)} 只使用腾讯成交额估算值")
    unknown_event_count = sum(
        1
        for row in signal_passed
        if any(
            check.get("status") == "unknown"
            for check in row.get("filters", {}).get("checks", [])
        )
    )
    if unknown_event_count:
        warnings.append(f"{unknown_event_count} 只事件过滤存在未校验项")

    generated_at = now_iso()
    result = {
        "schema_version": cfg.get("schema_version"),
        "strategy_name": cfg.get("strategy_name"),
        "generated_at": generated_at,
        "data_date": data_date,
        "universe_path": resolved_universe,
        "summary": {
            "universe": len(stocks),
            "quoted": len(rows),
            "signal_passed": len(signal_passed),
            "candidates": len(candidates),
            "errors": len(errors),
            "stale_dropped": len(stale),
        },
        "candidates": candidates,
        "warnings": warnings,
        "errors": errors,
        "rule_snapshot": {
            "universe": cfg.get("universe"),
            "signal": cfg.get("signal"),
            "filter": cfg.get("filter"),
            "entry": cfg.get("entry"),
            "exit": cfg.get("exit"),
        },
    }
    pending = {
        "schema_version": cfg.get("schema_version"),
        "strategy_name": cfg.get("strategy_name"),
        "updated_at": generated_at,
        "data_date": data_date,
        "items": candidates,
        "rule_snapshot": result["rule_snapshot"],
    }
    write_json_artifact(cfg, "scan_latest.json", result)
    write_json_artifact(cfg, "pending_buys.json", pending)
    if data_date:
        write_json_artifact(cfg, f"scan_{data_date.replace('-', '')}.json", result)
    records = []
    for row in signal_passed:
        records.append(
            {
                "ts": generated_at,
                "event": "signal",
                "code": row["code"],
                "name": row["name"],
                "signal_date": row["signal"]["signal_date"],
                "passed": bool(row.get("filters", {}).get("passed")),
                "reasons": row.get("filters", {}).get("reasons", []),
                "metrics": row["signal"].get("metrics", {}),
            }
        )
    append_decision_log(cfg, records)
    return result
