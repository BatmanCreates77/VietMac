"""
Milestone 2 gate: parse_products() must be pure (no network I/O) and must
parse each frozen fixture to its manifest-recorded product count. Run:

    pytest tests/test_scrapers.py -v

A failure here means a scraper's parsing logic changed behavior — the
fixture HTML is frozen, so it is never the site's fault.
"""
import json
import socket
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(REPO_ROOT / "macbook_scraper"))

from scrapers.cellphones_scraper import CellphonesScraper, CellphonesIphoneScraper
from scrapers.shopdunk_scraper import ShopDunkScraper, ShopDunkIphoneScraper
from scrapers.fptshop_scraper import FPTShopScraper, FPTShopIphoneScraper
from scrapers.topzone_scraper import TopZoneScraper

SCRAPER_CLASSES = {
    'cellphones': CellphonesScraper,
    'shopdunk': ShopDunkScraper,
    'fptshop': FPTShopScraper,
    'topzone': TopZoneScraper,
    'cellphones-iphone': CellphonesIphoneScraper,
    'shopdunk-iphone': ShopDunkIphoneScraper,
    'fptshop-iphone': FPTShopIphoneScraper,
}


def scraper_key(fixture):
    """Which scraper parses a fixture: the shop's Mac scraper unless the
    manifest names another (its iPhone scraper)."""
    return fixture.get("scraper", fixture["shop"])

MANIFEST = json.loads((Path(__file__).parent / "fixtures" / "manifest.json").read_text())


class NetworkAccessDuringParse(Exception):
    pass


def _block_network(monkeypatch):
    def guard(*args, **kwargs):
        raise NetworkAccessDuringParse(
            "parse_products() must be pure — no network access allowed"
        )
    monkeypatch.setattr(socket, "socket", guard)


@pytest.mark.parametrize(
    "fixture",
    MANIFEST["fixtures"],
    ids=[f"{scraper_key(f)}:{Path(f['file']).name}" for f in MANIFEST["fixtures"]],
)
def test_parse_products_matches_manifest_count(fixture, monkeypatch):
    scraper_cls = SCRAPER_CLASSES[scraper_key(fixture)]
    scraper = scraper_cls()

    fixture_path = Path(__file__).parent / "fixtures" / fixture["file"]
    html = fixture_path.read_text(encoding="utf-8")

    _block_network(monkeypatch)
    products = scraper.parse_products(html)

    assert len(products) == fixture["expected_product_count"], (
        f"{fixture['shop']} parsed {len(products)} products from "
        f"{fixture['file']}, expected {fixture['expected_product_count']}"
    )


@pytest.mark.parametrize("shop, scraper_cls", SCRAPER_CLASSES.items())
def test_product_schema_shape(shop, scraper_cls):
    """Every product dict must carry the full formalized schema, regardless
    of shop — this is what route.js's loadScrapedData() relies on."""
    matching_fixtures = [f for f in MANIFEST["fixtures"] if scraper_key(f) == shop]
    assert matching_fixtures, f"no fixture registered for {shop}"

    scraper = scraper_cls()
    fixture_path = Path(__file__).parent / "fixtures" / matching_fixtures[0]["file"]
    html = fixture_path.read_text(encoding="utf-8")
    products = scraper.parse_products(html)
    assert products, f"fixture for {shop} produced zero products"

    required_keys = {
        'model', 'raw_name', 'price_vnd', 'price_text', 'url', 'image_url',
        'shop', 'specs', 'product_id', 'clean_name',
    }
    for product in products:
        missing = required_keys - product.keys()
        assert not missing, f"{shop} product missing keys: {missing}"
        assert product['shop'] == scraper_cls.shop_name
        assert product['source'] == shop
        assert product['product_line'] == scraper_cls.product_line


def api_response(products=None, status=200, errors=None):
    response = MagicMock(status_code=status)
    response.json.return_value = {'data': {'products': products}, 'errors': errors}
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(f"{status} refused")
    return response


def api_product(name, price=0, special_price=0):
    return {
        'general': {'product_id': 1, 'name': name, 'url_path': 'some-mac.html'},
        'filterable': {'price': price, 'special_price': special_price, 'thumbnail': '/a/b.png'},
    }


def test_cellphones_reads_every_page_of_the_category():
    full = [api_product("MacBook Air M5", 1)] * CellphonesScraper.PAGE_SIZE
    with patch("scrapers.cellphones_scraper.requests.post",
               side_effect=[api_response(full), api_response(full[:3])]) as post, \
         patch("scrapers.cellphones_scraper.time.sleep"):
        html = CellphonesScraper().fetch_html('https://cellphones.com.vn/laptop/mac.html')
    assert len(json.loads(html)) == CellphonesScraper.PAGE_SIZE + 3
    assert post.call_count == 2
    assert 'VietMacBot' in post.call_args.kwargs['headers']['User-Agent']


