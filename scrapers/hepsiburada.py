import logging
import random
import time
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

from config import PAGE_LOAD_TIMEOUT, MIN_DELAY, MAX_DELAY, MAX_RESULTS_PER_SITE
from models.price_result import PriceResult
from scrapers.base import PriceScraper, create_stealth_page

logger = logging.getLogger(__name__)

SEARCH_URL = "https://www.hepsiburada.com/ara?q={query}"


class HepsiburadaScraper(PriceScraper):
    site_name = "Hepsiburada"

    def _scrape(self, query: str) -> list[PriceResult]:
        url = SEARCH_URL.format(query=quote_plus(query))

        with sync_playwright() as p:
            browser, page = create_stealth_page(p)

            try:
                page.goto(url, timeout=PAGE_LOAD_TIMEOUT * 1000, wait_until="domcontentloaded")
                page.wait_for_selector(
                    'li[class*="productListContent"]',
                    timeout=25_000,
                )
            except PWTimeoutError:
                title = page.title()
                if "güvenlik" in title.lower() or "security" in title.lower():
                    logger.warning("[Hepsiburada] BOT KORUMASI — site erişimi engellendi (sayfa: %s)", title)
                else:
                    logger.warning("[Hepsiburada] Timed out — page title: %s | URL: %s", title, url)
                browser.close()
                return []

            # Scroll to load more
            for i in range(3):
                page.evaluate(f"window.scrollTo(0, document.body.scrollHeight * {(i+1)/3})")
                time.sleep(1.5)
            time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            results = []
            cards = page.query_selector_all('li[class*="productListContent"]')
            logger.info("[Hepsiburada] Found %d cards on page", len(cards))

            for card in cards[:MAX_RESULTS_PER_SITE]:
                try:
                    name_el  = card.query_selector('h2[class*="title-module"]')
                    price_el = card.query_selector('div[class*="price-module_finalPrice"]')
                    link_el  = card.query_selector('a[class*="productCardLink"]')

                    if not (name_el and price_el):
                        continue

                    name      = name_el.inner_text().strip()
                    price_raw = price_el.inner_text().strip()
                    price     = self._parse_price(price_raw)

                    if not price:
                        continue

                    href = link_el.get_attribute("href") if link_el else ""
                    if href and not href.startswith("http"):
                        href = "https://www.hepsiburada.com" + href

                    results.append(PriceResult(
                        site=self.site_name,
                        product_name=name,
                        price=price,
                        price_str=price_raw,
                        url=href or url,
                    ))
                except Exception as exc:
                    logger.debug("[Hepsiburada] Card parse error: %s", exc)

            browser.close()

        return sorted(results, key=lambda r: r.price)
