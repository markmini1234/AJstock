from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from datetime import datetime
from zoneinfo import ZoneInfo

from positive_bias.core.calendar import session_is_allowed
from positive_bias.core.models import Bar, Stock
from positive_bias.data.base import MarketDataProvider
from positive_bias.services.cache import CachedMarketProvider
from positive_bias.services.config import load_config
from positive_bias.services.scanner import scan_freshness_error
from positive_bias.data.eastmoney import EastmoneyMarketProvider
from positive_bias.data.events import EastmoneyEventProvider, JsonEventProvider
from positive_bias.data.tdx import (
    TdxMarketProvider,
    apply_qfq,
    parse_intraday_rows,
    parse_quote_rows,
    qfq_factors,
)
from positive_bias.data.tencent import TencentMarketProvider


class DataProviderTests(unittest.TestCase):
    def test_eastmoney_kline_parser(self) -> None:
        row = "2026-10-22,10.00,10.50,10.60,9.90,12345,129000000.0,1.0,5.0,0.5,1.2"
        bars = EastmoneyMarketProvider.parse_klines([row])
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars[0].amount, 129000000.0)
        self.assertEqual(bars[0].pct_change, 5.0)
        self.assertEqual(bars[0].amount_source, "reported")

    def test_tencent_kline_parser_labels_proxy_amount(self) -> None:
        rows = [["2026-10-21", "10", "10", "10.1", "9.9", "1000"]]
        bars = TencentMarketProvider.parse_rows(rows)
        self.assertEqual(bars[0].amount_source, "proxy_close_x_volume")
        self.assertEqual(bars[0].amount, 1_000_000)

    def test_tdx_qfq_affine_adjustment(self) -> None:
        bars = [
            {
                "date": "2026-06-25",
                "open": 10.0,
                "high": 10.2,
                "low": 9.9,
                "close": 10.0,
                "volume": 100,
                "amount": 100000,
            },
            {
                "date": "2026-06-26",
                "open": 9.0,
                "high": 9.2,
                "low": 8.9,
                "close": 9.0,
                "volume": 100,
                "amount": 90000,
            },
        ]
        events = [
            {
                "date": "2026-06-26",
                "fenhong": 1.0,
                "peigujia": 0.0,
                "songzhuan": 0.0,
                "peigu": 0.0,
            }
        ]
        factors = qfq_factors([bar["date"] for bar in bars], events)
        self.assertAlmostEqual(factors[0][1], -0.1)
        adjusted = apply_qfq(bars, events)
        self.assertAlmostEqual(adjusted[0]["close"], 9.9)

    def test_tdx_quote_parser(self) -> None:
        quotes = parse_quote_rows(
            [
                {
                    "Exchange": 1,
                    "Code": "600519",
                    "Kline": {
                        "Last": 1309690,
                        "Open": 1303210,
                        "High": 1322000,
                        "Low": 1296000,
                        "Close": 1318490,
                        "Volume": 42491,
                        "Amount": 5576217088000,
                    },
                }
            ]
        )
        self.assertEqual(quotes[0]["code"], "sh600519")
        self.assertAlmostEqual(quotes[0]["price"], 1318.49)
        self.assertAlmostEqual(quotes[0]["pct_change"], 0.6719, places=4)

    def test_tdx_intraday_parser(self) -> None:
        bars = parse_intraday_rows(
            [
                {
                    "Open": 9860,
                    "High": 9880,
                    "Low": 9850,
                    "Close": 9870,
                    "Volume": 29737,
                    "Amount": 29_329_796_000,
                    "Time": "2026-10-28T14:50:00+08:00",
                    "UpCount": 1656,
                    "DownCount": 611,
                }
            ]
        )
        self.assertEqual(bars[0]["time"], "2026-10-28T14:50:00+08:00")
        self.assertAlmostEqual(bars[0]["close"], 9.87)
        self.assertAlmostEqual(bars[0]["amount"], 29_329_796)
        self.assertEqual(bars[0]["up_count"], 1656)

    def test_tdx_quotes_are_chunked_at_service_limit(self) -> None:
        provider = TdxMarketProvider("http://tdx.test", retries=1)
        calls = []

        def fake_get(path, params):
            calls.append((path, params))
            return []

        with patch.object(provider, "_get", side_effect=fake_get):
            provider.fetch_quotes([Stock(f"sh{600000 + index}") for index in range(81)])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "/quote")
        self.assertEqual(len(calls[0][1]["codes"].split(",")), 80)
        self.assertEqual(len(calls[1][1]["codes"].split(",")), 1)

    def test_tdx_finance_uses_separate_exchange_and_code(self) -> None:
        provider = TdxMarketProvider("http://tdx.test", retries=1)
        with patch.object(
            provider,
            "_get",
            return_value={"Code": "600000", "GuDongRenShu": 163327},
        ) as get:
            finance = provider.fetch_finance(Stock("sh600000"))
        self.assertEqual(finance["GuDongRenShu"], 163327)
        get.assert_called_once_with(
            "/finance",
            {"exchange": "sh", "code": "600000"},
        )

    def test_tdx_market_stats_returns_rows(self) -> None:
        provider = TdxMarketProvider("http://tdx.test", retries=1)
        with patch.object(
            provider,
            "_get",
            return_value=[{"Market": 1, "Code": "600000", "PETTM": 7.2}],
        ) as get:
            rows = provider.fetch_market_stats()
        self.assertEqual(rows[0]["PETTM"], 7.2)
        get.assert_called_once_with("/tdx/stat", {})

    def test_tdx_concept_block_parser(self) -> None:
        provider = TdxMarketProvider("http://tdx.test", retries=1)
        with patch.object(
            provider,
            "_get",
            return_value=[
                {
                    "Name": "测试概念",
                    "Index": "880001",
                    "Type": 2,
                    "Codes": ["600000", "000001"],
                }
            ],
        ):
            blocks = provider.fetch_concept_blocks()
        self.assertEqual(blocks[0]["name"], "测试概念")
        self.assertEqual(blocks[0]["index"], "880001")
        self.assertEqual(blocks[0]["codes"], ["600000", "000001"])

    def test_json_event_provider(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "events.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "events": [
                            {"code": "600000", "type": "financial", "date": "2026-10-20"},
                            {"code": "600000", "type": "ex_dividend", "date": "2026-10-21"},
                        ]
                    },
                    handle,
                )
            snapshot = JsonEventProvider(path).fetch_events(
                Stock("sh600000"), "2026-10-22"
            )
            self.assertEqual(snapshot.financial_dates, ("2026-10-20",))
            self.assertEqual(snapshot.ex_dividend_dates, ("2026-10-21",))
            self.assertEqual(snapshot.financial_status, "ok")

    def test_tdx_limit_pct_uses_raw_close(self) -> None:
        provider = TdxMarketProvider("http://tdx.test", retries=1)
        raw = [
            {"date": "2026-06-25", "open": 10, "high": 10, "low": 10, "close": 10, "volume": 1, "amount": 100},
            {"date": "2026-06-26", "open": 11, "high": 11, "low": 11, "close": 11, "volume": 1, "amount": 110},
        ]
        with patch.object(provider, "_raw_bars", return_value=raw), patch.object(
            provider, "_events", return_value=[]
        ):
            bars = provider.fetch_bars(Stock("sh600000"), 10)
        self.assertAlmostEqual(bars[-1].pct_change, 10.0)

    def test_cache_does_not_satisfy_deeper_history(self) -> None:
        class _Provider(MarketDataProvider):
            name = "fake"

            def __init__(self) -> None:
                self.limits: list[int] = []

            def fetch_bars(self, stock: Stock, limit: int = 90) -> list[Bar]:
                self.limits.append(limit)
                return [
                    Bar("2026-01-01", 10, 10, 10, 10, 1, 100, amount_source="reported")
                    for _ in range(min(limit, 3))
                ]

        with tempfile.TemporaryDirectory() as temp:
            provider = _Provider()
            cached = CachedMarketProvider(provider, temp, hours=12)
            stock = Stock("sh600000")
            cached.fetch_bars(stock, 90)
            cached.fetch_bars(stock, 800)
            cached.fetch_bars(stock, 90)
        self.assertEqual(provider.limits, [90, 800])

    def test_announcements_page_until_risk_lookback(self) -> None:
        provider = EastmoneyEventProvider(
            tempfile.gettempdir(),
            page_size=1,
            retries=1,
            risk_keywords=["立案调查"],
        )
        pages = {
            1: [{"notice_date": "2026-10-01", "title": "日常公告"}],
            2: [{"notice_date": "2025-01-02", "title": "关于公司被立案调查的公告"}],
        }

        def fake_page(stock, page_index):
            return pages.get(page_index, [])

        with patch.object(provider, "_announcement_page", side_effect=fake_page):
            _financial, risks, status = provider._fetch_announcements(Stock("sh600000"))
        self.assertEqual(status, "ok")
        self.assertEqual(risks[0]["title"], "关于公司被立案调查的公告")

    def test_holiday_is_not_a_stale_trading_day(self) -> None:
        cfg = load_config()
        holiday = datetime(2026, 10, 2, 20, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        self.assertIsNone(scan_freshness_error("2026-09-30", holiday, cfg, False))
        session = datetime(2026, 10, 9, 20, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        self.assertIsNotNone(scan_freshness_error("2026-09-30", session, cfg, False))
        self.assertTrue(session_is_allowed("2026-09-30", "2026-10-08", cfg, max_pending_sessions=1))
        self.assertFalse(session_is_allowed("2026-09-30", "2026-10-09", cfg, max_pending_sessions=1))


if __name__ == "__main__":
    unittest.main()
