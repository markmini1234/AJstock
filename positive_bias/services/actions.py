"""Dashboard actions implemented in-process on top of the existing services."""

from __future__ import annotations

import random
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from typing import Any, Callable
from zoneinfo import ZoneInfo

from positive_bias.core.calendar import session_is_allowed
from positive_bias.core.exit_rules import evaluate_exit
from positive_bias.core.models import Position, Stock
from positive_bias.core.primitives import floor_lot
from positive_bias.data.tdx import TdxMarketProvider
from positive_bias.data.universe import load_universe

from .backtest import load_backtest_bars, simulate
from .config import resolve_path, with_runtime_overrides
from .llm import buy_ratio_from_advice
from .paper import (
    account_equity,
    buy_from_plan,
    load_account,
    record_peak,
    reset_account,
    sell_position,
)
from .planner import plan_buys
from .scanner import build_market_provider, run_scan
from .storage import read_json_artifact, write_json_artifact


def scan_action(
    cfg: dict[str, Any],
    options: dict[str, Any],
    progress: Callable[[str], None],
) -> dict[str, Any]:
    runtime = with_runtime_overrides(
        cfg,
        max_workers=options.get("workers"),
        cache_hours=options.get("cache_hours"),
        fail_closed_events=options.get("fail_closed_events"),
    )
    result = run_scan(
        runtime,
        limit=options.get("limit"),
        force_stale=bool(options.get("force_stale", False)),
        progress=progress,
    )
    progress("扫描产物已写入 data/")
    return result["summary"]


def plan_action(
    cfg: dict[str, Any],
    options: dict[str, Any],
    progress: Callable[[str], None],
) -> dict[str, Any]:
    progress("读取待购池")
    pending = read_json_artifact(cfg, "pending_buys.json")
    if not pending:
        raise RuntimeError("pending_buys.json 不存在，请先扫描")
    account = load_account(cfg)
    held = [
        dict(value, code=code)
        for code, value in (account.get("positions") or {}).items()
        if isinstance(value, dict)
    ]
    if options.get("capital") not in (None, ""):
        capital = float(options["capital"])
    else:
        capital = account_equity(account)
        if capital <= 0:
            capital = float(cfg.get("paper", {}).get("initial_cash", 1_000_000))
    result = plan_buys(pending, cfg, capital=capital, existing_positions=held)
    write_json_artifact(cfg, "buy_plan_latest.json", result)
    progress(f"生成 {len(result['plans'])} 笔计划")
    return {
        "plans": len(result["plans"]),
        "skipped": len(result["skipped"]),
        "ending_gross_exposure_pct": result["ending_gross_exposure_pct"],
    }


def backtest_action(
    cfg: dict[str, Any],
    options: dict[str, Any],
    progress: Callable[[str], None],
) -> dict[str, Any]:
    universe_path = resolve_path(
        options.get("universe")
        or cfg.get("universe", {}).get("path", "data/universe_hs.json")
    )
    all_stocks = load_universe(universe_path or "", cfg)
    sample = max(1, int(options.get("sample", 30)))
    if sample < len(all_stocks):
        random.seed(int(options.get("seed", 42)))
        stocks = sorted(random.sample(all_stocks, sample), key=lambda stock: stock.code)
    else:
        stocks = all_stocks
    depth = max(120, int(options.get("bars", cfg.get("backtest", {}).get("kline_count", 800))))
    runtime = dict(cfg)
    runtime["data"] = dict(cfg.get("data", {}), kline_count=depth)
    provider = build_market_provider(runtime)
    progress(f"加载 {len(stocks)} 只股票、最多 {depth} 根日K")
    bars, errors = load_backtest_bars(
        provider,
        stocks,
        runtime,
        max_workers=int(options.get("workers", 8)),
    )
    progress(f"行情完成，成功 {len(bars)} 只，失败 {len(errors)} 只；开始组合回测")
    result = simulate(
        runtime,
        stocks,
        bars,
        start=options.get("start"),
        end=options.get("end"),
        max_workers=1,
    )
    result["errors"] = errors
    write_json_artifact(cfg, "backtest_latest.json", result)
    progress(
        f"回测完成：{result['metrics']['trades']} 笔，"
        f"收益 {result['metrics']['total_return_pct']:+.2f}%"
    )
    return result["metrics"]


