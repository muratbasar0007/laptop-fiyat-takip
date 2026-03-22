import logging
import random
import time
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

from config import PAGE_LOAD_TIMEOUT, MIN_DELAY, MAX_DELAY, MAX_RESULTS_PER_SITE
from models.price_result import PriceResult
from scrapers.base import PriceScraper, create_stealth_page

logger = logging.getLogger(__name__)

SEARCH_URL = "https://www.amazon.com.tr/s?k={query}"


class AmazonTRScraper(PriceScraper):
    site_name = "Amazon TR"

    def _scrape(self, query: str) -> list[PriceResult]:
        url = SEARCH_URL.format(query=quote_plus(query))

        with sync_playwright() as p:
            browser, page = create_stealth_page(p)

            try:
                page.goto(url, timeout=PAGE_LOAD_TIMEOUT * 1000, wait_until="domcontentloaded")
                page.wait_for_selector(
                    'div[data-component-type="s-search-result"]',
                    timeout=25_000,
                )
            except PWTimeoutError:
                title = page.title()
                if "üzgünüz" in title.lower() or "sorry" in title.lower() or "robot" in title.lower():
                    logger.warning("[Amazon TR] BOT KORUMASI — site erişimi engellendi (sayfa: %s)", title)
                else:
                    logger.warning("[Amazon TR] Timed out — page title: %s | URL: %s", title, url)
                browser.close()
                return []

            time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            # Scroll to load lazy content
            page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
            time.sleep(2)

            results = []
            cards = page.query_selector_all('div[data-component-type="s-search-result"]')
            logger.info("[Amazon TR] Found %d cards on page", len(cards))

            for card in cards[:MAX_RESULTS_PER_SITE]:
                try:
                    name_el  = card.query_selector("h2")
                    whole_el = card.query_selector("span.a-price-whole")

                    if not (name_el and whole_el):
                        continue

                    name = name_el.inner_text().strip()

                    # Price whole may contain dots, newlines, commas
                    whole = whole_el.inner_text().strip().replace("\n", "").replace(",", "")
                    frac_el = card.query_selector("span.a-price-fraction")
                    frac = frac_el.inner_text().strip() if frac_el else "00"

                    price_raw = f"{whole},{frac} TL"
                    price     = self._parse_price(price_raw)

                    if not price:
                        continue

                    link_el = card.query_selector("a.a-link-normal")
                    href = link_el.get_attribute("href") if link_el else ""
                    if href and not href.startswith("http"):
                        href = "https://www.amazon.com.tr" + href

                    results.append(PriceResult(
                        site=self.site_name,
                        product_name=name,
                        price=price,
                        price_str=price_raw,
                        url=href or url,
                    ))
                except Exception as exc:
                    logger.debug("[Amazon TR] Card parse error: %s", exc)

            browser.close()

        return sorted(results, key=lambda r: r.price)
