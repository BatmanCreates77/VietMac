"""The daily price alert (price_health.py)."""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "macbook_scraper"))

from price_health import SOURCE_NAMES, outdated_sources, report
from update_prices import SCRAPERS

NOW = datetime(2026, 12, 19, 12)


def data(**overrides):
    shops = {source: {'scraped_at': '2026-12-18T12:00:00'} for source in SOURCE_NAMES}
    for source, info in overrides.items():
        shops[source.replace('_', '-')] = info
    return {'summary': {'by_shop': shops}}


def test_every_scraped_source_is_watched():
    assert set(SOURCE_NAMES) == set(SCRAPERS)


def test_recent_prices_raise_nothing():
    assert outdated_sources(data(), 96, NOW) == []


def test_one_missed_update_is_not_an_alert_but_two_are():
    assert outdated_sources(data(fptshop={'scraped_at': '2026-12-15T18:00:00'}), 96, NOW) == []
    found = outdated_sources(data(fptshop={'scraped_at': '2026-12-15T06:00:00'}), 96, NOW)
    assert [source for source, _, _ in found] == ['fptshop']


def test_missing_shop_is_reported():
    assert outdated_sources(data(fptshop={}), 96, NOW) == [('fptshop', None, None)]


def test_paused_shop_raises_no_alert():
    assert outdated_sources(data(shopdunk={'scraped_at': '2026-11-17T12:00:07'}), 96, NOW) == []


def test_report_is_the_same_every_day_until_something_changes():
    broken = data(fptshop={'scraped_at': '2026-11-17T12:00:07', 'error': 'blocked by the shop (HTTP 403)'})
    text = report(outdated_sources(broken, 96, NOW))
    assert "FPT Shop Macs" in text and "2026-11-17" in text and "HTTP 403" in text
    assert text == report(outdated_sources(broken, 96, datetime(2026, 12, 21)))
