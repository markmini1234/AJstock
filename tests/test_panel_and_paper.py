from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from positive_bias.services.config import load_config
from positive_bias.services.paper import buy_from_plan, load_account, sell_position
from positive_bias.services.panel import render_panel
from positive_bias.services.panel_data import build_panel_data
from positive_bias.services.actions import (
    paper_auto_exit_action,
    paper_auto_open_action,
    paper_sell_action,
)
from positive_bias.services.storage import write_json_artifact
from tests.helpers import make_bars
from panel.api_client import ApiClient
from panel.pages import AutoPage


class PanelAndPaperTests(unittest.TestCase):
    def test_wait_job_raises_on_background_error(self) -> None:
        client = ApiClient()
        client.job = lambda _job_id: {
            "status": "error",
            "message": "任务失败",
            "error": "LlmError: provider rejected request",
        }
        with self.assertRaisesRegex(RuntimeError, "provider rejected request"):
            client.wait_job("job-1")

    def temp_config(self):
        temp = tempfile.TemporaryDirectory()
        cfg = load_config()
        cfg["data"]["data_dir"] = temp.name
        cfg["paper"]["initial_cash"] = 1_000_000
        plan = {
            "signal_data_date": "2026-10-21",
            "plans": [
                {
                    "code": "sh600000",
                    "name": "浦发银行",
                    "signal_date": "2026-10-22",
                    "signal_snapshot": {"metrics": {"ma20_bias_pct": 10.0}},
                    "max_entry_price": 10.2,
                    "quantity": 1000,
                }
            ]
        }
        write_json_artifact(cfg, "buy_plan_latest.json", plan)
        return temp, cfg

    def test_paper_buy_and_sell(self) -> None:
        temp, cfg = self.temp_config()
        with temp:
            buy_from_plan(
                cfg,
                code="sh600000",
                price=10.0,
                quantity=1000,
                trade_date="2026-10-22",
            )
            account = load_account(cfg)
            self.assertIn("sh600000", account["positions"])
            with self.assertRaises(ValueError):
                sell_position(cfg, code="sh600000", price=10.5, trade_date="2026-10-22")
            record = sell_position(
                cfg,
                code="sh600000",
                price=10.5,
                trade_date="2026-10-23",
                reason="test_exit",
            )
            self.assertGreater(record["pnl_amount"], 0)
            self.assertEqual(record["remaining_quantity"], 0)
            self.assertEqual(len(load_account(cfg)["positions"]), 0)

    def test_paper_partial_sell_preserves_cost_and_remaining_shares(self) -> None:
        temp, cfg = self.temp_config()
        with temp:
            buy_from_plan(
                cfg,
                code="sh600000",
                price=10.0,
                quantity=1000,
                trade_date="2026-10-22",
            )
            before = load_account(cfg)
            original_cash = before["cash"]
            original_cost = before["positions"]["sh600000"]["cost_basis"]
            with self.assertRaises(ValueError):
                sell_position(
                    cfg,
                    code="sh600000",
                    price=11.0,
                    quantity=1100,
                    trade_date="2026-10-23",
                )
            with self.assertRaises(ValueError):
                sell_position(
                    cfg,
                    code="sh600000",
                    price=11.0,
                    quantity=150,
                    trade_date="2026-10-23",
                )

            result = paper_sell_action(
                cfg,
                {
                    "code": "sh600000",
                    "price": 11.0,
                    "quantity": 500,
                    "trade_date": "2026-10-23",
                    "reason": "test_reduce",
                },
            )
            record = result["trade"]
            after = load_account(cfg)
            position = after["positions"]["sh600000"]
            self.assertEqual(record["quantity"], 500)
            self.assertEqual(record["remaining_quantity"], 500)
            self.assertEqual(record["cost_basis"], 5002.5)
            self.assertEqual(record["exit_fee"], 7.75)
            self.assertEqual(record["proceeds"], 5492.25)
            self.assertEqual(record["pnl_amount"], 489.75)
            self.assertEqual(position["quantity"], 500)
            self.assertEqual(position["cost_basis"], round(original_cost - 5002.5, 2))
            self.assertEqual(after["cash"], round(original_cash + 5492.25, 2))

    def test_paper_rejects_price_above_plan_cap(self) -> None:
        temp, cfg = self.temp_config()
        with temp:
            with self.assertRaises(ValueError):
                buy_from_plan(cfg, code="sh600000", price=10.21, trade_date="2026-10-22")

    def test_panel_render_contains_dashboard_sections(self) -> None:
        temp, cfg = self.temp_config()
        with temp:
            data = build_panel_data(cfg, probe_tdx=False)
            html = render_panel(data, live=False)
            self.assertIn("正<em>乖离</em>", html)
            self.assertIn("信号带", html)
            self.assertIn("TDX 链路", html)
            self.assertIn("买入比例", html)
            self.assertIn("自动下单", html)

    def test_panel_data_exposes_latest_llm_advice(self) -> None:
        temp, cfg = self.temp_config()
        with temp:
            write_json_artifact(
                cfg,
                "llm_analysis_latest.json",
                {
                    "generated_at": "2026-10-28T20:00:00+08:00",
                    "model_used": "test/model",
                    "analysis": {
                        "trade_recommendations": [
                            {
                                "code": "sh600000",
                                "name": "浦发银行",
                                "action": "watch",
                                "confidence": 0.6,
                                "reason": "等待承接确认",
                            }
                        ],
                        "position_alerts": [],
                    },
                },
            )
            data = build_panel_data(cfg, probe_tdx=False)
        self.assertEqual(data["llm"]["model_used"], "test/model")
        self.assertEqual(data["llm"]["trade_advice"]["sh600000"]["action"], "watch")

    @patch("positive_bias.services.actions.TdxMarketProvider.fetch_quotes")
    def test_auto_open_fills_plan_within_cap(self, fetch_quotes) -> None:
        temp, cfg = self.temp_config()
        fetch_quotes.return_value = [{"code": "sh600000", "price": 10.0}]
        with temp:
            write_json_artifact(
                cfg,
                "llm_analysis_latest.json",
                {
                    "data_date": "2026-10-21",
                    "analysis": {
                        "trade_recommendations": [
                            {
                                "code": "sh600000",
                                "action": "buy",
                                "confidence": 0.8,
                                "buy_ratio_pct": 100,
                            }
                        ]
                    }
                },
            )
            result = paper_auto_open_action(cfg, {"trade_date": "2026-10-22"})
            self.assertEqual(len(result["executed"]), 1)
            self.assertEqual(result["pending_remaining"], 0)
            self.assertIn("sh600000", load_account(cfg)["positions"])

    @patch("positive_bias.services.actions.TdxMarketProvider.fetch_quotes")
    def test_auto_open_requires_llm_advice(self, fetch_quotes) -> None:
        temp, cfg = self.temp_config()
        fetch_quotes.return_value = [{"code": "sh600000", "price": 10.0}]
        with temp:
            result = paper_auto_open_action(cfg, {"trade_date": "2026-10-22"})
            self.assertEqual(result["executed"], [])
            self.assertEqual(result["skipped"][0]["reason"], "llm_advice_stale_or_plan_date_unknown")
            self.assertEqual(result["pending_remaining"], 1)
            self.assertNotIn("sh600000", load_account(cfg)["positions"])

    @patch("positive_bias.services.actions.TdxMarketProvider.fetch_quotes")
    def test_auto_open_scales_quantity_by_llm_buy_ratio(self, fetch_quotes) -> None:
        temp, cfg = self.temp_config()
        fetch_quotes.return_value = [{"code": "sh600000", "price": 10.0}]
        with temp:
            write_json_artifact(
                cfg,
                "llm_analysis_latest.json",
                {
                    "data_date": "2026-10-21",
                    "analysis": {
                        "trade_recommendations": [
                            {
                                "code": "sh600000",
                                "action": "buy",
                                "confidence": 0.8,
                                "buy_ratio_pct": 50,
                            }
                        ]
                    }
                },
            )
            result = paper_auto_open_action(cfg, {"trade_date": "2026-10-22"})
            self.assertEqual(result["executed"][0]["quantity"], 500)
            self.assertEqual(result["executed"][0]["buy_ratio_pct"], 50.0)
            self.assertEqual(
                load_account(cfg)["positions"]["sh600000"]["quantity"],
                500,
            )

    @patch("positive_bias.services.actions.TdxMarketProvider.fetch_quotes")
    def test_auto_open_does_not_buy_when_llm_ratio_is_zero(self, fetch_quotes) -> None:
        temp, cfg = self.temp_config()
        fetch_quotes.return_value = [{"code": "sh600000", "price": 10.0}]
        with temp:
            write_json_artifact(
                cfg,
                "llm_analysis_latest.json",
                {
                    "data_date": "2026-10-21",
                    "analysis": {
                        "trade_recommendations": [
                            {
                                "code": "sh600000",
                                "action": "watch",
                                "confidence": 0.8,
                                "buy_ratio_pct": 0,
                            }
                        ]
                    }
                },
            )
            result = paper_auto_open_action(cfg, {"trade_date": "2026-10-22"})
            self.assertEqual(result["executed"], [])
            self.assertEqual(result["skipped"][0]["reason"], "llm_no_buy")
            self.assertEqual(result["pending_remaining"], 0)
            self.assertNotIn("sh600000", load_account(cfg)["positions"])

    @patch("positive_bias.services.actions.build_market_provider")
    @patch("positive_bias.services.actions.TdxMarketProvider.fetch_quotes")
    def test_auto_exit_closes_stop_loss(self, fetch_quotes, build_provider) -> None:
        temp, cfg = self.temp_config()
        fetch_quotes.return_value = [
            {"code": "sh600000", "price": 9.0, "low": 8.9, "high": 9.2}
        ]
        bars = make_bars([10.5, 10.2, 9.0], start=__import__("datetime").date(2026, 10, 20))
        build_provider.return_value.fetch_bars.return_value = bars
        with temp:
            buy_from_plan(
                cfg,
                code="sh600000",
                price=10.0,
                quantity=1000,
                trade_date="2026-10-21",
            )
            result = paper_auto_exit_action(cfg, {"trade_date": "2026-10-22"})
            self.assertEqual(len(result["sold"]), 1)
            self.assertEqual(result["sold"][0]["reason"], "hard_stop")
            self.assertEqual(len(load_account(cfg)["positions"]), 0)

    @patch("positive_bias.services.actions.build_market_provider")
    @patch("positive_bias.services.actions.TdxMarketProvider.fetch_quotes")
    def test_auto_exit_persists_peak_without_selling(self, fetch_quotes, build_provider) -> None:
        temp, cfg = self.temp_config()
        fetch_quotes.return_value = [
            {"code": "sh600000", "price": 10.4, "low": 10.2, "high": 11.2, "open": 10.1}
        ]
        bars = make_bars([10.0, 10.1, 10.4], start=__import__("datetime").date(2026, 10, 20))
        build_provider.return_value.fetch_bars.return_value = bars
        with temp:
            buy_from_plan(
                cfg,
                code="sh600000",
                price=10.0,
                quantity=1000,
                trade_date="2026-10-21",
            )
            result = paper_auto_exit_action(cfg, {"trade_date": "2026-10-22"})
            self.assertEqual(result["sold"], [])
            self.assertEqual(load_account(cfg)["positions"]["sh600000"]["peak_price"], 11.2)

    @patch("positive_bias.services.actions.build_market_provider")
    @patch("positive_bias.services.actions.TdxMarketProvider.fetch_quotes")
    def test_auto_exit_persists_peak_without_selling(self, fetch_quotes, build_provider) -> None:
        temp, cfg = self.temp_config()
        fetch_quotes.return_value = [
            {"code": "sh600000", "price": 10.4, "low": 10.2, "high": 11.2, "open": 10.1}
        ]
        bars = make_bars([10.0, 10.1, 10.4], start=__import__("datetime").date(2026, 10, 20))
        build_provider.return_value.fetch_bars.return_value = bars
        with temp:
            buy_from_plan(
                cfg,
                code="sh600000",
                price=10.0,
                quantity=1000,
                trade_date="2026-10-21",
            )
            result = paper_auto_exit_action(cfg, {"trade_date": "2026-10-22"})
            self.assertEqual(result["sold"], [])
            self.assertEqual(load_account(cfg)["positions"]["sh600000"]["peak_price"], 11.2)

    def test_auto_mode_uses_open_buy_window(self) -> None:
        buy_rows = [item for item in AutoPage.SCHEDULE if item[2] == "buy_window"]
        self.assertEqual(len(buy_rows), 1)
        self.assertEqual(buy_rows[0][0], "09:31—10:00")
        times = [item[0] for item in AutoPage.SCHEDULE]
        self.assertIn("19:00", times)
        self.assertIn("19:10", times)
        self.assertIn("19:20", times)
        self.assertIn("10:05", times)
        self.assertIn("14:50", times)
        self.assertNotIn("15:10", times)
        self.assertNotIn("15:20", times)


if __name__ == "__main__":
    unittest.main()
