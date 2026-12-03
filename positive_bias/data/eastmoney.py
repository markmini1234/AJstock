"""Eastmoney daily-K provider.

The kline endpoint reports turnover amount alongside adjusted OHLC. That makes it
suitable for a strategy whose volume ratio is explicitly defined on amount rather
than share volume.
"""

from __future__ import annotations

import json
import ssl
import time
import urllib.parse
import urllib.request

from positive_bias.core.models import Bar, Stock

from .base import MarketDataError, MarketDataProvider


class EastmoneyMarketProvider(MarketDataProvider):
    name = "eastmoney"
    HOSTS = (
        "https://push2his.eastmoney.com",
        "https://push2delay.eastmoney.com",
    )

    def __init__(self, timeout: float = 15.0, retries: int = 2) -> None:
        self.timeout = timeout
        self.retries = max(1, retries)

    @staticmethod
    def secid(stock: Stock) -> str:
        return f"{1 if stock.market == 'sh' else 0}.{stock.code6}"

    def _url(self, host: str, stock: Stock, limit: int) -> str:
        params = {
            "secid": self.secid(stock),
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
            "klt": "101",
            "fqt": "1",
            "lmt": str(max(limit, 61)),
            "end": "20500101",
        }
        return host + "/api/qt/stock/kline/get?" + urllib.parse.urlencode(params)

    def fetch_bars(self, stock: Stock, limit: int = 90) -> list[Bar]:
        errors: list[str] = []
        for attempt in range(self.retries):
            for host in self.HOSTS:
                try:
                    request = urllib.request.Request(
                        self._url(host, stock, limit),
                        headers={
                            "User-Agent": "Mozilla/5.0",
                            "Referer": "https://quote.eastmoney.com/",
                        },
                    )
                    context = ssl._create_unverified_context()
                    with urllib.request.urlopen(
                        request, timeout=self.timeout, context=context
                    ) as response:
                        body = json.loads(response.read())
                    data = body.get("data") if isinstance(body, dict) else None
                    rows = data.get("klines") if isinstance(data, dict) else None
                    bars = self.parse_klines(rows or [])
                    if bars:
                        return bars[-limit:]
                    errors.append(f"{host}: empty")
                except Exception as exc:  # noqa: BLE001 - provider boundary
                    errors.append(f"{host}: {type(exc).__name__}: {exc}")
            if attempt + 1 < self.retries:
                time.sleep(0.35 * (attempt + 1))
        raise MarketDataError(
            f"Eastmoney kline failed for {stock.exchange_code}: " + " | ".join(errors[-4:])
        )

    @staticmethod
    def parse_klines(rows: list[str]) -> list[Bar]:
        bars: list[Bar] = []
        for row in rows:
            parts = str(row).split(",")
            if len(parts) < 7:
                continue
            try:
                bars.append(
                    Bar(
                        date=parts[0],
                        open=float(parts[1]),
                        close=float(parts[2]),
                        high=float(parts[3]),
                        low=float(parts[4]),
                        volume=float(parts[5]),
                        amount=float(parts[6]),
                        pct_change=float(parts[8]) if len(parts) > 8 else None,
                        amount_source="reported",
                    )
                )
            except (TypeError, ValueError):
                continue
        bars.sort(key=lambda bar: bar.date)
        return bars
