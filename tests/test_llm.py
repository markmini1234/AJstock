from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from positive_bias.core.models import Stock
from positive_bias.data.tdx import TdxMarketProvider
from positive_bias.services.config import load_config
from positive_bias.services.llm import (
    LlmError,
    _finance_snapshot,
    _headers,
    _valuation_snapshot,
    analyze,
    build_llm_context,
    buy_ratio_from_advice,
    intraday_features,
    llm_status,
    normalize_analysis,
    save_model_choice,
    save_llm_config,
)


class LlmTests(unittest.TestCase):
    def test_normalize_rejects_unknown_codes_and_keeps_advisory_boundary(self) -> None:
        value = {
            "market_regime": {
                "label": "neutral",
                "summary": "指数分化",
                "index_views": [],
                "risks": ["成交额不足"],
            },
            "position_alerts": [
                {
                    "code": "sh999999",
                    "name": "虚构股票",
                    "level": "critical",
                    "message": "不存在",
                    "action": "exit",
                }
            ],
            "trade_recommendations": [
                {
                    "code": "sh600000",
                    "name": "浦发银行",
                    "action": "hold",
                    "urgency": "low",
                    "confidence": 0.7,
                    "buy_ratio_pct": 40,
                    "reason": "趋势未破坏",
                    "constraints": "不追高",
                }
            ],
            "overall": "维持规则执行",
            "data_gaps": [],
        }
        result = normalize_analysis(value, {"sh600000"})
        self.assertEqual(result["position_alerts"], [])
        self.assertEqual(len(result["trade_recommendations"]), 1)
        self.assertEqual(result["trade_recommendations"][0]["buy_ratio"], 0.4)
        self.assertEqual(result["trade_recommendations"][0]["buy_ratio_pct"], 40.0)
        self.assertEqual(result["execution"]["mode"], "advisory_only")
        self.assertFalse(result["execution"]["external_orders_allowed"])
        self.assertTrue(result["validation_warnings"])

    def test_buy_ratio_is_separate_from_confidence_and_zero_blocks_buy(self) -> None:
        self.assertEqual(buy_ratio_from_advice(None), 1.0)
        self.assertEqual(
            buy_ratio_from_advice(
                {"action": "hold", "confidence": 0.5, "buy_ratio_pct": 0}
            ),
            0.0,
        )
        self.assertEqual(
            buy_ratio_from_advice({"action": "watch", "confidence": 0.45}),
            0.0,
        )
        self.assertEqual(
            buy_ratio_from_advice({"buy_ratio_pct": 45, "confidence": 0.9}),
            0.45,
        )
        with self.assertRaises(LlmError):
            buy_ratio_from_advice({"buy_ratio_pct": 101})

    def test_analyze_uses_bounded_fallback_and_writes_artifact(self) -> None:
        temp = tempfile.TemporaryDirectory()
        cfg = load_config()
        cfg["data"]["data_dir"] = temp.name
        cfg["llm"]["model"] = "primary/model"
        cfg["llm"]["fallback_model"] = "fallback/model"
        context = {
            "as_of": "2026-10-28T15:00:00+08:00",
            "strategy": {"data_date": "2026-10-28"},
            "market_indices": [],
            "positions": [],
            "candidates": [],
            "data_gaps": [],
        }
        valid = {
            "market_regime": {
                "label": "neutral",
                "summary": "震荡",
                "index_views": [],
                "risks": [],
            },
            "position_alerts": [],
            "trade_recommendations": [],
            "overall": "等待确认",
            "data_gaps": [],
        }

        def fake_chat(_cfg, model, _context, _focus):
            if model == "primary/model":
                raise LlmError("primary unavailable")
            return {"value": valid, "model": "fallback-actual", "usage": {"total_tokens": 12}}

        with temp, patch(
            "positive_bias.services.llm.build_llm_context",
            return_value=(context, set()),
        ), patch("positive_bias.services.llm._chat", side_effect=fake_chat):
            result = analyze(cfg)
            self.assertEqual(result["model_used"], "fallback-actual")
            path = os.path.join(temp.name, "llm_analysis_latest.json")
            with open(path, "r", encoding="utf-8") as handle:
                saved = json.load(handle)
            self.assertEqual(saved["analysis"]["overall"], "等待确认")
            self.assertTrue(os.path.exists(os.path.join(temp.name, "llm_analysis_log.jsonl")))

    def test_save_model_choice_updates_config_atomically(self) -> None:
        temp = tempfile.TemporaryDirectory()
        with temp:
            path = os.path.join(temp.name, "config.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "strategy_name": "TEST",
                        "llm": {"model": "old/model", "auto_review": False},
                    },
                    handle,
                )
            cfg = load_config(path, enforce=False)
            with patch(
                "positive_bias.services.llm.list_models",
                return_value=[{"id": "new/model"}],
            ):
                result = save_model_choice(
                    cfg,
                    {"model": "new/model", "auto_review": True},
                )
            self.assertEqual(result["model"], "new/model")
            with open(path, "r", encoding="utf-8") as handle:
                saved = json.load(handle)
            self.assertEqual(saved["llm"]["model"], "new/model")
            self.assertTrue(saved["llm"]["auto_review"])

    def test_manual_magpie_analysis_budget_is_saved(self) -> None:
        temp = tempfile.TemporaryDirectory()
        with temp:
            path = os.path.join(temp.name, "config.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "strategy_name": "TEST",
                        "llm": {
                            "provider": "magpie",
                            "base_url": "http://127.0.0.1:3425/v1",
                            "model": "old/model",
                            "max_tokens": 4096,
                            "timeout_s": 90,
                            "temperature": 0,
                        },
                    },
                    handle,
                )
            cfg = load_config(path, enforce=False)
            with patch(
                "positive_bias.services.llm.list_models",
                return_value=[{"id": "new/model"}],
            ):
                save_llm_config(
                    cfg,
                    {
                        "provider": "magpie",
                        "model": "new/model",
                        "max_tokens": 16384,
                        "timeout_s": 120,
                        "temperature": 0.1,
                    },
                )
            saved = load_config(path, enforce=False)["llm"]
            self.assertEqual(saved["max_tokens"], 16384)
            self.assertEqual(saved["timeout_s"], 120)
            self.assertEqual(saved["temperature"], 0.1)

    def test_third_party_config_is_saved_without_exposing_key(self) -> None:
        temp = tempfile.TemporaryDirectory()
        with temp:
            path = os.path.join(temp.name, "config.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "strategy_name": "TEST",
                        "llm": {
                            "provider": "magpie",
                            "base_url": "http://127.0.0.1:3425/v1",
                            "model": "magpie/model",
                            "auto_review": False,
                        },
                    },
                    handle,
                )
            cfg = load_config(path, enforce=False)
            result = save_llm_config(
                cfg,
                {
                    "provider": "third_party",
                    "base_url": "https://llm.example.com/v1/",
                    "model": "vendor/model",
                    "fallback_model": "vendor/backup",
                    "api_key": "secret-value",
                    "timeout_s": 75,
                    "max_tokens": 8192,
                    "temperature": 0,
                    "auto_review": True,
                },
            )
            self.assertTrue(result["api_key_configured"])
            self.assertNotIn("api_key", result)
            with open(path, "r", encoding="utf-8") as handle:
                saved = json.load(handle)
            self.assertEqual(saved["llm"]["active_provider"], "third_party")
            self.assertEqual(saved["llm"]["provider"], "third_party")
            self.assertEqual(
                saved["llm"]["third_party"]["base_url"],
                "https://llm.example.com/v1",
            )
            self.assertEqual(saved["llm"]["third_party"]["api_key"], "secret-value")
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

            with patch(
                "positive_bias.services.llm.list_models",
                side_effect=LlmError("models endpoint unavailable"),
            ):
                status = llm_status(load_config(path, enforce=False))
            self.assertEqual(status["active_provider"], "third_party")
            self.assertTrue(status["providers"]["third_party"]["api_key_configured"])
            self.assertNotIn("secret-value", json.dumps(status, ensure_ascii=False))

    def test_environment_key_takes_priority_over_saved_key(self) -> None:
        settings = {
            "label": "第三方 OpenAI 兼容",
            "api_key_env": "TEST_THIRD_PARTY_KEY",
            "api_key": "saved-secret",
        }
        with patch.dict(os.environ, {"TEST_THIRD_PARTY_KEY": "env-secret"}):
            headers = _headers(settings)
        self.assertEqual(headers["Authorization"], "Bearer env-secret")

    def test_third_party_analysis_does_not_require_models_endpoint(self) -> None:
        temp = tempfile.TemporaryDirectory()
        cfg = load_config()
        cfg["data"]["data_dir"] = temp.name
        cfg["llm"]["active_provider"] = "third_party"
        cfg["llm"]["provider"] = "third_party"
        cfg["llm"]["third_party"] = {
            "base_url": "https://llm.example.com/v1",
            "model": "vendor/model",
            "api_key": "secret-value",
            "timeout_s": 30,
            "max_tokens": 8192,
            "temperature": 0,
        }
        context = {
            "as_of": "2026-10-28T15:00:00+08:00",
            "strategy": {"data_date": "2026-10-28"},
            "market_indices": [],
            "positions": [],
            "candidates": [],
            "data_gaps": [],
        }
        valid = {
            "market_regime": {
                "label": "neutral",
                "summary": "震荡",
                "index_views": [],
                "risks": [],
            },
            "position_alerts": [],
            "trade_recommendations": [],
            "overall": "等待确认",
            "data_gaps": [],
        }
        chat_response = {
            "model": "vendor/model",
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"content": json.dumps(valid, ensure_ascii=False)},
                }
            ],
            "usage": {"total_tokens": 12},
        }

        with temp, patch(
            "positive_bias.services.llm.build_llm_context",
            return_value=(context, set()),
        ), patch(
            "positive_bias.services.llm._request_json",
            return_value=chat_response,
        ) as request_json:
            result = analyze(cfg)
        self.assertEqual(result["provider"], "third_party")
        self.assertEqual(result["model_used"], "vendor/model")
        settings = request_json.call_args.args[0]
        self.assertEqual(settings["provider"], "third_party")
        self.assertEqual(settings["base_url"], "https://llm.example.com/v1")

    def test_intraday_features_summarize_opening_and_late_volume(self) -> None:
        bars = []
        for index in range(12):
            close = 10.0 + index * 0.02
            volume = 1000 + index * 100
            bars.append(
                {
                    "time": f"2026-10-28T{9 + (35 + index * 5) // 60:02d}:{(35 + index * 5) % 60:02d}:00+08:00",
                    "open": close - 0.01,
                    "high": close + 0.02,
                    "low": close - 0.03,
                    "close": close,
                    "volume": volume,
                    "amount": close * volume * 100,
                    "up_count": 0,
                    "down_count": 0,
                }
            )
        features = intraday_features(bars, prev_close=9.9)
        self.assertEqual(features["bar_count"], 12)
        self.assertAlmostEqual(features["last_price"], 10.22)
        self.assertGreater(features["day_change_pct"], 3.0)
        self.assertGreater(features["last_30m_volume_ratio"], 1.0)
        self.assertIn("opening_30m", features)

    def test_finance_snapshot_normalizes_amounts_to_yi(self) -> None:
        provider = TdxMarketProvider("http://tdx.test", retries=1)
        stock = Stock("sh600000", "浦发银行")
        with patch.object(
            provider,
            "fetch_finance",
            return_value={
                "UpdatedDate": 20260828,
                "IPODate": 19991110,
                "Industry": 1,
                "ZongGuBen": 33_305_837_500,
                "LiuTongGuBen": 33_305_837_500,
                "GuDongRenShu": 163_327,
                "ZongZiChan": 104_053_544_960_000,
                "JingZiChan": 8_337_729_280_000,
                "ZhuYingShouRu": 937_770_000_000,
                "YingYeLiRun": 364_870_000_000,
                "JingLiRun": 309_510_000_000,
            },
        ):
            rows, errors = _finance_snapshot(provider, [stock])
        self.assertEqual(errors, [])
        self.assertEqual(rows[stock.code]["updated_date"], "2026-08-28")
        self.assertEqual(rows[stock.code]["total_assets_yi"], 104_053.54)
        self.assertEqual(rows[stock.code]["net_profit_yi"], 309.51)

    def test_valuation_snapshot_maps_market_and_code(self) -> None:
        provider = TdxMarketProvider("http://tdx.test", retries=1)
        stocks = [Stock("sh600000"), Stock("sz000001")]
        with patch.object(
            provider,
            "fetch_market_stats",
            return_value=[
                {
                    "Market": 1,
                    "Code": "600000",
                    "Date": "20261027",
                    "PETTM": 7.2,
                    "Chg20": 3.1,
                },
                {
                    "Market": 0,
                    "Code": "000001",
                    "Date": "20261027",
                    "PETTM": 5.1,
                    "Chg20": -1.2,
                },
            ],
        ):
            rows, missing = _valuation_snapshot(provider, stocks)
        self.assertEqual(missing, [])
        self.assertEqual(rows["sh600000"]["pe_ttm"], 7.2)
        self.assertEqual(rows["sz000001"]["return_20d_pct"], -1.2)

    def test_build_context_includes_tdx_enrichments(self) -> None:
        cfg = load_config()
        panel = {
            "market_time": "2026-10-28T20:00:00+08:00",
            "strategy_name": "TEST",
            "data_date": "2026-10-28",
            "warnings": [],
            "paper": {
                "positions": [
                    {
                        "code": "sh600000",
                        "name": "浦发银行",
                        "entry_price": 10.0,
                        "last_price": 10.2,
                    }
                ]
            },
            "signals": [
                {
                    "code": "sz000001",
                    "name": "平安银行",
                    "signal": {"signal_date": "2026-10-28", "metrics": {}},
                    "events": {"financial_dates": ["2026-10-30"]},
                }
            ],
            "plan": {"plans": []},
            "decisions": [],
            "rules": {},
        }
        quotes = [
            {
                "code": code,
                "price": 10.0,
                "pct_change": 1.0,
                "open": 9.9,
                "high": 10.1,
                "low": 9.8,
                "prev_close": 9.9,
                "amount": 100_000_000,
            }
            for code in ("sh000001", "sz399001", "sz399006", "sh000300", "sh600000", "sz000001")
        ]
        intraday = {
            "sh600000": {"last_price": 10.2},
            "sz000001": {"last_price": 10.1},
        }
        finance = {"sh600000": {"shareholder_count": 1000}}
        valuation = {"sh600000": {"pe_ttm": 5.0}, "sz000001": {"pe_ttm": 6.0}}
        sectors = [{"name": "银行", "change_1d_pct": 1.2}]
        concepts = {"600000": ["银行"], "000001": ["银行"]}
        breadth = {"status": "ok", "up": 2000, "down": 1500}
        auction = {"match_0925": 100000}
        with patch(
            "positive_bias.services.llm.build_panel_data",
            return_value=panel,
        ), patch(
            "positive_bias.services.llm.TdxMarketProvider.fetch_quotes",
            return_value=quotes,
        ), patch(
            "positive_bias.services.llm._fetch_intraday_snapshots",
            return_value=(intraday, []),
        ), patch(
            "positive_bias.services.llm._finance_snapshot",
            return_value=(finance, []),
        ), patch(
            "positive_bias.services.llm._valuation_snapshot",
            return_value=(valuation, []),
        ), patch(
            "positive_bias.services.llm._sector_snapshot",
            return_value=(sectors, concepts, []),
        ), patch(
            "positive_bias.services.llm._market_breadth_snapshot",
            return_value=breadth,
        ), patch(
            "positive_bias.services.llm._auction_snapshot",
            return_value=auction,
        ):
            context, known = build_llm_context(cfg, "all")
        self.assertIn("sh600000", known)
        self.assertEqual(context["market_breadth"]["up"], 2000)
        self.assertEqual(context["market_auction"]["match_0925"], 100000)
        self.assertEqual(context["positions"][0]["concepts"], ["银行"])
        self.assertEqual(context["positions"][0]["intraday"]["last_price"], 10.2)
        self.assertEqual(context["positions"][0]["valuation"]["pe_ttm"], 5.0)
        self.assertEqual(context["candidates"][0]["financial_dates"], ["2026-10-30"])


if __name__ == "__main__":
    unittest.main()
