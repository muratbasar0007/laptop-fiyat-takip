import logging
import random
import time
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

from config import PAGE_LOAD_TIMEOUT, MIN_DELAY, MAX_DELAY, MAX_RESULTS_PER_SITE
from models.price_result import PriceResult
from scrapers.base import PriceScraper, _random_ua

logger = logging.getLogger(__name__)

SEARCH_URL = "https://www.hepsiburada.com/ara?q={query}"


class HepsiburadaScraper(PriceScraper):
    """
    Hepsiburada uses Cloudflare. Playwright with headless Chromium provides
    the most realistic browser fingerprint available without proxies.
    GitHub Actions data-center IPs may occasionally be blocked — graceful fallback to [].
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
                # Wait for product cards
                page.wait_for_selector(
                    "li[class*='productListContent'], [data-test-id='product-card']",
                    timeout=20_000,
                )
            except PWTimeoutError:
                raise RuntimeError("Hepsiburada timed out — possible Cloudflare block")

            time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            results = []
            cards = page.query_selector_all(
                "li[class*='productListContent'], [data-test-id='product-card']"
            )

            for card in cards[:MAX_RESULTS_PER_SITE * 2]:
                try:
                    name_el = (
                        card.query_selector("h3[class*='product-title']")
                        or card.query_selector("[class*='title']")
                    )
                    price_el = (
                        card.query_selector("[data-bind*='priceValue']")
                        or card.query_selector("[class*='price']")
                    )
                    link_el = card.query_selector("a")

                    if not (name_el and price_el):
                        continue

                    name      = name_el.inner_text().strip()
                    price_raw = price_el.inner_text().strip()
                    price     = self._parse_price(price_raw)
                    href      = link_el.get_attribute("href") if link_el else ""
                    if href and not href.startswith("http"):
                        href = "https://www.hepsiburada.com" + href

                    if name and price:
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
