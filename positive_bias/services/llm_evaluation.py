"""Delayed evaluation of LLM buy-plan vetoes against the strategy baseline."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from positive_bias.core.models import Bar, Stock

from .llm_decisions import load_decisions
from .scanner import build_market_provider
from .storage import now_iso, write_json_artifact


def _outcome(
    decision: dict[str, Any],
    bars: list[Bar],
    cfg: dict[str, Any],
    horizon: int,
) -> dict[str, Any]:
    code = str(decision["code"])
    signal_date = str(decision.get("signal_date") or decision.get("plan_data_date") or "")
    ordered = sorted((bar for bar in bars if bar.date > signal_date), key=lambda bar: bar.date)
    base = {"decision_id": decision["decision_id"], "code": code, "horizon": horizon}
    if not ordered:
        return {**base, "status": "pending"}
    cap = float(decision.get("max_entry_price") or 0.0)
    slippage = float(cfg.get("backtest", {}).get("slippage_bps", 5.0)) / 10000.0
    entry = ordered[0]
    entry_price = entry.open * (1.0 + slippage)
    if cap <= 0 or entry_price > cap:
        return {
            **base,
            "status": "not_executable",
            "entry_date": entry.date,
            "entry_price": round(entry_price, 4),
            "max_entry_price": cap,
        }
    if len(ordered) < horizon:
        return {**base, "status": "pending", "entry_date": entry.date}
    window = ordered[:horizon]
    exit_bar = window[-1]
    fee_bps = float(cfg.get("backtest", {}).get("fee_bps", 3.0))
    stamp_bps = float(cfg.get("backtest", {}).get("stamp_tax_bps", 5.0))
    gross = exit_bar.close / entry_price - 1.0
    net_return = gross - (2.0 * fee_bps + stamp_bps) / 10000.0
    max_return = max(bar.high / entry_price - 1.0 for bar in window)
    max_drawdown = min(bar.low / entry_price - 1.0 for bar in window)
    evaluation_cfg = cfg.get("llm_evaluation", {})
    good_limit = float(evaluation_cfg.get("good_veto_max_return_pct", -3.0))
    false_limit = float(evaluation_cfg.get("false_veto_min_return_pct", 3.0))
    net_pct = net_return * 100.0
    outcome = "good_veto" if net_pct <= good_limit else (
        "false_veto" if net_pct >= false_limit else "neutral"
    )
    return {
        **base,
        "status": "complete",
        "outcome": outcome,
        "entry_date": entry.date,
        "exit_date": exit_bar.date,
        "entry_price": round(entry_price, 4),
        "exit_price": round(exit_bar.close, 4),
        "net_return_pct": round(net_pct, 4),
        "max_return_pct": round(max_return * 100.0, 4),
        "max_drawdown_pct": round(max_drawdown * 100.0, 4),
    }


def evaluate_llm_vetoes(
    cfg: dict[str, Any],
    *,
    horizons: tuple[int, ...] = (1, 3, 5, 10),
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    decisions = [
        row for row in load_decisions(cfg)
        if (not from_date or str(row.get("plan_data_date") or "") >= from_date)
        and (not to_date or str(row.get("plan_data_date") or "") <= to_date)
    ]
    latest_by_plan_code: dict[tuple[str, str], dict[str, Any]] = {}
    for row in decisions:
        key = (str(row.get("plan_id") or row["decision_id"]), str(row["code"]))
        latest_by_plan_code[key] = row
    decisions = list(latest_by_plan_code.values())
    provider = build_market_provider(cfg)
    stocks = {
        str(row["code"]): Stock(str(row["code"]), str(row.get("name") or ""))
        for row in decisions
    }
    bars_by_code: dict[str, list[Bar]] = {}
    errors: list[dict[str, str]] = []

    def load(item: tuple[str, Stock]) -> tuple[str, list[Bar], str | None]:
        code, stock = item
        try:
            bars = provider.fetch_bars(
                stock, int(cfg.get("backtest", {}).get("kline_count", 800))
            )
            return code, bars, None
        except Exception as exc:
            return code, [], f"{type(exc).__name__}: {exc}"

    if stocks:
        with ThreadPoolExecutor(max_workers=min(8, len(stocks))) as executor:
            for code, bars, error in executor.map(load, stocks.items()):
                bars_by_code[code] = bars
                if error:
                    errors.append({"code": code, "error": error})

    outcomes = [
        _outcome(
            decision,
            bars_by_code.get(str(decision["code"]), []),
            cfg,
            horizon,
        )
        for decision in decisions
        for horizon in horizons
    ]
    summary: dict[str, Any] = {}
    for horizon in horizons:
        rows = [row for row in outcomes if row["horizon"] == horizon]
        complete = [row for row in rows if row["status"] == "complete"]
        good = sum(row.get("outcome") == "good_veto" for row in complete)
        false = sum(row.get("outcome") == "false_veto" for row in complete)
        summary[str(horizon)] = {
            "evaluated": len(complete),
            "pending": sum(row["status"] == "pending" for row in rows),
            "not_executable": sum(row["status"] == "not_executable" for row in rows),
            "good_veto": good,
            "false_veto": false,
            "neutral": len(complete) - good - false,
            "veto_accuracy_pct": round(good / len(complete) * 100.0, 2) if complete else None,
            "false_veto_pct": round(false / len(complete) * 100.0, 2) if complete else None,
            "average_net_return_pct": (
                round(sum(row["net_return_pct"] for row in complete) / len(complete), 4)
                if complete
                else None
            ),
        }
    report = {
        "schema_version": "positive_bias.llm_evaluation.v1",
        "generated_at": now_iso(),
        "decision_count": len(decisions),
        "errors": errors,
        "summary": summary,
        "outcomes": outcomes,
    }
    write_json_artifact(cfg, "llm_evaluation_latest.json", report)
    return report
