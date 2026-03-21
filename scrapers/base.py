import logging
import random
import re
import time
from abc import ABC, abstractmethod
from typing import Optional

import requests
from fake_useragent import UserAgent

from config import MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT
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
        """
        if not raw:
            return None
        # Remove currency symbols and whitespace
        cleaned = raw.replace("TL", "").replace("₺", "").strip()
        # If both dot and comma present: dot = thousands sep, comma = decimal sep
        if "." in cleaned and "," in cleaned:
            cleaned = cleaned.replace(".", "").replace(",", ".")
        elif "," in cleaned:
            # Only comma — could be decimal separator
            parts = cleaned.split(",")
            if len(parts) == 2 and len(parts[1]) <= 2:
                cleaned = cleaned.replace(",", ".")
            else:
                cleaned = cleaned.replace(",", "")
        # Remove remaining non-numeric chars except dot
        cleaned = re.sub(r"[^\d.]", "", cleaned)
        try:
            return float(cleaned)
        except ValueError:
            return None
