"""Next-session entry planning and chase limit."""

from __future__ import annotations

from typing import Any

from .models import Check, SignalResult
from .primitives import floor_lot


def build_buy_intent(
    signal: SignalResult,
    cfg: dict[str, Any],
    *,
    capital: float,
    positions_count: int,
    gross_exposure_pct: float,
) -> dict[str, Any]:
    entry = cfg.get("entry", {})
    max_chase = float(entry.get("max_chase_pct", 2.0))
    signal_price = float(signal.metrics["close"])
    max_entry_price = round(signal_price * (1.0 + max_chase / 100.0), 2)
    position_pct = float(entry.get("position_pct", 0.075))
    min_pct = float(entry.get("min_position_pct", 0.05))
    max_pct = float(entry.get("max_position_pct", 0.08))
    max_positions = int(entry.get("max_positions", 10))
    max_gross = float(entry.get("max_gross_exposure", 0.8))

    checks = [
        Check("收盘确认", bool(entry.get("confirm_on_close", True)), status="ok"),
        Check(
            "最大持仓数",
            positions_count < max_positions,
            positions_count,
            f"<{max_positions}",
            f"持仓数已达上限{max_positions}" if positions_count >= max_positions else "",
        ),
        Check(
            "总仓位上限",
            gross_exposure_pct + position_pct <= max_gross + 1e-9,
            round(gross_exposure_pct + position_pct, 6),
            f"<={max_gross:g}",
            "新增仓位将超过总仓位上限" if gross_exposure_pct + position_pct > max_gross else "",
        ),
    ]
    allowed = all(check.passed for check in checks)
    budget = capital * position_pct if allowed else 0.0
    quantity = floor_lot(budget / max_entry_price, int(entry.get("lot_size", 100)))
    if quantity <= 0 and allowed:
        checks.append(Check("最小一手", False, quantity, ">=100股", "资金不足一手"))
        allowed = False
    if position_pct < min_pct or position_pct > max_pct:
        checks.append(
            Check(
                "单票仓位区间",
                False,
                position_pct,
                [min_pct, max_pct],
                f"单票仓位{position_pct:.1%}不在[{min_pct:.0%},{max_pct:.0%}]",
            )
        )
        allowed = False
    return {
        "code": signal.code,
        "name": signal.name,
        "signal_date": signal.signal_date,
        "signal_price": signal_price,
        "earliest_buy_session": "next_trading_session",
        "buy_window_minutes": int(entry.get("window_minutes", 30)),
        "max_entry_price": max_entry_price,
        "max_chase_pct": max_chase,
        "position_pct": position_pct,
        "quantity": quantity,
        "status": "pending" if allowed else "rejected",
        "checks": [check.to_dict() for check in checks],
        "signal_snapshot": signal.to_dict(),
        "rule_snapshot": {
            "strategy_name": cfg.get("strategy_name"),
            "schema_version": cfg.get("schema_version"),
        },
    }


def entry_price_allowed(
    price: float,
    signal_price: float,
    max_chase_pct: float,
) -> tuple[bool, float, float]:
    cap = round(signal_price * (1.0 + max_chase_pct / 100.0), 2)
    return price <= cap, cap, (price / signal_price - 1.0) * 100.0
