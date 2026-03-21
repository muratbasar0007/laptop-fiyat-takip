import logging
import random
import time
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

from config import PAGE_LOAD_TIMEOUT, MIN_DELAY, MAX_DELAY, MAX_RESULTS_PER_SITE
from models.price_result import PriceResult
from scrapers.base import PriceScraper, _random_ua

logger = logging.getLogger(__name__)

BASE_URL   = "https://www.trendyol.com"
SEARCH_URL = BASE_URL + "/sr?q={query}"


class TrendyolScraper(PriceScraper):
    """
    Trendyol uses Cloudflare WAF. Playwright with real Chromium binary
    is used to render the page naturally. Lazy-loaded cards require a scroll.
    """

    site_name = "Trendyol"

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
                page.wait_for_selector("div.p-card-wrppr", timeout=20_000)
            except PWTimeoutError:
                raise RuntimeError("Trendyol timed out — possible Cloudflare block")

            # Scroll to trigger lazy-load
            page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
            time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            results = []
            cards = page.query_selector_all("div.p-card-wrppr")

            for card in cards[:MAX_RESULTS_PER_SITE * 2]:
                try:
                    name_el  = card.query_selector("span.prdct-desc-cntnr-name")
                    # Prefer discounted price; fall back to selling price
                    price_el = (
                        card.query_selector("div.prc-box-dscntd")
                        or card.query_selector("div.prc-box-sllng")
                    )
                    link_el  = card.query_selector("a")

                    if not (name_el and price_el):
                        continue

                    name      = name_el.inner_text().strip()
                    price_raw = price_el.inner_text().strip()
                    price     = self._parse_price(price_raw)
                    href      = link_el.get_attribute("href") if link_el else ""
                    if href and not href.startswith("http"):
                        href = BASE_URL + href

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
                    logger.debug("[Trendyol] Card parse error: %s", exc)
                    continue

            browser.close()

        return sorted(results, key=lambda r: r.price)
