from __future__ import annotations

import unittest

from positive_bias.core.entry_rules import build_buy_intent, entry_price_allowed
from positive_bias.core.models import SignalResult
from positive_bias.services.config import load_config
from positive_bias.services.planner import plan_buys


def signal(code: str = "sh600000") -> SignalResult:
    return SignalResult(
        code=code,
        name="浦发银行",
        signal_date="2026-10-22",
        passed=True,
        metrics={"close": 10.0, "ma20_bias_pct": 10.0, "amount_ratio": 2.0},
    )


class EntryRuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = load_config()

    def test_entry_cap(self) -> None:
        allowed, cap, chase = entry_price_allowed(10.2, 10.0, 2.0)
        self.assertTrue(allowed)
        self.assertEqual(cap, 10.2)
        self.assertAlmostEqual(chase, 2.0)
        self.assertFalse(entry_price_allowed(10.21, 10.0, 2.0)[0])

    def test_single_position_inside_required_bounds(self) -> None:
        plan = build_buy_intent(
            signal(),
            self.cfg,
            capital=1_000_000,
            positions_count=0,
            gross_exposure_pct=0.0,
        )
        self.assertEqual(plan["status"], "pending")
        self.assertGreaterEqual(plan["position_pct"], 0.05)
        self.assertLessEqual(plan["position_pct"], 0.08)
        self.assertEqual(plan["quantity"] % 100, 0)

    def test_gross_exposure_limit(self) -> None:
        plan = build_buy_intent(
            signal(),
            self.cfg,
            capital=1_000_000,
            positions_count=9,
            gross_exposure_pct=0.79,
        )
        self.assertEqual(plan["status"], "rejected")

    def test_planner_skips_existing_and_respects_max_positions(self) -> None:
        items = []
        for index in range(12):
            item = {
                "code": f"sh6000{index:02d}",
                "name": f"股票{index}",
                "status": "pending",
                "signal": signal(f"sh6000{index:02d}").to_dict(),
            }
            items.append(item)
        pending = {"items": items, "data_date": "2026-10-22"}
        result = plan_buys(pending, self.cfg, capital=1_000_000)
        self.assertEqual(len(result["plans"]), 10)
        self.assertEqual(len(result["skipped"]), 2)


if __name__ == "__main__":
    unittest.main()
