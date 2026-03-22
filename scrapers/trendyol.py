import logging
import random
import time
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

from config import PAGE_LOAD_TIMEOUT, MIN_DELAY, MAX_DELAY, MAX_RESULTS_PER_SITE
from models.price_result import PriceResult
from scrapers.base import PriceScraper, create_stealth_page

logger = logging.getLogger(__name__)

BASE_URL   = "https://www.trendyol.com"
SEARCH_URL = BASE_URL + "/sr?q={query}"


class TrendyolScraper(PriceScraper):
    site_name = "Trendyol"

    # Scrape up to this many pages (Trendyol uses &pi=1, &pi=2, …)
    MAX_PAGES = 3

    def _scrape(self, query: str) -> list[PriceResult]:
        all_results: list[PriceResult] = []
        seen_names: set[str] = set()

        with sync_playwright() as p:
            browser, page = create_stealth_page(p)

            try:
                for page_num in range(1, self.MAX_PAGES + 1):
                    page_url = SEARCH_URL.format(query=quote_plus(query))
                    if page_num > 1:
                        page_url += f"&pi={page_num}"

                    logger.info("[Trendyol] Loading page %d: %s", page_num, page_url)

                    try:
                        page.goto(page_url, timeout=PAGE_LOAD_TIMEOUT * 1000, wait_until="domcontentloaded")
                        page.wait_for_selector(".product-card", timeout=20_000)
                    except PWTimeoutError:
                        title = page.title()
                        logger.warning("[Trendyol] Page %d timed out — title: %s", page_num, title)
                        break

                    # Scroll 6 times to load lazy content
                    for i in range(6):
                        page.evaluate(f"window.scrollTo(0, document.body.scrollHeight * {(i+1)/6})")
                        time.sleep(1.0)
                    time.sleep(random.uniform(1.0, 2.0))

                    cards = page.query_selector_all(".product-card")
                    logger.info("[Trendyol] Page %d: %d cards found", page_num, len(cards))

                    page_results = 0
                    for card in cards:
                        try:
                            name_el  = card.query_selector("h2.title")
                            price_el = card.query_selector("div.sale-price")

                            if not (name_el and price_el):
                                continue

                            name      = name_el.inner_text().strip()
                            price_raw = price_el.inner_text().strip()
                            price     = self._parse_price(price_raw)

                            if not price:
                                continue

                            # Deduplicate by product name
                            if name in seen_names:
                                continue
                            seen_names.add(name)

                            # Card is wrapped in <a>
                            href = card.evaluate("el => el.closest('a')?.href || ''")
                            if href and not href.startswith("http"):
                                href = BASE_URL + href

                            all_results.append(PriceResult(
                                site=self.site_name,
                                product_name=name,
                                price=price,
                                price_str=price_raw,
                                url=href or page_url,
                            ))
                            page_results += 1
                        except Exception as exc:
                            logger.debug("[Trendyol] Card parse error: %s", exc)

                    logger.info("[Trendyol] Page %d: %d new products parsed", page_num, page_results)

                    if len(all_results) >= MAX_RESULTS_PER_SITE:
                        break

                    # Small delay between pages
                    if page_num < self.MAX_PAGES:
                        time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            finally:
                browser.close()

        return sorted(all_results[:MAX_RESULTS_PER_SITE], key=lambda r: r.price)
