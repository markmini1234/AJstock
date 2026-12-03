"""OpenAI-compatible advisory analysis for monitoring and Paper trade planning."""

from __future__ import annotations

import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable
from urllib.parse import urlparse

from positive_bias.core.filter_rules import limit_threshold_pct
from positive_bias.core.models import Stock
from positive_bias.data.tdx import TdxMarketProvider
from positive_bias.data.universe import load_universe

from .config import resolve_path
from .panel_data import build_panel_data
from .storage import data_dir, now_iso, read_json_artifact, write_json_artifact
from .llm_decisions import record_buy_plan_decisions


INDEXES = (
    ("sh000001", "上证指数"),
    ("sz399001", "深证成指"),
    ("sz399006", "创业板指"),
    ("sh000300", "沪深300"),
)
MARKET_REGIMES = {"risk_on", "neutral", "risk_off"}
ALERT_LEVELS = {"info", "warning", "critical"}
TRADE_ACTIONS = {"buy", "hold", "reduce", "exit", "watch"}
FOCUS_LABELS = {
    "all": "持仓盯盘、大盘监控和智能交易建议",
    "watch": "持仓盯盘与出场风险",
    "market": "大盘环境、指数结构和系统性风险",
    "trade": "买入、减仓和出场建议",
}
PROVIDER_LABELS = {
    "magpie": "Magpie 路由",
    "third_party": "第三方 OpenAI 兼容",
}
BROAD_CONCEPTS = {
    "ST板块",
    "次新股",
    "通达信88",
    "融资融券",
    "深股通",
    "沪股通",
    "MSCI中国",
    "富时罗素",
    "标准普尔",
    "机构重仓",
    "基金重仓",
    "社保重仓",
    "QFII重仓",
    "养老金",
    "转债标的",
    "昨日涨停",
    "昨日连板",
}


class LlmError(RuntimeError):
    """Raised when the configured LLM provider cannot produce a valid result."""


def _provider_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    llm = cfg.get("llm") or {}
    provider = str(llm.get("active_provider") or llm.get("provider") or "magpie").strip()
    if provider not in PROVIDER_LABELS:
        raise LlmError(f"不支持的 LLM Provider: {provider}")
    source = llm if provider == "magpie" else llm.get("third_party")
    if not isinstance(source, dict):
        source = {}
    return {
        "provider": provider,
        "label": PROVIDER_LABELS[provider],
        "base_url": str(source.get("base_url") or "").strip(),
        "model": str(source.get("model") or "").strip(),
        "fallback_model": str(source.get("fallback_model") or "").strip(),
        "api_key_env": str(source.get("api_key_env") or "").strip(),
        "api_key": str(source.get("api_key") or "").strip(),
        "timeout_s": float(source.get("timeout_s", llm.get("timeout_s", 90))),
        "max_tokens": int(source.get("max_tokens", llm.get("max_tokens", 4096))),
        "temperature": float(source.get("temperature", llm.get("temperature", 0.0))),
    }


def _endpoint(settings: dict[str, Any], path: str) -> str:
    base = str(settings.get("base_url") or "").rstrip("/")
    if not base:
        raise LlmError(f"{settings['label']} base_url 未配置")
    parsed = urlparse(base)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise LlmError(f"{settings['label']} base_url 必须是 http(s) 地址")
    return base + path


def _headers(settings: dict[str, Any]) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "positive-bias-panel/1",
    }
    env_name = str(settings.get("api_key_env") or "")
    token = (os.environ.get(env_name) or "").strip() if env_name else ""
    if not token:
        token = str(settings.get("api_key") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _request_json(
    settings: dict[str, Any],
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    *,
    timeout: float | None = None,
) -> dict[str, Any]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        _endpoint(settings, path),
        data=data,
        method=method,
        headers=_headers(settings),
    )
    try:
        with urllib.request.urlopen(
            request,
            timeout=timeout or float(settings.get("timeout_s", 90)),
        ) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("error", {})
        except Exception:
            detail = {}
        message = detail.get("message") if isinstance(detail, dict) else str(detail)
        raise LlmError(
            f"{settings['label']} HTTP {exc.code}: {message or exc.reason}"
        ) from exc
    except urllib.error.URLError as exc:
        raise LlmError(f"{settings['label']} 连接失败: {exc.reason}") from exc
    if not isinstance(payload, dict):
        raise LlmError(f"{settings['label']} 返回不是 JSON 对象")
    return payload


