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
    PRICE_FLOOR,
    PRICE_CEILING,
    TITLE_KEYWORD,
)
from core import price_tracker, reporter
from scrapers.amazon_tr import AmazonTRScraper
from scrapers.cimri import CimriScraper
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


def _deduplicate(results: list) -> list:
    """
    Same product from multiple sources (e.g. Trendyol direct + Trendyol via Cimri)
    → keep only the lowest price for each (product_name, base_store) pair.
    """
    seen: dict[str, object] = {}
    for r in results:
        # "Trendyol (Cimri)" → "trendyol", "Trendyol" → "trendyol"
        base_store = r.site.split(" (")[0].lower()
        key = (r.product_name.lower()[:50], base_store)
        if key not in seen or r.price < seen[key].price:
            seen[key] = r
    return list(seen.values())


def main():
    _setup_logging()
    logger = logging.getLogger("main")

    tz     = pytz.timezone("Europe/Istanbul")
    now_tr = datetime.now(tz)
    mode   = _decide_send_mode(now_tr)

    logger.info("=" * 60)
    logger.info("Price monitor started | %s | mode=%s", now_tr.strftime("%d.%m.%Y %H:%M TR"), mode)
    logger.info("Search query: %r | filter: '%s' in title, %d-%d TL",
                SEARCH_QUERY, TITLE_KEYWORD, PRICE_FLOOR, PRICE_CEILING)

    # ── Run all scrapers ───────────────────────────────────────────────────────
    scrapers = [
        CimriScraper(),        # Ana kaynak: tüm mağazaları tek sayfada toplar
        TrendyolScraper(),     # Yedek: doğrudan Trendyol taraması
        HepsiburadaScraper(),  # Genelde engellenir ama denenir
        AmazonTRScraper(),     # Genelde engellenir ama denenir
    ]

    raw_results = []
    site_status = {}  # site_name → result count (for reporting)
    for scraper in scrapers:
        results = scraper.scrape(SEARCH_QUERY)  # Never raises — returns [] on error
        site_status[scraper.site_name] = len(results)
        raw_results.extend(results)

    logger.info("Raw results: %d from %d scrapers", len(raw_results), len(scrapers))
    for site, count in site_status.items():
        logger.info("  %s: %d raw results", site, count)

    # ── Deduplicate across sources ────────────────────────────────────────────
    raw_results = _deduplicate(raw_results)
    logger.info("After deduplication: %d unique results", len(raw_results))

    # ── Central filtering: title keyword + price range ──────────────────────────
    keyword_lower = TITLE_KEYWORD.lower()
    all_results = []
    filtered_out = []  # products that matched keyword but failed price filter
    for r in raw_results:
        name_lower = r.product_name.lower()
        if keyword_lower not in name_lower:
            logger.info("  SKIP (no '%s' in title): [%s] %.0f TL — %s",
                        TITLE_KEYWORD, r.site, r.price, r.product_name[:80])
            continue
        if r.price < PRICE_FLOOR or r.price > PRICE_CEILING:
            logger.info("  SKIP (price %.0f outside %d-%d): [%s] %s",
                        r.price, PRICE_FLOOR, PRICE_CEILING, r.site, r.product_name[:80])
            filtered_out.append(r)
            continue
        all_results.append(r)

    all_results.sort(key=lambda r: r.price)
    filtered_out.sort(key=lambda r: r.price)
    logger.info("After filtering ('%s' in title, %d-%d TL): %d results, %d filtered out",
                TITLE_KEYWORD, PRICE_FLOOR, PRICE_CEILING, len(all_results), len(filtered_out))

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
            reporter.send_full_report(
                all_results, SEARCH_QUERY, reason=mode,
                site_status=site_status, filtered_out=filtered_out,
            )
            email_sent = True
        except Exception as exc:
            logger.error("Failed to send full report: %s", exc)

    if not email_sent:
        logger.info("No email sent (no price drops, not a forced-send run)")

    logger.info("Price monitor finished | email_sent=%s", email_sent)
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
