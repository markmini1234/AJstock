from __future__ import annotations

import unittest

from positive_bias.core.rule_contract import contract_drifts, enforce_rule_contract
from positive_bias.services.config import load_config


class RuleContractTests(unittest.TestCase):
    def test_default_config_matches_contract(self) -> None:
        self.assertEqual(contract_drifts(load_config()), [])

    def test_core_drift_is_rejected(self) -> None:
        cfg = load_config()
        cfg["signal"]["volume_ratio_min"] = 1.2
        with self.assertRaises(RuntimeError):
            enforce_rule_contract(cfg)

    def test_experimental_rule_can_explicitly_unlock(self) -> None:
        cfg = load_config()
        cfg["rule_contract"]["enforce_locked_core_signal"] = False
        cfg["signal"]["volume_ratio_min"] = 1.2
        enforce_rule_contract(cfg)


if __name__ == "__main__":
    unittest.main()
