"""Data-provider interfaces and JSON cache helpers."""

from __future__ import annotations

import json
import os
import time
from abc import ABC, abstractmethod
from typing import Any

from positive_bias.core.models import Bar, EventSnapshot, Stock


class MarketDataError(RuntimeError):
    pass


class MarketDataProvider(ABC):
    name = "base"

    @abstractmethod
    def fetch_bars(self, stock: Stock, limit: int = 90) -> list[Bar]:
        raise NotImplementedError


class EventDataProvider(ABC):
    name = "base"

    @abstractmethod
    def fetch_events(self, stock: Stock, signal_date: str) -> EventSnapshot:
        raise NotImplementedError


def load_json(path: str, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def save_json(path: str, value: Any) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    temp = f"{path}.tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, path)


def cache_fresh(path: str, hours: float) -> bool:
    if hours <= 0 or not os.path.exists(path):
        return False
    age = time.time() - os.path.getmtime(path)
    return age <= hours * 3600
