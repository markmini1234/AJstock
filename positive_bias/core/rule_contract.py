"""Protect the user-specified production signal from silent parameter drift."""

from __future__ import annotations

from typing import Any


CORE_CONTRACT = {
    "universe.min_price": 5.0,
    "universe.min_avg_amount_yi": 1.0,
    "signal.ma_fast": 20,
    "signal.ma_slow": 60,
    "signal.ma20_bias_min_pct": 8.0,
    "signal.ma20_bias_max_pct": 25.0,
    "signal.ma60_bias_min_pct": 5.0,
    "signal.ma60_bias_max_pct": 20.0,
    "signal.volume_ratio_min": 1.3,
    "signal.volume_lookback": 5,
    "signal.require_trend": True,
    "signal.require_high_proximity": True,
    "signal.high_lookback": 20,
    "signal.high_proximity_min": 0.95,
    "entry.max_chase_pct": 2.0,
    "entry.window_minutes": 30,
    "entry.position_pct": 0.075,
    "entry.max_positions": 10,
    "entry.max_gross_exposure": 0.8,
    "entry.max_pending_sessions": 1,
    "exit.hard_stop_pct": 6.0,
    "exit.trend_ma": 20,
    "exit.exit_below_ma": True,
    "exit.bias_exit_below_pct": 3.0,
    "exit.time_stop_days": 10,
    "exit.profit_activate_pct": 12.0,
    "exit.trailing_drawdown_pct": 5.0,
}


def _get_path(cfg: dict[str, Any], path: str) -> Any:
    node: Any = cfg
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def contract_drifts(cfg: dict[str, Any]) -> list[str]:
    drifts = []
    for path, expected in CORE_CONTRACT.items():
        actual = _get_path(cfg, path)
        if isinstance(expected, float):
            try:
                matches = abs(float(actual) - expected) < 1e-6
            except (TypeError, ValueError):
                matches = False
        else:
            matches = actual == expected
        if not matches:
            drifts.append(f"{path}={actual!r}, expected {expected!r}")
    return drifts


def enforce_rule_contract(cfg: dict[str, Any]) -> None:
    guard = cfg.get("rule_contract", {})
    if not guard.get("enforce_locked_core_signal", True):
        return
    drifts = contract_drifts(cfg)
    if drifts:
        raise RuntimeError(
            "正乖离核心规则发生漂移。实验参数请另起 strategy_name 并关闭 "
            "rule_contract.enforce_locked_core_signal。漂移项: " + "; ".join(drifts)
        )
