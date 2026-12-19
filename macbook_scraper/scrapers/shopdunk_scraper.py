#!/usr/bin/env python3
"""
ShopDunk Scraper - reads the listing pages in a normal, visible Chrome window.

ShopDunk rebuilt its site after 2026-11-17 and its Cloudflare rules refuse
headless browsers (403), while robots.txt allows crawling. So this opens the
installed Chrome the way a visitor would, with nothing disguised: no fake user
agent and no hiding of automation. If ShopDunk refuses that as well, the
scraper stops at the first page instead of retrying or working around it.

Needs a screen and Google Chrome, so it runs on the Mac, not in the cloud job.
"""

from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup
import re
import time
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from scrapers.base_scraper import BaseScraper

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class BlockedByShop(Exception):
    """The shop refused the visit. Not retried."""


class ShopDunkScraper(BaseScraper):
    shop_name = 'shopdunk'
    base_url = 'https://shopdunk.com'

    # The product image inside a listing card; banners, menus and the footer
    # link to products without one.
    CARD_IMAGE_SELECTOR = 'img[data-product-card-img]'
    MAX_PAGES = 15
    PAGE_PAUSE_SECONDS = 4

    def __init__(self):
        super().__init__()
        self._failure = None

    def _parse_model_name(self, name):
        """Parse and clean Mac model name"""
        if not name:
            return None

        name = name.strip()
        # Remove common suffixes
        # Remove notes like "(Đủ hộp, PK)", but keep a trailing config such
        # as "(10 core GPU| 16GB RAM| 512GB SSD)": it is the only thing that
        # tells apart e.g. 12 "MacBook Pro 14 inch M5 2025" listings.
        name = re.sub(r'\s*\([^()\d]*\)\s*$', '', name)
        name = re.sub(r'\s*-\s*Cũ.*', '', name)  # Remove "Cũ đẹp"
        name = re.sub(r'\s*Cũ.*', '', name)

        return name

    def page_urls(self):
        return ["https://shopdunk.com/mac"]

    @staticmethod
    def _page_count(html):
        """Highest ?page=N the listing's pager links to."""
        soup = BeautifulSoup(html, 'html.parser')
        pages = [
            int(match.group(1))
            for link in soup.select('a[href*="page="]')
            if (match := re.search(r'[?&]page=(\d+)', link['href']))
        ]
        return max(pages, default=1)

    def fetch_html(self, url, retry=2):
        """All pages of a listing, joined, read in one browser window."""
        for attempt in range(retry):
            try:
                logger.info(f"Opening Chrome for: {url} (attempt {attempt + 1}/{retry})")
                with sync_playwright() as p:
                    browser = p.chromium.launch(channel='chrome', headless=False)
                    try:
                        return self._read_listing(browser.new_page(locale='vi-VN'), url)
                    finally:
                        browser.close()
            except BlockedByShop as e:
                self._failure = str(e)
                logger.error(f"  {e}")
                return None
            except Exception as e:
                self._failure = f"{type(e).__name__}: {str(e).splitlines()[0]}" if str(e) else type(e).__name__
                logger.error(f"Error reading {url}: {self._failure}")
                if attempt < retry - 1:
                    time.sleep(60)
        return None

    def _read_listing(self, page, url):
        pages = [self._read_page(page, url)]
        total = min(self._page_count(pages[0]), self.MAX_PAGES)
        for number in range(2, total + 1):
            time.sleep(self.PAGE_PAUSE_SECONDS)
            pages.append(self._read_page(page, f"{url}?page={number}"))
        logger.info(f"  Read {len(pages)} page(s)")
        return '\n'.join(pages)

    def _read_page(self, page, url):
        response = page.goto(url, wait_until='domcontentloaded', timeout=60000)
        if response is not None and response.status in (401, 403, 429):
            raise BlockedByShop(f"blocked by the shop (HTTP {response.status})")
        page.wait_for_selector(self.CARD_IMAGE_SELECTOR, state='attached', timeout=30000)
        # The cards are in the first HTML; this lets the page settle.
        time.sleep(2)
        return page.content()

    def parse_products(self, html):
        """Parse products from HTML. Pure function, no network I/O."""
        soup = BeautifulSoup(html, 'html.parser')
        products = []

        images = soup.select(f'a[href*="/products/"] {self.CARD_IMAGE_SELECTOR}')
        logger.info(f"Found {len(images)} product items")

        for image in images:
            try:
                card = image.find_parent('a')
                name_elem = card.select_one('p')
                raw_name = (name_elem.get_text(strip=True) if name_elem else image.get('alt') or '').strip()

                if not self._is_wanted(raw_name):
                    continue

                model_name = self._parse_model_name(raw_name)
                price_text = self._current_price(card)

                url = card['href']
                if not url.startswith('http'):
                    url = f"{self.base_url}/{url.lstrip('/')}"

                products.append(self._build_product(
                    model_name=model_name,
                    raw_name=raw_name,
                    price_text=price_text,
                    url=url,
                    image_url=image.get('src'),
                    extra_specs_source=raw_name,
                ))
                logger.info(f"  ✓ {model_name[:60]} - {price_text}")

            except Exception as e:
                logger.error(f"Error parsing product: {e}")
                continue

        return products

    @staticmethod
    def _current_price(card):
        """The card's selling price: the one that isn't crossed out."""
        for elem in card.select('span'):
            text = elem.get_text(strip=True)
            if re.fullmatch(r'\d[\d.]*\s*[₫đ]', text) and 'line-through' not in (elem.get('class') or []):
                return text
        return None

    def page_delay_seconds(self):
        return 5

    def failure_message(self):
        return self._failure or 'No products found'


class ShopDunkIphoneScraper(ShopDunkScraper):
    product_line = 'iphone'

    def page_urls(self):
        return ["https://shopdunk.com/iphone"]

    def _parse_model_name(self, name):
        name = super()._parse_model_name(name)
        return re.sub(r'^(?:Điện thoại|Apple)\s+', '', name) if name else name


if __name__ == '__main__':
    for scraper_class in (ShopDunkScraper, ShopDunkIphoneScraper):
        result = scraper_class().scrape()
        print(f"\n{result['shop']}: success={result['success']}, {result['count']} products")
        for product in result['products'][:5]:
            print(f"  {product['model']} | {product['price_text']} | {product['url']}")
