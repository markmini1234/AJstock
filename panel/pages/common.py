"""Shared helpers for panel pages."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QLayout

from positive_bias.core.primitives import floor_lot
from positive_bias.services.llm import buy_ratio_from_advice
from panel.components import KpiCard


ACTION_LABELS = {
    "buy": "买入",
    "hold": "持有",
    "reduce": "减仓",
    "exit": "出场",
    "watch": "观察",
}

EXIT_REASON_LABELS: dict[str, tuple[str, str]] = {
    "hard_stop": ("硬止损", "warn"),
    "profit_trailing_stop": ("移动止盈", "info"),
    "bias_below_3pct": ("乖离 < 3%", "mut"),
    "time_stop": ("持股到期", "mut"),
    "ma60_break": ("跌破 MA60", "warn"),
    "panel_manual": ("手动卖出", "ol"),
}


def action_tag_spec(advice: dict[str, Any] | None, fallback: str = "待分析") -> tuple[str, str, str]:
    """Return (label, variant, confidence_text) for a trade/position advice dict."""
    if not isinstance(advice, dict):
        return fallback, "mut", ""
    action = str(advice.get("action") or "").lower()
    level = str(advice.get("level") or "").upper()
    ratio = advice.get("buy_ratio_pct")
    if action == "buy":
        label = f"买入 {float(ratio):.0f}%" if ratio is not None else "买入"
        variant = "up"
    elif action == "hold":
        label = "持有"
        variant = "vi"
    elif action == "reduce":
        label = "减仓"
        variant = "am"
    elif action == "exit":
        label = "出场"
        variant = "warn"
    elif action == "watch":
        label = "观察"
        variant = "am"
    else:
        label = action.upper() or fallback
        variant = "mut"
    if level in {"CRITICAL", "WARNING"}:
        label = f"{label} · {level}"
        variant = "warn"
    conf_text = ""
    conf = advice.get("confidence")
    if conf is not None:
        try:
            conf_text = f"{float(conf):.0%}"
        except (TypeError, ValueError):
            conf_text = ""
    return label, variant, conf_text


def execution_tag_spec(text: str) -> tuple[str, str]:
    if text == "已持有":
        return text, "vi"
    if text == "自动下单":
        return "计划中", "info"
    if text == "不建议买入":
        return "不买", "warn"
    if text == "待智能建议":
        return "待建议", "ol"
    return text or "无计划", "mut"


def exit_reason_spec(reason: str) -> tuple[str, str]:
    key = str(reason or "").strip().lower()
    if key in EXIT_REASON_LABELS:
        return EXIT_REASON_LABELS[key]
    return (reason or "—"), "mut"


def advice_text(advice: dict[str, Any] | None, fallback: str = "—") -> str:
    label, _variant, conf = action_tag_spec(advice, fallback)
    return f"{label} · {conf}" if conf else label


def advice_tip(advice: dict[str, Any] | None) -> str:
    if not isinstance(advice, dict):
        return ""
    parts = [
        str(advice.get("message") or ""),
        str(advice.get("reason") or ""),
        str(advice.get("constraints") or ""),
    ]
    return "\n".join(part for part in parts if part)


def buy_execution(
    plan: dict[str, Any],
    advice: dict[str, Any] | None,
) -> tuple[float, int]:
    ratio = buy_ratio_from_advice(advice, default=0.0)
    planned_quantity = int(plan.get("quantity") or 0)
    return ratio, floor_lot(planned_quantity * ratio, 100)


def plan_execution_status(
    advice: dict[str, Any] | None,
    quantity: int,
) -> str:
    if not advice or advice.get("buy_ratio_pct") is None:
        return "待智能建议"
    if quantity <= 0:
        return "不建议买入"
    return "自动下单"


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def metric_card(
    title: str,
    value: str,
    sub: str = "",
    color: str | None = None,
    *,
    compact: bool = False,
) -> KpiCard:
    return KpiCard(title, value, sub, value_color=color, compact=compact)
