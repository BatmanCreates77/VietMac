"""
India price check (macbook_scraper/india_prices.py): every number it
publishes is compared against on the site ("save ₹X in Vietnam" / "cheaper
in India"), so each safeguard here maps to a real way it went wrong while
building it (2026-10-04/05).
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "macbook_scraper"))

from india_prices import (
    MAC_SOURCE, IndiaPriceUpdater, mac_key, parse_apple_india, parse_apple_mac_links,
    parse_apple_mac_product,
)

FIXTURES = Path(__file__).parent / "fixtures" / "raw" / "india"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8", errors="ignore")


# --- Apple India -----------------------------------------------------------

def test_apple_india_price_list():
    offers = parse_apple_india(fixture("apple_iphone_18_pro_products.json.txt"), "https://apple.example")
    assert offers[("iPhone 18 Pro", "256GB")]["price"] == 164900
    assert offers[("iPhone 18 Pro Max", "2TB")]["price"] == 329900
    offers = parse_apple_india(fixture("apple_iphone_17e_products.json.txt"), "https://apple.example")
    assert {k: v["price"] for k, v in offers.items()} == {
        ("iPhone 17e", "256GB"): 79900, ("iPhone 17e", "512GB"): 104900,
    }


def test_iphone_air_is_left_out():
    """Apple India's Air (₹1,49,900) is a newer model than the first-gen Air
    retailers sell (₹1,19,900); the name can't tell them apart."""
    html = '"price":{"fullPrice":149900.00},"category":"iphone","name":"iPhone Air 256GB Sky Blue"'
    assert parse_apple_india(html, "u") == {}


# --- Failed sources --------------------------------------------------------

KEY = ("iPhone 18 Pro", "256GB")
APPLE_OFFER = {"source": "Apple India", "price": 164900, "url": "a", "title": "t"}


def _updater(tmp_path, apple, macs=()):
    updater = IndiaPriceUpdater(tmp_path, delay_seconds=0)
    updater.fetch_apple = lambda: apple
    updater.fetch_macs = lambda: list(macs)
    return updater


def _seed(tmp_path, hours_ago):
    payload = {"sources": {"Apple India": {
        "checked_at": (datetime.now() - timedelta(hours=hours_ago)).isoformat(),
        "status": "fresh",
        "offers": [{"key": list(KEY), **APPLE_OFFER, "price": 159900}],
    }}}
    (tmp_path / "india_prices.json").write_text(json.dumps(payload))


def test_iphone_price_list(tmp_path):
    entry = _updater(tmp_path, {KEY: APPLE_OFFER}).run()["products"]["iPhone 18 Pro 256GB"]
    assert (entry["best_price"], entry["best_source"], entry["best_url"]) == (164900, "Apple India", "a")


def test_failed_source_keeps_recent_prices_marked_carried_forward(tmp_path):
    _seed(tmp_path, hours_ago=48)
    result = _updater(tmp_path, {}).run()
    assert result["sources"]["Apple India"]["status"] == "carried_forward"
    assert result["products"]["iPhone 18 Pro 256GB"]["best_price"] == 159900


def test_failed_source_drops_prices_older_than_one_missed_run(tmp_path):
    _seed(tmp_path, hours_ago=150)
    result = _updater(tmp_path, {}).run()
    assert result["sources"] == {} and result["products"] == {}


# --- Macs (Apple India only) -----------------------------------------------

@pytest.mark.parametrize("name, key", [
    # Real names, 2026-12-26, including Apple's assorted inch marks.
    ('MacBook Air, 13″, M5 Chip, 10-core\xa0CPU, 8-core\xa0GPU, Silver, 16GB memory, 512GB storage',
     "MacBook Air|M5|13|8|16|512GB|standard"),
    ('MacBook Pro, 14", M6 Chip, 12-core CPU, 12-core GPU, Space Black, Nano-texture display, 16GB memory, 1TB storage',
     "MacBook Pro|M6|14|12|16|1TB|nano"),
    ('iMac, 24”, M6 Chip, 10-core CPU, 10-core GPU, Blue, Stand, 16GB memory, 256GB storage',
     "iMac|M6|24|10|16|256GB|standard"),
    ('Mac mini, M5 Pro Chip, 15-core CPU, 16-core GPU, 24GB memory, 512GB storage',
     "Mac mini|M5 Pro||16|24|512GB|standard"),
    ('MacBook Neo, Blush, 256GB', "MacBook Neo|256GB"),
    # A missing part must never become a partial match.
    ('MacBook Air, M5 Chip, 10-core GPU, 16GB memory, 512GB storage', None),
    ('MacBook Air, 13″, M5 Chip, 10-core GPU, 512GB storage', None),
])
def test_mac_key(name, key):
    assert mac_key(name) == key


AIR = 'MacBook Air, 13″, M5 Chip, 10-core CPU, 8-core GPU, {}, 16GB memory, 512GB storage'


def mac_page(name, price, currency="INR"):
    data = {"@type": "Product", "name": name, "offers": [{"priceCurrency": currency, "price": price}]}
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def test_mac_links_keep_one_page_per_configuration():
    html = "".join(f'<div class="item"> <a href=" https://a/{c} "><div class="details">{AIR.format(c)}</div></a></div>'
                   for c in ("Silver", "Midnight"))
    assert parse_apple_mac_links(html) == {"MacBook Air|M5|13|8|16|512GB|standard": "https://a/Silver"}


def test_mac_price_comes_from_structured_data_in_rupees_only():
    assert parse_apple_mac_product(mac_page(AIR.format("Silver"), 149900.0)) == (
        "MacBook Air|M5|13|8|16|512GB|standard", 149900)
    assert parse_apple_mac_product(mac_page(AIR.format("Silver"), 1099.0, "USD")) is None
    assert parse_apple_mac_product("<html>blocked</html>") is None


def test_mac_page_for_another_configuration_is_rejected():
    link = f'<div class="item"><a href="https://a/x"><div class="details">{AIR.format("Silver")}</div></a></div>'
    other = mac_page(AIR.format("Silver").replace("512GB", "1TB"), 185900.0)
    updater = IndiaPriceUpdater("/tmp", delay_seconds=0)
    with patch.object(updater, "_get", side_effect=lambda url: other if url == "https://a/x" else link):
        assert updater.fetch_macs() == []


def test_mac_prices_stay_out_of_the_iphone_list(tmp_path):
    offer = {"key": "MacBook Neo|256GB", "price": 79900, "url": "https://a/neo"}
    payload = _updater(tmp_path, {}, [offer]).run()
    assert payload["products"] == {}
    assert payload["sources"][MAC_SOURCE]["offers"] == [offer]
