"""
Price history management and drop detection.

price_history.json schema:
{
  "<SEARCH_QUERY>": {
    "<site>|<product_name_normalized>": {
      "price": 45999.0,
      "price_str": "45.999 TL",
      "url": "https://...",
      "product_name": "Full product name",
      "site": "Akakce",
      "last_seen": "2026-03-22T10:00:00"
    },
    ...
  }
}
"""

import json
import logging
import os
from datetime import datetime
from typing import Optional

from models.price_result import PriceResult

logger = logging.getLogger(__name__)


def _normalize(text: str) -> str:
    """Compact key from product name — strips extra whitespace, lowercases."""
    return " ".join(text.lower().split())[:120]


def _make_key(result: PriceResult) -> str:
    return f"{result.site}|{_normalize(result.product_name)}"


def load_history(filepath: str) -> dict:
    if not os.path.exists(filepath):
        return {}
    try:
        with open(filepath, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Could not load price history: %s — starting fresh", exc)
        return {}


def save_history(filepath: str, history: dict):
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
    except OSError as exc:
        logger.error("Could not save price history: %s", exc)


def find_price_drops(
    current_results: list[PriceResult],
    query: str,
    history_filepath: str,
) -> list[tuple[PriceResult, Optional[float]]]:
    """
    Compare current scrape results against saved history.

    Returns a list of (PriceResult, previous_price) tuples where:
    - previous_price is None  → brand new product (never seen before)
    - previous_price > result.price → genuine price drop

    After comparison, updates history with current best prices and saves.
    """
    history = load_history(history_filepath)
    query_history: dict = history.get(query, {})

    drops: list[tuple[PriceResult, Optional[float]]] = []

    for result in current_results:
        key = _make_key(result)
        prev = query_history.get(key)

        if prev is None:
            # First time seeing this product — record it but don't alert
            logger.debug("New product recorded: %s @ %.0f TL", result.product_name, result.price)
        else:
            prev_price = prev["price"]
            if result.price < prev_price:
                logger.info(
                    "Price drop: %s  %.0f → %.0f TL (%.1f%%)",
                    result.product_name,
                    prev_price,
                    result.price,
                    (prev_price - result.price) / prev_price * 100,
                )
                drops.append((result, prev_price))

    # Update history with current prices (keep lowest if price went up)
    for result in current_results:
        key = _make_key(result)
        prev = query_history.get(key)
        # Always update to current price (track real-time, not historical minimum)
        query_history[key] = {
            "price":        result.price,
            "price_str":    result.price_str,
            "url":          result.url,
            "product_name": result.product_name,
            "site":         result.site,
            "last_seen":    datetime.now().isoformat(timespec="seconds"),
        }

    history[query] = query_history
    save_history(history_filepath, history)

    logger.info("Price history updated: %d products tracked for %r", len(query_history), query)
    return drops
