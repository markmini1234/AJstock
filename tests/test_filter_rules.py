from __future__ import annotations

import unittest

from positive_bias.core.filter_rules import evaluate_filters
from positive_bias.core.models import Bar, EventSnapshot, Stock
from positive_bias.services.config import load_config

from tests.helpers import breakout_bars


class FilterRuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = load_config()
        self.stock = Stock("sh600000", "浦发银行")
        self.bars = breakout_bars()

    def events(self, **kwargs) -> EventSnapshot:
        values = {
            "code": self.stock.code,
            "financial_status": "ok",
            "ex_dividend_status": "ok",
            "risk_status": "ok",
            "source": "test",
        }
        values.update(kwargs)
        return EventSnapshot(**values)

    def test_clean_events_pass(self) -> None:
        result = evaluate_filters(self.stock, self.bars, self.events(), self.cfg)
        self.assertTrue(result.passed, result.reasons)

    def test_financial_window_veto(self) -> None:
        signal_date = self.bars[-1].date
        result = evaluate_filters(
            self.stock,
            self.bars,
            self.events(financial_dates=(signal_date,)),
            self.cfg,
        )
        self.assertFalse(result.passed)
        self.assertTrue(any("财报公告窗口" in reason for reason in result.reasons))

    def test_ex_dividend_window_veto(self) -> None:
        signal_date = self.bars[-1].date
        result = evaluate_filters(
            self.stock,
            self.bars,
            self.events(ex_dividend_dates=(signal_date,)),
            self.cfg,
        )
        self.assertFalse(result.passed)
        self.assertTrue(any("除权除息窗口" in reason for reason in result.reasons))

    def test_recent_risk_announcement_veto(self) -> None:
        result = evaluate_filters(
            self.stock,
            self.bars,
            self.events(
                risk_events=(
                    {"date": "2026-02-20", "title": "关于公司被立案调查的公告"},
                )
            ),
            self.cfg,
        )
        self.assertFalse(result.passed)
        self.assertTrue(any("重大风险公告" in reason for reason in result.reasons))

    def test_positive_delisting_risk_cancellation_is_not_veto(self) -> None:
        result = evaluate_filters(
            self.stock,
            self.bars,
            self.events(
                risk_events=(
                    {"date": "2026-02-20", "title": "关于撤销退市风险警示的公告"},
                )
            ),
            self.cfg,
        )
        self.assertTrue(result.passed, result.reasons)

    def test_same_day_limit_up_veto(self) -> None:
        bars = list(self.bars)
        bars[-1] = Bar(
            **{
                **bars[-1].to_dict(),
                "pct_change": 10.0,
            }
        )
        result = evaluate_filters(self.stock, bars, self.events(), self.cfg)
        self.assertFalse(result.passed)
        self.assertTrue(any("涨停" in reason for reason in result.reasons))

    def test_recent_limit_down_veto(self) -> None:
        bars = list(self.bars)
        bars[-3] = Bar(
            **{
                **bars[-3].to_dict(),
                "pct_change": -10.0,
            }
        )
        result = evaluate_filters(self.stock, bars, self.events(), self.cfg)
        self.assertFalse(result.passed)
        self.assertTrue(any("跌停" in reason for reason in result.reasons))

    def test_disabled_event_sources_pass_when_fail_closed(self) -> None:
        cfg = load_config()
        cfg["filter"]["fail_closed_on_unknown_events"] = True
        result = evaluate_filters(
            self.stock,
            self.bars,
            EventSnapshot(
                code=self.stock.code,
                financial_status="off",
                ex_dividend_status="off",
                risk_status="off",
            ),
            cfg,
        )
        self.assertTrue(result.passed, result.reasons)
        self.assertEqual(result.warnings, [])

    def test_disabled_event_sources_pass_when_fail_closed(self) -> None:
        cfg = load_config()
        cfg["filter"]["fail_closed_on_unknown_events"] = True
        result = evaluate_filters(
            self.stock,
            self.bars,
            EventSnapshot(
                code=self.stock.code,
                financial_status="off",
                ex_dividend_status="off",
                risk_status="off",
            ),
            cfg,
        )
        self.assertTrue(result.passed, result.reasons)
        self.assertEqual(result.warnings, [])

    def test_unknown_events_warn_by_default(self) -> None:
        result = evaluate_filters(
            self.stock,
            self.bars,
            EventSnapshot(code=self.stock.code),
            self.cfg,
        )
        self.assertTrue(result.passed)
        self.assertEqual(len(result.warnings), 3)

    def test_unknown_events_fail_closed(self) -> None:
        cfg = load_config()
        cfg["filter"]["fail_closed_on_unknown_events"] = True
        result = evaluate_filters(
            self.stock,
            self.bars,
            EventSnapshot(code=self.stock.code),
            cfg,
        )
        self.assertFalse(result.passed)

    def test_concept_overheat_is_optional_and_can_veto(self) -> None:
        cfg = load_config()
        cfg["filter"]["concept_overheat_enabled"] = True
        result = evaluate_filters(
            self.stock,
            self.bars,
            self.events(),
            cfg,
            concept_limit_up_count=3,
        )
        self.assertFalse(result.passed)
        self.assertTrue(any("透支" in reason for reason in result.reasons))


if __name__ == "__main__":
    unittest.main()
