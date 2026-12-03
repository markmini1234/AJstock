from __future__ import annotations

import unittest

from positive_bias.core.models import Stock
from positive_bias.services.backtest import simulate
from positive_bias.services.config import load_config

from tests.helpers import make_bars


class BacktestTests(unittest.TestCase):
    def test_portfolio_backtest_completes_and_records_trade(self) -> None:
        cfg = load_config()
        cfg["backtest"]["initial_cash"] = 1_000_000
        closes = [10.0] * 70 + [10.9] + [11.0] * 20 + [10.7] * 10
        amounts = [1.5e8] * 70 + [3e8] + [1.5e8] * 30
        opens = closes[:]
        opens[71] = 10.92
        bars = make_bars(closes, amounts=amounts, opens=opens)
        stock = Stock("sh600000", "浦发银行")
        result = simulate(cfg, [stock], {stock.code: bars})
        self.assertEqual(result["stock_count"], 1)
        self.assertGreaterEqual(result["metrics"]["signals"], 1)
        self.assertGreaterEqual(result["metrics"]["trades"], 1)
        self.assertIn("max_drawdown_pct", result["metrics"])

    def test_empty_data_returns_zero_summary(self) -> None:
        cfg = load_config()
        result = simulate(cfg, [Stock("sh600000")], {})
        self.assertEqual(result["metrics"]["trades"], 0)
        self.assertEqual(result["metrics"]["total_return_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
