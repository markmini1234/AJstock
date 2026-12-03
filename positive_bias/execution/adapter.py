"""Safe execution adapter contract for future brokerage integration."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class OrderIntent:
    code: str
    side: str
    quantity: int
    limit_price: float
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BrokerAdapter(ABC):
    @abstractmethod
    def submit(self, intent: OrderIntent) -> dict[str, Any]:
        raise NotImplementedError


class PaperAdapter(BrokerAdapter):
    """Records orders without any external side effect."""

    def submit(self, intent: OrderIntent) -> dict[str, Any]:
        return {
            "adapter": "paper",
            "status": "recorded_not_sent",
            "order": intent.to_dict(),
        }


def build_adapter(cfg: dict[str, Any]) -> BrokerAdapter:
    execution = cfg.get("execution", {})
    if execution.get("enabled", False):
        raise RuntimeError(
            "真实执行默认禁用；当前项目未配置券商适配器。"
            "请先实现并审计外部 BrokerAdapter。"
        )
    adapter = str(execution.get("adapter", "paper"))
    if adapter != "paper":
        raise RuntimeError(f"unsupported disabled execution adapter: {adapter}")
    return PaperAdapter()
