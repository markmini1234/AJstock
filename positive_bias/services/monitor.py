"""Exit monitoring for a manually supplied position."""

from __future__ import annotations

from typing import Any

from positive_bias.core.exit_rules import evaluate_exit
from positive_bias.core.models import Position


def check_position_exit(
    position: Position,
    bars: list,
    cfg: dict[str, Any],
    *,
    current_price: float | None = None,
    current_date: str | None = None,
) -> dict[str, Any]:
    decision = evaluate_exit(
        position,
        bars,
        cfg,
        current_price=current_price,
        current_date=current_date,
    )
    return {
        "position": position.to_dict(),
        **decision.to_dict(),
    }
