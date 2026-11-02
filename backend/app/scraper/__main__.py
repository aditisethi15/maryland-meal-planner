"""Scrape a day of UMD menus into a JSON snapshot.

    python -m app.scraper 2026-10-27 [--out data/snapshots]
"""

import argparse
import json
from datetime import date
from pathlib import Path

from app.scraper.umd import scrape_day


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("day", nargs="?", default=date.today().isoformat())
    parser.add_argument("--out", default="data/snapshots")
    args = parser.parse_args()

    day = date.fromisoformat(args.day)
    snapshot = scrape_day(day)
    out = Path(args.out) / f"{day.isoformat()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snapshot, indent=1, sort_keys=True))
    print(f"wrote {out} ({len(snapshot['items'])} items, {len(snapshot['entries'])} entries)")


if __name__ == "__main__":
    main()