@pytest.mark.parametrize("answer", [
    api_response(status=403),
    # GraphQL puts failures in a 200 answer; it must not read as "0 products".
    api_response(products=None, errors=[{'message': 'boom'}]),
])
def test_cellphones_refused_or_broken_answer_is_a_failure(answer):
    with patch("scrapers.cellphones_scraper.requests.post", return_value=answer), \
         patch("scrapers.cellphones_scraper.time.sleep"):
        result = CellphonesScraper().scrape()
    assert result['success'] is False


@pytest.mark.parametrize("price, special_price, expected", [
    (35990000.0, 34890000.0, 34890000),  # on sale
    (79990000.0, 0, 79990000),           # not on sale: special_price is 0
    (0, 0, None),                        # no published price
])
def test_cellphones_price_shown_on_the_page(price, special_price, expected):
    html = json.dumps([api_product("MacBook Pro 14 M5 | Chính hãng Apple Việt Nam", price, special_price)])
    product, = CellphonesScraper().parse_products(html)
    assert product['price_vnd'] == expected
    assert product['model'] == "MacBook Pro 14 M5"
    assert product['url'] == "https://cellphones.com.vn/some-mac.html"


def shopdunk_chrome(pages):
    """Fake Playwright whose page answers goto() from {url: (status, html)}."""
    page = MagicMock()

    def goto(url, **kwargs):
        status, page.content.return_value = pages[url]
        return MagicMock(status=status)

    page.goto.side_effect = goto
    playwright = MagicMock()
    playwright.chromium.launch.return_value.new_page.return_value = page
    manager = MagicMock()
    manager.__enter__.return_value = playwright
    manager.__exit__.return_value = False
    return page, playwright, manager


def test_shopdunk_reads_every_listing_page_undisguised(no_sleep):
    pager = '<a href="/mac?page=2">2</a><a href="/mac?page=3">3</a>'
    page, playwright, manager = shopdunk_chrome({
        "https://shopdunk.com/mac": (200, "ONE" + pager),
        "https://shopdunk.com/mac?page=2": (200, "TWO" + pager),
        "https://shopdunk.com/mac?page=3": (200, "THREE" + pager),
    })
    with patch("scrapers.shopdunk_scraper.sync_playwright", return_value=manager):
        html = ShopDunkScraper().fetch_html("https://shopdunk.com/mac")
    assert all(word in html for word in ("ONE", "TWO", "THREE"))
    playwright.chromium.launch.assert_called_once_with(channel='chrome', headless=False)


def test_shopdunk_stops_at_once_when_blocked(no_sleep):
    page, playwright, manager = shopdunk_chrome({"https://shopdunk.com/mac": (403, "blocked")})
    with patch("scrapers.shopdunk_scraper.sync_playwright", return_value=manager):
        result = ShopDunkScraper().scrape()
    assert result['success'] is False
    assert "403" in result['error']
    assert page.goto.call_count == 1, "a refusal must not be retried"


def test_shopdunk_price_is_the_current_one_not_the_crossed_out_one():
    html = """<a href="/products/x"><img data-product-card-img="true" alt="x">
      <p>Mac mini M6 16GB 256GB</p>
      <span class="line-through">25.999.000₫</span><span class="bold">24.490.000₫</span></a>"""
    product, = ShopDunkScraper().parse_products(html)
    assert product['price_vnd'] == 24490000
    assert product['url'] == "https://shopdunk.com/products/x"


FPT_READY_HTML =(Path(__file__).parent / "fixtures" / "raw" / "fptshop" / "live_macbook_listing.html").read_text(encoding="utf-8")
FPT_CHALLENGE_HTML = "<html><head><title>Just a moment...</title></head><body></body></html>"


def make_fake_cdp_browser(pages):
    """A stand-in for sb_cdp.Chrome whose get_page_source() walks through
    `pages` (repeating the last one)."""
    browser = MagicMock()
    sequence = list(pages)
    browser.get_page_source.side_effect = lambda: sequence.pop(0) if len(sequence) > 1 else sequence[0]
    return browser


@pytest.fixture
def no_sleep():
    with patch("scrapers.fptshop_scraper.time.sleep"), patch("scrapers.base_scraper.time.sleep"):
        yield


