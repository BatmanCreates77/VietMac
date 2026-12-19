#!/usr/bin/env python3
"""
CellphoneS Scraper - plain HTTP, no browser.

CellphoneS rebuilt its site after 2026-11-17 and every selector the old
Playwright scraper relied on disappeared. The new listing pages get their
products from CellphoneS's own catalogue endpoint, so this asks that endpoint
the same question the page does (same category, province and stock filter) and
gets every product in one or two requests. It identifies itself honestly; if
CellphoneS starts refusing it, the run fails and the old prices are kept.
"""

import json
import logging
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))
from scrapers.base_scraper import BaseScraper

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

API_URL = 'https://api.cellphones.com.vn/v2/graphql/query'
USER_AGENT = 'VietMacBot/1.0 (+https://viet-mac.vercel.app)'
IMAGE_BASE = (
    'https://cdn2.cellphones.com.vn/insecure/rs:fill:358:358/q:90/plain/'
    'https://cellphones.com.vn/media/catalog/product'
)
# Filters copied from the listing page's own request (2026-12-19): province 30
# is Ho Chi Minh City, the site's default.
PRODUCTS_QUERY = """query GetProductsByCateId {
  products(
    filter: {
      static: {
        categories: ["%(category)s"], province_id: 30,
        stock: { from: 0 }, company_stock_id: [46, 152, 56, 4920]
      },
      dynamic: {}
    },
    page: %(page)d, size: %(size)d, sort: [{ view: desc }]
  ) {
    general { product_id name url_path }
    filterable { price special_price thumbnail }
  }
}"""


class CellphonesScraper(BaseScraper):
    shop_name = 'cellphones'
    base_url = 'https://cellphones.com.vn'

    # Listing page -> the catalogue category that page shows.
    CATEGORY_IDS = {'https://cellphones.com.vn/laptop/mac.html': '5'}
    PAGE_SIZE = 100
    MAX_PAGES = 10

    def page_urls(self):
        return list(self.CATEGORY_IDS)

    def _parse_model_name(self, name):
        """Parse Mac model name and extract specs"""
        if not name:
            return None

        name = name.strip()
        name = re.sub(r'\s*\|\s*Chính hãng.*', '', name)
        name = re.sub(r'\s*Chính hãng.*', '', name)

        return name

    def fetch_html(self, url, retry=3):
        """Every product of the listing, as a JSON array (text, so that
        parse_products() stays a pure function of what was fetched)."""
        category = self.CATEGORY_IDS[url]
        for attempt in range(retry):
            try:
                logger.info(f"Fetching category {category} (attempt {attempt + 1}/{retry})")
                return json.dumps(self._fetch_category(category), ensure_ascii=False)
            except (requests.RequestException, ValueError) as e:
                logger.error(f"Error fetching category {category}: {e}")
                if attempt < retry - 1:
                    time.sleep((attempt + 1) * 20)
        return None

    def _fetch_category(self, category):
        products = []
        for page in range(1, self.MAX_PAGES + 1):
            query = PRODUCTS_QUERY % {'category': category, 'page': page, 'size': self.PAGE_SIZE}
            response = requests.post(
                API_URL,
                json={'query': query, 'variables': {}},
                headers={'User-Agent': USER_AGENT},
                timeout=60,
            )
            response.raise_for_status()
            payload = response.json()
            # GraphQL reports failures inside a 200 response.
            batch = (payload.get('data') or {}).get('products')
            if payload.get('errors') or not isinstance(batch, list):
                raise ValueError(f"unexpected answer: {str(payload)[:200]}")
            products += batch
            if len(batch) < self.PAGE_SIZE:
                break
            time.sleep(2)
        return products

    def parse_products(self, html):
        """Parse products from fetch_html()'s JSON. Pure function, no
        network I/O."""
        items = json.loads(html)
        logger.info(f"Found {len(items)} product items")
        products = []

        for item in items:
            try:
                general, details = item['general'], item['filterable']
                raw_name = (general.get('name') or '').strip()
                if not self._is_wanted(raw_name):
                    continue

                model_name = self._parse_model_name(raw_name)

                # special_price is the sale price; 0 means "not on sale", when
                # the page shows `price`. Both 0 means no price is published.
                price = int(details.get('special_price') or details.get('price') or 0)
                price_text = f"{price:,}đ".replace(',', '.') if price else None

                url_path = general.get('url_path')
                thumbnail = details.get('thumbnail')
                products.append(self._build_product(
                    model_name=model_name,
                    raw_name=raw_name,
                    price_text=price_text,
                    url=f"{self.base_url}/{url_path.lstrip('/')}" if url_path else None,
                    image_url=IMAGE_BASE + thumbnail if thumbnail else None,
                    extra_specs_source=model_name,
                ))
                logger.info(f"  ✓ {model_name[:60]} - {price_text}")

            except (AttributeError, KeyError, TypeError, ValueError) as e:
                logger.error(f"Error parsing product: {e}")
                continue

        return products

    def page_delay_seconds(self):
        return 3


class CellphonesIphoneScraper(CellphonesScraper):
    product_line = 'iphone'

    CATEGORY_IDS = {'https://cellphones.com.vn/mobile/apple.html': '132'}

    def _parse_model_name(self, name):
        name = super()._parse_model_name(name)
        return re.sub(r'^(?:Điện thoại|Apple)\s+', '', name) if name else name


if __name__ == '__main__':
    for scraper_class in (CellphonesScraper, CellphonesIphoneScraper):
        result = scraper_class().scrape()
        print(f"\n{result['shop']}: success={result['success']}, {result['count']} products")
        for product in result['products'][:5]:
            print(f"  {product['model']} | {product['price_text']} | {product['url']}")
