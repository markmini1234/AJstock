"""Turn pending signals into bounded next-session buy plans."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from positive_bias.core.entry_rules import build_buy_intent
from positive_bias.core.models import SignalResult

from .storage import now_iso


def plan_buys(
    pending: dict[str, Any],
    cfg: dict[str, Any],
    *,
    capital: float,
    existing_positions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    existing = existing_positions or []
    existing_codes = {
        _normalize_code(str(position.get("code", "")))
        for position in existing
        if isinstance(position, dict)
    }
    market_value = sum(_position_value(position) for position in existing if isinstance(position, dict))
    starting_gross = market_value / capital if capital > 0 else 1.0
    gross = starting_gross
    positions_count = len(existing)
    plans = []
    skipped = []

    items = sorted(
        pending.get("items", []),
        key=lambda item: (
            float(item.get("signal", {}).get("metrics", {}).get("ma20_bias_pct") or -999),
            float(item.get("signal", {}).get("metrics", {}).get("amount_ratio") or 0),
        ),
        reverse=True,
    )
    for item in items:
        code6 = _normalize_code(str(item.get("code", "")))
        if code6 in existing_codes:
            skipped.append({"code": item.get("code"), "reason": "already_held"})
            continue
        signal_data = item.get("signal", {})
        signal = SignalResult(
            code=str(item.get("code")),
            name=str(item.get("name", "")),
            signal_date=str(signal_data.get("signal_date", "")),
            passed=bool(signal_data.get("passed")),
            metrics=signal_data.get("metrics", {}),
        )
        plan = build_buy_intent(
            signal,
            cfg,
            capital=capital,
            positions_count=positions_count,
            gross_exposure_pct=gross,
        )
        if plan["status"] == "pending":
            plans.append(plan)
            existing_codes.add(code6)
            positions_count += 1
            gross += float(plan["position_pct"])
        else:
            skipped.append(
                {
                    "code": item.get("code"),
                    "reason": "portfolio_limit",
                    "checks": plan["checks"],
                }
            )
    planned_notional = sum(
        float(plan["quantity"]) * float(plan["max_entry_price"]) for plan in plans
    )
    ending_gross = (
        starting_gross + planned_notional / capital
        if capital > 0
        else starting_gross
    )
    result = {
        "schema_version": cfg.get("schema_version"),
        "strategy_name": cfg.get("strategy_name"),
        "generated_at": now_iso(),
        "signal_data_date": pending.get("data_date"),
        "capital": capital,
        "starting_positions": len(existing),
        "starting_gross_exposure_pct": round(starting_gross, 6),
        "planned_notional": round(planned_notional, 2),
        "ending_gross_exposure_pct": round(ending_gross, 6),
        "plans": plans,
        "skipped": skipped,
        "execution_enabled": bool(cfg.get("execution", {}).get("enabled", False)),
    }
    result["plan_id"] = plan_id(result)
    return result


def plan_id(plan_doc: dict[str, Any]) -> str:
    payload = {
        "strategy_name": plan_doc.get("strategy_name"),
        "signal_data_date": plan_doc.get("signal_data_date"),
        "plans": plan_doc.get("plans") or [],
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:24]


def _normalize_code(code: str) -> str:
    raw = code.lower().strip()
    if raw.startswith(("sh", "sz", "bj")):
        raw = raw[2:]
    return raw.zfill(6)


def _position_value(position: dict[str, Any]) -> float:
    explicit = position.get("market_value")
    if explicit is not None:
        try:
            return float(explicit)
        except (TypeError, ValueError):
            pass
    try:
        quantity = float(position.get("quantity") or 0.0)
        price = float(
            position.get("current_price")
            or position.get("price")
            or position.get("entry_price")
            or 0.0
        )
        return quantity * price
    except (TypeError, ValueError):
        return 0.0
