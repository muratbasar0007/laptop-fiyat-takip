"""
Laptop Price Monitor — Main Entry Point

Orchestrates scraping → price-drop detection → email reporting.
Designed to run as a one-shot script on GitHub Actions (cron-triggered).

E-posta gönderim kuralları:
  1. Fiyat düşüşü varsa → her zaman bildir
  2. Her gün 13:00 TR → fiyat değişimi olmasa bile tam rapor gönder
  3. 22-24 Mart 2026 (test dönemi) → her çalışmada tam rapor gönder
"""

import logging
import logging.handlers
import os
import sys
from datetime import date, datetime

import pytz

from config import (
    LOG_FILE,
    LOG_MAX_BYTES,
    LOG_BACKUP_COUNT,
    PRICE_HISTORY_FILE,
    SEARCH_QUERY,
)
from core import price_tracker, reporter
from scrapers.akakce import AkakceScraper
from scrapers.amazon_tr import AmazonTRScraper
from scrapers.epey import EpeyScraper
from scrapers.hepsiburada import HepsiburadaScraper
from scrapers.trendyol import TrendyolScraper

# ── Test-period dates (22–24 Mart 2026) ───────────────────────────────────────
_TEST_DATES = {date(2026, 3, 22), date(2026, 3, 23), date(2026, 3, 24)}


def _setup_logging():
    os.makedirs("logs", exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    fh = logging.handlers.RotatingFileHandler(
        LOG_FILE,
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root.addHandler(fh)

    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    root.addHandler(ch)


def _decide_send_mode(now_tr: datetime) -> str | None:
    """
    Returns:
      "drop_only"    → sadece fiyat düşüşü varsa gönder (normal mod)
      "daily_13"     → her gün 13:00 tam raporu
      "test_period"  → 22-24 Mart test dönemi tam rapor
    """
    today = now_tr.date()

    if today in _TEST_DATES:
        return "test_period"

    if now_tr.hour == 13:
        return "daily_13"

    return "drop_only"


def main():
    _setup_logging()
    logger = logging.getLogger("main")

    tz     = pytz.timezone("Europe/Istanbul")
    now_tr = datetime.now(tz)
    mode   = _decide_send_mode(now_tr)

    logger.info("=" * 60)
    logger.info("Price monitor started | %s | mode=%s", now_tr.strftime("%d.%m.%Y %H:%M TR"), mode)
    logger.info("Search query: %r", SEARCH_QUERY)

    # ── Run all scrapers ───────────────────────────────────────────────────────
    scrapers = [
        AkakceScraper(),
        EpeyScraper(),
        HepsiburadaScraper(),
        TrendyolScraper(),
        AmazonTRScraper(),
    ]

    all_results = []
    for scraper in scrapers:
        results = scraper.scrape(SEARCH_QUERY)  # Never raises — returns [] on error
        all_results.extend(results)

    logger.info("Total results: %d from %d scrapers", len(all_results), len(scrapers))

    # ── Compare with history ───────────────────────────────────────────────────
    drops = price_tracker.find_price_drops(all_results, SEARCH_QUERY, PRICE_HISTORY_FILE)
    logger.info("Price drops detected: %d", len(drops))

    # ── Decide what to send ────────────────────────────────────────────────────
    email_sent = False

    if drops:
        # Always alert on price drops regardless of mode
        try:
            reporter.send_price_drop_report(drops, SEARCH_QUERY)
            email_sent = True
        except Exception as exc:
            logger.error("Failed to send drop alert: %s", exc)

    if not email_sent and mode in ("daily_13", "test_period"):
        # Send a full report even without drops
        try:
            reporter.send_full_report(all_results, SEARCH_QUERY, reason=mode)
            email_sent = True
        except Exception as exc:
            logger.error("Failed to send full report: %s", exc)

    if not email_sent:
        logger.info("No email sent (no price drops, not a forced-send run)")

    logger.info("Price monitor finished | email_sent=%s", email_sent)
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
