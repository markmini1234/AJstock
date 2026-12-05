"""Strategy profile management and validated persistence into config.json."""

from __future__ import annotations

import copy
import json
import os
import re
import stat
import tempfile
import uuid
from typing import Any

from positive_bias.core.rule_contract import CORE_CONTRACT, contract_drifts, enforce_rule_contract

from .config import load_config
from .storage import data_dir, load_json, now_iso, save_json


BUILTIN_CORE_ID = "builtin_core"
STRATEGIES_FILENAME = "strategies.json"
STRATEGY_SECTIONS = ("universe", "signal", "filter", "entry", "exit", "backtest")

DEFAULT_STRATEGY_SNAPSHOT: dict[str, Any] = {
    "strategy_name": "POSITIVE_BIAS_TREND_CONTINUATION_A_SHARE_T1",
    "rule_contract": {
        "enforce_locked_core_signal": True,
        "note": "锁定用户给定的正乖离核心信号。实验参数请另起 strategy_name 并显式关闭锁定。",
    },
    "universe": {
        "exclude_st": True,
        "exclude_special_boards": True,
        "excluded_board_prefixes": ["sh688", "sh689", "sz300", "sz301", "sz302", "bj"],
        "min_price": 5.0,
        "min_avg_amount_yi": 1.0,
        "min_bars": 61,
    },
    "signal": {
        "ma_fast": 20,
        "ma_slow": 60,
        "ma20_bias_min_pct": 8.0,
        "ma20_bias_max_pct": 25.0,
        "ma60_bias_min_pct": 5.0,
        "ma60_bias_max_pct": 20.0,
        "volume_ratio_min": 1.3,
        "volume_lookback": 5,
        "require_trend": True,
        "require_high_proximity": True,
        "high_lookback": 20,
        "high_proximity_min": 0.95,
    },
    "filter": {
        "financial_blackout_days_before": 5,
        "financial_blackout_days_after": 1,
        "block_limit_up_same_or_prev_day": True,
        "limit_up_tolerance_pct": 0.2,
        "ex_dividend_window_days": 2,
        "limit_down_lookback_days": 10,
        "limit_down_tolerance_pct": 0.2,
        "concept_overheat_enabled": False,
        "concept_limit_up_veto_count": 3,
        "risk_announcement_lookback_days": 365,
        "risk_announcement_keywords": [
            "退市",
            "终止上市",
            "强制退市",
            "立案调查",
            "财务造假",
            "虚假记载",
            "重大违法",
            "风险警示",
            "无法表示意见",
            "破产",
            "资产冻结",
        ],
        "fail_closed_on_unknown_events": False,
        "fail_closed_on_unknown_concept": False,
    },
    "entry": {
        "confirm_on_close": True,
        "buy_next_session": True,
        "max_chase_pct": 2.0,
        "window_minutes": 30,
        "position_pct": 0.075,
        "min_position_pct": 0.05,
        "max_position_pct": 0.08,
        "max_positions": 10,
        "min_positions": 5,
        "max_gross_exposure": 0.8,
        "lot_size": 100,
        "max_pending_sessions": 1,
    },
    "exit": {
        "hard_stop_pct": 6.0,
        "trend_ma": 20,
        "exit_below_ma": True,
        "bias_exit_below_pct": 3.0,
        "time_stop_days": 10,
        "time_stop_min_profit_pct": 1.0,
        "profit_activate_pct": 12.0,
        "trailing_drawdown_pct": 5.0,
    },
    "backtest": {
        "initial_cash": 1000000.0,
        "kline_count": 800,
        "entry_mode": "next_open_cap",
        "fee_bps": 3.0,
        "slippage_bps": 5.0,
        "stamp_tax_bps": 5.0,
    },
}


def _strategies_path(cfg: dict[str, Any]) -> str:
    return os.path.join(data_dir(cfg), STRATEGIES_FILENAME)


def _builtin_profile() -> dict[str, Any]:
    snap = copy.deepcopy(DEFAULT_STRATEGY_SNAPSHOT)
    return {
        "id": BUILTIN_CORE_ID,
        "name": "正乖离基准 (锁定生产版)",
        "description": "严格遵循核心契约锁 (CORE_CONTRACT) 的生产策略基准，防止参数静默漂移。",
        "builtin": True,
        "updated_at": "",
        **snap,
    }


