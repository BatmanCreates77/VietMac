#!/usr/bin/env python3
"""
India price check: Apple India's official price for each iPhone and Mac, so
the site can say "save ₹X in Vietnam" or "cheaper in India" honestly.

Apple's own pages (apple.com/in) are the only source. Shops may sell for less,
and the site says so next to the comparison.

Safeguards:
  - iPhone Air and Duo are left out: Apple India's current Air (₹1,49,900)
    is a newer model than the first-generation Air Vietnamese shops may still
    sell, and the name alone can't tell them apart.
  - Macs: one page per configuration states the exact configuration and price
    together, so nothing is inferred; a configuration is compared only when
    chip, screen, GPU, RAM, storage and display glass all match.
  - A source that fails keeps its previous prices for one missed run at
    most, then they are dropped.
"""

import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from utils.spec_parser import SpecParser

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)

APPLE_INDIA_PAGES = [
    "https://www.apple.com/in/shop/buy-iphone/iphone-18-pro",
    "https://www.apple.com/in/shop/buy-iphone/iphone-17",
    "https://www.apple.com/in/shop/buy-iphone/iphone-17e",
    "https://www.apple.com/in/shop/buy-iphone/iphone-16",
]
APPLE_INDIA_MAC_PAGES = [
    f"https://www.apple.com/in/shop/buy-mac/{line}"
    for line in ("macbook-air", "macbook-pro", "macbook-neo", "mac-mini", "imac", "mac-studio")
]
MAC_SOURCE = "Apple India (Mac)"
EXCLUDED_MODELS = {"iPhone Air", "iPhone Duo"}
# Scrapes run every other day; a failed source keeps its last prices for
# one missed run (2 x 48h, plus slack), never longer.
MAX_SOURCE_AGE_HOURS = 100


def _key(title, parser):
    specs = parser.parse_iphone(title)
    model, storage = specs.get("model_type"), specs.get("storage_display")
    if not storage or model in (None, "iPhone") or model in EXCLUDED_MODELS:
        return None
    return model, storage


def parse_apple_india(html, page_url, parser=None):
    """Pure: Apple's buy page embeds every SKU as
    {"price":{"fullPrice":164900.00},"category":"iphone","name":"iPhone 18 Pro 256GB Silver"}.
    Colours share a price; returns {(model, storage): offer}."""
    parser = parser or SpecParser()
    offers = {}
    pattern = r'"price":\{"fullPrice":([\d.]+)\},"category":"iphone","name":"([^"]+)"'
    for price, name in re.findall(pattern, html):
        key = _key(name, parser)
        if key and key not in offers:
            offers[key] = {"source": "Apple India", "price": int(float(price)),
                           "url": page_url, "title": name}
    return offers


def mac_key(name):
    """"MacBook Air, 13″, M5 Chip, 10-core CPU, 8-core GPU, Silver, 16GB
    memory, 512GB storage" -> "MacBook Air|M5|13|8|16|512GB|standard".
    lib/prices.js builds the same key for the Vietnamese listings. None when
    any part is missing: a partial match would compare different machines."""
    name = name.replace("\xa0", " ")
    model = name.split(",")[0].strip()
    if model == "MacBook Neo":
        # One chip, screen and memory size; Apple only states the storage.
        storage = re.search(r"\b(\d+(?:GB|TB))\b", name)
        return f"MacBook Neo|{storage.group(1)}" if storage else None
    chip = re.search(r"\b(M\d+(?: (?:Pro|Max|Ultra))?) Chip", name)
    gpu = re.search(r"(\d+)-core GPU", name)
    ram = re.search(r"(\d+)GB memory", name)
    storage = re.search(r"(\d+(?:GB|TB)) storage", name)
    screen = re.search(r"\b(\d+)[\"″”]", name)
    if not (chip and gpu and ram and storage) or not (screen or model in ("Mac mini", "Mac Studio")):
        return None
    glass = "nano" if re.search(r"nano-texture", name, re.IGNORECASE) else "standard"
    return "|".join([model, chip.group(1), screen.group(1) if screen else "",
                     gpu.group(1), ram.group(1), storage.group(1), glass])


def parse_apple_mac_links(html):
    """Pure: {key: url}, one page per configuration (colours share a price)."""
    links = {}
    for item in BeautifulSoup(html, "html.parser").select("div.item > a[href]"):
        details = item.select_one(".details")
        key = mac_key(details.get_text(" ", strip=True)) if details else None
        if key:
            links.setdefault(key, item["href"].strip())
    return links


