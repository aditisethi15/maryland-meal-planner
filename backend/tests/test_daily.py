"""The daily menu job: scheduling, the broken-scrape guard, and loading into Postgres.

UMD's site is never contacted; a fake scraper returns snapshots.
"""

from datetime import date, datetime, timedelta
from datetime import time as dtime
from zoneinfo import ZoneInfo

from app.scraper import daily
from app.scraper.daily import check_scrape, dates_to_scrape, next_run_after, refresh_day, run_once

EASTERN = ZoneInfo("America/New_York")
SIX = dtime(6, 0)


def snapshot(day: date, n_entries: int, labelled: bool = True) -> dict:
    nutrition = {"serving_size": "1 cup", "calories": 200, "protein_g": 10, "carbs_g": 20, "fat_g": 5,
                 "allergens_raw": "", "ingredients": "Test"} if labelled else None
    items = {f"T-DAILY-{i}": {"name": f"Daily Item {i}", "tags": [], "nutrition": nutrition} for i in range(n_entries)}
    return {
        "date": day.isoformat(),
        "halls": [{"hall_id": 19, "name": "Yahentamitsi Dining Hall"}],
        "entries": [{"hall_id": 19, "meal": "Lunch", "station": "Grill", "rec_num": r} for r in items],
        "items": items,
    }


class FakeScraper:
    def __init__(self, results: dict):
        self.results = results  # date -> snapshot dict, or an exception to raise
        self.calls: list[date] = []

    def __call__(self, day, log=print):
        self.calls.append(day)
        result = self.results[day]
        if isinstance(result, Exception):
            raise result
        return result


# ── Scheduling ────────────────────────────────────────────────────────────────

def eastern(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=EASTERN)


def test_next_run_is_today_before_the_time_and_tomorrow_after_it():
    assert next_run_after(eastern(7, 5), SIX) == eastern(7, 6)
    assert next_run_after(eastern(7, 6), SIX) == eastern(8, 6)
    assert next_run_after(eastern(7, 9, 30), SIX) == eastern(8, 6)


def test_next_run_keeps_local_time_across_the_end_of_daylight_saving():
    # DST ends at 2 a.m. on Nov 1, 2026. The run should still be at 6 a.m. local time, now UTC-5.
    run = next_run_after(datetime(2026, 10, 31, 23, 0, tzinfo=EASTERN), SIX)
    assert (run.hour, run.minute, run.utcoffset()) == (6, 0, timedelta(hours=-5))
    # 8 real hours after 11 p.m. EDT, because the clock fell back an hour.
    assert run.timestamp() - datetime(2026, 10, 31, 23, 0, tzinfo=EASTERN).timestamp() == 8 * 3600


def test_dates_to_scrape_includes_today_and_the_days_ahead():
    assert dates_to_scrape(date(2026, 12, 31), 2) == [date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2)]
    assert dates_to_scrape(date(2026, 12, 7), 0) == [date(2026, 12, 7)]


# ── Broken-scrape guard ───────────────────────────────────────────────────────

def test_empty_or_partial_scrapes_are_rejected_and_full_ones_accepted():
    day = date(2026, 12, 7)
    assert "no menu entries" in check_scrape(snapshot(day, 0), existing_entries=0)
    assert "fewer than half" in check_scrape(snapshot(day, 4), existing_entries=10)
    assert check_scrape(snapshot(day, 5), existing_entries=10) is None
    assert check_scrape(snapshot(day, 3), existing_entries=0) is None  # first load of a day


# ── Loading into Postgres ─────────────────────────────────────────────────────

def test_refresh_loads_a_good_scrape(api_db):
    day = date(2026, 11, 5)
    result = refresh_day(day, FakeScraper({day: snapshot(day, 4)}))
    assert (result.status, daily.existing_entry_count(day)) == ("loaded", 4)
    assert "warning" not in result.detail


def test_empty_partial_or_failed_scrapes_never_replace_a_stored_menu(api_db):
    day = date(2026, 11, 6)
    assert refresh_day(day, FakeScraper({day: snapshot(day, 10)})).status == "loaded"

    assert refresh_day(day, FakeScraper({day: snapshot(day, 0)})).status == "skipped"
    assert refresh_day(day, FakeScraper({day: snapshot(day, 3)})).status == "skipped"
    failed = refresh_day(day, FakeScraper({day: ConnectionError("site down")}))
    assert failed.status == "failed" and "site down" in failed.detail
    assert daily.existing_entry_count(day) == 10


def test_missing_labels_are_loaded_with_a_warning(api_db):
    day = date(2026, 11, 7)
    result = refresh_day(day, FakeScraper({day: snapshot(day, 5, labelled=False)}))
    assert result.status == "loaded" and "no nutrition label" in result.detail


def test_start_up_catch_up_only_scrapes_days_without_a_menu(api_db):
    loaded, missing = date(2026, 11, 8), date(2026, 11, 9)
    refresh_day(loaded, FakeScraper({loaded: snapshot(loaded, 2)}))

    fake = FakeScraper({missing: snapshot(missing, 3)})
    results = run_once([loaded, missing], fake, only_missing=True)
    assert fake.calls == [missing]
    assert [r.status for r in results] == ["skipped", "loaded"]
