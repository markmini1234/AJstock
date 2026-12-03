from __future__ import annotations

import unittest

from positive_bias.core.models import Bar, Stock
from positive_bias.core.signal_rules import (
    amount_ratio,
    evaluate_signal,
    is_special_board,
    is_st_name,
)
from positive_bias.services.config import load_config

from tests.helpers import breakout_bars, make_bars


class SignalRuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = load_config()
        self.stock = Stock("sh600000", "浦发银行")

    def test_core_positive_bias_signal_passes(self) -> None:
        result = evaluate_signal(self.stock, breakout_bars(), self.cfg)
        self.assertTrue(result.passed, result.reasons)
        self.assertGreaterEqual(result.metrics["ma20_bias_pct"], 8.0)
        self.assertLessEqual(result.metrics["ma20_bias_pct"], 25.0)
        self.assertGreaterEqual(result.metrics["amount_ratio"], 1.3)

    def test_signal_rejects_overheated_bias(self) -> None:
        bars = make_bars([10.0] * 60 + [13.0], amounts=[1.5e8] * 60 + [3e8])
        result = evaluate_signal(self.stock, bars, self.cfg)
        self.assertFalse(result.passed)
        self.assertTrue(any("乖离不在" in reason for reason in result.reasons))

    def test_amount_ratio_uses_previous_five_sessions(self) -> None:
        self.assertAlmostEqual(amount_ratio([1, 1, 1, 1, 1, 2], 5), 2.0)

    def test_st_and_board_exclusions(self) -> None:
        self.assertTrue(is_st_name("*ST测试"))
        self.assertTrue(is_st_name("退市测试"))
        self.assertTrue(is_special_board(Stock("sz300001"), self.cfg))
        self.assertTrue(is_special_board(Stock("sh688001"), self.cfg))
        self.assertFalse(is_special_board(self.stock, self.cfg))

    def test_trend_confirmation_can_veto(self) -> None:
        closes = [10.0] * 60 + [10.9]
        bars = make_bars(closes)
        bars[-1] = Bar(
            date=bars[-1].date,
            open=bars[-1].open,
            high=bars[-1].high,
            low=bars[-1].low,
            close=bars[-1].close,
            volume=3_000_000,
            amount=3e8,
            pct_change=12.0,
        )
        # Make MA20 lower than MA60 by forcing a long downtrend before the jump.
        for index, bar in enumerate(bars[:60]):
            price = 14.0 - index * 0.05
            bars[index] = Bar(
                date=bar.date,
                open=price,
                high=price,
                low=price,
                close=price,
                volume=bar.volume,
                amount=bar.amount,
                pct_change=bar.pct_change,
            )
        result = evaluate_signal(self.stock, bars, self.cfg)
        self.assertFalse(result.passed)


if __name__ == "__main__":
    unittest.main()
