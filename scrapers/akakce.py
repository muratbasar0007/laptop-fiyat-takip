import logging
from urllib.parse import quote_plus

from bs4 import BeautifulSoup

from config import REQUEST_TIMEOUT, MAX_RESULTS_PER_SITE
from models.price_result import PriceResult
from scrapers.base import PriceScraper

logger = logging.getLogger(__name__)

BASE_URL = "https://www.akakce.com"
SEARCH_URL = BASE_URL + "/search/?q={query}"


class AkakceScraper(PriceScraper):
    """
    Akakçe is a price aggregator — it already collects prices from 100+ stores.
    Scraping it gives a broad market view with minimal anti-bot protection.
    """

    site_name = "Akakce"

    def _scrape(self, query: str) -> list[PriceResult]:
        url = SEARCH_URL.format(query=quote_plus(query))
        session = self._get_session()
        resp = session.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "lxml")
        results = []

        # Akakçe product list: <ul class="pL"> contains <li> items
        # Each <li> has: <h3> with product link, price in <span class="pt_v"> or similar
        for li in soup.select("ul.pL > li"):
            name_tag  = li.select_one("h3 a") or li.select_one("a.p_a")
            # Try multiple known price selectors
            price_tag = (
                li.select_one("span.pt_v")
                or li.select_one("span.prc_v")
                or li.select_one("[class*='pt_']")
                or li.select_one("[class*='prc']")
            )

            if not (name_tag and price_tag):
                continue

            name      = name_tag.get_text(strip=True)
            price_raw = price_tag.get_text(strip=True)
            price     = self._parse_price(price_raw)
            href      = name_tag.get("href", "")
            if href and not href.startswith("http"):
                href = BASE_URL + href

            if name and price and href:
                results.append(PriceResult(
                    site=self.site_name,
                    product_name=name,
                    price=price,
                    price_str=price_raw,
                    url=href,
                ))

            if len(results) >= MAX_RESULTS_PER_SITE:
                break

            self._random_delay()

        if not results:
            logger.warning("[Akakce] No results parsed — HTML structure may have changed. "
                           "Check selectors against live DOM at: %s", url)

        return sorted(results, key=lambda r: r.price)