def paper_buy_action(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    account = buy_from_plan(
        cfg,
        code=str(body.get("code") or ""),
        price=float(body.get("price") or 0.0),
        quantity=int(body["quantity"]) if body.get("quantity") not in (None, "") else None,
        trade_date=body.get("trade_date") or None,
    )
    return {"ok": True, "cash": account["cash"], "positions": len(account["positions"])}


def paper_sell_action(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    record = sell_position(
        cfg,
        code=str(body.get("code") or ""),
        price=float(body.get("price") or 0.0),
        quantity=int(body["quantity"]) if body.get("quantity") not in (None, "") else None,
        reason=str(body.get("reason") or "manual"),
        trade_date=body.get("trade_date") or None,
    )
    return {"ok": True, "trade": record}


def paper_reset_action(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    if body.get("confirm") is not True:
        raise ValueError("重置 paper 账户需要 confirm=true")
    account = reset_account(cfg)
    return {"ok": True, "cash": account["cash"]}


def paper_auto_open_action(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Paper-buy eligible next-session plans at the current TDX quote."""
    plan_doc = read_json_artifact(cfg, "buy_plan_latest.json", {}) or {}
    plans = list(plan_doc.get("plans") or [])
    if not plans:
        return {
            "ok": True,
            "executed": [],
            "skipped": [{"reason": "no_plans"}],
            "pending_remaining": 0,
            "retryable": False,
        }
    if body.get("trade_date"):
        today = str(body["trade_date"])[:10]
    else:
        try:
            tz = ZoneInfo(str(cfg.get("timezone", "Asia/Shanghai")))
            today = datetime.now(tz).date().isoformat()
        except Exception:  # noqa: BLE001
            today = date.today().isoformat()
    signal_date = str(plan_doc.get("signal_data_date") or "")
    max_pending = int(cfg.get("entry", {}).get("max_pending_sessions", 1))
    if not session_is_allowed(signal_date, today, cfg, max_pending_sessions=max_pending):
        return {
            "ok": True,
            "executed": [],
            "skipped": [{"reason": "plan_not_for_next_session"}],
            "pending_remaining": 0,
            "retryable": False,
        }
    if not body.get("trade_date"):
        try:
            now = datetime.now(ZoneInfo(str(cfg.get("timezone", "Asia/Shanghai"))))
        except Exception:  # noqa: BLE001
            now = datetime.now()
        window = int(cfg.get("entry", {}).get("window_minutes", 30))
        start = 9 * 60 + 31
        end = start + max(window, 1) - 1
        minutes = now.hour * 60 + now.minute
        if minutes < start or minutes > end:
            return {
                "ok": True,
                "trade_date": today,
                "executed": [],
                "skipped": [{"reason": "outside_buy_window"}],
                "pending_remaining": len(plans),
                "retryable": minutes < start,
            }
    account = load_account(cfg)
    held = set(account.get("positions") or {})
    llm_doc = read_json_artifact(cfg, "llm_analysis_latest.json", {}) or {}
    llm_analysis = llm_doc.get("analysis") if isinstance(llm_doc, dict) else {}
    llm_date = str(llm_doc.get("data_date") or (llm_doc.get("context_summary") or {}).get("data_date") or "")
    plan_date = str(plan_doc.get("signal_data_date") or "")
    if not plan_date or llm_date != plan_date:
        return {
            "ok": True,
            "trade_date": today,
            "executed": [],
            "skipped": [{"reason": "llm_advice_stale_or_plan_date_unknown", "plan_data_date": plan_date or None, "llm_data_date": llm_date or None}],
            "pending_remaining": len(plans),
            "retryable": True,
        }
    advice_by_code = {
        str(item.get("code")): dict(item)
        for item in ((llm_analysis or {}).get("trade_recommendations") or [])
        if isinstance(item, dict) and item.get("code")
    }
    provider = TdxMarketProvider(
        str(cfg.get("data", {}).get("tdx_url") or "") or None,
        timeout=min(float(cfg.get("data", {}).get("request_timeout_s", 15)), 8.0),
        retries=1,
    )
    stocks = [
        Stock(str(item.get("code")), str(item.get("name") or ""))
        for item in plans
        if str(item.get("code")) not in held
    ]
    quotes = {quote["code"]: quote for quote in provider.fetch_quotes(stocks)}
    executed = []
    skipped = []
    no_buy = set()
    lot_size = int(cfg.get("entry", {}).get("lot_size", 100))
    for plan in plans:
        code = str(plan.get("code") or "")
        if code in held:
            skipped.append({"code": code, "reason": "already_held"})
            continue
        advice = advice_by_code.get(code)
        if not advice or advice.get("buy_ratio_pct") is None:
            no_buy.add(code)
            skipped.append({"code": code, "reason": "llm_buy_ratio_missing"})
            continue
        buy_ratio = buy_ratio_from_advice(advice)
        planned_quantity = int(plan.get("quantity") or 0)
        quantity = floor_lot(planned_quantity * buy_ratio, lot_size)
        if quantity <= 0:
            no_buy.add(code)
            skipped.append(
                {
                    "code": code,
                    "reason": "llm_no_buy",
                    "buy_ratio_pct": round(buy_ratio * 100.0, 2),
                }
            )
            continue
        quote = quotes.get(code)
        if not quote:
            skipped.append({"code": code, "reason": "quote_missing"})
            continue
        price = float(quote.get("price") or 0.0)
        cap = float(plan.get("max_entry_price") or 0.0)
        if price <= 0 or price > cap:
            skipped.append({"code": code, "reason": "above_chase_cap", "price": price, "cap": cap})
            continue
        try:
            buy_from_plan(
                cfg,
                code=code,
                price=price,
                quantity=quantity,
                trade_date=today,
            )
            executed.append(
                {
                    "code": code,
                    "price": price,
                    "quantity": quantity,
                    "buy_ratio_pct": round(buy_ratio * 100.0, 2),
                }
            )
        except Exception as exc:  # noqa: BLE001 - continue remaining plans
            skipped.append({"code": code, "reason": str(exc)})
    latest_account = load_account(cfg)
    latest_held = set(latest_account.get("positions") or {})
    pending_remaining = sum(
        1
        for plan in plans
        if str(plan.get("code") or "") not in latest_held
        and str(plan.get("code") or "") not in no_buy
    )
    return {
        "ok": True,
        "trade_date": today,
        "executed": executed,
        "skipped": skipped,
        "pending_remaining": pending_remaining,
        "retryable": pending_remaining > 0,
    }


def paper_auto_exit_action(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Evaluate all paper positions with TDX quotes and close any exit signals."""
    account = load_account(cfg)
    positions = [
        dict(value, code=code)
        for code, value in (account.get("positions") or {}).items()
        if isinstance(value, dict)
    ]
    if not positions:
        return {"ok": True, "sold": [], "held": []}
    if body.get("trade_date"):
        today = str(body["trade_date"])[:10]
    else:
        try:
            tz = ZoneInfo(str(cfg.get("timezone", "Asia/Shanghai")))
            today = datetime.now(tz).date().isoformat()
        except Exception:  # noqa: BLE001
            today = date.today().isoformat()
    tdx = TdxMarketProvider(
        str(cfg.get("data", {}).get("tdx_url") or "") or None,
        timeout=min(float(cfg.get("data", {}).get("request_timeout_s", 15)), 8.0),
        retries=1,
    )
    provider = build_market_provider(cfg)
    stocks = [Stock(item["code"], str(item.get("name") or "")) for item in positions]
    quotes = {quote["code"]: quote for quote in tdx.fetch_quotes(stocks)}

    def load_bars(item: dict[str, Any]):
        return item["code"], provider.fetch_bars(Stock(item["code"]), 120)

    with ThreadPoolExecutor(max_workers=min(6, len(positions))) as executor:
        bars_by_code = dict(executor.map(load_bars, positions))
    sold = []
    held = []
    for item in positions:
        code = str(item["code"])
        quote = quotes.get(code) or {}
        bars = bars_by_code.get(code) or []
        if not bars or (not quote.get("price") and bars[-1].date != today):
            held.append({"code": code, "reason": "market_data_unavailable_or_stale"})
            continue
        price = float(quote.get("price") or bars[-1].close)
        position = Position(
            code=code,
            entry_date=str(item.get("entry_date")),
            entry_price=float(item.get("entry_price")),
            quantity=int(item.get("quantity")),
            peak_price=float(item.get("peak_price") or item["entry_price"]),
            entry_bias_pct=float(item.get("entry_bias_pct") or 0.0),
        )
        decision = evaluate_exit(
            position,
            bars,
            cfg,
            current_price=price,
            current_date=today,
            intraday_low=quote.get("low"),
            intraday_high=quote.get("high"),
            intraday_open=quote.get("open"),
        )
        if decision.sell:
            fill = float(decision.price or price)
            record = sell_position(
                cfg,
                code=code,
                price=fill,
                reason=decision.reason,
                trade_date=today,
            )
            sold.append(
                {
                    "code": code,
                    "price": fill,
                    "reason": decision.reason,
                    "pnl_amount": record.get("pnl_amount"),
                }
            )
        else:
            updated_peak = decision.metrics.get("updated_peak")
            if updated_peak is not None:
                record_peak(cfg, code, float(updated_peak))
            held.append({"code": code, "reason": decision.reason})
    return {"ok": True, "trade_date": today, "sold": sold, "held": held}
