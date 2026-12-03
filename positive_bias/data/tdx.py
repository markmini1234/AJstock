"""Local TDX HTTP provider with forward-adjusted OHLC and reported amount."""

from __future__ import annotations

import json
import math
import os
import time
import urllib.parse
import urllib.request
from typing import Any

from positive_bias.core.models import Bar, Stock

from .base import MarketDataError, MarketDataProvider


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _date(value: Any) -> str:
    raw = str(value or "").strip()
    if "T" in raw:
        raw = raw.split("T", 1)[0]
    if "-" in raw:
        return raw[:10]
    if len(raw) >= 8 and raw[:8].isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
    return ""


def _round_half_up(value: float, digits: int = 2) -> float:
    scale = 10**digits
    return math.copysign(math.floor(abs(value) * scale + 0.5) / scale, value)


def qfq_factors(
    dates: list[str],
    events: list[dict[str, Any]],
) -> list[tuple[float, float]]:
    """Return affine forward-adjustment factors anchored at the latest bar."""
    if not dates:
        return []
    anchor = dates[-1][:10]
    eligible = [
        event for event in events if str(event.get("date", ""))[:10] <= anchor
    ]
    eligible.sort(key=lambda event: str(event.get("date", "")))
    factors = [(1.0, 0.0)] * len(dates)
    multiplier = 1.0
    offset = 0.0
    event_index = len(eligible) - 1
    for index in range(len(dates) - 1, -1, -1):
        current = dates[index][:10]
        batch = []
        while (
            event_index >= 0
            and str(eligible[event_index].get("date", ""))[:10] > current
        ):
            batch.append(eligible[event_index])
            event_index -= 1
        for event in reversed(batch):
            songzhuan = _to_float(event.get("songzhuan"))
            peigu = _to_float(event.get("peigu"))
            fenhong = _to_float(event.get("fenhong"))
            peigujia = _to_float(event.get("peigujia"))
            event_m = (10.0 + songzhuan + peigu) / 10.0
            event_c = (fenhong - peigu * peigujia) / 10.0
            multiplier = multiplier / (event_m or 1.0)
            offset = offset - multiplier * event_c
        factors[index] = (multiplier, offset)
    return factors