def list_models(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    settings = _provider_settings(cfg)
    payload = _request_json(settings, "GET", "/models", timeout=8)
    rows = payload.get("data")
    if not isinstance(rows, list):
        raise LlmError(f"{settings['label']} /models 缺少 data 列表")
    models = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        models.append(
            {
                "id": str(row["id"]),
                "display_name": str(row.get("display_name") or row["id"]),
                "owned_by": str(row.get("owned_by") or ""),
                "reasoning": bool(row.get("reasoning")),
                "context_length": row.get("context_length"),
            }
        )
    return models


def _extract_json(content: str) -> dict[str, Any]:
    text = content.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise LlmError("模型输出中没有 JSON 对象")
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LlmError(f"模型 JSON 解析失败: {exc}") from exc
    if not isinstance(value, dict):
        raise LlmError("模型输出 JSON 必须是对象")
    return value


def buy_ratio_from_advice(
    advice: dict[str, Any] | None,
    *,
    default: float = 1.0,
) -> float:
    """Return the requested fraction of one stock's planned position."""
    if not advice:
        return default
    raw_ratio = advice.get("buy_ratio_pct")
    if raw_ratio is None:
        return 0.0
    ratio_pct = float(raw_ratio)
    if not 0.0 <= ratio_pct <= 100.0:
        raise LlmError(f"buy_ratio_pct 必须在 0 到 100 之间: {ratio_pct}")
    return ratio_pct / 100.0


def normalize_analysis(value: dict[str, Any], known_codes: set[str]) -> dict[str, Any]:
    market = value.get("market_regime")
    if not isinstance(market, dict):
        raise LlmError("模型输出缺少 market_regime 对象")
    label = str(market.get("label") or "").strip().lower()
    if label not in MARKET_REGIMES:
        raise LlmError(f"market_regime.label 非法: {label or 'empty'}")
    warnings: list[str] = []
    alerts = []
    for row in value.get("position_alerts") or []:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "")
        if code not in known_codes:
            warnings.append(f"忽略未知持仓告警代码: {code}")
            continue
        level = str(row.get("level") or "info").lower()
        if level not in ALERT_LEVELS:
            level = "warning"
        alerts.append(
            {
                "code": code,
                "name": str(row.get("name") or ""),
                "level": level,
                "message": str(row.get("message") or ""),
                "action": str(row.get("action") or "watch"),
            }
        )
    recommendations = []
    for row in value.get("trade_recommendations") or []:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "")
        if code not in known_codes:
            warnings.append(f"忽略未知交易建议代码: {code}")
            continue
        action = str(row.get("action") or "watch").lower()
        if action not in TRADE_ACTIONS:
            raise LlmError(f"交易建议 action 非法: {action}")
        buy_ratio = (
            buy_ratio_from_advice(
                {
                    "action": action,
                    "confidence": row.get("confidence"),
                    "buy_ratio_pct": row.get("buy_ratio_pct"),
                }
            )
            if row.get("buy_ratio_pct") is not None
            else 0.0
        )
        recommendations.append(
            {
                "code": code,
                "name": str(row.get("name") or ""),
                "action": action,
                "urgency": str(row.get("urgency") or "low"),
                "confidence": row.get("confidence"),
                "buy_ratio": buy_ratio,
                "buy_ratio_pct": round(buy_ratio * 100.0, 2),
                "reason": str(row.get("reason") or ""),
                "constraints": str(row.get("constraints") or ""),
            }
        )
    return {
        "market_regime": {
            "label": label,
            "summary": str(market.get("summary") or ""),
            "index_views": list(market.get("index_views") or []),
            "risks": [str(item) for item in (market.get("risks") or [])],
        },
        "position_alerts": alerts,
        "trade_recommendations": recommendations,
        "overall": str(value.get("overall") or ""),
        "data_gaps": [str(item) for item in (value.get("data_gaps") or [])],
        "validation_warnings": warnings,
        "execution": {
            "mode": "advisory_only",
            "paper_only": True,
            "external_orders_allowed": False,
        },
    }


def _pct_change(value: float | None, base: float | None) -> float | None:
    if value is None or base is None or base <= 0:
        return None
    return round((value / base - 1.0) * 100.0, 3)


def _aggregate_intraday(
    bars: list[dict[str, Any]],
    size: int,
) -> list[dict[str, Any]]:
    output = []
    for offset in range(0, len(bars), size):
        chunk = bars[offset : offset + size]
        if not chunk:
            continue
        volume = sum(float(bar.get("volume") or 0.0) for bar in chunk)
        amount = sum(float(bar.get("amount") or 0.0) for bar in chunk)
        output.append(
            {
                "time": str(chunk[-1].get("time") or ""),
                "open": float(chunk[0].get("open") or 0.0),
                "high": max(float(bar.get("high") or 0.0) for bar in chunk),
                "low": min(float(bar.get("low") or 0.0) for bar in chunk),
                "close": float(chunk[-1].get("close") or 0.0),
                "volume": volume,
                "amount": amount,
            }
        )
    return output


def intraday_features(
    bars: list[dict[str, Any]],
    prev_close: float | None = None,
) -> dict[str, Any]:
    if not bars:
        return {}
    latest_date = str(bars[-1].get("time") or "")[:10]
    day_bars = [
        bar for bar in bars if str(bar.get("time") or "")[:10] == latest_date
    ]
    if not day_bars:
        return {}
    first = day_bars[0]
    last = day_bars[-1]
    day_open = float(first.get("open") or 0.0)
    day_high = max(float(bar.get("high") or 0.0) for bar in day_bars)
    day_low = min(float(bar.get("low") or 0.0) for bar in day_bars)
    day_close = float(last.get("close") or 0.0)
    volume = sum(float(bar.get("volume") or 0.0) for bar in day_bars)
    amount = sum(float(bar.get("amount") or 0.0) for bar in day_bars)
    vwap = amount / (volume * 100.0) if volume > 0 else None
    opening = _aggregate_intraday(day_bars[:6], 6)
    blocks_30m = _aggregate_intraday(day_bars, 6)
    last_30m = blocks_30m[-1] if blocks_30m else {}
    previous_30m = blocks_30m[-3:-1]
    previous_volume = (
        sum(float(bar.get("volume") or 0.0) for bar in previous_30m)
        / len(previous_30m)
        if previous_30m
        else 0.0
    )
    last_30m_volume = float(last_30m.get("volume") or 0.0)
    previous_30m_close = blocks_30m[-2]["close"] if len(blocks_30m) >= 2 else None
    up_count = int(last.get("up_count") or 0)
    down_count = int(last.get("down_count") or 0)
    return {
        "as_of": last.get("time"),
        "bar_count": len(day_bars),
        "last_price": day_close,
        "day_change_pct": _pct_change(day_close, prev_close or day_open),
        "change_from_open_pct": _pct_change(day_close, day_open),
        "day_high": day_high,
        "day_low": day_low,
        "high_position_pct": round(
            (day_close - day_low) / (day_high - day_low) * 100.0, 3
        )
        if day_high > day_low
        else None,
        "vwap": round(vwap, 3) if vwap else None,
        "price_vs_vwap_pct": _pct_change(day_close, vwap),
        "opening_30m": opening[0] if opening else None,
        "opening_30m_return_pct": _pct_change(
            float(opening[0]["close"]), float(opening[0]["open"])
        )
        if opening
        else None,
        "last_30m_return_pct": _pct_change(
            float(last_30m.get("close") or 0.0), previous_30m_close
        ),
        "last_30m_volume_ratio": round(last_30m_volume / previous_volume, 3)
        if previous_volume > 0
        else None,
        "up_count": up_count or None,
        "down_count": down_count or None,
    }


