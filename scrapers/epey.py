import logging
import random
import time
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

from config import PAGE_LOAD_TIMEOUT, MIN_DELAY, MAX_DELAY, MAX_RESULTS_PER_SITE
from models.price_result import PriceResult
from scrapers.base import PriceScraper, _random_ua

logger = logging.getLogger(__name__)

BASE_URL   = "https://www.epey.com"
# Epey's generic search doesn't return laptops reliably.
# Use the laptop category page which lists all laptops with prices.
SEARCH_URL = BASE_URL + "/laptop/ara/{query}/"


class EpeyScraper(PriceScraper):
    """
    Epey is a Turkish price aggregator. Uses Playwright because requests gets 403.

    Confirmed selectors (2026-03):
      Card row:  .metin.row
      Name:      .adi.cell  (first <a> has product name text + href)
      Price:     .fiyat.cell a  (text = "330.059,00 TL", href = product fiyat page)
      Specs:     .ozellik cells (RAM, CPU, screen size)

    Note: First card may be a sponsored "Hemen Satın Al" link without a price.
    """

    site_name = "Epey"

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
                page.wait_for_selector(".metin.row", timeout=20_000)
            except PWTimeoutError:
                raise RuntimeError("Epey timed out")

            time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            results = []
            cards = page.query_selector_all(".metin.row")

            for card in cards[:MAX_RESULTS_PER_SITE * 3]:
                try:
                    name_cell  = card.query_selector(".adi.cell")
                    price_cell = card.query_selector(".fiyat.cell")

                    if not (name_cell and price_cell):
                        continue

                    # Name from the .adi cell
                    name_link = name_cell.query_selector("a")
                    name = name_link.inner_text().strip() if name_link else ""

                    # Price from the .fiyat cell <a> tag
                    price_link = price_cell.query_selector("a")
                    if not price_link:
                        continue

                    price_text = price_link.inner_text().strip()

                    # Skip sponsored "Hemen Satın Al" cards that have no numeric price
                    if "TL" not in price_text:
                        continue

                    # Extract just the price part (before any "X site, Y fiyat" text)
                    price_raw = price_text.split("\n")[0].strip()
                    price = self._parse_price(price_raw)

                    # Link to product page
                    href = name_link.get_attribute("href") if name_link else ""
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
                except Exception as exc:
                    logger.debug("[Epey] Card parse error: %s", exc)
                    continue

            browser.close()

        return sorted(results, key=lambda r: r.price)