def apply_qfq(bars: list[dict[str, Any]], events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    factors = qfq_factors([str(bar["date"]) for bar in bars], events)
    output = []
    for bar, (multiplier, offset) in zip(bars, factors):
        row = dict(bar)
        for field in ("open", "high", "low", "close"):
            row[field] = _round_half_up(multiplier * float(bar[field]) + offset, 2)
        output.append(row)
    return output


def parse_quote_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    quotes = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        kline = row.get("Kline") or {}
        code6 = str(row.get("Code") or "").zfill(6)
        market = "sh" if int(_to_float(row.get("Exchange"))) == 1 else "sz"
        close = _to_float(kline.get("Close")) / 1000.0
        prev_close = _to_float(kline.get("Last")) / 1000.0
        if close <= 0:
            continue
        quotes.append(
            {
                "code": f"{market}{code6}",
                "price": round(close, 3),
                "open": round(_to_float(kline.get("Open")) / 1000.0, 3),
                "high": round(_to_float(kline.get("High")) / 1000.0, 3),
                "low": round(_to_float(kline.get("Low")) / 1000.0, 3),
                "prev_close": round(prev_close, 3) if prev_close > 0 else None,
                "pct_change": round((close / prev_close - 1.0) * 100.0, 4)
                if prev_close > 0
                else None,
                "volume": _to_float(kline.get("Volume")),
                "amount": _to_float(kline.get("Amount")) / 1000.0,
                "time": str(kline.get("Time") or ""),
                "source": "tdx",
            }
        )
    return quotes


def parse_intraday_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    bars = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        timestamp = str(row.get("Time") or "")
        if not timestamp:
            continue
        bars.append(
            {
                "time": timestamp,
                "open": round(_to_float(row.get("Open")) / 1000.0, 3),
                "high": round(_to_float(row.get("High")) / 1000.0, 3),
                "low": round(_to_float(row.get("Low")) / 1000.0, 3),
                "close": round(_to_float(row.get("Close")) / 1000.0, 3),
                "volume": _to_float(row.get("Volume")),
                "amount": _to_float(row.get("Amount")) / 1000.0,
                "up_count": int(_to_float(row.get("UpCount"))),
                "down_count": int(_to_float(row.get("DownCount"))),
            }
        )
    bars.sort(key=lambda bar: bar["time"])
    return bars


class TdxMarketProvider(MarketDataProvider):
    name = "tdx"

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout: float = 10.0,
        retries: int = 1,
    ) -> None:
        self.base_url = (
            base_url
            or os.environ.get("TDX_API_URL")
            or "http://127.0.0.1:8080"
        ).rstrip("/")
        self.timeout = timeout
        self.retries = max(1, retries)

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        url = self.base_url + path + "?" + urllib.parse.urlencode(params)
        last_error: Exception | None = None
        for _ in range(self.retries):
            try:
                request = urllib.request.Request(
                    url, headers={"User-Agent": "positive-bias-engine"}
                )
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    body = json.loads(response.read())
                if body.get("code") not in (0, "0", None):
                    raise RuntimeError(body.get("msg") or "tdx service error")
                return body.get("data")
            except Exception as exc:  # noqa: BLE001 - provider boundary
                last_error = exc
        raise MarketDataError(f"TDX {path} failed: {last_error}")

    def health(self, *, sample_code: str = "sh600519") -> dict[str, Any]:
        started = time.perf_counter()
        result: dict[str, Any] = {
            "name": "tdx",
            "url": self.base_url,
            "online": False,
            "latency_ms": None,
            "sample": None,
            "error": "",
        }
        try:
            request = urllib.request.Request(
                self.base_url + "/",
                headers={"User-Agent": "positive-bias-dashboard"},
            )
            with urllib.request.urlopen(request, timeout=min(self.timeout, 4.0)) as response:
                body = json.loads(response.read())
            if not isinstance(body, dict) or body.get("code") not in (0, "0", None):
                raise RuntimeError(body.get("msg") if isinstance(body, dict) else "bad health response")
            quotes = self.fetch_quotes([Stock(sample_code)])
            result.update(
                {
                    "online": True,
                    "latency_ms": round((time.perf_counter() - started) * 1000.0, 1),
                    "sample": quotes[0] if quotes else None,
                }
            )
        except Exception as exc:  # noqa: BLE001 - health endpoint must not break panel
            result["error"] = f"{type(exc).__name__}: {exc}"
            result["latency_ms"] = round((time.perf_counter() - started) * 1000.0, 1)
        return result

    def fetch_quotes(self, stocks: list[Stock]) -> list[dict[str, Any]]:
        if not stocks:
            return []
        quotes = []
        for offset in range(0, len(stocks), 80):
            codes = ",".join(
                stock.exchange_code for stock in stocks[offset : offset + 80]
            )
            data = self._get("/quote", {"codes": codes})
            rows = data if isinstance(data, list) else []
            quotes.extend(parse_quote_rows(rows))
        return quotes

    @staticmethod
    def _is_index(stock: Stock) -> bool:
        code6 = stock.code6
        if stock.market == "sh":
            return code6.startswith(("000", "880", "881")) or code6 == "999999"
        if stock.market == "sz":
            return code6.startswith("399")
        if stock.market == "bj":
            return code6.startswith("899")
        return False

    def _kline_path(self, stock: Stock, interval: str) -> str:
        root = "index" if self._is_index(stock) else "kline"
        return f"/{root}/{interval}"

    def _raw_bars(self, stock: Stock, limit: int) -> list[dict[str, Any]]:
        data = self._get(
            self._kline_path(stock, "day"),
            {"code": stock.exchange_code, "start": 0, "count": max(limit, 61)},
        )
        rows = data.get("List") if isinstance(data, dict) else []
        bars = []
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            date = _date(row.get("Time"))
            if not date:
                continue
            bars.append(
                {
                    "date": date,
                    "open": _to_float(row.get("Open")) / 1000.0,
                    "high": _to_float(row.get("High")) / 1000.0,
                    "low": _to_float(row.get("Low")) / 1000.0,
                    "close": _to_float(row.get("Close")) / 1000.0,
                    "volume": _to_float(row.get("Volume")),
                    "amount": _to_float(row.get("Amount")) / 1000.0,
                }
            )
        bars.sort(key=lambda bar: bar["date"])
        return bars

    def fetch_intraday_bars(
        self,
        stock: Stock,
        interval: str = "5minute",
        count: int = 48,
    ) -> list[dict[str, Any]]:
        if interval not in {"minute", "5minute", "15minute", "30minute", "60minute"}:
            raise ValueError(f"unsupported intraday interval: {interval}")
        data = self._get(
            self._kline_path(stock, interval),
            {"code": stock.exchange_code, "start": 0, "count": max(1, int(count))},
        )
        rows = data.get("List") if isinstance(data, dict) else []
        return parse_intraday_rows(rows or [])

    def fetch_finance(self, stock: Stock) -> dict[str, Any]:
        data = self._get(
            "/finance",
            {"exchange": stock.market, "code": stock.code6},
        )
        return data if isinstance(data, dict) else {}

    def fetch_market_stats(self) -> list[dict[str, Any]]:
        data = self._get("/tdx/stat", {})
        return [dict(row) for row in data or [] if isinstance(row, dict)]

    def fetch_call_auction(self, stock: Stock) -> list[dict[str, Any]]:
        data = self._get("/call_auction", {"code": stock.exchange_code})
        rows = data.get("List") if isinstance(data, dict) else []
        samples = []
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            samples.append(
                {
                    "time": str(row.get("Time") or ""),
                    "price": round(_to_float(row.get("Price")) / 1000.0, 3),
                    "match": int(_to_float(row.get("Match"))),
                    "unmatched": int(_to_float(row.get("Unmatched"))),
                    "flag": int(_to_float(row.get("Flag"))),
                }
            )
        samples.sort(key=lambda sample: sample["time"])
        return samples

    def fetch_concept_blocks(self) -> list[dict[str, Any]]:
        data = self._get("/block/data/index", {"file": "block_gn.dat"})
        rows = data if isinstance(data, list) else []
        blocks = []
        for row in rows:
            if not isinstance(row, dict) or not row.get("Name"):
                continue
            blocks.append(
                {
                    "name": str(row["Name"]),
                    "index": str(row.get("Index") or ""),
                    "type": int(_to_float(row.get("Type"))),
                    "codes": [
                        str(code).zfill(6)
                        for code in (row.get("Codes") or [])
                        if str(code).isdigit()
                    ],
                }
            )
        return blocks

    def _events(self, stock: Stock) -> list[dict[str, Any]]:
        data = self._get("/gbbq", {"code": stock.exchange_code})
        rows = data.get("List") if isinstance(data, dict) else []
        events = []
        for row in rows or []:
            if not isinstance(row, dict) or int(_to_float(row.get("Category"))) != 1:
                continue
            date = _date(row.get("Time"))
            if date:
                events.append(
                    {
                        "date": date,
                        "fenhong": _to_float(row.get("C1")),
                        "peigujia": _to_float(row.get("C2")),
                        "songzhuan": _to_float(row.get("C3")),
                        "peigu": _to_float(row.get("C4")),
                    }
                )
        return events

    def fetch_bars(self, stock: Stock, limit: int = 90) -> list[Bar]:
        raw = self._raw_bars(stock, limit)
        if not raw:
            raise MarketDataError(f"TDX returned no bars for {stock.exchange_code}")
        adjusted = apply_qfq(raw, self._events(stock))
        bars = []
        previous_raw_close = None
        for raw_row, row in zip(raw, adjusted):
            close = float(row["close"])
            raw_close = float(raw_row["close"])
            # Limit filters need the exchange move. Forward adjustment removes
            # the ex-dividend gap and would hide a real limit-up or limit-down.
            pct = (
                (raw_close / previous_raw_close - 1.0) * 100.0
                if previous_raw_close and previous_raw_close > 0
                else None
            )
            previous_raw_close = raw_close
            bars.append(
                Bar(
                    date=str(row["date"]),
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=close,
                    volume=float(row["volume"]),
                    amount=float(row["amount"]),
                    pct_change=pct,
                    amount_source="reported",
                )
            )
        return bars[-limit:]
