"""Persistent local paper-trading account for the desktop panel."""

from __future__ import annotations

import threading
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from positive_bias.core.primitives import floor_lot

from .storage import data_dir, ensure_data_dirs, load_json, now_iso, save_json


_LOCK = threading.RLock()


def _path(cfg: dict[str, Any]) -> str:
    return f"{data_dir(cfg)}/paper_account.json"


def _now_date(cfg: dict[str, Any]) -> str:
    try:
        tz = ZoneInfo(str(cfg.get("timezone", "Asia/Shanghai")))
    except Exception:  # noqa: BLE001
        tz = None
    return datetime.now(tz).date().isoformat() if tz else date.today().isoformat()


def _default_account(cfg: dict[str, Any]) -> dict[str, Any]:
    initial = float(
        cfg.get("paper", {}).get(
            "initial_cash",
            cfg.get("backtest", {}).get("initial_cash", 1_000_000.0),
        )
    )
    return {
        "schema_version": "positive_bias.paper.v1",
        "strategy_name": cfg.get("strategy_name"),
        "initial_cash": initial,
        "cash": initial,
        "positions": {},
        "closed": [],
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }


def load_account(cfg: dict[str, Any]) -> dict[str, Any]:
    ensure_data_dirs(cfg)
    with _LOCK:
        return _load_account_locked(cfg)


def _load_account_locked(cfg: dict[str, Any]) -> dict[str, Any]:
    account = load_json(_path(cfg), None)
    if not isinstance(account, dict):
        account = _default_account(cfg)
        save_json(_path(cfg), account)
    account.setdefault("positions", {})
    account.setdefault("closed", [])
    account.setdefault("cash", account.get("initial_cash", 0.0))
    account.setdefault("initial_cash", cfg.get("paper", {}).get("initial_cash", 0.0))
    return account


def _save(cfg: dict[str, Any], account: dict[str, Any]) -> None:
    account["updated_at"] = now_iso()
    save_json(_path(cfg), account)


def _commission(notional: float, cfg: dict[str, Any]) -> float:
    paper = cfg.get("paper", {})
    fee_bps = float(paper.get("fee_bps", cfg.get("backtest", {}).get("fee_bps", 3.0)))
    return max(5.0, notional * fee_bps / 10000.0) if notional > 0 else 0.0


def _exposure(account: dict[str, Any]) -> float:
    total = 0.0
    for position in (account.get("positions") or {}).values():
        if not isinstance(position, dict):
            continue
        try:
            total += float(position.get("quantity") or 0.0) * float(position.get("entry_price") or 0.0)
        except (TypeError, ValueError):
            continue
    return total


def account_equity(account: dict[str, Any]) -> float:
    try:
        cash = float(account.get("cash") or 0.0)
    except (TypeError, ValueError):
        cash = 0.0
    return cash + _exposure(account)


def _sell_cost(notional: float, cfg: dict[str, Any]) -> float:
    paper = cfg.get("paper", {})
    stamp_bps = float(
        paper.get("stamp_tax_bps", cfg.get("backtest", {}).get("stamp_tax_bps", 5.0))
    )
    return _commission(notional, cfg) + notional * stamp_bps / 10000.0


def buy_from_plan(
    cfg: dict[str, Any],
    *,
    code: str,
    price: float,
    quantity: int | None = None,
    trade_date: str | None = None,
    plan_path: str | None = None,
) -> dict[str, Any]:
    plan_doc = load_json(plan_path or f"{data_dir(cfg)}/buy_plan_latest.json", {}) or {}
    plans = plan_doc.get("plans", []) if isinstance(plan_doc, dict) else []
    plan = next((item for item in plans if str(item.get("code")) == code), None)
    if not plan:
        raise ValueError(f"{code} 不在最新买入计划中")
    price = float(price)
    cap = float(plan.get("max_entry_price") or 0.0)
    if price <= 0 or price > cap + 1e-9:
        raise ValueError(f"成交价必须大于0且不高于计划上限 {cap:.2f}")

    with _LOCK:
        account = _load_account_locked(cfg)
        if code in account["positions"]:
            raise ValueError(f"{code} 已有 paper 持仓，禁止重复买入")
        entry_cfg = cfg.get("entry", {})
        max_positions = int(entry_cfg.get("max_positions", 10))
        if len(account["positions"]) >= max_positions:
            raise ValueError(f"持仓数已达上限 {max_positions}")
        lot_size = int(entry_cfg.get("lot_size", 100))
        planned_quantity = int(plan.get("quantity") or 0)
        quantity = planned_quantity if quantity is None else int(quantity)
        quantity = floor_lot(quantity, lot_size)
        if quantity <= 0 or quantity > planned_quantity:
            raise ValueError(f"数量必须为 {lot_size} 股整数倍且不超过计划数量 {planned_quantity}")
        notional = round(price * quantity, 2)
        fee = round(_commission(notional, cfg), 2)
        if notional + fee > float(account["cash"]):
            raise ValueError("paper 账户现金不足")
        equity = account_equity(account)
        max_gross = float(entry_cfg.get("max_gross_exposure", 0.8))
        if equity > 0 and (_exposure(account) + notional) / equity > max_gross + 1e-9:
            raise ValueError("新增仓位将超过总仓位上限")
        day = trade_date or _now_date(cfg)
        account["cash"] = round(float(account["cash"]) - notional - fee, 2)
        account["positions"][code] = {
            "code": code, "name": plan.get("name", ""), "entry_date": day,
            "entry_price": price, "quantity": quantity,
            "cost_basis": round(notional + fee, 2), "peak_price": price,
            "entry_bias_pct": float(plan.get("signal_snapshot", {}).get("metrics", {}).get("ma20_bias_pct") or 0.0),
            "signal_date": plan.get("signal_date"), "created_at": now_iso(),
        }
        _save(cfg, account)
    return account


