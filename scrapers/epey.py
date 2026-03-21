import logging
from urllib.parse import quote_plus

from bs4 import BeautifulSoup

from config import REQUEST_TIMEOUT, MAX_RESULTS_PER_SITE
from models.price_result import PriceResult
from scrapers.base import PriceScraper

logger = logging.getLogger(__name__)

BASE_URL   = "https://www.epey.com"
SEARCH_URL = BASE_URL + "/arama/?q={query}"


class EpeyScraper(PriceScraper):
    """
    Epey is a Turkish price aggregator similar to Akakçe.
    Collects prices from many merchants for easy comparison.
    """

    site_name = "Epey"

    def _scrape(self, query: str) -> list[PriceResult]:
        url = SEARCH_URL.format(query=quote_plus(query))
        session = self._get_session()
        resp = session.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "lxml")
        results = []

        # Epey product cards: div.urun or similar container
        # Product name: h3 a, Price: span containing "fiyat" in class name
        for card in soup.select("div.urun, li.urun, div[class*='urun']"):
            name_tag  = card.select_one("h3 a") or card.select_one("a[class*='urun']")
            price_tag = (
                card.select_one("span.fn_fiyat")
                or card.select_one("[class*='fiyat']")
                or card.select_one("strong[class*='price']")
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

        if not results:
            logger.warning("[Epey] No results parsed — HTML structure may have changed. "
                           "Check selectors at: %s", url)

        return sorted(results, key=lambda r: r.price)
