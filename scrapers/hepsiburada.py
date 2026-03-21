import logging
import random
import time
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

from config import PAGE_LOAD_TIMEOUT, MIN_DELAY, MAX_DELAY, MAX_RESULTS_PER_SITE, PRICE_CEILING
from models.price_result import PriceResult
from scrapers.base import PriceScraper, _random_ua

logger = logging.getLogger(__name__)

SEARCH_URL = "https://www.hepsiburada.com/ara?q={query}"


class HepsiburadaScraper(PriceScraper):
    """
    Hepsiburada uses Cloudflare + CSS-module class names (auto-generated hashes).
    Selectors use substring match [class*="..."] to survive hash changes.

    Confirmed selectors (2026-03):
      Card:  li[class*="productListContent"]
      Title: h2[class*="title-module_titleRoot"]  (text = product name)
      Link:  a[class*="productCardLink"]
      Price: div[class*="price-module_finalPrice"]  = "47.999 TL"
    """

    site_name = "Hepsiburada"

    def _scrape(self, query: str) -> list[PriceResult]:
        url = SEARCH_URL.format(query=quote_plus(query))

        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            ctx = browser.new_context(
                locale="tr-TR",
                user_agent=_random_ua(),
                viewport={"width": 1920, "height": 1080},
            )
            page = ctx.new_page()

            try:
                page.goto(url, timeout=PAGE_LOAD_TIMEOUT * 1000, wait_until="domcontentloaded")
                page.wait_for_selector(
                    'li[class*="productListContent"]',
                    timeout=20_000,
                )
            except PWTimeoutError:
                raise RuntimeError("Hepsiburada timed out — possible Cloudflare block")

            time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            results = []
            cards = page.query_selector_all('li[class*="productListContent"]')

            for card in cards[:MAX_RESULTS_PER_SITE * 2]:
                try:
                    name_el  = card.query_selector('h2[class*="title-module"]')
                    price_el = card.query_selector('div[class*="price-module_finalPrice"]')
                    link_el  = card.query_selector('a[class*="productCardLink"]')

                    if not (name_el and price_el):
                        continue

                    name      = name_el.inner_text().strip()
                    price_raw = price_el.inner_text().strip()
                    price     = self._parse_price(price_raw)
                    href      = link_el.get_attribute("href") if link_el else ""
                    if href and not href.startswith("http"):
                        href = "https://www.hepsiburada.com" + href

                    if name and price and price <= PRICE_CEILING:
                        results.append(PriceResult(
                            site=self.site_name,
                            product_name=name,
                            price=price,
                            price_str=price_raw,
                            url=href or url,
                        ))
                        if len(results) >= MAX_RESULTS_PER_SITE:
                            break
                except Exception as exc:
                    logger.debug("[Hepsiburada] Card parse error: %s", exc)
                    continue

            browser.close()

        return sorted(results, key=lambda r: r.price)
