import logging
import random
import time
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

from config import PAGE_LOAD_TIMEOUT, MIN_DELAY, MAX_DELAY, MAX_RESULTS_PER_SITE, PRICE_CEILING
from models.price_result import PriceResult
from scrapers.base import PriceScraper, create_stealth_page

logger = logging.getLogger(__name__)

BASE_URL   = "https://www.trendyol.com"
SEARCH_URL = BASE_URL + "/sr?q={query}"


class TrendyolScraper(PriceScraper):
    site_name = "Trendyol"

    def _scrape(self, query: str) -> list[PriceResult]:
        url = SEARCH_URL.format(query=quote_plus(query))

        with sync_playwright() as p:
            browser, page = create_stealth_page(p)

            try:
                page.goto(url, timeout=PAGE_LOAD_TIMEOUT * 1000, wait_until="domcontentloaded")
                page.wait_for_selector(".product-card", timeout=20_000)
            except PWTimeoutError:
                logger.warning("[Trendyol] Page load timed out — URL: %s", url)
                browser.close()
                return []

            # Scroll multiple times to load more products
            for i in range(3):
                page.evaluate(f"window.scrollTo(0, document.body.scrollHeight * {(i+1)/3})")
                time.sleep(1.5)
            time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            results = []
            cards = page.query_selector_all(".product-card")
            logger.info("[Trendyol] Found %d cards on page", len(cards))

            for card in cards[:MAX_RESULTS_PER_SITE]:
                try:
                    name_el  = card.query_selector("h2.title")
                    price_el = card.query_selector("div.sale-price")

                    if not (name_el and price_el):
                        continue

                    name      = name_el.inner_text().strip()
                    price_raw = price_el.inner_text().strip()
                    price     = self._parse_price(price_raw)

                    if not price or price > PRICE_CEILING:
                        continue

                    # Card is wrapped in <a>
                    href = card.evaluate("el => el.closest('a')?.href || ''")
                    if href and not href.startswith("http"):
                        href = BASE_URL + href

                    results.append(PriceResult(
                        site=self.site_name,
                        product_name=name,
                        price=price,
                        price_str=price_raw,
                        url=href or url,
                    ))
                except Exception as exc:
                    logger.debug("[Trendyol] Card parse error: %s", exc)

            browser.close()

        return sorted(results, key=lambda r: r.price)