def parse_apple_mac_product(html):
    """Pure: (key, price) from a configuration page's structured data."""
    for script in BeautifulSoup(html, "html.parser").select('script[type="application/ld+json"]'):
        data = json.loads(script.string or "{}")
        if data.get("@type") != "Product":
            continue
        offer = data["offers"][0]
        key = mac_key(data["name"])
        if key and offer.get("priceCurrency") == "INR" and offer.get("price"):
            return key, int(offer["price"])
    return None


def price_list(offers):
    """[offer] -> {"model storage": entry}, the shape lib/prices.js reads."""
    return {
        f"{model} {storage}": {
            "model_type": model, "storage": storage,
            "best_price": offer["price"], "best_source": offer["source"], "best_url": offer["url"],
        }
        for offer in offers for model, storage in [offer["key"]]
    }


class IndiaPriceUpdater:
    RETRY_STATUSES = {429, 503}
    RETRY_WAIT_SECONDS = 20

    def __init__(self, output_dir, session=None, delay_seconds=4):
        self.output_file = Path(output_dir) / "india_prices.json"
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-IN,en;q=0.9"})
        self.delay_seconds = delay_seconds
        self.parser = SpecParser()

    def _get(self, url):
        response = self.session.get(url, timeout=30)
        if response.status_code in self.RETRY_STATUSES:
            time.sleep(self.RETRY_WAIT_SECONDS)
            response = self.session.get(url, timeout=30)
        response.raise_for_status()
        # Without a charset requests falls back to Latin-1, which mangles the
        # inch marks in Apple's Mac names.
        response.encoding = "utf-8"
        return response.text

    def fetch_apple(self):
        offers = {}
        for url in APPLE_INDIA_PAGES:
            offers.update(parse_apple_india(self._get(url), url, self.parser))
            time.sleep(self.delay_seconds)
        return offers

    def fetch_macs(self):
        links, offers, failures = {}, [], []
        for url in APPLE_INDIA_MAC_PAGES:
            try:
                for key, link in parse_apple_mac_links(self._get(url)).items():
                    links.setdefault(key, link)
            except requests.RequestException as e:
                failures.append(f"{url}: {e}")
            time.sleep(self.delay_seconds)
        for expected, url in links.items():
            try:
                found = parse_apple_mac_product(self._get(url))
                # The page must be the configuration the link promised.
                if found and found[0] == expected:
                    offers.append({"key": expected, "price": found[1], "url": url})
                else:
                    failures.append(f"{url}: unexpected content")
            except (requests.RequestException, ValueError, KeyError, IndexError) as e:
                failures.append(f"{url}: {e}")
            time.sleep(self.delay_seconds)
        if failures:
            logger.warning(f"India: {MAC_SOURCE} {len(failures)} page(s) failed: {failures}")
        return offers

    def _previous(self):
        try:
            return json.loads(self.output_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    @staticmethod
    def _fresh_enough(checked_at, now):
        try:
            age = now - datetime.fromisoformat(checked_at)
        except (TypeError, ValueError):
            return False
        return age.total_seconds() / 3600 <= MAX_SOURCE_AGE_HOURS

    def run(self):
        """Fetch every source, keep a failed source's previous prices only
        while they are recent, then write india_prices.json. Never raises:
        the Vietnam update must not depend on this."""
        now = datetime.now()
        previous = self._previous().get("sources", {})
        sources = {}

        def record(name, fetch):
            try:
                offers = fetch()
                if not offers:
                    raise ValueError("no products parsed (blocked or page changed)")
                sources[name] = {"checked_at": now.isoformat(), "status": "fresh", "offers": offers}
                logger.info(f"India: {name} {len(offers)} offers")
            except Exception as e:
                old = previous.get(name)
                if old and self._fresh_enough(old.get("checked_at"), now):
                    sources[name] = {**old, "status": "carried_forward", "error": str(e)}
                    logger.warning(f"India: {name} failed ({e}); keeping prices from {old['checked_at']}")
                else:
                    logger.warning(f"India: {name} failed ({e}); no recent prices to keep")

        record("Apple India", lambda: [{"key": list(k), **v} for k, v in self.fetch_apple().items()])
        record(MAC_SOURCE, self.fetch_macs)

        products = price_list(sources.get("Apple India", {}).get("offers", []))
        payload = {
            "timestamp": now.isoformat(),
            "currency": "INR",
            "sources": sources,
            "products": products,
        }
        self.output_file.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
        logger.info(f"India: {len(products)} model/storage prices written to {self.output_file}")
        return payload