def _extract_snapshot(cfg: dict[str, Any]) -> dict[str, Any]:
    snap: dict[str, Any] = {
        "strategy_name": str(cfg.get("strategy_name") or DEFAULT_STRATEGY_SNAPSHOT["strategy_name"]),
        "rule_contract": copy.deepcopy(
            cfg.get("rule_contract") or DEFAULT_STRATEGY_SNAPSHOT["rule_contract"]
        ),
    }
    for section in STRATEGY_SECTIONS:
        base = copy.deepcopy(DEFAULT_STRATEGY_SNAPSHOT[section])
        current = cfg.get(section)
        if isinstance(current, dict):
            base.update(copy.deepcopy(current))
        snap[section] = base
    return snap


def _load_custom_profiles(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    raw = load_json(_strategies_path(cfg), {"profiles": []})
    items = raw.get("profiles") if isinstance(raw, dict) else []
    if not isinstance(items, list):
        return []
    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("id") or "").strip()
        if not pid or pid == BUILTIN_CORE_ID:
            continue
        snap = _extract_snapshot(item)
        out.append(
            {
                "id": pid,
                "name": str(item.get("name") or snap["strategy_name"]),
                "description": str(item.get("description") or ""),
                "builtin": False,
                "updated_at": str(item.get("updated_at") or ""),
                **snap,
            }
        )
    return out


def _save_custom_profiles(cfg: dict[str, Any], profiles: list[dict[str, Any]]) -> None:
    cleaned = [p for p in profiles if not p.get("builtin") and p.get("id") != BUILTIN_CORE_ID]
    save_json(_strategies_path(cfg), {"profiles": cleaned})


def _num(val: Any, name: str, *, min_v: float | None = None, max_v: float | None = None) -> float:
    try:
        out = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是有效数字") from exc
    if min_v is not None and out < min_v:
        raise ValueError(f"{name} 不能小于 {min_v}")
    if max_v is not None and out > max_v:
        raise ValueError(f"{name} 不能大于 {max_v}")
    return out


def _int(val: Any, name: str, *, min_v: int | None = None, max_v: int | None = None) -> int:
    try:
        out = int(round(float(val)))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是整数") from exc
    if min_v is not None and out < min_v:
        raise ValueError(f"{name} 不能小于 {min_v}")
    if max_v is not None and out > max_v:
        raise ValueError(f"{name} 不能大于 {max_v}")
    return out


