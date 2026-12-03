from __future__ import annotations

import unittest

from positive_bias.core.exit_rules import evaluate_exit
from positive_bias.core.models import Bar, Position
from positive_bias.services.config import load_config

from tests.helpers import make_bars


class ExitRuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = load_config()
        self.entry_date = "2026-03-01"
        self.position = Position(
            code="sh600000",
            entry_date=self.entry_date,
            entry_price=10.0,
            quantity=1000,
            peak_price=10.0,
        )

    def test_t1_blocks_same_day_exit(self) -> None:
        bars = make_bars([10.0] * 5)
        decision = evaluate_exit(
            self.position,
            bars,
            self.cfg,
            current_price=9.0,
            current_date=self.entry_date,
        )
        self.assertFalse(decision.sell)
        self.assertEqual(decision.reason, "t1_block")

    def test_hard_stop(self) -> None:
        bars = make_bars([10.0, 9.35, 9.3], start=__import__("datetime").date(2026, 3, 1))
        decision = evaluate_exit(
            self.position,
            bars,
            self.cfg,
            current_price=9.3,
            current_date=bars[-1].date,
            intraday_low=9.35,
        )
        self.assertTrue(decision.sell)
        self.assertEqual(decision.reason, "hard_stop")
        self.assertAlmostEqual(decision.price, 9.3)

    def test_hard_stop_touch_fills_at_stop_not_close(self) -> None:
        bars = make_bars(
            [10.0, 10.2, 9.6],
            start=__import__("datetime").date(2026, 3, 1),
            opens=[10.0, 10.2, 10.0],
        )
        decision = evaluate_exit(
            self.position,
            bars,
            self.cfg,
            current_price=9.6,
            current_date=bars[-1].date,
            intraday_low=9.2,
            intraday_open=10.0,
        )
        self.assertTrue(decision.sell)
        self.assertEqual(decision.reason, "hard_stop")
        self.assertAlmostEqual(decision.price, 9.4)

    def test_same_bar_high_does_not_arm_trailing_stop(self) -> None:
        bars = make_bars([10.0, 11.5], start=__import__("datetime").date(2026, 3, 1))
        decision = evaluate_exit(
            self.position,
            bars,
            self.cfg,
            current_price=10.6,
            current_date=bars[-1].date,
            intraday_low=10.6,
            intraday_high=11.5,
        )
        self.assertFalse(decision.sell)
        self.assertEqual(decision.reason, "hold")
        self.assertAlmostEqual(decision.metrics["updated_peak"], 11.5)

    def test_bias_contraction_after_ma20_holds(self) -> None:
        closes = [10.0, 11.2] + [11.2] * 19 + [11.05]
        bars = make_bars(closes, start=__import__("datetime").date(2026, 3, 1))
        position = Position("sh600000", bars[0].date, 10.8, 1000, 11.2)
        decision = evaluate_exit(
            position,
            bars,
            self.cfg,
            current_price=11.05,
            current_date=bars[-1].date,
            intraday_low=11.0,
        )
        self.assertTrue(decision.sell)
        self.assertIn(decision.reason, {"bias_below_3pct", "close_below_ma20"})

    def test_profit_trailing_after_12_pct(self) -> None:
        bars = make_bars([10.0, 11.3, 10.7], start=__import__("datetime").date(2026, 3, 1))
        position = Position("sh600000", bars[0].date, 10.0, 1000, 11.3)
        decision = evaluate_exit(
            position,
            bars,
            self.cfg,
            current_price=10.7,
            current_date=bars[-1].date,
            intraday_low=10.7,
        )
        self.assertTrue(decision.sell)
        self.assertEqual(decision.reason, "profit_trailing_stop")


if __name__ == "__main__":
    unittest.main()
