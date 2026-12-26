#!/usr/bin/env python3
"""
Which shops have old prices? Run daily by .github/workflows/price-update.yml,
which opens a GitHub issue when this reports any.

Shops are scraped about every 48h, so prices older than 96h mean two misses in
a row, whatever the reason: the shop changed or blocked us, the Mac was off,
or the job itself broke. That is why this looks at the published data instead
of counting failed runs — a run that never happened reports no failure.
"""
import argparse
import json
from datetime import datetime
from pathlib import Path

from update_prices import ACTIVE_SOURCES

DATA_FILE = Path(__file__).parent / "output" / "latest_products.json"

SOURCE_NAMES = {
    'cellphones': 'CellphoneS Macs',
    'cellphones-iphone': 'CellphoneS iPhones',
    'shopdunk': 'ShopDunk Macs',
    'shopdunk-iphone': 'ShopDunk iPhones',
    'fptshop': 'FPT Shop Macs',
    'fptshop-iphone': 'FPT Shop iPhones',
}


def outdated_sources(data, max_age_hours, now=None):
    """[(source, last good scrape or None, error)] for sources whose prices
    are older than max_age_hours."""
    now = now or datetime.now()
    summary = data.get('summary', {}).get('by_shop', {})
    outdated = []
    for source in ACTIVE_SOURCES:
        info = summary.get(source, {})
        scraped_at = info.get('scraped_at')
        try:
            age_hours = (now - datetime.fromisoformat(scraped_at)).total_seconds() / 3600
        except (TypeError, ValueError):
            age_hours = None
        if age_hours is None or age_hours > max_age_hours:
            outdated.append((source, scraped_at, info.get('error')))
    return outdated


def report(outdated):
    """Markdown for the issue. Only changes when a shop breaks or recovers,
    or its error changes, so the issue isn't re-announced every day."""
    lines = ["These shops have missed at least two price updates in a row:", ""]
    for source, scraped_at, error in outdated:
        last = scraped_at[:10] if scraped_at else 'never'
        lines.append(f"- **{SOURCE_NAMES[source]}**: last good prices {last}. "
                     f"{f'Last error: {error}' if error else 'No error recorded, so the job probably did not run.'}")
    lines += ["", "The site hides prices older than 7 days. This issue closes itself once prices are fresh again."]
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description='Report shops with outdated prices')
    parser.add_argument('--max-age-hours', type=float, default=96)
    args = parser.parse_args()
    outdated = outdated_sources(json.loads(DATA_FILE.read_text(encoding='utf-8')), args.max_age_hours)
    if outdated:
        print(report(outdated))


if __name__ == '__main__':
    main()
