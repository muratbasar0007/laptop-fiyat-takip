import logging
import random
import re
import time
from abc import ABC, abstractmethod
from typing import Optional

import requests
from fake_useragent import UserAgent
from playwright.sync_api import sync_playwright, BrowserContext, Page
from playwright_stealth import Stealth

from config import MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT, PAGE_LOAD_TIMEOUT, SCRAPERAPI_KEY
from models.price_result import PriceResult

logger = logging.getLogger(__name__)

try:
    _ua = UserAgent()
except Exception:
    _ua = None


def _random_ua() -> str:
    if _ua:
        try:
            return _ua.random
        except Exception:
            pass
    return (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )


def create_stealth_page(pw) -> tuple:
    """
    Create a stealth browser + page that avoids bot detection.
    Returns (browser, page) — caller must close browser when done.
    """
    browser = pw.chromium.launch(
        headless=True,
        args=[
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-blink-features=AutomationControlled",
        ],
    )
    ctx = browser.new_context(
        locale="tr-TR",
        user_agent=_random_ua(),
        viewport={"width": 1920, "height": 1080},
        java_script_enabled=True,
    )
    page = ctx.new_page()
    Stealth().apply_stealth_sync(page)  # Apply stealth patches (v2.x API)
    return browser, page


def fetch_via_scraperapi(url: str) -> Optional[str]:
    """
    Fetch a URL through ScraperAPI (JS-rendered).
    Returns HTML string on success, None on failure.
    Requires SCRAPERAPI_KEY to be set.
    """
    if not SCRAPERAPI_KEY:
        return None
    api_url = "http://api.scraperapi.com"
    params = {
        "api_key": SCRAPERAPI_KEY,
        "url": url,
        "render": "true",
    }
    try:
        resp = requests.get(api_url, params=params, timeout=70)
        resp.raise_for_status()
        logger.info("ScraperAPI success for %s (%d bytes)", url[:80], len(resp.text))
        return resp.text
    except Exception as exc:
        logger.warning("ScraperAPI failed for %s: %s", url[:80], exc)
        return None


class PriceScraper(ABC):
    """Abstract base for all site scrapers."""

    site_name: str = "Unknown"

    def scrape(self, query: str) -> list[PriceResult]:
        """Public entry point — wraps _scrape with full error isolation."""
        try:
            logger.info("[%s] Scraping: %r", self.site_name, query)
            results = self._scrape(query)
            logger.info("[%s] Found %d results", self.site_name, len(results))
            return results
        except Exception as exc:
            logger.error("[%s] Failed: %s", self.site_name, exc, exc_info=True)
            return []

    @abstractmethod
    def _scrape(self, query: str) -> list[PriceResult]:
        ...

    def _get_session(self) -> requests.Session:
        session = requests.Session()
        session.headers.update({
            "User-Agent": _random_ua(),
            "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Encoding": "gzip, deflate, br",
        })
        return session

    def _random_delay(self):
        time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

    def _parse_price(self, raw: str) -> Optional[float]:
        """
        Handles Turkish price formats:
          "45.999,00 TL"  → 45999.0
          "45.999 TL"     → 45999.0
          "45999"         → 45999.0
          "1.234.567 TL"  → 1234567.0
        """
        if not raw:
            return None
        cleaned = raw.replace("TL", "").replace("₺", "").strip()
        if "." in cleaned and "," in cleaned:
            # "48.999,00" → remove dots (thousands), comma → decimal
            cleaned = cleaned.replace(".", "").replace(",", ".")
        elif "," in cleaned:
            parts = cleaned.split(",")
            if len(parts) == 2 and len(parts[1]) <= 2:
                cleaned = cleaned.replace(",", ".")
            else:
                cleaned = cleaned.replace(",", "")
        elif "." in cleaned:
            # "48.999" or "1.234.567" → dot is thousands separator (Turkish format)
            parts = cleaned.split(".")
            if all(len(p) == 3 for p in parts[1:]):
                # Every part after the first has exactly 3 digits → thousands separator
                cleaned = cleaned.replace(".", "")
            # else: ambiguous (e.g. "48.99") → leave as decimal
        cleaned = re.sub(r"[^\d.]", "", cleaned)
        try:
            return float(cleaned)
        except ValueError:
            return None
