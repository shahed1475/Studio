"""The audience in one place (config/audience.json): US, UK and Europe."""
import datetime as dt

import audience
import googletrends
import planner
import scheduler


def test_the_posting_times_suit_every_market():
    """Each slot is between 09:00 and 23:00 on every viewer's clock: no video comes out while a market sleeps."""
    now = dt.datetime(2027, 1, 3, tzinfo=dt.timezone.utc)
    for slots in (scheduler.SLOTS_DEFAULT, scheduler.SHORT_SLOTS_DEFAULT):
        times = planner.slot_times(slots, now, days=9)
        assert times
        for at in times:
            for c in audience.load()["clocks"]:
                assert 9 <= at.astimezone(audience.ZoneInfo(c["zone"])).hour < 23, (at, c)


def test_every_market_is_searched_and_the_main_one_most_often():
    start = dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
    seen = [audience.region(start + dt.timedelta(days=i)) for i in range(16)]
    assert set(seen) == set(audience.load()["search_regions"]) and seen.count("US") == 8
    assert {"US", "GB", "DE"} <= set(googletrends.GEOS)


def test_a_moment_is_shown_on_every_clock():
    assert audience.clocks(dt.datetime(2027, 1, 3, 15, tzinfo=dt.timezone.utc)) == "US Sun 10:00 · UK Sun 15:00 · Europe Sun 16:00"


def test_the_writer_is_told_who_watches():
    from pathlib import Path

    source = (Path(audience.__file__).parent / "scriptgen.py").read_text(encoding="utf-8")
    assert "US audience" not in source and source.count("audience.for_writer()") == 4
    assert "United Kingdom" in audience.for_writer()
