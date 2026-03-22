import logging
import random
import re
import time
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeoutError

from config import PAGE_LOAD_TIMEOUT, MIN_DELAY, MAX_DELAY, MAX_RESULTS_PER_SITE
from models.price_result import PriceResult
from scrapers.base import PriceScraper, create_stealth_page

logger = logging.getLogger(__name__)

BASE_URL = "https://www.cimri.com"
SEARCH_URL = BASE_URL + "/arama?q={query}&sort=price,asc"

# JavaScript executed inside the page to extract product data.
# Uses DOM structure (not class names) so it survives CSS-module hash changes.
_EXTRACT_JS = """
() => {
    const results = [];
    const articles = document.querySelectorAll('article');

    for (const article of articles) {
        // --- Product name & link ---
        // First child is the name section: <a> (with link) or <div> (no link).
        const nameSection = article.children[0];
        if (!nameSection) continue;

        const productName = nameSection.textContent.trim();
        if (!productName) continue;

        const linkEl = (nameSection.tagName === 'A') ? nameSection : article.querySelector('a');
        const href = linkEl ? linkEl.href : '';

        // --- Store prices ---
        // Second child holds store entries. Each entry is a nested div
        // containing a price string *and* an <img> whose alt = store name.
        const priceSection = article.children[1];
        if (!priceSection) continue;

        // Walk the tree to find every node that has exactly one <img> child
        // and text matching a TL price pattern.
        const entries = [];
        const candidates = priceSection.querySelectorAll('div');
        for (const div of candidates) {
            const img = div.querySelector(':scope > div img, :scope img');
            if (!img || !img.alt) continue;
            // Skip if this div has child divs that ALSO have img (i.e. it's a wrapper)
            const childImgs = div.querySelectorAll(':scope > div img');
            if (childImgs.length > 1) continue;

            // The first price-like text in this div
            const text = div.textContent;
            const priceMatch = text.match(/([\d.]+,\d{2})\s*TL/);
            if (!priceMatch) continue;

            entries.push({
                store: img.alt.trim(),
                priceRaw: priceMatch[1] + ' TL',
            });
        }

        if (entries.length === 0) continue;

        results.push({
            name: productName.substring(0, 200),
            url: href,
            stores: entries,
        });
    }
    return results;
}
"""


class CimriScraper(PriceScraper):
    site_name = "Cimri"

    MAX_PAGES = 2

    def _scrape(self, query: str) -> list[PriceResult]:
        all_results: list[PriceResult] = []
        seen_keys: set[str] = set()

        with sync_playwright() as p:
            browser, page = create_stealth_page(p)

            try:
                for page_num in range(1, self.MAX_PAGES + 1):
                    page_url = SEARCH_URL.format(query=quote_plus(query))
                    if page_num > 1:
                        page_url += f"&page={page_num}"

                    logger.info("[Cimri] Loading page %d", page_num)

                    try:
                        page.goto(page_url, timeout=PAGE_LOAD_TIMEOUT * 1000, wait_until="domcontentloaded")
                        page.wait_for_selector("article", timeout=20_000)
                    except PWTimeoutError:
                        title = page.title()
                        logger.warning("[Cimri] Page %d timed out — title: %s", page_num, title)
                        break

                    # Scroll to trigger lazy loading
                    for i in range(5):
                        page.evaluate(f"window.scrollTo(0, document.body.scrollHeight * {(i+1)/5})")
                        time.sleep(0.8)
                    time.sleep(random.uniform(1.0, 2.0))

                    # Extract structured data via JS
                    try:
                        products = page.evaluate(_EXTRACT_JS)
                    except Exception as exc:
                        logger.warning("[Cimri] JS extraction failed on page %d: %s", page_num, exc)
                        break

                    logger.info("[Cimri] Page %d: %d products extracted", page_num, len(products))

                    for product in products:
                        name = product["name"]
                        url = product.get("url") or page_url

                        if url and not url.startswith("http"):
                            url = BASE_URL + url

                        for store_entry in product["stores"]:
                            store = store_entry["store"]
                            price_raw = store_entry["priceRaw"]
                            price = self._parse_price(price_raw)
                            if not price:
                                continue

                            # Deduplicate: same product + same store
                            key = f"{name[:50].lower()}|{store.lower()}"
                            if key in seen_keys:
                                continue
                            seen_keys.add(key)

                            all_results.append(PriceResult(
                                site=f"{store} (Cimri)",
                                product_name=name,
                                price=price,
                                price_str=price_raw,
                                url=url,
                            ))

                    if len(all_results) >= MAX_RESULTS_PER_SITE:
                        break

                    # Delay between pages
                    if page_num < self.MAX_PAGES:
                        time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            finally:
                browser.close()

        return sorted(all_results[:MAX_RESULTS_PER_SITE], key=lambda r: r.price)
