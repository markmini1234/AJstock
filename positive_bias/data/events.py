"""Financial-disclosure and ex-right event providers."""

from __future__ import annotations

import json
import os
import ssl
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from typing import Any

from positive_bias.core.filter_rules import FINANCIAL_KEYWORDS
from positive_bias.core.models import EventSnapshot, Stock

from .base import EventDataProvider, cache_fresh, load_json, save_json


def _risk_title(title: str, keywords: list[str]) -> bool:
    if any(marker in title for marker in ("撤销退市风险警示", "不触及退市", "不存在退市")):
        return False
    return any(keyword in title for keyword in keywords)


class EastmoneyEventProvider(EventDataProvider):
    name = "eastmoney"
    ANNOUNCEMENT_API = "https://np-anotice-stock.eastmoney.com/api/security/ann"
    BONUS_API = "https://datacenter-web.eastmoney.com/api/data/v1/get"

    def __init__(
        self,
        cache_dir: str,
        *,
        cache_hours: float = 24,
        page_size: int = 50,
        timeout: float = 15,
        retries: int = 2,
        risk_keywords: list[str] | None = None,
    ) -> None:
        self.cache_dir = cache_dir
        self.cache_hours = cache_hours
        self.page_size = page_size
        self.timeout = timeout
        self.retries = max(1, retries)
        self.risk_keywords = list(risk_keywords or [])

    def _cache_path(self, stock: Stock) -> str:
        return os.path.join(self.cache_dir, f"{stock.exchange_code}_events.json")

    def _request_json(self, url: str, headers: dict[str, str]) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(self.retries):
            try:
                request = urllib.request.Request(url, headers=headers)
                context = ssl._create_unverified_context()
                with urllib.request.urlopen(
                    request, timeout=self.timeout, context=context
                ) as response:
                    return json.loads(response.read())
            except Exception as exc:  # noqa: BLE001 - provider boundary
                last_error = exc
                if attempt + 1 < self.retries:
                    time.sleep(0.35 * (attempt + 1))
        raise RuntimeError(str(last_error or "request failed"))

    def _announcement_page(self, stock: Stock, page_index: int) -> list[dict[str, Any]]:
        params = {
            "sr": "-1",
            "page_size": str(self.page_size),
            "page_index": str(page_index),
            "ann_type": "A",
            "client_source": "web",
            "stock_list": stock.code6,
            "f_node": "0",
            "s_node": "0",
        }
        url = self.ANNOUNCEMENT_API + "?" + urllib.parse.urlencode(params)
        body = self._request_json(
            url,
            {
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://data.eastmoney.com/",
            },
        )
        items = ((body.get("data") or {}).get("list") or []) if isinstance(body, dict) else []
        return [item for item in items if isinstance(item, dict)]

    def _fetch_announcements(
        self,
        stock: Stock,
    ) -> tuple[list[str], list[dict[str, str]], str]:
        # Risk veto looks back 365 days. One page of 50 notices misses active names.
        oldest_needed = date.today() - timedelta(days=400)
        items: list[dict[str, Any]] = []
        for page_index in range(1, 11):
            try:
                batch = self._announcement_page(stock, page_index)
            except Exception:
                if page_index == 1:
                    raise
                break
            if not batch:
                break
            items.extend(batch)
            notice_days = []
            for item in batch:
                raw = str(item.get("notice_date", ""))[:10]
                try:
                    notice_days.append(date.fromisoformat(raw))
                except ValueError:
                    continue
            if notice_days and min(notice_days) <= oldest_needed:
                break
            if len(batch) < self.page_size:
                break
        financial_dates = sorted(
            {
                str(item.get("notice_date", ""))[:10]
                for item in items
                if isinstance(item, dict)
                and any(
                    keyword in str(item.get("title") or item.get("title_ch") or "")
                    for keyword in FINANCIAL_KEYWORDS
                )
            }
        )
        risk_events = []
        for item in items:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or item.get("title_ch") or "").strip()
            if _risk_title(title, self.risk_keywords):
                risk_events.append(
                    {
                        "date": str(item.get("notice_date", ""))[:10],
                        "title": title,
                    }
                )
        risk_events.sort(key=lambda event: event["date"])
        return financial_dates, risk_events, "ok"

    def _fetch_ex_dividend_dates(self, stock: Stock) -> tuple[list[str], str]:
        params = {
            "reportName": "RPT_SHAREBONUS_DET",
            "columns": "SECURITY_CODE,EX_DIVIDEND_DATE,NOTICE_DATE,ASSIGN_PROGRESS",
            "filter": f'(SECURITY_CODE="{stock.code6}")',
            "pageNumber": "1",
            "pageSize": "40",
            "sortColumns": "EX_DIVIDEND_DATE",
            "sortTypes": "-1",
            "source": "WEB",
            "client": "WEB",
        }
        url = self.BONUS_API + "?" + urllib.parse.urlencode(params)
        body = self._request_json(
            url,
            {
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://data.eastmoney.com/",
            },
        )
        rows = ((body.get("result") or {}).get("data") or []) if isinstance(body, dict) else []
        dates = sorted(
            {
                str(row.get("EX_DIVIDEND_DATE", ""))[:10]
                for row in rows
                if isinstance(row, dict) and row.get("EX_DIVIDEND_DATE")
            }
        )
        return dates, "ok"

    def fetch_events(self, stock: Stock, signal_date: str) -> EventSnapshot:
        del signal_date  # cache is per trading day via TTL; provider is date-agnostic
        path = self._cache_path(stock)
        cached = load_json(path)
        if (
            isinstance(cached, dict)
            and cache_fresh(path, self.cache_hours)
            and (not self.risk_keywords or cached.get("risk_status"))
        ):
            return EventSnapshot(
                code=stock.code,
                financial_dates=tuple(cached.get("financial_dates") or ()),
                ex_dividend_dates=tuple(cached.get("ex_dividend_dates") or ()),
                risk_events=tuple(
                    dict(event)
                    for event in (cached.get("risk_events") or ())
                    if isinstance(event, dict)
                ),
                financial_status=str(cached.get("financial_status") or "unknown"),
                ex_dividend_status=str(cached.get("ex_dividend_status") or "unknown"),
                risk_status=str(cached.get("risk_status") or "unknown"),
                source=self.name,
                error=str(cached.get("error") or ""),
            )

        errors: list[str] = []
        try:
            financial_dates, risk_events, financial_status = self._fetch_announcements(stock)
            risk_status = "ok" if self.risk_keywords else "off"
        except Exception as exc:  # noqa: BLE001
            financial_dates, risk_events, financial_status = [], [], "unknown"
            risk_status = "unknown"
            errors.append(f"financial: {exc}")
        try:
            ex_dates, ex_status = self._fetch_ex_dividend_dates(stock)
        except Exception as exc:  # noqa: BLE001
            ex_dates, ex_status = [], "unknown"
            errors.append(f"ex_dividend: {exc}")

        snapshot = EventSnapshot(
            code=stock.code,
            financial_dates=tuple(financial_dates),
            ex_dividend_dates=tuple(ex_dates),
            risk_events=tuple(risk_events),
            financial_status=financial_status,
            ex_dividend_status=ex_status,
            risk_status=risk_status,
            source=self.name,
            error="; ".join(errors),
        )
        save_json(path, snapshot.to_dict())
        return snapshot


