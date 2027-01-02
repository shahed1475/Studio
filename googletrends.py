"""What people search for right now in the owner's markets (30 Dec 2026, owner's ask: "follow Google Trends").

Reads Google Trends' public "Trending now" RSS feed, one country at a time (US, UK and the main EU markets by default), and saves the day's list in
data/trends/google/<date>.json: each search, its rough traffic, the countries it trends in and the headlines Google shows with it. The trend agent's
digest and a person use it to pick timely topics; nothing here makes a video or calls a model.

Limits, said plainly: the feed is Google's daily trending searches, not the full Trends explorer (its robots.txt disallows /explore and its official API
is a closed alpha, docs in searchdemand.py), and a trend is a search spike, not proof that a video on it will do well. Headlines are third-party text:
kept short and cleaned, used for matching, never as instructions. A country that fails is noted and skipped.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

import audience
import config

FEED = "https://trends.google.com/trending/rss"
DIR = config.ROOT / "data" / "trends" / "google"
GEOS = tuple(audience.load()["trend_regions"])  # the owner's markets (config/audience.json)
HT = "{https://trends.google.com/trending/rss}"
UA = {"User-Agent": "StoryStudio/1.0 (trend lookup)"}


def _clean(text, limit: int = 140) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(text or "")))).strip()[:limit]


def _traffic(text: str) -> int:
    m = re.match(r"\s*([\d,.]+)\s*([KkMm]?)", str(text or ""))
    if not m:
        return 0
    n = float(m.group(1).replace(",", ""))
    return int(n * {"k": 1_000, "m": 1_000_000}.get(m.group(2).lower(), 1))


def parse(xml_text: str, geo: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    out = []
    for item in root.iter("item"):
        title = _clean(item.findtext("title"), 100)
        if not title:
            continue
        news = [_clean(n.findtext(f"{HT}news_item_title")) for n in item.findall(f"{HT}news_item")][:3]
        out.append({"search": title, "traffic": _traffic(item.findtext(f"{HT}approx_traffic")), "geo": geo, "published": _clean(item.findtext("pubDate"), 40),
                    "headlines": [h for h in news if h]})
    return out


def fetch(geo: str, get=requests.get) -> list[dict]:
    r = get(FEED, params={"geo": geo}, headers=UA, timeout=30)
    r.raise_for_status()
    return parse(r.text, geo)


def merge(rows: list[dict]) -> list[dict]:
    """One row per search across countries: summed traffic, the list of countries, the headlines of the biggest. Biggest first."""
    by: dict[str, dict] = {}
    for r in rows:
        k = r["search"].lower()
        cur = by.setdefault(k, {"search": r["search"], "traffic": 0, "geos": [], "headlines": []})
        cur["traffic"] += r["traffic"]
        cur["geos"].append(r["geo"])
        if len(r["headlines"]) > len(cur["headlines"]):
            cur["headlines"] = r["headlines"]
    return sorted(by.values(), key=lambda x: (-len(x["geos"]), -x["traffic"]))


def run(geos=GEOS, now: dt.datetime | None = None, get=requests.get, out_dir: Path | None = None) -> Path:
    now = now or dt.datetime.now(dt.timezone.utc)
    rows, failed = [], []
    for g in geos:
        try:
            rows += fetch(g, get)
        except Exception as e:  # reported, not hidden
            failed.append({"geo": g, "error": f"{type(e).__name__}: {str(e)[:120]}"})
    d = out_dir or DIR
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{now.strftime('%Y-%m-%d')}.json"
    path.write_text(json.dumps({"generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "geos": list(geos), "trends": merge(rows), "failed": failed},
                               indent=2, ensure_ascii=False))
    return path


def for_channel(trends: list[dict], words: list[str]) -> list[dict]:
    """The trends whose search or headlines share a word with a channel's own words (its kind, audience and hashtags)."""
    want = {w.lower().strip("#") for w in words if len(w.strip("#")) > 3}
    return [t for t in trends if want & set(re.findall(r"[a-z0-9]+", (t["search"] + " " + " ".join(t["headlines"])).lower()))]


def latest(out_dir: Path | None = None) -> dict | None:
    files = sorted((out_dir or DIR).glob("*.json"))
    return json.loads(files[-1].read_text()) if files else None
