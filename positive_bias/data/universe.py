"""Universe loading and cheap pre-network exclusions."""

from __future__ import annotations

import json
from typing import Any

from positive_bias.core.models import Stock
from positive_bias.core.signal_rules import is_special_board, is_st_name


def load_universe(
    path: str,
    cfg: dict[str, Any],
    *,
    limit: int | None = None,
) -> list[Stock]:
    with open(path, "r", encoding="utf-8") as handle:
        rows = json.load(handle)
    if not isinstance(rows, list):
        raise ValueError(f"universe must be a JSON list: {path}")
    excluded_boards = bool(cfg.get("universe", {}).get("exclude_special_boards", True))
    excluded_st = bool(cfg.get("universe", {}).get("exclude_st", True))
    stocks: list[Stock] = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("code"):
            continue
        stock = Stock(code=str(row["code"]), name=str(row.get("name") or ""))
        if excluded_st and is_st_name(stock.name):
            continue
        if excluded_boards and is_special_board(stock, cfg):
            continue
        stocks.append(stock)
        if limit is not None and len(stocks) >= limit:
            break
    return stocks