def test_fptshop_waits_through_cloudflare_challenge(no_sleep):
    browser = make_fake_cdp_browser([FPT_CHALLENGE_HTML, FPT_CHALLENGE_HTML, FPT_READY_HTML])
    with patch("scrapers.fptshop_scraper.sb_cdp.Chrome", return_value=browser):
        html = FPTShopScraper().fetch_html("https://fptshop.com.vn/x")

    assert html is not None and "cardInfo" in html


def test_fptshop_reuses_one_browser_and_always_closes_it(no_sleep):
    """Solve Cloudflare once per run, then reuse the session; and never leave
    a stray Chrome behind after a scheduled run."""
    browser = make_fake_cdp_browser([FPT_READY_HTML])
    with patch("scrapers.fptshop_scraper.sb_cdp.Chrome", return_value=browser) as chrome:
        result = FPTShopScraper().scrape()

    assert result['success'] and result['count'] > 0
    assert chrome.call_count == 1, "one browser for all listing pages"
    assert browser.open.call_count == len(FPTShopScraper().page_urls())
    browser.driver.stop.assert_called_once()


def test_fptshop_gives_up_with_fresh_browser_per_attempt(no_sleep):
    """A page stuck on the challenge must time out (not hang a scheduled run),
    and each retry must start a new browser rather than reuse a stuck one."""
    with patch("scrapers.fptshop_scraper.sb_cdp.Chrome",
               side_effect=lambda: make_fake_cdp_browser([FPT_CHALLENGE_HTML])) as chrome:
        html = FPTShopScraper().fetch_html("https://fptshop.com.vn/x", retry=2)

    assert html is None
    assert chrome.call_count == 2


@pytest.mark.parametrize("raw_name, expected", [
    ("MacBook Air M5 13 inch 2026", True),
    ("Macbook Air M5 13-inch", True),  # ShopDunk's casing; was dropped
    ("Apple Mac mini M6 12CPU 12GPU 16GB 256GB 2026", True),
    ("iMac M4 2024 24 inch", True),
    ("Apple Mac Studio M5 Max 18CPU 32GPU 36GB 512GB 2026", True),
    ("Mac Pro M2 Ultra 2023 | Chính hãng Apple Việt Nam", True),
    ("Apple Studio Display XDR 27 5K Ngàm VESA 2026", False),
    ("Studio Display", False),
    ("", False),
    (None, False),
])
def test_is_mac(raw_name, expected):
    assert CellphonesScraper._is_mac(raw_name) is expected


IPHONE_FIXTURES = Path(__file__).parent / "fixtures" / "raw"


@pytest.mark.parametrize("scraper_cls, fixture", [
    (CellphonesIphoneScraper, "cellphones/iphone_listing.json"),
    (ShopDunkIphoneScraper, "shopdunk/iphone_listing.html"),
    (FPTShopIphoneScraper, "fptshop/iphone_listing.html"),
])
def test_iphone_listings_parse_model_and_storage(scraper_cls, fixture):
    products = scraper_cls().parse_products((IPHONE_FIXTURES / fixture).read_text(encoding="utf-8"))
    for p in products:
        assert p['specs']['model_type'].startswith('iPhone ') and p['specs']['storage_display'], p['model']
        assert not p['model'].startswith(('Điện thoại', 'Apple')), p['model']
    unique = {p['url']: p for p in products}.values()
    pairs = [(p['specs']['model_type'], p['specs']['storage_display']) for p in unique]
    assert len(pairs) == len(set(pairs)), "same model + storage listed twice"


def test_fptshop_iphone_carrier_bundle_is_excluded():
    html = (IPHONE_FIXTURES / "fptshop/iphone_listing.html").read_text(encoding="utf-8")
    names = [p['model'] for p in FPTShopIphoneScraper().parse_products(html)]
    assert "iPhone 16e 128GB" in names
    assert not any("SIM" in n for n in names)


def test_fptshop_variants_one_product_per_storage_at_cheapest_in_stock_colour():
    """Real iPhone 18 Pro page data (2026-10-02): 4 sizes x 4 colours. The
    1TB tier has a colour with inventory 0, which must not set the price."""
    html = (IPHONE_FIXTURES / "fptshop/iphone_product_page.html").read_text(encoding="utf-8")
    products = FPTShopIphoneScraper().parse_variants(html)
    by_size = {p['specs']['storage_display']: p for p in products}
    assert sorted(by_size) == ['1TB', '256GB', '2TB', '512GB']
    assert {s: p['price_vnd'] for s, p in by_size.items()} == {
        '256GB': 38990000, '512GB': 45490000, '1TB': 58490000, '2TB': 77990000,
    }
    assert len({p['url'] for p in products}) == 4, "each size needs its own ?sku= URL"
    assert all('?sku=' in p['url'] and p['specs']['model_type'] == 'iPhone 18 Pro' for p in products)


