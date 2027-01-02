"""Who the videos are for (config/audience.json): the words for the writer, the country a search asks for, and the clock posting times are set on."""
import datetime as dt
import json
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

FILE = Path(__file__).resolve().parent / "config" / "audience.json"


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


def zone() -> str:
    """The clock the posting times are set on."""
    return load()["clocks"][0]["zone"]


def region(now: dt.datetime | None = None) -> str:
    """The country a YouTube search asks for. The main one every other day, the others in turn between: every market is looked at, and the daily quota stays the same."""
    day = (now or dt.datetime.now(dt.timezone.utc)).date().toordinal()
    others = [r for r in load()["search_regions"] if r != load()["main"]]
    return load()["main"] if day % 2 == 0 or not others else others[day // 2 % len(others)]


def clocks(at: dt.datetime) -> str:
    """One moment on every viewer's clock: "US Sun 10:00 · UK Sun 15:00 · Europe Sun 16:00"."""
    return " · ".join(f"{c['name']} {at.astimezone(ZoneInfo(c['zone'])):%a %H:%M}" for c in load()["clocks"])


def for_writer() -> str:
    """The audience in one or two lines, for a prompt."""
    return f"{load()['who']}. {load()['writing']}"