class JsonEventProvider(EventDataProvider):
    """Offline provider for tests and controlled research runs.

    Expected format:
    {"events": [{"code": "600000", "type": "financial|ex_dividend|risk",
                 "date": "2026-10-20"}]}
    """

    name = "json"

    def __init__(self, path: str) -> None:
        self.path = path
        self.data = load_json(path, {}) or {}

    def fetch_events(self, stock: Stock, signal_date: str) -> EventSnapshot:
        del signal_date
        financial: list[str] = []
        ex_dividend: list[str] = []
        risk_events: list[dict[str, str]] = []
        for event in self.data.get("events", []):
            if not isinstance(event, dict) or str(event.get("code", "")).zfill(6) != stock.code6:
                continue
            event_type = str(event.get("type", ""))
            event_date = str(event.get("date", ""))[:10]
            if event_type == "financial":
                financial.append(event_date)
            elif event_type == "ex_dividend":
                ex_dividend.append(event_date)
            elif event_type == "risk":
                risk_events.append(
                    {"date": event_date, "title": str(event.get("title") or "risk event")}
                )
        return EventSnapshot(
            code=stock.code,
            financial_dates=tuple(sorted(financial)),
            ex_dividend_dates=tuple(sorted(ex_dividend)),
            risk_events=tuple(risk_events),
            financial_status="ok",
            ex_dividend_status="ok",
            risk_status="ok",
            source=self.name,
        )