def _fetch_intraday_snapshots(
    tdx: TdxMarketProvider,
    stocks: list[Stock],
    quotes: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    unique = {stock.code: stock for stock in stocks}
    snapshots: dict[str, dict[str, Any]] = {}
    errors = []

    def load(stock: Stock) -> tuple[str, dict[str, Any] | None, str]:
        try:
            bars = tdx.fetch_intraday_bars(stock, "5minute", 48)
            quote = quotes.get(stock.code) or {}
            return (
                stock.code,
                intraday_features(bars, quote.get("prev_close")),
                "",
            )
        except Exception as exc:  # noqa: BLE001 - per-stock degraded context
            return stock.code, None, f"{stock.code}: {type(exc).__name__}: {exc}"

    with ThreadPoolExecutor(max_workers=min(4, len(unique) or 1)) as executor:
        for code, snapshot, error in executor.map(load, unique.values()):
            if snapshot:
                snapshots[code] = snapshot
            if error:
                errors.append(error)
    return snapshots, errors


def _market_breadth_snapshot(
    cfg: dict[str, Any],
    tdx: TdxMarketProvider,
) -> dict[str, Any]:
    universe_path = resolve_path(cfg.get("universe", {}).get("path", "data/universe_hs.json"))
    if not universe_path:
        raise RuntimeError("universe 路径未配置")
    stocks = load_universe(universe_path, cfg)
    if not stocks:
        raise RuntimeError("universe 为空")
    quotes = tdx.fetch_quotes(stocks)
    by_code = {stock.code: stock for stock in stocks}
    changes = []
    up = down = flat = limit_up = limit_down = 0
    tolerance_up = float(cfg.get("filter", {}).get("limit_up_tolerance_pct", 0.2))
    tolerance_down = float(cfg.get("filter", {}).get("limit_down_tolerance_pct", 0.2))
    for quote in quotes:
        code = str(quote.get("code") or "")
        stock = by_code.get(code)
        change = quote.get("pct_change")
        if stock is None or change is None:
            continue
        change = float(change)
        changes.append((change, code, stock.name))
        if change > 0:
            up += 1
        elif change < 0:
            down += 1
        else:
            flat += 1
        threshold = limit_threshold_pct(stock, stock.name)
        if change >= threshold - tolerance_up:
            limit_up += 1
        if change <= -(threshold - tolerance_down):
            limit_down += 1
    if not changes:
        raise RuntimeError("TDX 批量报价未返回有效涨跌幅")
    changes.sort()
    median = changes[len(changes) // 2][0]
    return {
        "status": "ok",
        "universe": len(stocks),
        "quoted": len(changes),
        "coverage_pct": round(len(changes) / len(stocks) * 100.0, 2),
        "up": up,
        "down": down,
        "flat": flat,
        "limit_up": limit_up,
        "limit_down": limit_down,
        "up_down_ratio": round(up / down, 3) if down else None,
        "median_change_pct": round(median, 3),
        "top_gainers": [
            {"code": code, "name": name, "pct_change": round(change, 3)}
            for change, code, name in reversed(changes[-5:])
        ],
        "top_losers": [
            {"code": code, "name": name, "pct_change": round(change, 3)}
            for change, code, name in changes[:5]
        ],
    }


def _auction_snapshot(
    tdx: TdxMarketProvider,
    prev_close: float | None,
) -> dict[str, Any]:
    samples = tdx.fetch_call_auction(Stock("sh000001", "上证指数"))
    if not samples:
        return {}
    latest_date = str(samples[-1].get("time") or "")[:10]
    opening = [
        sample
        for sample in samples
        if str(sample.get("time") or "").startswith(latest_date)
        and "09:15:00" <= str(sample.get("time") or "")[11:19] <= "09:30:00"
    ]
    if not opening:
        return {}

    def last_before(clock: str) -> dict[str, Any] | None:
        eligible = [
            sample
            for sample in opening
            if str(sample.get("time") or "")[11:19] <= clock
        ]
        return eligible[-1] if eligible else None

    at_0920 = last_before("09:20:00")
    at_0925 = last_before("09:25:00")
    last = opening[-1]
    return {
        "as_of": last.get("time"),
        "samples": len(opening),
        "last_price": last.get("price"),
        "price_vs_prev_close_pct": _pct_change(last.get("price"), prev_close),
        "match_0920": at_0920.get("match") if at_0920 else None,
        "match_0925": at_0925.get("match") if at_0925 else None,
        "match_growth_0920_0925": (
            round(
                float(at_0925.get("match") or 0.0)
                / float(at_0920.get("match") or 1.0),
                3,
            )
            if at_0920 and at_0925 and float(at_0920.get("match") or 0.0) > 0
            else None
        ),
        "unmatched_0925": at_0925.get("unmatched") if at_0925 else None,
        "unmatched_side": (
            "buy"
            if at_0925 and int(at_0925.get("flag") or 0) > 0
            else "sell"
            if at_0925
            else None
        ),
    }


def _sector_snapshot(
    tdx: TdxMarketProvider,
    target_codes: list[str],
    max_blocks: int,
) -> tuple[list[dict[str, Any]], dict[str, list[str]], list[str]]:
    blocks = tdx.fetch_concept_blocks()
    target_code6 = {code[2:] if code.startswith(("sh", "sz", "bj")) else code for code in target_codes}
    code_by_code6 = {
        code[2:] if code.startswith(("sh", "sz", "bj")) else code: code
        for code in target_codes
    }
    by_code: dict[str, list[dict[str, Any]]] = {}
    for block in blocks:
        if block["name"] in BROAD_CONCEPTS:
            continue
        for code in block["codes"]:
            by_code.setdefault(code, []).append(block)

    concept_map: dict[str, list[str]] = {}
    selected: dict[tuple[str, str], dict[str, Any]] = {}
    for code6 in target_code6:
        candidates = sorted(
            by_code.get(code6, []),
            key=lambda block: (len(block["codes"]), block["name"]),
        )
        concept_map[code6] = [block["name"] for block in candidates[:3]]
        for block in candidates[:3]:
            key = (block["name"], block["index"])
            entry = selected.setdefault(
                key,
                {**block, "affected_codes": []},
            )
            entry["affected_codes"].append(code_by_code6[code6])

    ranked = sorted(
        selected.values(),
        key=lambda block: (-len(block["affected_codes"]), len(block["codes"]), block["name"]),
    )[: max(1, int(max_blocks))]
    errors = []

    def load(block: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if not block.get("index"):
            return None, ""
        try:
            bars = tdx.fetch_bars(Stock(f"sh{block['index']}", block["name"]), 6)
            if len(bars) < 2:
                return None, f"{block['name']}: 日K不足"
            change_1d = _pct_change(bars[-1].close, bars[-2].close)
            change_5d = _pct_change(bars[-1].close, bars[0].close)
            return (
                {
                    "name": block["name"],
                    "index_code": f"sh{block['index']}",
                    "members": len(block["codes"]),
                    "change_1d_pct": change_1d,
                    "change_5d_pct": change_5d,
                    "affected_codes": block["affected_codes"],
                },
                "",
            )
        except Exception as exc:  # noqa: BLE001 - sector-level degraded context
            return None, f"{block['name']}: {type(exc).__name__}: {exc}"

    rows = []
    with ThreadPoolExecutor(max_workers=min(4, len(ranked) or 1)) as executor:
        for row, error in executor.map(load, ranked):
            if row:
                rows.append(row)
            if error:
                errors.append(error)
    rows.sort(
        key=lambda row: row.get("change_1d_pct")
        if row.get("change_1d_pct") is not None
        else -999.0,
        reverse=True,
    )
    return rows, concept_map, errors


def _finance_snapshot(
    tdx: TdxMarketProvider,
    stocks: list[Stock],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    unique = {stock.code: stock for stock in stocks}
    rows = {}
    errors = []

    def load(stock: Stock) -> tuple[str, dict[str, Any] | None, str]:
        try:
            data = tdx.fetch_finance(stock)
            updated = str(data.get("UpdatedDate") or "")
            ipo = str(data.get("IPODate") or "")

            def amount_yi(field: str) -> float | None:
                value = data.get(field)
                if value is None:
                    return None
                return round(float(value) / 1_000_000_000.0, 2)

            return (
                stock.code,
                {
                    "updated_date": (
                        f"{updated[:4]}-{updated[4:6]}-{updated[6:8]}"
                        if len(updated) >= 8
                        else updated
                    ),
                    "ipo_date": (
                        f"{ipo[:4]}-{ipo[4:6]}-{ipo[6:8]}"
                        if len(ipo) >= 8
                        else ipo
                    ),
                    "industry_code": data.get("Industry"),
                    "total_shares": data.get("ZongGuBen"),
                    "float_shares": data.get("LiuTongGuBen"),
                    "shareholder_count": data.get("GuDongRenShu"),
                    "total_assets_yi": amount_yi("ZongZiChan"),
                    "net_assets_yi": amount_yi("JingZiChan"),
                    "revenue_yi": amount_yi("ZhuYingShouRu"),
                    "operating_profit_yi": amount_yi("YingYeLiRun"),
                    "net_profit_yi": amount_yi("JingLiRun"),
                    "amount_unit": "亿元",
                },
                "",
            )
        except Exception as exc:  # noqa: BLE001 - per-stock degraded context
            return stock.code, None, f"{stock.code}: {type(exc).__name__}: {exc}"

    with ThreadPoolExecutor(max_workers=min(4, len(unique) or 1)) as executor:
        for code, row, error in executor.map(load, unique.values()):
            if row:
                rows[code] = row
            if error:
                errors.append(error)
    return rows, errors


def _valuation_snapshot(
    tdx: TdxMarketProvider,
    stocks: list[Stock],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    rows = tdx.fetch_market_stats()
    market_names = {0: "sz", 1: "sh", 2: "bj"}
    wanted = {(stock.market, stock.code6): stock.code for stock in stocks}
    values: dict[str, dict[str, Any]] = {}
    for row in rows:
        code6 = str(row.get("Code") or "").zfill(6)
        market = market_names.get(int(row.get("Market") or 0))
        code = wanted.get((market, code6))
        if not code:
            continue
        raw_date = str(row.get("Date") or "")
        as_of = (
            f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
            if len(raw_date) >= 8
            else raw_date
        )
        values[code] = {
            "as_of": as_of,
            "pe_ttm": row.get("PETTM"),
            "pe_static": row.get("PEStatic"),
            "dividend_yield_pct": row.get("DivYield"),
            "trend_days": row.get("TrendDays"),
            "change_pct": row.get("ChangePct"),
            "return_5d_pct": row.get("Chg5"),
            "return_10d_pct": row.get("Chg10"),
            "return_20d_pct": row.get("Chg20"),
            "return_60d_pct": row.get("Chg60"),
            "return_ytd_pct": row.get("ChgYTD"),
        }
    missing = [stock.code for stock in stocks if stock.code not in values]
    return values, missing


def build_llm_context(cfg: dict[str, Any], focus: str) -> tuple[dict[str, Any], set[str]]:
    panel = build_panel_data(cfg, probe_tdx=True)
    data_gaps = list(panel.get("warnings") or [])
    llm_cfg = cfg.get("llm", {})
    tdx = TdxMarketProvider(
        str(cfg.get("data", {}).get("tdx_url") or "") or None,
        timeout=min(float(cfg.get("data", {}).get("request_timeout_s", 15)), 8.0),
        retries=max(1, int(cfg.get("data", {}).get("retries", 2))),
    )
    position_items = [
        dict(item)
        for item in (panel.get("paper") or {}).get("positions") or []
        if item.get("code")
    ]
    candidate_items = [
        dict(item)
        for item in (panel.get("signals") or [])[
            : int(llm_cfg.get("context_candidates", 12))
        ]
        if item.get("code")
    ]
    target_stocks = list(
        {
            str(item["code"]): Stock(
                str(item["code"]),
                str(item.get("name") or ""),
            )
            for item in [*position_items, *candidate_items]
        }.values()
    )
    index_stocks = [Stock(code, name) for code, name in INDEXES]
    quotes: dict[str, dict[str, Any]] = {}
    indices = []
    try:
        quotes = {
            quote["code"]: quote
            for quote in tdx.fetch_quotes([*index_stocks, *target_stocks])
        }
        for code, name in INDEXES:
            quote = quotes.get(code)
            if not quote:
                data_gaps.append(f"{code} {name} 指数报价缺失")
                continue
            indices.append(
                {
                    "code": code,
                    "name": name,
                    "price": quote.get("price"),
                    "pct_change": quote.get("pct_change"),
                    "open": quote.get("open"),
                    "high": quote.get("high"),
                    "low": quote.get("low"),
                    "prev_close": quote.get("prev_close"),
                    "amount": quote.get("amount"),
                }
            )
    except Exception as exc:  # noqa: BLE001 - explicit degraded context
        data_gaps.append(f"指数行情不可用: {type(exc).__name__}: {exc}")

    intraday_limit = max(1, int(llm_cfg.get("context_intraday", 24)))
    intraday_targets = target_stocks[:intraday_limit]
    if len(target_stocks) > len(intraday_targets):
        data_gaps.append(
            f"分时特征仅覆盖前 {len(intraday_targets)} 个目标，另有 "
            f"{len(target_stocks) - len(intraday_targets)} 个未请求"
        )
    intraday, intraday_errors = _fetch_intraday_snapshots(tdx, intraday_targets, quotes)
    if intraday_errors:
        data_gaps.append(
            f"分时特征缺失 {len(intraday_errors)} 只: "
            + " | ".join(intraday_errors[:3])
        )
    if intraday and all(
        not (item.get("up_count") or item.get("down_count"))
        for item in intraday.values()
    ):
        data_gaps.append("个股分时买卖家数不可用（TDX 5分钟K线未返回 UpCount/DownCount）")

    finance_limit = max(1, int(llm_cfg.get("context_finance", 24)))
    finance_stocks = list(
        {
            str(item["code"]): Stock(
                str(item["code"]),
                str(item.get("name") or ""),
            )
            for item in [*position_items, *candidate_items]
        }.values()
    )
    finance_targets = finance_stocks[:finance_limit]
    if len(finance_stocks) > finance_limit:
        data_gaps.append(
            f"财务摘要仅覆盖前 {len(finance_targets)} 个目标，另有 "
            f"{len(finance_stocks) - finance_limit} 个未请求"
        )
    finance, finance_errors = _finance_snapshot(tdx, finance_targets)
    if finance_errors:
        data_gaps.append(
            f"财务摘要缺失 {len(finance_errors)} 只: "
            + " | ".join(finance_errors[:3])
        )

    valuation: dict[str, dict[str, Any]] = {}
    try:
        valuation, valuation_missing = _valuation_snapshot(tdx, target_stocks)
        if valuation_missing:
            data_gaps.append(
                f"估值/趋势摘要缺失 {len(valuation_missing)} 只: "
                + ", ".join(valuation_missing[:5])
            )
    except Exception as exc:  # noqa: BLE001 - explicit degraded context
        data_gaps.append(f"估值/趋势摘要不可用: {type(exc).__name__}: {exc}")

    sector_heat: list[dict[str, Any]] = []
    concept_map: dict[str, list[str]] = {}
    try:
        sector_heat, concept_map, sector_errors = _sector_snapshot(
            tdx,
            [stock.code for stock in target_stocks],
            int(llm_cfg.get("context_sector_blocks", 8)),
        )
        if sector_errors:
            data_gaps.append(
                f"板块强度缺失 {len(sector_errors)} 个: "
                + " | ".join(sector_errors[:3])
            )
    except Exception as exc:  # noqa: BLE001 - explicit degraded context
        data_gaps.append(f"概念板块不可用: {type(exc).__name__}: {exc}")

    market_breadth: dict[str, Any] = {"status": "unavailable"}
    try:
        market_breadth = _market_breadth_snapshot(cfg, tdx)
    except Exception as exc:  # noqa: BLE001 - explicit degraded context
        data_gaps.append(f"市场宽度不可用: {type(exc).__name__}: {exc}")

    market_auction: dict[str, Any] = {}
    try:
        index_quote = quotes.get("sh000001") or {}
        market_auction = _auction_snapshot(tdx, index_quote.get("prev_close"))
    except Exception as exc:  # noqa: BLE001 - explicit degraded context
        data_gaps.append(f"集合竞价不可用: {type(exc).__name__}: {exc}")

    positions = []
    known_codes: set[str] = set()
    for item in position_items:
        code = str(item["code"])
        known_codes.add(code)
        positions.append(
            {
                "code": code,
                "name": item.get("name"),
                "quantity": item.get("quantity"),
                "entry_date": item.get("entry_date"),
                "entry_price": item.get("entry_price"),
                "last_price": item.get("last_price"),
                "pnl_pct": item.get("pnl_pct"),
                "current_bias_pct": item.get("current_bias_pct"),
                "ma_trend": item.get("ma_trend"),
                "stop_price": item.get("stop_price"),
                "held_trading_days": item.get("held_trading_days"),
                "exit_signal": item.get("exit_signal"),
                "exit_reason": item.get("exit_reason"),
                "intraday": intraday.get(code) or {},
                "concepts": concept_map.get(Stock(code).code6, []),
                "finance": finance.get(code) or {},
                "valuation": valuation.get(code) or {},
            }
        )
    candidates = []
    for item in candidate_items:
        code = str(item["code"])
        known_codes.add(code)
        signal = item.get("signal") or {}
        metrics = signal.get("metrics") or {}
        events = item.get("events") or {}
        candidates.append(
            {
                "code": code,
                "name": item.get("name"),
                "signal_date": signal.get("signal_date"),
                "close": metrics.get("close"),
                "ma20_bias_pct": metrics.get("ma20_bias_pct"),
                "ma60_bias_pct": metrics.get("ma60_bias_pct"),
                "amount_ratio": metrics.get("amount_ratio"),
                "avg_amount_20d_yi": metrics.get("avg_amount_20d_yi"),
                "max_entry_price": item.get("max_entry_price"),
                "filters_passed": (item.get("filters") or {}).get("passed"),
                "financial_dates": events.get("financial_dates") or [],
                "ex_dividend_dates": events.get("ex_dividend_dates") or [],
                "risk_events": events.get("risk_events") or [],
                "intraday": intraday.get(code) or {},
                "concepts": concept_map.get(Stock(code).code6, []),
                "finance": finance.get(code) or {},
                "valuation": valuation.get(code) or {},
            }
        )
    plan = panel.get("plan") or {}
    for item in plan.get("plans") or []:
        known_codes.add(str(item.get("code") or ""))
    decisions = []
    for item in (panel.get("decisions") or [])[
        : int(cfg.get("llm", {}).get("context_decisions", 20))
    ]:
        decisions.append(
            {
                "ts": item.get("ts"),
                "code": item.get("code"),
                "name": item.get("name"),
                "passed": item.get("passed"),
                "reasons": item.get("reasons"),
            }
        )
    context = {
        "as_of": panel.get("market_time"),
        "focus": focus,
        "strategy": {
            "name": panel.get("strategy_name"),
            "data_date": panel.get("data_date"),
            "rules": panel.get("rules"),
        },
        "market_indices": indices,
        "market_breadth": market_breadth,
        "market_auction": market_auction,
        "sector_heat": sector_heat,
        "portfolio": {
            key: (panel.get("paper") or {}).get(key)
            for key in (
                "initial_cash",
                "cash",
                "market_value",
                "equity",
                "unrealized_pnl",
                "realized_pnl",
                "total_return_pct",
            )
        },
        "positions": positions,
        "buy_plan": {
            "plan_id": plan.get("plan_id"),
            "signal_data_date": plan.get("signal_data_date"),
            "ending_gross_exposure_pct": plan.get("ending_gross_exposure_pct"),
            "plans": plan.get("plans") or [],
        },
        "candidates": candidates,
        "recent_decisions": decisions,
        "data_gaps": data_gaps,
        "guardrails": {
            "external_orders_allowed": False,
            "paper_only": True,
            "llm_may_not_change_rule_thresholds": True,
            "recommend_only_from_supplied_codes": True,
        },
    }
    return context, known_codes


def _system_prompt(focus: str) -> str:
    return f"""你是 A 股正乖离趋势延续系统的风险顾问，本轮重点是：{FOCUS_LABELS[focus]}。

必须遵守：
1. 只能使用输入 JSON 中的行情、持仓、计划、规则和决策记录，禁止编造新闻、公告、价格或代码。
2. 不得修改策略阈值，不得声称已下单。输出只是建议，系统仍为 Paper-only。
3. 正乖离策略只做趋势延续：优先识别过热、趋势破坏、止损和追高风险。
4. 只对输入中出现的股票代码给建议；没有把握就建议 watch，并写明数据缺口。
5. 优先使用 market_breadth、market_auction、intraday、sector_heat、valuation 和 finance
   判断承接、板块拥挤、估值与流动性；字段缺失时明确写 data_gaps，不得自行补造。
6. 输出严格 JSON 对象，不要 Markdown 或解释。
7. 对 buy_plan.plans 中的每只股票，trade_recommendations 必须给出 buy_ratio_pct：
   0 表示本次不买，100 表示买满该股计划仓位。买入比例不是置信度。
   实际新增总仓位 = 计划 position_pct × buy_ratio_pct / 100。
   风险偏高、数据不足或不宜追高时必须下调比例；不建议买入时明确写 0。

JSON 结构：
{{
  "market_regime": {{
    "label": "risk_on|neutral|risk_off",
    "summary": "大盘判断",
    "index_views": [{{"code": "...", "view": "..."}}],
    "risks": ["..."]
  }},
  "position_alerts": [
    {{"code": "...", "name": "...", "level": "info|warning|critical",
      "message": "...", "action": "hold|reduce|exit|watch"}}
  ],
  "trade_recommendations": [
    {{"code": "...", "name": "...", "action": "buy|hold|reduce|exit|watch",
      "urgency": "low|medium|high", "confidence": 0.0, "buy_ratio_pct": 0,
      "reason": "...", "constraints": "..."}}
  ],
  "overall": "给交易员的一段总结",
  "data_gaps": ["..."]
}}"""


def _chat(cfg: dict[str, Any], model: str, context: dict[str, Any], focus: str) -> dict[str, Any]:
    settings = _provider_settings(cfg)
    payload = _request_json(
        settings,
        "POST",
        "/chat/completions",
        {
            "model": model,
            "messages": [
                {"role": "system", "content": _system_prompt(focus)},
                {
                    "role": "user",
                    "content": json.dumps(context, ensure_ascii=False, separators=(",", ":")),
                },
            ],
            "response_format": {"type": "json_object"},
            "temperature": settings["temperature"],
            "max_tokens": settings["max_tokens"],
            "stream": False,
        },
    )
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LlmError(f"{settings['label']} 响应缺少 choices")
    choice = choices[0] if isinstance(choices[0], dict) else {}
    finish_reason = str(choice.get("finish_reason") or "")
    message = choice.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise LlmError(
            f"{settings['label']} 响应缺少文本内容"
            f"（finish_reason={finish_reason or 'unknown'}）"
        )
    if finish_reason == "length":
        raise LlmError(f"{settings['label']} 输出达到 max_tokens 上限，JSON 可能不完整")
    return {
        "value": _extract_json(content),
        "model": str(payload.get("model") or model),
        "usage": payload.get("usage") or {},
    }


def analyze(cfg: dict[str, Any], *, focus: str = "all", model: str | None = None) -> dict[str, Any]:
    if focus not in FOCUS_LABELS:
        raise ValueError(f"unsupported LLM focus: {focus}")
    llm = cfg.get("llm", {})
    if not bool(llm.get("enabled", True)):
        raise LlmError("LLM 功能未启用")
    settings = _provider_settings(cfg)
    context, known_codes = build_llm_context(cfg, focus)
    primary = str(model or settings["model"] or "").strip()
    fallback = str(settings["fallback_model"] or "").strip()
    candidates = list(dict.fromkeys(item for item in (primary, fallback) if item))
    if not candidates:
        raise LlmError(f"{settings['label']} 模型未配置")
    failures = []
    for candidate in candidates:
        try:
            response = _chat(cfg, candidate, context, focus)
            analysis = normalize_analysis(response["value"], known_codes)
            result = {
                "schema_version": "positive_bias.llm.v1",
                "generated_at": now_iso(),
                "provider": settings["provider"],
                "requested_model": primary,
                "model_used": response["model"],
                "focus": focus,
                "data_date": context["strategy"]["data_date"],
                "plan_id": (context.get("buy_plan") or {}).get("plan_id"),
                "context_summary": {
                    "as_of": context["as_of"],
                    "data_date": context["strategy"]["data_date"],
                    "indices": len(context["market_indices"]),
                    "market_breadth": (context.get("market_breadth") or {}).get("status"),
                    "sectors": len(context.get("sector_heat") or []),
                    "positions": len(context["positions"]),
                    "candidates": len(context["candidates"]),
                    "intraday": sum(
                        bool(item.get("intraday"))
                        for item in [*context["positions"], *context["candidates"]]
                    ),
                    "finance": sum(
                        bool(item.get("finance"))
                        for item in [*context["positions"], *context["candidates"]]
                    ),
                    "valuation": sum(
                        bool(item.get("valuation"))
                        for item in [*context["positions"], *context["candidates"]]
                    ),
                    "data_gaps": context["data_gaps"],
                },
                "analysis": analysis,
                "usage": response["usage"],
            }
            result["decision_count"] = record_buy_plan_decisions(
                cfg, result=result, context=context
            )
            write_json_artifact(cfg, "llm_analysis_latest.json", result)
            log_path = os.path.join(data_dir(cfg), "llm_analysis_log.jsonl")
            with open(log_path, "a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n"
                )
            return result
        except Exception as exc:  # noqa: BLE001 - bounded fallback model
            failures.append(f"{candidate}: {type(exc).__name__}: {exc}")
    raise LlmError(
        f"所有 {settings['label']} 模型均失败: " + " | ".join(failures)
    )


def llm_status(cfg: dict[str, Any]) -> dict[str, Any]:
    latest = read_json_artifact(cfg, "llm_analysis_latest.json", {}) or {}
    evaluation = read_json_artifact(cfg, "llm_evaluation_latest.json", {}) or {}
    llm = cfg.get("llm", {})
    settings = _provider_settings(cfg)
    providers = {}
    for provider in PROVIDER_LABELS:
        provider_cfg = {
            **cfg,
            "llm": {
                **llm,
                "active_provider": provider,
                "provider": provider,
            },
        }
        values = _provider_settings(provider_cfg)
        env_name = str(values["api_key_env"] or "")
        if env_name and (os.environ.get(env_name) or "").strip():
            key_source = "environment"
        elif values["api_key"]:
            key_source = "config"
        else:
            key_source = ""
        providers[provider] = {
            "provider": provider,
            "label": values["label"],
            "base_url": values["base_url"],
            "model": values["model"],
            "fallback_model": values["fallback_model"],
            "api_key_env": values["api_key_env"],
            "api_key_configured": bool(key_source),
            "api_key_source": key_source,
            "timeout_s": values["timeout_s"],
            "max_tokens": values["max_tokens"],
            "temperature": values["temperature"],
        }
    result = {
        "enabled": bool(llm.get("enabled", True)),
        "provider": settings["provider"],
        "active_provider": settings["provider"],
        "provider_label": settings["label"],
        "base_url": settings["base_url"],
        "selected_model": settings["model"],
        "fallback_model": settings["fallback_model"],
        "api_key_configured": providers[settings["provider"]]["api_key_configured"],
        "api_key_source": providers[settings["provider"]]["api_key_source"],
        "providers": providers,
        "auto_review": bool(llm.get("auto_review", False)),
        "models": [],
        "models_error": "",
        "latest": latest,
        "evaluation": evaluation,
    }
    try:
        result["models"] = list_models(cfg)
    except Exception as exc:  # noqa: BLE001 - status must expose model outage
        result["models_error"] = f"{type(exc).__name__}: {exc}"
    return result


def save_llm_config(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    provider = str(body.get("provider") or "").strip()
    if provider not in PROVIDER_LABELS:
        raise ValueError(f"provider 必须是 magpie 或 third_party: {provider or 'empty'}")
    model = str(body.get("model") or "").strip()
    if not model:
        raise ValueError("model 不能为空")
    path = str(cfg.get("_config_path") or "")
    if not path:
        raise ValueError("配置文件路径缺失")
    with open(path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    llm = raw.setdefault("llm", {})
    llm["active_provider"] = provider
    llm["provider"] = provider
    if "auto_review" in body:
        llm["auto_review"] = bool(body["auto_review"])
    base_url = str(body.get("base_url") or "").strip()
    fallback_model = str(body.get("fallback_model") or "").strip()
    api_key_env = str(body.get("api_key_env") or "").strip()
    api_key = str(body.get("api_key") or "").strip()
    timeout_s = float(body.get("timeout_s", 90))
    max_tokens = int(body.get("max_tokens", 4096))
    temperature = float(body.get("temperature", 0.0))
    if not 1 <= timeout_s <= 600:
        raise ValueError("timeout_s 必须在 1 到 600 秒之间")
    if not 256 <= max_tokens <= 65536:
        raise ValueError("max_tokens 必须在 256 到 65536 之间")
    if not 0 <= temperature <= 2:
        raise ValueError("temperature 必须在 0 到 2 之间")
    if provider == "magpie":
        available = {
            item["id"]
            for item in list_models(
                {
                    **cfg,
                    "llm": {
                        **llm,
                        "active_provider": "magpie",
                        "provider": "magpie",
                    },
                }
            )
        }
        if model not in available:
            raise ValueError(f"Magpie 中不存在模型: {model}")
        llm["model"] = model
        if "fallback_model" in body:
            llm["fallback_model"] = fallback_model
        if "api_key_env" in body:
            llm["api_key_env"] = api_key_env
        if api_key:
            llm["api_key"] = api_key
        if "timeout_s" in body:
            llm["timeout_s"] = timeout_s
        if "max_tokens" in body:
            llm["max_tokens"] = max_tokens
        if "temperature" in body:
            llm["temperature"] = temperature
    else:
        parsed = urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("third_party.base_url 必须是 http(s) 地址")
        third_party = llm.setdefault("third_party", {})
        third_party.update(
            {
                "label": PROVIDER_LABELS["third_party"],
                "base_url": base_url.rstrip("/"),
                "model": model,
                "fallback_model": fallback_model,
                "api_key_env": api_key_env,
                "timeout_s": timeout_s,
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
        )
        if api_key:
            third_party["api_key"] = api_key
    directory = os.path.dirname(path)
    fd, temp = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=directory)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(raw, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    has_direct_key = bool(
        str(llm.get("api_key") or "").strip()
        or str((llm.get("third_party") or {}).get("api_key") or "").strip()
    )
    if has_direct_key:
        os.chmod(temp, 0o600)
    os.replace(temp, path)
    return {
        "ok": True,
        "provider": provider,
        "model": model,
        "auto_review": bool(llm.get("auto_review", False)),
        "api_key_configured": bool(
            api_key
            or (api_key_env and (os.environ.get(api_key_env) or "").strip())
            or (
                provider == "magpie"
                and str(llm.get("api_key") or "").strip()
            )
            or (
                provider == "third_party"
                and str((llm.get("third_party") or {}).get("api_key") or "").strip()
            )
        ),
    }


def save_model_choice(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    settings = _provider_settings(cfg)
    return save_llm_config(
        cfg,
        {
            **body,
            "provider": settings["provider"],
        },
    )


def llm_model_action(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    return save_model_choice(cfg, body)


def llm_config_action(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    return save_llm_config(cfg, body)


def llm_analysis_action(
    cfg: dict[str, Any],
    options: dict[str, Any],
    progress: Callable[[str], None],
) -> dict[str, Any]:
    if options.get("automatic") and not bool(cfg.get("llm", {}).get("auto_review", False)):
        return {
            "ok": True,
            "skipped": "auto_review_disabled",
            "message": "LLM 自动复核未开启",
        }
    focus = str(options.get("focus") or "all")
    progress("构建指数、持仓、计划与规则快照")
    result = analyze(cfg, focus=focus, model=options.get("model"))
    analysis = result["analysis"]
    progress(f"模型 {result['model_used']} 完成分析")
    return {
        "ok": True,
        "model_used": result["model_used"],
        "generated_at": result["generated_at"],
        "market_regime": analysis["market_regime"]["label"],
        "alerts": len(analysis["position_alerts"]),
        "recommendations": len(analysis["trade_recommendations"]),
        "overall": analysis["overall"],
    }