def test_fptshop_variants_skip_sizes_with_nothing_in_stock():
    html = (IPHONE_FIXTURES / "fptshop/iphone_product_page.html").read_text(encoding="utf-8")
    html = html.replace('\\"inventory\\":', '\\"inventory\\":0,\\"was\\":')
    assert FPTShopIphoneScraper().parse_variants(html) == []


def test_fptshop_variants_absent_returns_empty():
    assert FPTShopIphoneScraper().parse_variants("<html><body>nothing</body></html>") == []


@pytest.mark.parametrize("raw_name, expected", [
    ("iPhone 17 Pro Max 256GB | Chính hãng", True),
    ("Điện thoại iPhone 16 Pro Max 256GB", True),
    ("iPhone 16e 128GB SIM Viettel", False),
    ("Ốp lưng iPhone 17 Pro Max MagSafe", False),
    ("Cáp sạc USB-C cho iPhone", False),
    ("iPhone 15 Pro Max 256GB cũ đẹp", False),
    ("MacBook Air M5 13 inch", False),
])
def test_is_iphone(raw_name, expected):
    assert CellphonesScraper._is_iphone(raw_name) is expected


def _variant_page(skus):
    payload = '7:{"variantResult":' + json.dumps({"skus": skus}) + '}'
    return f'<script>self.__next_f.push([1,{json.dumps(payload)}])</script>'


def _sku(size, colour, price, inventory, kind="Normal"):
    return {"displayName": f"iPhone 16e {size}", "name": f"iPhone 16e {size} {colour}",
            "type": kind, "price": price, "inventory": inventory,
            "slug": f"dien-thoai/iphone-16e?sku={size}-{colour}"}


def test_fptshop_variants_treat_negative_inventory_as_sold_out():
    """Real case 2026-10-02: the 16e 256GB's two colours had inventory 0 and
    -1, priced 16.49M — below the in-stock 128GB at 17.99M. It is sold out
    and must not appear as the cheapest 16e."""
    html = _variant_page([
        _sku("128GB", "White", 17990000, 266),
        _sku("256GB", "Black", 16490000, 0),
        _sku("256GB", "White", 16490000, -1),
        _sku("512GB", "White", 18990000, 3),
    ])
    sizes = {p['specs']['storage_display']: p['price_vnd'] for p in FPTShopIphoneScraper().parse_variants(html)}
    assert sizes == {'128GB': 17990000, '512GB': 18990000}


def test_fptshop_variants_ignore_non_retail_skus():
    html = _variant_page([
        _sku("128GB", "White", 17990000, 10),
        _sku("128GB", "Black SIM Viettel", 13690000, 50),
        _sku("128GB", "Black", 12000000, 5, kind="Combo"),
    ])
    assert [p['price_vnd'] for p in FPTShopIphoneScraper().parse_variants(html)] == [17990000]


def firecrawl_answer(html="", target_status=200, status=200):
    response = MagicMock(status_code=status)
    response.json.return_value = {'data': {'rawHtml': html, 'metadata': {'statusCode': target_status}}}
    return response


@pytest.fixture
def firecrawl_key(monkeypatch):
    monkeypatch.setenv('FIRECRAWL_API_KEY', 'test-key')


def test_fptshop_uses_firecrawl_basic_mode_when_it_has_a_key(no_sleep, firecrawl_key):
    with patch("scrapers.fptshop_scraper.requests.post", return_value=firecrawl_answer(FPT_READY_HTML)) as post, \
         patch("scrapers.fptshop_scraper.sb_cdp.Chrome") as chrome:
        assert FPTShopScraper().fetch_html("https://fptshop.com.vn/x") == FPT_READY_HTML
    chrome.assert_not_called()
    sent = post.call_args.kwargs['json']
    assert sent['proxy'] == 'basic', "a refusal must not be retried through stronger proxies"
    assert sent['maxAge'] == 0


@pytest.mark.parametrize("answer", [
    firecrawl_answer(target_status=403),  # the shop refuses
    firecrawl_answer(status=402),         # out of credits
])
def test_fptshop_firecrawl_refusals_are_final(answer, no_sleep, firecrawl_key):
    with patch("scrapers.fptshop_scraper.requests.post", return_value=answer) as post:
        assert FPTShopScraper().fetch_html("https://fptshop.com.vn/x") is None
    assert post.call_count == 1
