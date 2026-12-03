"""Optional concept-overheat data lookup."""

from __future__ import annotations

from positive_bias.data.base import load_json
from positive_bias.services.config import resolve_path


def load_concept_counts(path: str | None) -> dict[str, int]:
    resolved = resolve_path(path)
    if not resolved:
        return {}
    data = load_json(resolved, {}) or {}
    rows = data.get("limit_up_counts", data) if isinstance(data, dict) else {}
    output: dict[str, int] = {}
    if not isinstance(rows, dict):
        return output
    for code, value in rows.items():
        raw = value.get("limit_up_count") if isinstance(value, dict) else value
        try:
            output[str(code).zfill(6)] = int(raw)
        except (TypeError, ValueError):
            continue
    return output
