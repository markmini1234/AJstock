from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import unittest
from email.message import Message
from types import SimpleNamespace

from positive_bias.api.server import make_handler
from positive_bias.services.config import DEFAULT_CONFIG_PATH, load_config
from positive_bias.services.jobs import JobManager
from positive_bias.services.strategy import (
    BUILTIN_CORE_ID,
    activate_strategy_profile_action,
    delete_strategy_profile_action,
    save_active_strategy_action,
    save_strategy_profile_action,
    strategy_state,
)


class StrategyManagementTests(unittest.TestCase):
    def _make_temp_cfg(self) -> tuple[tempfile.TemporaryDirectory, str, dict]:
        tmp = tempfile.TemporaryDirectory()
        cfg_path = os.path.join(tmp.name, "config.json")
        shutil.copyfile(DEFAULT_CONFIG_PATH, cfg_path)
        with open(cfg_path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        raw.setdefault("data", {})["data_dir"] = os.path.join(tmp.name, "data")
        with open(cfg_path, "w", encoding="utf-8") as handle:
            json.dump(raw, handle, ensure_ascii=False, indent=2)
        cfg = load_config(cfg_path)
        return tmp, cfg_path, cfg

    def test_initial_state_has_builtin_locked_profile(self) -> None:
        tmp, _cfg_path, cfg = self._make_temp_cfg()
        with tmp:
            state = strategy_state(cfg)
            self.assertTrue(state["ok"])
            self.assertTrue(state["locked"])
            self.assertEqual(state["drift_count"], 0)
            self.assertEqual(state["active_profile_id"], BUILTIN_CORE_ID)
            self.assertEqual(len(state["profiles"]), 1)
            self.assertTrue(state["profiles"][0]["builtin"])
            self.assertTrue(state["profiles"][0]["is_active"])

    def test_locked_contract_rejects_core_drift(self) -> None:
        tmp, _cfg_path, cfg = self._make_temp_cfg()
        with tmp:
            with self.assertRaisesRegex(ValueError, "正乖离核心规则发生漂移"):
                save_active_strategy_action(
                    cfg,
                    {
                        "rule_contract": {"enforce_locked_core_signal": True},
                        "signal": {"ma20_bias_min_pct": 10.0},
                    },
                )

    def test_unlock_and_save_preserves_other_config_sections(self) -> None:
        tmp, cfg_path, cfg = self._make_temp_cfg()
        with tmp:
            state = save_active_strategy_action(
                cfg,
                {
                    "strategy_name": "POSITIVE_BIAS_EXP_TEST",
                    "rule_contract": {
                        "enforce_locked_core_signal": False,
                        "note": "实验放量参数",
                    },
                    "signal": {"volume_ratio_min": 1.6},
                    "exit": {"hard_stop_pct": 5.0},
                },
            )
            self.assertFalse(state["locked"])
            self.assertGreaterEqual(state["drift_count"], 2)
            self.assertEqual(state["active"]["strategy_name"], "POSITIVE_BIAS_EXP_TEST")
            self.assertEqual(state["active"]["signal"]["volume_ratio_min"], 1.6)
            self.assertEqual(state["active"]["exit"]["hard_stop_pct"], 5.0)

            with open(cfg_path, "r", encoding="utf-8") as handle:
                persisted = json.load(handle)
            self.assertIn("llm", persisted)
            self.assertIn("paper", persisted)
            self.assertEqual(persisted["strategy_name"], "POSITIVE_BIAS_EXP_TEST")

    def test_profile_crud_and_activate_lifecycle(self) -> None:
        tmp, _cfg_path, cfg = self._make_temp_cfg()
        with tmp:
            created = save_strategy_profile_action(
                cfg,
                {
                    "name": "放量实验方案",
                    "strategy_name": "POSITIVE_BIAS_EXP_VOL18",
                    "description": "提高量比阈值至 1.8",
                    "rule_contract": {"enforce_locked_core_signal": False},
                    "signal": {"volume_ratio_min": 1.8},
                    "apply": False,
                },
            )
            pid = created["saved_profile_id"]
            self.assertEqual(len(created["profiles"]), 2)
            self.assertEqual(created["active_profile_id"], BUILTIN_CORE_ID)

            activated = activate_strategy_profile_action(cfg, {"id": pid})
            self.assertEqual(activated["active_profile_id"], pid)
            self.assertEqual(activated["active"]["signal"]["volume_ratio_min"], 1.8)

            restored = activate_strategy_profile_action(cfg, {"id": BUILTIN_CORE_ID})
            self.assertEqual(restored["active_profile_id"], BUILTIN_CORE_ID)
            self.assertTrue(restored["locked"])
            self.assertEqual(restored["active"]["signal"]["volume_ratio_min"], 1.3)

            deleted = delete_strategy_profile_action(cfg, {"id": pid})
            self.assertEqual(len(deleted["profiles"]), 1)

            with self.assertRaisesRegex(ValueError, "不可删除"):
                delete_strategy_profile_action(cfg, {"id": BUILTIN_CORE_ID})

    def test_validation_rejects_invalid_ranges(self) -> None:
        tmp, _cfg_path, cfg = self._make_temp_cfg()
        with tmp:
            with self.assertRaisesRegex(ValueError, "快均线周期"):
                save_active_strategy_action(
                    cfg,
                    {
                        "rule_contract": {"enforce_locked_core_signal": False},
                        "signal": {"ma_fast": 60, "ma_slow": 20},
                    },
                )
            with self.assertRaisesRegex(ValueError, "单票仓位"):
                save_active_strategy_action(
                    cfg,
                    {
                        "rule_contract": {"enforce_locked_core_signal": False},
                        "entry": {"min_position_pct": 0.1, "position_pct": 0.05, "max_position_pct": 0.08},
                    },
                )

    def test_http_strategy_endpoints(self) -> None:
        tmp, cfg_path, _cfg = self._make_temp_cfg()
        with tmp:
            handler_cls = make_handler(cfg_path, JobManager())

            def invoke(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
                raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
                headers = Message()
                headers["Host"] = "127.0.0.1:8800"
                headers["Content-Type"] = "application/json"
                headers["Content-Length"] = str(len(raw_body))

                handler = handler_cls.__new__(handler_cls)
                handler.path = path
                handler.headers = headers
                handler.rfile = io.BytesIO(raw_body)
                handler.wfile = io.BytesIO()
                handler.server = SimpleNamespace(server_port=8800)
                captured: dict = {}

                def send_response(code: int, _msg=None) -> None:
                    captured["status"] = code

                handler.send_response = send_response
                handler.send_header = lambda _k, _v: None
                handler.end_headers = lambda: None
                if method == "GET":
                    handler.do_GET()
                else:
                    handler.do_POST()
                return captured["status"], json.loads(handler.wfile.getvalue().decode("utf-8"))

            status, health = invoke("GET", "/api/health")
            self.assertEqual(status, 200)
            self.assertGreaterEqual(health["panel_api"], 5)
            self.assertIn("strategy", health["capabilities"])

            status, state = invoke("GET", "/api/strategy")
            self.assertEqual(status, 200)
            self.assertEqual(state["active_profile_id"], BUILTIN_CORE_ID)

            status, saved = invoke(
                "POST",
                "/api/actions/strategy-profile-save",
                {
                    "name": "API 方案",
                    "strategy_name": "POSITIVE_BIAS_API_EXP",
                    "rule_contract": {"enforce_locked_core_signal": False},
                    "signal": {"volume_ratio_min": 1.5},
                    "apply": True,
                },
            )
            self.assertEqual(status, 200)
            self.assertEqual(saved["active"]["strategy_name"], "POSITIVE_BIAS_API_EXP")

    def test_strategy_page_and_nav_group_headless(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from panel.api_client import ApiClient, ApiWorker
        from panel.pages import StrategyPage
        from panel.widgets import NavPanel

        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)

        research_group = dict(NavPanel.GROUPS).get("研究", [])
        self.assertIn("strategy", research_group)
        self.assertIn("backtest", research_group)
        self.assertIn("logs", research_group)

        tmp, _cfg_path, cfg = self._make_temp_cfg()
        with tmp:
            worker = ApiWorker(ApiClient(port=8800))
            page = StrategyPage(worker)
            page.on_data(strategy_state(cfg))
            payload = page._collect_form_payload()
            self.assertEqual(payload["strategy_name"], cfg["strategy_name"])
            self.assertAlmostEqual(payload["entry"]["position_pct"], 0.075, places=4)
            self.assertAlmostEqual(payload["signal"]["ma20_bias_min_pct"], 8.0, places=4)
            page.deleteLater()
