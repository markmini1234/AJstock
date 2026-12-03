"""Tencent fallback provider.

Tencent's daily K response omits historical turnover amount. We estimate amount
with adjusted close x share volume x 100 and label every affected bar so callers
can distinguish proxy liquidity from reported turnover.
"""

from __future__ import annotations

import json
import ssl
import time
import urllib.parse
import urllib.request

from positive_bias.core.models import Bar, Stock

from .base import MarketDataError, MarketDataProvider


class TencentMarketProvider(MarketDataProvider):
    name = "tencent"
    API = "https://ifzq.gtimg.cn/appstock/app/fqkline/get"

    def __init__(self, timeout: float = 15.0, retries: int = 2) -> None:
        self.timeout = timeout
        self.retries = max(1, retries)

    def fetch_bars(self, stock: Stock, limit: int = 90) -> list[Bar]:
        params = {
            "param": f"{stock.exchange_code},day,,,{max(limit, 61)},qfq",
        }
        url = self.API + "?" + urllib.parse.urlencode(params)
        errors: list[str] = []
        for attempt in range(self.retries):
            try:
                request = urllib.request.Request(
                    url, headers={"User-Agent": "Mozilla/5.0"}
                )
                context = ssl._create_unverified_context()
                with urllib.request.urlopen(
                    request, timeout=self.timeout, context=context
                ) as response:
                    body = json.loads(response.read())
                data = (body.get("data") or {}).get(stock.exchange_code, {})
                rows = data.get("qfqday") or data.get("day") or []
                bars = self.parse_rows(rows)
                if bars:
                    return bars[-limit:]
                errors.append("empty response")
            except Exception as exc:  # noqa: BLE001 - provider boundary
                errors.append(f"{type(exc).__name__}: {exc}")
            if attempt + 1 < self.retries:
                time.sleep(0.35 * (attempt + 1))
        raise MarketDataError(
            f"Tencent kline failed for {stock.exchange_code}: " + " | ".join(errors[-3:])
        )

    @staticmethod
    def parse_rows(rows: list[list[str]]) -> list[Bar]:
        bars = []
        previous_close = None
        for row in rows:
            if len(row) < 6:
                continue
            try:
                close = float(row[2])
                volume = float(row[5])
                pct = (
                    (close / previous_close - 1.0) * 100.0
                    if previous_close and previous_close > 0
                    else None
                )
                bars.append(
                    Bar(
                        date=str(row[0])[:10],
                        open=float(row[1]),
                        close=close,
                        high=float(row[3]),
                        low=float(row[4]),
                        volume=volume,
                        amount=close * volume * 100.0,
                        pct_change=pct,
                        amount_source="proxy_close_x_volume",
                    )
                )
                previous_close = close
            except (TypeError, ValueError):
                continue
        bars.sort(key=lambda bar: bar.date)
        return bars
