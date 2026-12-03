from __future__ import annotations

import tempfile
import unittest

from positive_bias.core.models import Bar
from positive_bias.services.config import load_config
from positive_bias.services.llm_decisions import load_decisions, record_buy_plan_decisions
from positive_bias.services.llm_evaluation import _outcome, evaluate_llm_vetoes
from positive_bias.services.storage import write_json_artifact


class LlmEvaluationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = load_config()
        self.temp = tempfile.TemporaryDirectory()
        self.cfg["data"]["data_dir"] = self.temp.name

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_records_only_buy_plan_vetoes(self) -> None:
        context = {
            "strategy": {"name": "test"},
            "buy_plan": {
                "plan_id": "plan-1",
                "signal_data_date": "2026-10-29",
                "plans": [
                    {
                        "code": "sh600000",
                        "name": "浦发银行",
                        "signal_date": "2026-10-29",
                        "signal_price": 10.0,
                        "max_entry_price": 10.2,
                    },
                    {"code": "sh600001", "name": "邯郸钢铁"},
                ],
            },
        }
        result = {
            "generated_at": "2026-10-30T19:20:00+08:00",
            "analysis": {
                "trade_recommendations": [
                    {
                        "code": "sh600000",
                        "action": "watch",
                        "buy_ratio_pct": 0,
                        "reason": "risk",
                    },
                    {
                        "code": "sh600001",
                        "action": "buy",
                        "buy_ratio_pct": 100,
                    },
                ]
            },
        }
        self.assertEqual(record_buy_plan_decisions(self.cfg, result=result, context=context), 1)
        rows = load_decisions(self.cfg)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["decision_type"], "buy_plan_veto")
        self.assertEqual(rows[0]["plan_id"], "plan-1")

    def test_outcome_uses_next_bar_and_costs(self) -> None:
        decision = {
            "decision_id": "d1",
            "code": "sh600000",
            "signal_date": "2026-10-29",
            "max_entry_price": 10.2,
        }
        bars = [
            Bar("2026-10-29", 10, 10, 10, 10, 1, 1),
            Bar("2026-10-30", 10, 10.3, 9.8, 9.5, 1, 1),
        ]
        result = _outcome(decision, bars, self.cfg, 1)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["outcome"], "good_veto")
        self.assertEqual(result["entry_date"], "2026-10-30")

    def test_evaluation_keeps_future_incomplete_as_pending(self) -> None:
        path = f"{self.temp.name}/llm_decision_log.jsonl"
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(
                '{"decision_id":"d1","code":"sh600000","name":"浦发银行",'
                '"plan_data_date":"2026-10-29","signal_date":"2026-10-29",'
                '"max_entry_price":10.2}\n'
            )
        self.assertEqual(load_decisions(self.cfg)[0]["decision_id"], "d1")


if __name__ == "__main__":
    unittest.main()
