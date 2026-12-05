"""Build the dashboard read model from artifacts, TDX and the paper account."""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from positive_bias.core.exit_rules import evaluate_exit
from positive_bias.core.models import Position, Stock
from positive_bias.data.tdx import TdxMarketProvider

from .paper import load_account, record_peak
from .scanner import build_market_provider
from .storage import data_dir, load_json, now_iso, read_json_artifact


def _enrich_positions(
    cfg: dict[str, Any],
    account: dict[str, Any],
    tdx: TdxMarketProvider,
    provider,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw_positions = [
        dict(value, code=code)
        for code, value in (account.get("positions") or {}).items()
        if isinstance(value, dict)
    ]
    if not raw_positions:
        return [], {}
    stocks = [Stock(code=item["code"], name=str(item.get("name") or "")) for item in raw_positions]
    try:
        quotes = {quote["code"]: quote for quote in tdx.fetch_quotes(stocks)}
    except Exception:  # noqa: BLE001 - fall back to daily close
        quotes = {}

    def load_bars(item: dict[str, Any]):
        try:
            stock = next(stock for stock in stocks if stock.code == item["code"])
            return item["code"], provider.fetch_bars(stock, 120)
        except Exception:
            return item["code"], []

    with ThreadPoolExecutor(max_workers=min(6, len(raw_positions))) as executor:
        bars_by_code = dict(executor.map(load_bars, raw_positions))

    market_value = 0.0
    unrealized = 0.0
    enriched = []
    for item in raw_positions:
        code = item["code"]
        quote = quotes.get(code) or {}
        bars = bars_by_code.get(code) or []
        last_price = float(quote.get("price") or (bars[-1].close if bars else item["entry_price"]))
        quantity = int(item.get("quantity") or 0)
        entry_price = float(item.get("entry_price") or 0.0)
        value = round(last_price * quantity, 2)
        pnl = round(value - float(item.get("cost_basis") or entry_price * quantity), 2)
        market_value += value
        unrealized += pnl
        position = Position(
            code=code,
            entry_date=str(item.get("entry_date")),
            entry_price=entry_price,
            quantity=quantity,
            peak_price=float(item.get("peak_price") or entry_price),
            entry_bias_pct=float(item.get("entry_bias_pct") or 0.0),
        )
        current_date = _market_today(cfg)
        decision = evaluate_exit(
            position,
            bars,
            cfg,
            current_price=last_price,
            current_date=current_date,
            intraday_low=quote.get("low"),
            intraday_high=quote.get("high"),
            intraday_open=quote.get("open"),
        )
        updated_peak = decision.metrics.get("updated_peak")
        if updated_peak is not None:
            record_peak(cfg, code, float(updated_peak))
        enriched.append(
            {
                **item,
                "last_price": round(last_price, 3),
                "pct_change": quote.get("pct_change"),
                "market_value": value,
                "pnl_amount": pnl,
                "pnl_pct": round((last_price / entry_price - 1.0) * 100.0, 4)
                if entry_price > 0
                else 0.0,
                "quote_source": quote.get("source") or ("bars" if bars else "entry"),
                "held_trading_days": decision.metrics.get("held_trading_days"),
                "ma_trend": decision.metrics.get("ma_trend"),
                "current_bias_pct": decision.metrics.get("current_bias_pct"),
                "stop_price": decision.metrics.get("stop_price"),
                "exit_signal": decision.sell,
                "exit_reason": decision.reason,
                "exit_detail": decision.metrics,
            }
        )
    return enriched, {
        "market_value": round(market_value, 2),
        "unrealized_pnl": round(unrealized, 2),
        "quote_count": len(quotes),
    }


def _market_today(cfg: dict[str, Any]) -> str:
    try:
        tz = ZoneInfo(str(cfg.get("timezone", "Asia/Shanghai")))
        return datetime.now(tz).date().isoformat()
    except Exception:  # noqa: BLE001
        return date.today().isoformat()


def build_panel_data(cfg: dict[str, Any], *, probe_tdx: bool = True) -> dict[str, Any]:
    scan = read_json_artifact(cfg, "scan_latest.json", {}) or {}
    plan = read_json_artifact(cfg, "buy_plan_latest.json", {}) or {}
    backtest = read_json_artifact(cfg, "backtest_latest.json", {}) or {}
    llm_latest = read_json_artifact(cfg, "llm_analysis_latest.json", {}) or {}
    llm_evaluation = read_json_artifact(cfg, "llm_evaluation_latest.json", {}) or {}
    if not isinstance(llm_latest, dict):
        llm_latest = {}
    account = load_account(cfg)
    market = build_market_provider(cfg)
    timeout = float(cfg.get("data", {}).get("request_timeout_s", 15))
    tdx = TdxMarketProvider(
        str(cfg.get("data", {}).get("tdx_url") or "") or None,
        timeout=min(timeout, 8.0),
        retries=1,
    )
    sample_codes = [
        str(item.get("code"))
        for item in scan.get("candidates", [])[:1]
        if isinstance(item, dict) and item.get("code")
    ]
    tdx_health = (
        tdx.health(sample_code=sample_codes[0] if sample_codes else "sh600519")
        if probe_tdx
        else {"name": "tdx", "url": tdx.base_url, "online": None, "latency_ms": None}
    )
    positions, paper_market = _enrich_positions(cfg, account, tdx, market)
    closed = list(reversed(account.get("closed") or []))[:30]
    realized = sum(float(item.get("pnl_amount") or 0.0) for item in account.get("closed") or [])
    market_value = float(paper_market.get("market_value") or 0.0)
    cash = float(account.get("cash") or 0.0)
    initial = float(account.get("initial_cash") or 0.0)
    equity = round(cash + market_value, 2)

    decisions = []
    log_path = os.path.join(data_dir(cfg), "decision_log.jsonl")
    try:
        with open(log_path, "r", encoding="utf-8") as handle:
            lines = handle.readlines()[-30:]
        decisions = [json.loads(line) for line in lines if line.strip()]
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        decisions = []

    curve = (backtest.get("equity_curve") or [])[-180:]
    if len(curve) > 120:
        step = max(1, len(curve) // 120)
        curve = curve[::step]
        if curve and curve[-1] != backtest["equity_curve"][-1]:
            curve.append(backtest["equity_curve"][-1])
    try:
        tz = ZoneInfo(str(cfg.get("timezone", "Asia/Shanghai")))
        market_time = datetime.now(tz).isoformat(timespec="seconds")
    except Exception:  # noqa: BLE001
        market_time = now_iso()
    llm_analysis = (
        llm_latest.get("analysis")
        if isinstance(llm_latest, dict) and isinstance(llm_latest.get("analysis"), dict)
        else {}
    )
    llm_trade_advice = {
        str(item.get("code")): dict(item)
        for item in (llm_analysis.get("trade_recommendations") or [])
        if isinstance(item, dict) and item.get("code")
    }
    llm_position_alerts = {
        str(item.get("code")): dict(item)
        for item in (llm_analysis.get("position_alerts") or [])
        if isinstance(item, dict) and item.get("code")
    }
    return {
        "generated_at": now_iso(),
        "market_time": market_time,
        "strategy_name": cfg.get("strategy_name"),
        "data_date": scan.get("data_date"),
        "summary": scan.get("summary", {}),
        "warnings": scan.get("warnings", []),
        "signals": scan.get("candidates", []),
        "plan": plan,
        "llm": {
            "generated_at": llm_latest.get("generated_at"),
            "model_used": llm_latest.get("model_used"),
            "trade_advice": llm_trade_advice,
            "position_alerts": llm_position_alerts,
            "market_regime": llm_analysis.get("market_regime") or {},
            "overall": llm_analysis.get("overall") or "",
            "data_gaps": llm_analysis.get("data_gaps")
            or (llm_latest.get("context_summary") or {}).get("data_gaps")
            or [],
            "evaluation": llm_evaluation.get("summary", {}) if isinstance(llm_evaluation, dict) else {},
        },
        "backtest": {
            "metrics": backtest.get("metrics", {}),
            "start": backtest.get("start"),
            "end": backtest.get("end"),
            "stock_count": backtest.get("stock_count", 0),
            "equity_curve": curve,
            "trades": (backtest.get("trades") or [])[-12:][::-1],
            "event_filter": backtest.get("event_filter"),
        },
        "paper": {
            "initial_cash": initial,
            "cash": round(cash, 2),
            "market_value": market_value,
            "equity": equity,
            "unrealized_pnl": float(paper_market.get("unrealized_pnl") or 0.0),
            "realized_pnl": round(realized, 2),
            "total_pnl": round(equity - initial, 2),
            "total_return_pct": round((equity / initial - 1.0) * 100.0, 4)
            if initial > 0
            else 0.0,
            "positions": positions,
            "closed": closed,
        },
        "tdx": {
            **tdx_health,
            "provider": cfg.get("data", {}).get("provider", "auto"),
            "route": cfg.get("data", {}).get("fallback_provider_order", []),
        },
        "rules": {
            "signal": cfg.get("signal", {}),
            "entry": cfg.get("entry", {}),
            "exit": cfg.get("exit", {}),
        },
        "decisions": decisions[-15:][::-1],
        "execution": {
            "enabled": bool(cfg.get("execution", {}).get("enabled", False)),
            "mode": "paper",
        },
    }


def load_cached_bars(cfg: dict[str, Any], code: str, limit: int = 60) -> list[dict[str, Any]]:
    """Read cached daily bars for a stock and compute MA20/MA60 for chart display."""
    safe_code = "".join(ch for ch in str(code or "").lower() if ch.isalnum())
    if not safe_code:
        return []
    cache_dir = os.path.join(data_dir(cfg), "cache")
    if not os.path.isdir(cache_dir):
        return []
    prefix = f"{safe_code}_"
    candidates = [
        os.path.join(cache_dir, name)
        for name in os.listdir(cache_dir)
        if name.startswith(prefix) and name.endswith(".json")
    ]
    if not candidates:
        return []
    candidates.sort(key=lambda path: os.path.getmtime(path), reverse=True)
    raw = load_json(candidates[0], [])
    if isinstance(raw, dict):
        raw = raw.get("bars") or []
    if not isinstance(raw, list) or not raw:
        return []
    closes: list[float] = []
    enriched: list[dict[str, Any]] = []
    for bar in raw:
        if not isinstance(bar, dict):
            continue
        try:
            close = float(bar.get("close") or 0.0)
            open_price = float(bar.get("open") or close)
            high = float(bar.get("high") or max(open_price, close))
            low = float(bar.get("low") or min(open_price, close))
        except (TypeError, ValueError):
            continue
        closes.append(close)
        ma20 = round(sum(closes[-20:]) / 20.0, 4) if len(closes) >= 20 else None
        ma60 = round(sum(closes[-60:]) / 60.0, 4) if len(closes) >= 60 else None
        enriched.append(
            {
                "date": str(bar.get("date") or ""),
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
                "volume": float(bar.get("volume") or 0.0),
                "amount": float(bar.get("amount") or 0.0),
                "ma20": ma20,
                "ma60": ma60,
            }
        )
    return enriched[-max(1, int(limit)) :]
