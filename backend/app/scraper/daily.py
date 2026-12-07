"""Keep upcoming menus current by scraping UMD on a daily schedule.

    python -m app.scraper.daily                  # run forever (the `scraper` compose service)
    python -m app.scraper.daily --once           # refresh once and exit (for cron or a manual run)
    python -m app.scraper.daily --once --date 2026-12-07 --days-ahead 0

Each run scrapes today plus SCRAPE_DAYS_AHEAD days, in dining-hall time, and loads
them straight into Postgres. Loading a day replaces that day's menu, so a scrape
that looks broken (no entries, or far fewer than are already stored) is skipped
instead of wiping good data.
"""

from __future__ import annotations

import argparse
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as dtime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.config import get_settings
from app.db import SessionLocal
from app.models import MenuEntry
from app.scraper.ingest import load_snapshot
from app.scraper.umd import scrape_day

log = logging.getLogger("app.scraper.daily")

# A scrape with fewer entries than this share of what is already stored for that day is
# treated as partial (a hall page failed to parse, or the site changed) and not loaded.
MIN_SHARE_OF_EXISTING = 0.5
# Warn when more than this share of the day's items came back without a nutrition label.
MAX_MISSING_LABEL_SHARE = 0.2

Scraper = Callable[..., dict]


@dataclass
class DayResult:
    day: date
    status: str  # "loaded" | "skipped" | "failed"
    detail: str


def dates_to_scrape(today: date, days_ahead: int) -> list[date]:
    return [today + timedelta(days=i) for i in range(days_ahead + 1)]


def next_run_after(now: datetime, at: dtime) -> datetime:
    """The next wall-clock time `at` after `now`, in now's time zone."""
    candidate = now.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
    if candidate <= now:
        # Adding a day to an aware datetime keeps the wall-clock time, so DST changes are handled.
        candidate += timedelta(days=1)
    return candidate


def check_scrape(snapshot: dict, existing_entries: int) -> str | None:
    """Why this scrape should not be loaded, or None if it looks complete."""
    new = len(snapshot["entries"])
    if new == 0:
        return "no menu entries (the menu may not be posted yet, or the page could not be read)"
    if existing_entries and new < existing_entries * MIN_SHARE_OF_EXISTING:
        return f"only {new} entries, fewer than half of the {existing_entries} already stored"
    return None


def existing_entry_count(day: date) -> int:
    with SessionLocal() as session:
        return session.scalar(select(func.count()).select_from(MenuEntry).where(MenuEntry.date == day)) or 0


def refresh_day(day: date, scrape: Scraper = scrape_day) -> DayResult:
    """Scrape one day and load it, unless the scrape looks broken."""
    try:
        snapshot = scrape(day, log=log.info)
    except Exception as exc:  # network, HTTP and parsing errors
        return DayResult(day, "failed", f"scrape failed: {exc}")

    try:
        reason = check_scrape(snapshot, existing_entry_count(day))
        if reason:
            return DayResult(day, "skipped", reason)
        with SessionLocal() as session:
            counts = load_snapshot(session, snapshot)
    except Exception as exc:  # database unavailable, schema not migrated yet
        return DayResult(day, "failed", f"could not load into the database: {exc}")

    detail = f"{counts['items']} items, {counts['entries']} entries"
    items = snapshot["items"]
    missing = sum(1 for item in items.values() if not item.get("nutrition"))
    if items and missing / len(items) > MAX_MISSING_LABEL_SHARE:
        detail += f"; warning: {missing} items have no nutrition label, so the planner can't use them"
    return DayResult(day, "loaded", detail)


def run_once(
    days: list[date], scrape: Scraper = scrape_day, only_missing: bool = False
) -> list[DayResult]:
    results = []
    for day in days:
        if only_missing:
            try:
                if existing_entry_count(day):
                    results.append(DayResult(day, "skipped", "already loaded"))
                    continue
            except Exception as exc:
                results.append(DayResult(day, "failed", f"could not read the database: {exc}"))
                continue
        result = refresh_day(day, scrape)
        level = logging.WARNING if result.status == "failed" else logging.INFO
        log.log(level, "%s: %s (%s)", day.isoformat(), result.status, result.detail)
        results.append(result)
    return results


def wait_for_database(timeout_s: float = 300, interval_s: float = 5) -> None:
    """Wait until the menu tables exist; the backend runs the migrations when it starts."""
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            existing_entry_count(date.today())
            return
        except Exception as exc:
            if time.monotonic() > deadline:
                raise RuntimeError("The database is not ready; is the backend running its migrations?") from exc
            log.info("waiting for the database...")
            time.sleep(interval_s)


def _sleep_until(target: datetime) -> None:
    # Compare timestamps, not aware datetimes, so a DST change doesn't shift the wait by an hour.
    time.sleep(max(0.0, target.timestamp() - time.time()))


def serve() -> None:
    settings = get_settings()
    tz = ZoneInfo(settings.scrape_timezone)
    at = dtime.fromisoformat(settings.scrape_time)
    days_ahead = settings.scrape_days_ahead

    wait_for_database()
    # Catch up on start: fill in any upcoming day that has no menu yet.
    log.info("start-up check for missing upcoming menus")
    run_once(dates_to_scrape(datetime.now(tz).date(), days_ahead), only_missing=True)

    pending: list[date] = []
    retries_left = 0
    while True:
        now = datetime.now(tz)
        target = next_run_after(now, at)
        retrying = bool(pending) and retries_left > 0
        if retrying:
            target = min(target, now + timedelta(minutes=settings.scrape_retry_minutes))
        log.info("next run at %s", target.isoformat(timespec="minutes"))
        _sleep_until(target)

        if retrying and datetime.now(tz) < next_run_after(now, at):
            days, retries_left = pending, retries_left - 1
        else:
            days, retries_left = dates_to_scrape(datetime.now(tz).date(), days_ahead), settings.scrape_max_retries
        results = run_once(days)
        pending = [r.day for r in results if r.status != "loaded"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--once", action="store_true", help="refresh once and exit")
    parser.add_argument("--date", type=date.fromisoformat, help="first day to scrape (default: today)")
    parser.add_argument("--days-ahead", type=int, help="extra days after the first (default: SCRAPE_DAYS_AHEAD)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # One line per HTTP request (~600 per day) would bury the results; failed labels are still logged.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if not args.once:
        serve()
        return 0
    settings = get_settings()
    start = args.date or datetime.now(ZoneInfo(settings.scrape_timezone)).date()
    days_ahead = settings.scrape_days_ahead if args.days_ahead is None else args.days_ahead
    results = run_once(dates_to_scrape(start, days_ahead))
    return 1 if any(r.status == "failed" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
