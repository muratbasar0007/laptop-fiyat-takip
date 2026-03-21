import logging
import random
import time
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

from config import PAGE_LOAD_TIMEOUT, MIN_DELAY, MAX_DELAY, MAX_RESULTS_PER_SITE, PRICE_CEILING
from models.price_result import PriceResult
from scrapers.base import PriceScraper, _random_ua

logger = logging.getLogger(__name__)

SEARCH_URL = "https://www.amazon.com.tr/s?k={query}"


class AmazonTRScraper(PriceScraper):
    """
    Amazon Turkey search results. Amazon splits prices into whole + fraction spans.

    Confirmed selectors (2026-03):
      Card:     div[data-component-type="s-search-result"]
      Title:    h2  (text content = product name)
      Link:     h2 ancestor <a>, or first meaningful <a> in card
      Price:    span.a-price-whole  (e.g. "45.043")
                span.a-price-fraction  (e.g. "99")
    """

    site_name = "Amazon TR"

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
                    'div[data-component-type="s-search-result"]',
                    timeout=20_000,
                )
            except PWTimeoutError:
                raise RuntimeError("Amazon TR timed out")

            time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            results = []
            cards = page.query_selector_all('div[data-component-type="s-search-result"]')

            for card in cards[:MAX_RESULTS_PER_SITE * 2]:
                try:
                    # Title is inside <h2> — may be wrapped in <a><span> or directly
                    name_el  = card.query_selector("h2")
                    whole_el = card.query_selector("span.a-price-whole")

                    if not (name_el and whole_el):
                        continue

                    name = name_el.inner_text().strip()

                    # Price: whole part may contain dots and trailing comma/newline
                    whole = whole_el.inner_text().strip().replace("\n", "").replace(",", "")
                    frac_el = card.query_selector("span.a-price-fraction")
                    frac = frac_el.inner_text().strip() if frac_el else "00"

                    price_raw = f"{whole},{frac} TL"
                    price     = self._parse_price(price_raw)

                    # Link: find <a> tags, pick one with meaningful href
                    link_el = card.query_selector("a.a-link-normal")
                    href = link_el.get_attribute("href") if link_el else ""
                    if href and not href.startswith("http"):
                        href = "https://www.amazon.com.tr" + href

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
                    logger.debug("[Amazon TR] Card parse error: %s", exc)
                    continue

            browser.close()

        return sorted(results, key=lambda r: r.price)