def sell_position(
    cfg: dict[str, Any],
    *,
    code: str,
    price: float,
    quantity: int | None = None,
    reason: str = "manual",
    trade_date: str | None = None,
) -> dict[str, Any]:
    price = float(price)
    if price <= 0:
        raise ValueError("卖出价必须大于0")
    with _LOCK:
        account = _load_account_locked(cfg)
        position = account["positions"].get(code)
        if not isinstance(position, dict):
            raise ValueError(f"{code} 没有 paper 持仓")
        day = trade_date or _now_date(cfg)
        if day <= str(position.get("entry_date", "")):
            raise ValueError("A 股 T+1：买入当日不能卖出")
        held_quantity = int(position.get("quantity") or 0)
        lot_size = int(cfg.get("entry", {}).get("lot_size", 100))
        sold_quantity = held_quantity if quantity is None else int(quantity)
        if sold_quantity <= 0 or sold_quantity > held_quantity:
            raise ValueError(f"卖出数量必须大于0且不超过持仓数量 {held_quantity}")
        if sold_quantity % lot_size:
            raise ValueError(f"卖出数量必须为 {lot_size} 股整数倍")
        total_cost_basis = float(position.get("cost_basis") or 0.0)
        remaining_quantity = held_quantity - sold_quantity
        sold_cost_basis = round(total_cost_basis * sold_quantity / held_quantity, 2) if remaining_quantity else total_cost_basis
        remaining_cost_basis = round(total_cost_basis - sold_cost_basis, 2)
        notional = round(price * sold_quantity, 2)
        fee = round(_sell_cost(notional, cfg), 2)
        proceeds = round(notional - fee, 2)
        pnl = round(proceeds - sold_cost_basis, 2)
        entry_notional = round(float(position["entry_price"]) * sold_quantity, 2)
        record = {
        **position,
        "quantity": sold_quantity,
        "cost_basis": sold_cost_basis,
        "exit_date": day,
        "exit_price": price,
        "exit_reason": reason,
        "exit_fee": fee,
        "proceeds": proceeds,
        "pnl_amount": pnl,
        "pnl_pct": round(pnl / entry_notional * 100.0, 4) if entry_notional else 0.0,
        "remaining_quantity": remaining_quantity,
        "closed_at": now_iso(),
    }
        if remaining_quantity:
            position["quantity"] = remaining_quantity
            position["cost_basis"] = remaining_cost_basis
        else:
            account["positions"].pop(code)
        account["closed"].append(record)
        account["cash"] = round(float(account["cash"]) + proceeds, 2)
        _save(cfg, account)
    return record


def record_peak(cfg: dict[str, Any], code: str, peak: float) -> None:
    """Raise a stored peak. Never lowers it, and ignores closed positions."""
    try:
        peak = float(peak)
    except (TypeError, ValueError):
        return
    if peak <= 0:
        return
    with _LOCK:
        account = _load_account_locked(cfg)
        position = account["positions"].get(code)
        if not isinstance(position, dict):
            return
        try:
            current = float(position.get("peak_price") or position.get("entry_price") or 0.0)
        except (TypeError, ValueError):
            current = 0.0
        if peak <= current + 1e-9:
            return
        position["peak_price"] = round(peak, 4)
        _save(cfg, account)


def reset_account(cfg: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        account = _default_account(cfg)
        _save(cfg, account)
        return account
