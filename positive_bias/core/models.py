"""Shared data contracts for the positive-bias strategy."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Stock:
    code: str
    name: str = ""

    @property
    def code6(self) -> str:
        raw = self.code.lower().strip()
        if raw.startswith(("sh", "sz", "bj")):
            raw = raw[2:]
        return raw.zfill(6)

    @property
    def market(self) -> str:
        raw = self.code.lower().strip()
        if raw.startswith(("sh", "sz", "bj")):
            return raw[:2]
        return "sh" if self.code6.startswith(("5", "6", "9")) else "sz"

    @property
    def exchange_code(self) -> str:
        return f"{self.market}{self.code6}"


@dataclass(frozen=True)
class Bar:
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float
    pct_change: float | None = None
    amount_source: str = "reported"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Bar":
        return cls(
            date=str(value["date"])[:10],
            open=float(value["open"]),
            high=float(value["high"]),
            low=float(value["low"]),
            close=float(value["close"]),
            volume=float(value.get("volume") or 0.0),
            amount=float(value.get("amount") or 0.0),
            pct_change=(
                float(value["pct_change"])
                if value.get("pct_change") is not None
                else None
            ),
            amount_source=str(value.get("amount_source") or "reported"),
        )


@dataclass(frozen=True)
class EventSnapshot:
    code: str
    financial_dates: tuple[str, ...] = ()
    ex_dividend_dates: tuple[str, ...] = ()
    risk_events: tuple[dict[str, str], ...] = ()
    financial_status: str = "unknown"
    ex_dividend_status: str = "unknown"
    risk_status: str = "unknown"
    source: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["financial_dates"] = list(self.financial_dates)
        data["ex_dividend_dates"] = list(self.ex_dividend_dates)
        data["risk_events"] = [dict(event) for event in self.risk_events]
        return data


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    value: Any = None
    threshold: Any = None
    reason: str = ""
    status: str = "ok"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SignalResult:
    code: str
    name: str
    signal_date: str
    passed: bool
    checks: list[Check] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def reasons(self) -> list[str]:
        return [check.reason for check in self.checks if not check.passed and check.reason]

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "signal_date": self.signal_date,
            "passed": self.passed,
            "checks": [check.to_dict() for check in self.checks],
            "metrics": self.metrics,
            "reasons": self.reasons,
        }


@dataclass
class FilterResult:
    code: str
    passed: bool
    checks: list[Check] = field(default_factory=list)

    @property
    def reasons(self) -> list[str]:
        return [check.reason for check in self.checks if not check.passed and check.reason]

    @property
    def warnings(self) -> list[str]:
        return [
            check.reason
            for check in self.checks
            if check.passed and check.status not in {"ok", "off"} and check.reason
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "passed": self.passed,
            "checks": [check.to_dict() for check in self.checks],
            "reasons": self.reasons,
            "warnings": self.warnings,
        }


@dataclass(frozen=True)
class Position:
    code: str
    entry_date: str
    entry_price: float
    quantity: int
    peak_price: float
    entry_bias_pct: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Position":
        return cls(
            code=str(value["code"]),
            entry_date=str(value["entry_date"])[:10],
            entry_price=float(value["entry_price"]),
            quantity=int(value["quantity"]),
            peak_price=float(value.get("peak_price") or value["entry_price"]),
            entry_bias_pct=float(value.get("entry_bias_pct") or 0.0),
        )


@dataclass
class ExitDecision:
    sell: bool
    reason: str
    price: float | None
    checks: list[Check] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sell": self.sell,
            "reason": self.reason,
            "price": self.price,
            "checks": [check.to_dict() for check in self.checks],
            "metrics": self.metrics,
        }
