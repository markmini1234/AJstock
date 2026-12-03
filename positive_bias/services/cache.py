"""Cache wrappers around market and event providers."""

from __future__ import annotations

import os

from positive_bias.core.models import Bar, Stock
from positive_bias.data.base import (
    EventDataProvider,
    MarketDataProvider,
    cache_fresh,
    load_json,
    save_json,
)


class CachedMarketProvider(MarketDataProvider):
    def __init__(self, provider: MarketDataProvider, cache_dir: str, hours: float) -> None:
        self.provider = provider
        self.cache_dir = cache_dir
        self.hours = hours
        self.name = provider.name

    def _path(self, stock: Stock) -> str:
        return os.path.join(self.cache_dir, f"{stock.exchange_code}_{self.provider.name}.json")

    def fetch_bars(self, stock: Stock, limit: int = 90) -> list[Bar]:
        path = self._path(stock)
        cached_bars, fetched_limit = _cached_bars(load_json(path))
        if (
            cached_bars is not None
            and cache_fresh(path, self.hours)
            and fetched_limit >= limit
        ):
            return cached_bars[-limit:]
        bars = self.provider.fetch_bars(stock, limit)
        save_json(
            path,
            {
                "fetched_limit": limit,
                "bars": [bar.to_dict() for bar in bars],
            },
        )
        return bars


def _cached_bars(cached: object) -> tuple[list[Bar] | None, int]:
    rows: list | None
    fetched_limit = 0
    if isinstance(cached, dict) and isinstance(cached.get("bars"), list):
        rows = cached["bars"]
        try:
            fetched_limit = int(cached.get("fetched_limit") or 0)
        except (TypeError, ValueError):
            fetched_limit = 0
    elif isinstance(cached, list):
        rows = cached
    else:
        return None, 0
    bars = [Bar.from_dict(row) for row in rows if isinstance(row, dict)]
    if not bars:
        return None, 0
    if fetched_limit <= 0:
        fetched_limit = len(bars)
    return bars, fetched_limit


class FallbackMarketProvider(MarketDataProvider):
    def __init__(self, primary: MarketDataProvider, fallback: MarketDataProvider) -> None:
        self.primary = primary
        self.fallback = fallback
        self.name = f"{primary.name}+{fallback.name}"

    def fetch_bars(self, stock: Stock, limit: int = 90) -> list[Bar]:
        try:
            return self.primary.fetch_bars(stock, limit)
        except Exception as primary_error:  # noqa: BLE001
            try:
                return self.fallback.fetch_bars(stock, limit)
            except Exception as fallback_error:  # noqa: BLE001
                raise RuntimeError(
                    f"all market providers failed for {stock.exchange_code}: "
                    f"{primary_error} | fallback: {fallback_error}"
                ) from fallback_error


class RoutedMarketProvider(MarketDataProvider):
    """Try providers in order while preserving the first successful source."""

    def __init__(self, providers: list[MarketDataProvider]) -> None:
        if not providers:
            raise ValueError("at least one market provider is required")
        self.providers = providers
        self.name = "+".join(provider.name for provider in providers)

    def fetch_bars(self, stock: Stock, limit: int = 90) -> list[Bar]:
        errors = []
        for provider in self.providers:
            try:
                bars = provider.fetch_bars(stock, limit)
                if bars:
                    return bars
                errors.append(f"{provider.name}: empty")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{provider.name}: {type(exc).__name__}: {exc}")
        raise RuntimeError(
            f"all market providers failed for {stock.exchange_code}: " + " | ".join(errors)
        )


class UnavailableEventProvider(EventDataProvider):
    name = "unavailable"

    def fetch_events(self, stock: Stock, signal_date: str):
        from positive_bias.core.models import EventSnapshot

        return EventSnapshot(code=stock.code, source=self.name)
