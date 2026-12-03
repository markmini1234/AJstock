"""Configuration loading and project-relative path resolution."""

from __future__ import annotations

import copy
import json
import os
from typing import Any

from positive_bias.core.rule_contract import enforce_rule_contract


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_CONFIG_PATH = os.path.join(PROJECT_ROOT, "config.json")


def resolve_path(path: str | None) -> str | None:
    if not path:
        return None
    return path if os.path.isabs(path) else os.path.join(PROJECT_ROOT, path)


def load_config(path: str | None = None, *, enforce: bool = True) -> dict[str, Any]:
    config_path = path or DEFAULT_CONFIG_PATH
    with open(config_path, "r", encoding="utf-8") as handle:
        cfg = json.load(handle)
    if not isinstance(cfg, dict):
        raise ValueError(f"config must be an object: {config_path}")
    cfg = copy.deepcopy(cfg)
    cfg["_project_root"] = PROJECT_ROOT
    cfg["_config_path"] = os.path.abspath(config_path)
    if enforce:
        enforce_rule_contract(cfg)
    return cfg


def with_runtime_overrides(
    cfg: dict[str, Any],
    *,
    max_workers: int | None = None,
    cache_hours: float | None = None,
    fail_closed_events: bool | None = None,
) -> dict[str, Any]:
    out = copy.deepcopy(cfg)
    data = out.setdefault("data", {})
    filters = out.setdefault("filter", {})
    if max_workers is not None:
        data["max_workers"] = max(1, max_workers)
    if cache_hours is not None:
        data["cache_hours"] = max(0.0, cache_hours)
    if fail_closed_events is not None:
        filters["fail_closed_on_unknown_events"] = bool(fail_closed_events)
    return out