def validate_strategy_snapshot(
    base_cfg: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Merge, type-check, bounds-check, and contract-check a strategy snapshot."""
    snap = _extract_snapshot(base_cfg)

    if "strategy_name" in payload:
        strategy_name = str(payload.get("strategy_name") or "").strip()
        if not strategy_name:
            raise ValueError("strategy_name 不能为空")
        if len(strategy_name) > 96:
            raise ValueError("strategy_name 长度不能超过 96 字符")
        snap["strategy_name"] = strategy_name

    if isinstance(payload.get("rule_contract"), dict):
        rc = payload["rule_contract"]
        if "enforce_locked_core_signal" in rc:
            snap["rule_contract"]["enforce_locked_core_signal"] = bool(rc["enforce_locked_core_signal"])
        if "note" in rc:
            snap["rule_contract"]["note"] = str(rc.get("note") or "").strip()

    for section in STRATEGY_SECTIONS:
        if isinstance(payload.get(section), dict):
            snap[section].update(copy.deepcopy(payload[section]))

    # Universe validation
    u = snap["universe"]
    u["exclude_st"] = bool(u.get("exclude_st", True))
    u["exclude_special_boards"] = bool(u.get("exclude_special_boards", True))
    u["min_price"] = _num(u.get("min_price"), "最低股价", min_v=0.0, max_v=10000.0)
    u["min_avg_amount_yi"] = _num(u.get("min_avg_amount_yi"), "最低日均成交额(亿)", min_v=0.0, max_v=1000.0)
    u["min_bars"] = _int(u.get("min_bars"), "最少K线根数", min_v=20, max_v=2000)

    # Signal validation
    s = snap["signal"]
    s["ma_fast"] = _int(s.get("ma_fast"), "快均线周期", min_v=2, max_v=250)
    s["ma_slow"] = _int(s.get("ma_slow"), "慢均线周期", min_v=5, max_v=500)
    if s["ma_fast"] >= s["ma_slow"]:
        raise ValueError("快均线周期 (ma_fast) 必须小于慢均线周期 (ma_slow)")
    s["ma20_bias_min_pct"] = _num(s.get("ma20_bias_min_pct"), "MA20乖离下限%", min_v=-50.0, max_v=100.0)
    s["ma20_bias_max_pct"] = _num(s.get("ma20_bias_max_pct"), "MA20乖离上限%", min_v=-50.0, max_v=200.0)
    if s["ma20_bias_min_pct"] >= s["ma20_bias_max_pct"]:
        raise ValueError("MA20 乖离下限必须小于上限")
    s["ma60_bias_min_pct"] = _num(s.get("ma60_bias_min_pct"), "MA60乖离下限%", min_v=-50.0, max_v=100.0)
    s["ma60_bias_max_pct"] = _num(s.get("ma60_bias_max_pct"), "MA60乖离上限%", min_v=-50.0, max_v=200.0)
    if s["ma60_bias_min_pct"] >= s["ma60_bias_max_pct"]:
        raise ValueError("MA60 乖离下限必须小于上限")
    s["volume_ratio_min"] = _num(s.get("volume_ratio_min"), "成交额量比下限", min_v=0.1, max_v=50.0)
    s["volume_lookback"] = _int(s.get("volume_lookback"), "量比回看天数", min_v=1, max_v=120)
    s["require_trend"] = bool(s.get("require_trend", True))
    s["require_high_proximity"] = bool(s.get("require_high_proximity", True))
    s["high_lookback"] = _int(s.get("high_lookback"), "新高回看天数", min_v=2, max_v=250)
    s["high_proximity_min"] = _num(s.get("high_proximity_min"), "新高接近度", min_v=0.5, max_v=1.0)

    # Filter validation
    f = snap["filter"]
    f["financial_blackout_days_before"] = _int(
        f.get("financial_blackout_days_before"), "财报前禁买天数", min_v=0, max_v=60
    )
    f["financial_blackout_days_after"] = _int(
        f.get("financial_blackout_days_after"), "财报后禁买天数", min_v=0, max_v=60
    )
    f["block_limit_up_same_or_prev_day"] = bool(f.get("block_limit_up_same_or_prev_day", True))
    f["ex_dividend_window_days"] = _int(f.get("ex_dividend_window_days"), "除权除息窗口", min_v=0, max_v=30)
    f["limit_down_lookback_days"] = _int(f.get("limit_down_lookback_days"), "跌停回看天数", min_v=0, max_v=120)
    f["concept_overheat_enabled"] = bool(f.get("concept_overheat_enabled", False))
    f["concept_limit_up_veto_count"] = _int(
        f.get("concept_limit_up_veto_count"), "题材过热涨停阈值", min_v=1, max_v=100
    )
    f["risk_announcement_lookback_days"] = _int(
        f.get("risk_announcement_lookback_days"), "风险公告回看天数", min_v=0, max_v=1095
    )
    f["fail_closed_on_unknown_events"] = bool(f.get("fail_closed_on_unknown_events", False))
    f["fail_closed_on_unknown_concept"] = bool(f.get("fail_closed_on_unknown_concept", False))

    # Entry validation
    e = snap["entry"]
    e["confirm_on_close"] = bool(e.get("confirm_on_close", True))
    e["buy_next_session"] = bool(e.get("buy_next_session", True))
    e["max_chase_pct"] = _num(e.get("max_chase_pct"), "最大追价上限%", min_v=0.0, max_v=20.0)
    e["window_minutes"] = _int(e.get("window_minutes"), "开盘观察窗口(分钟)", min_v=1, max_v=240)
    e["min_position_pct"] = _num(e.get("min_position_pct"), "最小单票仓位", min_v=0.01, max_v=1.0)
    e["position_pct"] = _num(e.get("position_pct"), "目标单票仓位", min_v=0.01, max_v=1.0)
    e["max_position_pct"] = _num(e.get("max_position_pct"), "最大单票仓位", min_v=0.01, max_v=1.0)
    if not (e["min_position_pct"] <= e["position_pct"] <= e["max_position_pct"]):
        raise ValueError("单票仓位必须满足：最小仓位 ≤ 目标仓位 ≤ 最大仓位")
    e["min_positions"] = _int(e.get("min_positions"), "最小持仓数", min_v=1, max_v=100)
    e["max_positions"] = _int(e.get("max_positions"), "最大持仓数", min_v=1, max_v=100)
    if e["min_positions"] > e["max_positions"]:
        raise ValueError("最小持仓数不能大于最大持仓数")
    e["max_gross_exposure"] = _num(e.get("max_gross_exposure"), "总仓位上限", min_v=0.05, max_v=1.0)
    e["lot_size"] = _int(e.get("lot_size", 100), "每手股数", min_v=100, max_v=1000)
    e["max_pending_sessions"] = _int(e.get("max_pending_sessions"), "挂单有效交易日", min_v=1, max_v=10)

    # Exit validation
    x = snap["exit"]
    x["hard_stop_pct"] = _num(x.get("hard_stop_pct"), "硬止损%", min_v=0.5, max_v=50.0)
    x["trend_ma"] = _int(x.get("trend_ma"), "趋势出场均线", min_v=2, max_v=250)
    x["exit_below_ma"] = bool(x.get("exit_below_ma", True))
    x["bias_exit_below_pct"] = _num(x.get("bias_exit_below_pct"), "正乖离衰减出场%", min_v=-20.0, max_v=50.0)
    x["time_stop_days"] = _int(x.get("time_stop_days"), "时间止损天数", min_v=1, max_v=120)
    x["time_stop_min_profit_pct"] = _num(
        x.get("time_stop_min_profit_pct"), "时间止损最低盈利%", min_v=-20.0, max_v=50.0
    )
    x["profit_activate_pct"] = _num(x.get("profit_activate_pct"), "移动止盈激活涨幅%", min_v=1.0, max_v=200.0)
    x["trailing_drawdown_pct"] = _num(x.get("trailing_drawdown_pct"), "移动止盈回撤%", min_v=0.5, max_v=50.0)

    # Backtest validation
    b = snap["backtest"]
    b["initial_cash"] = _num(b.get("initial_cash"), "回测初始资金", min_v=10000.0, max_v=1e11)
    b["kline_count"] = _int(b.get("kline_count"), "回测K线根数", min_v=120, max_v=3000)
    entry_mode = str(b.get("entry_mode") or "next_open_cap")
    if entry_mode not in {"next_open_cap", "next_open", "signal_close"}:
        raise ValueError(f"不支持的回测入场模式: {entry_mode}")
    b["entry_mode"] = entry_mode
    b["fee_bps"] = _num(b.get("fee_bps"), "手续费(bps)", min_v=0.0, max_v=100.0)
    b["slippage_bps"] = _num(b.get("slippage_bps"), "滑点(bps)", min_v=0.0, max_v=200.0)
    b["stamp_tax_bps"] = _num(b.get("stamp_tax_bps"), "印花税(bps)", min_v=0.0, max_v=100.0)

    # Enforce rule contract if lock is enabled
    try:
        enforce_rule_contract(snap)
    except RuntimeError as exc:
        raise ValueError(str(exc)) from exc

    return snap


def _write_config_snapshot(cfg: dict[str, Any], snap: dict[str, Any]) -> None:
    path = str(cfg.get("_config_path") or "")
    if not path:
        raise ValueError("配置文件路径缺失")
    with open(path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        raise ValueError(f"配置文件格式无效: {path}")

    raw["strategy_name"] = snap["strategy_name"]
    raw["rule_contract"] = copy.deepcopy(snap["rule_contract"])
    for section in STRATEGY_SECTIONS:
        raw[section] = copy.deepcopy(snap[section])

    try:
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        mode = None

    directory = os.path.dirname(os.path.abspath(path))
    fd, temp = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=directory)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(raw, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    if mode is not None:
        os.chmod(temp, mode)
    os.replace(temp, path)


def _snapshots_equal(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if str(a.get("strategy_name")) != str(b.get("strategy_name")):
        return False
    if bool((a.get("rule_contract") or {}).get("enforce_locked_core_signal", True)) != bool(
        (b.get("rule_contract") or {}).get("enforce_locked_core_signal", True)
    ):
        return False
    for section in STRATEGY_SECTIONS:
        if a.get(section) != b.get(section):
            return False
    return True


def strategy_state(cfg: dict[str, Any]) -> dict[str, Any]:
    """Return active strategy parameters, contract lock state, and all profiles."""
    active = _extract_snapshot(cfg)
    builtin = _builtin_profile()
    customs = _load_custom_profiles(cfg)
    all_profiles = [builtin, *customs]

    active_profile_id: str | None = None
    enriched_profiles: list[dict[str, Any]] = []
    for profile in all_profiles:
        snap = _extract_snapshot(profile)
        drifts = contract_drifts(snap)
        is_exact = _snapshots_equal(active, snap)
        if is_exact and active_profile_id is None:
            active_profile_id = profile["id"]
        enriched_profiles.append(
            {
                **profile,
                "locked": bool(snap["rule_contract"].get("enforce_locked_core_signal", True)),
                "drift_count": len(drifts),
                "drifts": drifts,
                "is_active": is_exact,
            }
        )

    # If no exact match, fall back to matching by strategy_name for highlighting
    if active_profile_id is None:
        for profile in enriched_profiles:
            if profile["strategy_name"] == active["strategy_name"]:
                active_profile_id = profile["id"]
                break

    drifts = contract_drifts(active)
    return {
        "ok": True,
        "active": active,
        "active_profile_id": active_profile_id,
        "locked": bool(active["rule_contract"].get("enforce_locked_core_signal", True)),
        "drifts": drifts,
        "drift_count": len(drifts),
        "core_contract": CORE_CONTRACT,
        "profiles": enriched_profiles,
    }


def save_active_strategy_action(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Validate and save strategy parameters directly to active config.json."""
    snap = validate_strategy_snapshot(cfg, body)
    _write_config_snapshot(cfg, snap)

    # Optionally sync back to an existing custom profile if specified
    profile_id = str(body.get("profile_id") or "").strip()
    if profile_id and profile_id != BUILTIN_CORE_ID and body.get("sync_profile", False):
        customs = _load_custom_profiles(cfg)
        updated = False
        for item in customs:
            if item["id"] == profile_id:
                if body.get("name"):
                    item["name"] = str(body["name"]).strip()
                if "description" in body:
                    item["description"] = str(body.get("description") or "").strip()
                item["updated_at"] = now_iso()
                for key in ("strategy_name", "rule_contract", *STRATEGY_SECTIONS):
                    item[key] = copy.deepcopy(snap[key])
                updated = True
                break
        if updated:
            _save_custom_profiles(cfg, customs)

    reloaded = load_config(cfg.get("_config_path"), enforce=False)
    reloaded.setdefault("data", {})["data_dir"] = data_dir(cfg)
    return strategy_state(reloaded)


def save_strategy_profile_action(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Create or update a named strategy profile in data/strategies.json."""
    name = str(body.get("name") or "").strip()
    if not name:
        raise ValueError("策略方案名称不能为空")
    if len(name) > 64:
        raise ValueError("策略方案名称不能超过 64 字符")

    profile_id = str(body.get("id") or "").strip()
    if profile_id == BUILTIN_CORE_ID:
        raise ValueError("内置基准策略为只读模板，请另存为新策略方案")

    snap = validate_strategy_snapshot(cfg, body)
    customs = _load_custom_profiles(cfg)
    description = str(body.get("description") or "").strip()

    if not profile_id:
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", snap["strategy_name"].lower()).strip("_")[:24] or "custom"
        profile_id = f"{slug}_{uuid.uuid4().hex[:6]}"

    record = {
        "id": profile_id,
        "name": name,
        "description": description,
        "builtin": False,
        "updated_at": now_iso(),
        **snap,
    }

    replaced = False
    for idx, item in enumerate(customs):
        if item["id"] == profile_id:
            customs[idx] = record
            replaced = True
            break
    if not replaced:
        customs.append(record)
    _save_custom_profiles(cfg, customs)

    if body.get("apply", False):
        _write_config_snapshot(cfg, snap)
        reloaded = load_config(cfg.get("_config_path"), enforce=False)
        reloaded.setdefault("data", {})["data_dir"] = data_dir(cfg)
        state = strategy_state(reloaded)
    else:
        state = strategy_state(cfg)
    state["saved_profile_id"] = profile_id
    return state


def activate_strategy_profile_action(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Activate a strategy profile (builtin or custom) into config.json."""
    profile_id = str(body.get("id") or "").strip()
    if not profile_id:
        raise ValueError("缺少策略方案 id")

    target: dict[str, Any] | None = None
    if profile_id == BUILTIN_CORE_ID:
        target = _builtin_profile()
    else:
        for item in _load_custom_profiles(cfg):
            if item["id"] == profile_id:
                target = item
                break
    if target is None:
        raise ValueError(f"未找到策略方案: {profile_id}")

    snap = validate_strategy_snapshot(cfg, target)
    _write_config_snapshot(cfg, snap)
    reloaded = load_config(cfg.get("_config_path"), enforce=False)
    reloaded.setdefault("data", {})["data_dir"] = data_dir(cfg)
    state = strategy_state(reloaded)
    state["activated_profile_id"] = profile_id
    return state


def delete_strategy_profile_action(cfg: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Delete a custom strategy profile from data/strategies.json."""
    profile_id = str(body.get("id") or "").strip()
    if not profile_id:
        raise ValueError("缺少策略方案 id")
    if profile_id == BUILTIN_CORE_ID:
        raise ValueError("内置基准策略不可删除")

    customs = _load_custom_profiles(cfg)
    remaining = [item for item in customs if item["id"] != profile_id]
    if len(remaining) == len(customs):
        raise ValueError(f"未找到策略方案: {profile_id}")
    _save_custom_profiles(cfg, remaining)
    state = strategy_state(cfg)
    state["deleted_profile_id"] = profile_id
    return state
