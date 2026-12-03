"""Immutable LLM decision snapshots used for delayed outcome evaluation."""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from .storage import data_dir, ensure_data_dirs, now_iso


def _decision_id(item: dict[str, Any]) -> str:
    encoded = json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:24]


def record_buy_plan_decisions(
    cfg: dict[str, Any],
    *,
    result: dict[str, Any],
    context: dict[str, Any],
) -> int:
    plan = context.get("buy_plan") or {}
    if not plan.get("plan_id"):
        return 0
    plan_items = {
        str(item.get("code")): item
        for item in plan.get("plans") or []
        if isinstance(item, dict) and item.get("code")
    }
    recommendations = {
        str(item.get("code")): item
        for item in (result.get("analysis") or {}).get("trade_recommendations") or []
        if isinstance(item, dict) and item.get("code")
    }
    rows: list[dict[str, Any]] = []
    for code, plan_item in plan_items.items():
        recommendation = recommendations.get(code)
        if not recommendation:
            continue
        ratio = float(recommendation.get("buy_ratio_pct") or 0.0)
        action = str(recommendation.get("action") or "watch")
        if ratio > 0 and action == "buy":
            continue
        snapshot = {
            "schema_version": "positive_bias.llm_decision.v1",
            "decision_id": "",
            "analysis_id": result.get("generated_at"),
            "recorded_at": now_iso(),
            "strategy_name": context.get("strategy", {}).get("name"),
            "plan_id": plan.get("plan_id"),
            "code": code,
            "name": plan_item.get("name") or recommendation.get("name") or "",
            "decision_type": "buy_plan_veto",
            "veto_level": "full" if ratio <= 0.0 else "partial",
            "action": action,
            "buy_ratio_pct": round(ratio, 4),
            "confidence": recommendation.get("confidence"),
            "reason": recommendation.get("reason") or "",
            "plan_data_date": plan.get("signal_data_date"),
            "signal_date": plan_item.get("signal_date"),
            "signal_price": plan_item.get("signal_price"),
            "max_entry_price": plan_item.get("max_entry_price"),
            "position_pct": plan_item.get("position_pct"),
        }
        snapshot["decision_id"] = _decision_id(
            {key: value for key, value in snapshot.items() if key != "decision_id"}
        )
        rows.append(snapshot)
    if not rows:
        return 0
    ensure_data_dirs(cfg)
    path = os.path.join(data_dir(cfg), "llm_decision_log.jsonl")
    with open(path, "a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    return len(rows)


def load_decisions(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    path = os.path.join(data_dir(cfg), "llm_decision_log.jsonl")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            rows = [json.loads(line) for line in handle if line.strip()]
    except FileNotFoundError:
        return []
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"LLM 决策日志损坏: {path}: {exc}") from exc
    except OSError as exc:
        raise RuntimeError(f"LLM 决策日志读取失败: {path}: {exc}") from exc
    return [row for row in rows if isinstance(row, dict) and row.get("decision_id")]
