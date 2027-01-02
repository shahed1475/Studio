"""Public-domain films for the movie channel (29 Dec 2026).

Finds films on the Internet Archive, keeps only those that are provably free to re-publish, downloads one, and writes a record in films/<slug>/ that the owner
approves and hands off (`run.py film ...`). It never touches a film that fails the rule, and never strips, hides or alters anything to get past a
platform's copyright matching: a film that a platform claims is the owner's call (dispute with the saved proof, or drop it).

The rule (US law, which is what YouTube, Facebook, Instagram and TikTok act on for a US-published film):
- the Internet Archive item carries a public-domain mark or CC0 as its licence, AND
- its year is at least 96 years ago (US works published in 1930 became public domain on 1 Jan 2026; each new year adds one more year).
Both have to hold: an uploader's licence field alone is a claim, and an old year alone says nothing about a later restoration or a new soundtrack.
The proof (item address, licence address, year, the metadata as read) is saved in the record's `pd_proof`.
"""
from __future__ import annotations

import datetime as dt
import html
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

import config

FILMS = config.ROOT / "films"
SEARCH = "https://archive.org/advancedsearch.php"
META = "https://archive.org/metadata/"
DOWNLOAD = "https://archive.org/download/"
PD_LICENCE = re.compile(r"creativecommons\.org/(publicdomain/(mark|zero)/|licenses/publicdomain)", re.I)
TS = "%Y-%m-%dT%H:%M:%SZ"


class NotFree(Exception):
    """The film does not pass the public-domain rule."""


def _get(url: str, timeout: int = 60):
    import requests

    r = requests.get(url, timeout=timeout, headers={"User-Agent": "studio-pdfilms/1.0"})
    r.raise_for_status()
    return r


def pd_cutoff_year(today: dt.date | None = None) -> int:
    """The newest publication year that is public domain in the US today."""
    return (today or dt.date.today()).year - 96


def _year(meta: dict) -> int | None:
    for key in ("year", "date"):
        m = re.search(r"\b(18|19|20)\d{2}\b", str(meta.get(key, "")))
        if m:
            return int(m.group(0))
    return None


def verdict(meta: dict, today: dt.date | None = None) -> tuple[bool, str]:
    """(free, why) for one item's metadata."""
    lic = str(meta.get("licenseurl", ""))
    year = _year(meta)
    if not PD_LICENCE.search(lic):
        return False, f"its licence is not a public-domain mark or CC0 ({lic or 'none given'})"
    if year is None:
        return False, "it has no year, so its US public-domain status cannot be shown"
    if year > pd_cutoff_year(today):
        return False, f"it is from {year}; only films from {pd_cutoff_year(today)} or earlier are public domain in the US today"
    return True, f"public-domain mark and published {year} (US cutoff {pd_cutoff_year(today)})"


def search(query: str, rows: int = 10, get=_get, today: dt.date | None = None) -> list[dict]:
    """Feature films matching the words, each with its verdict. Only items that pass are returned first."""
    q = f"({query}) AND collection:(feature_films OR silent_films) AND mediatype:movies"
    url = (f"{SEARCH}?q={quote(q)}&fl[]=identifier&fl[]=title&fl[]=year&fl[]=date&fl[]=licenseurl&fl[]=downloads"
           f"&sort[]=downloads+desc&rows={int(rows)}&output=json")
    docs = get(url).json().get("response", {}).get("docs", [])
    out = []
    for d in docs:
        ok, why = verdict(d, today)
        out.append({"identifier": d.get("identifier"), "title": d.get("title"), "year": _year(d), "free": ok, "why": why})
    return sorted(out, key=lambda r: not r["free"])


def _best_file(files: list[dict]) -> dict | None:
    """The best playable MP4: an original MP4 if there is one, else the h.264 derivative, else any MP4; the largest of the kind."""
    mp4 = [f for f in files if str(f.get("name", "")).lower().endswith(".mp4")]
    for test in (lambda f: f.get("source") == "original", lambda f: "h.264" in str(f.get("format", "")).lower(), lambda f: True):
        pick = [f for f in mp4 if test(f)]
        if pick:
            return max(pick, key=lambda f: int(f.get("size") or 0))
    return None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "film"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def make(identifier: str, get=_get, today: dt.date | None = None, now: dt.datetime | None = None, download=None) -> Path:
    """Check, download and record one film. Raises NotFree when it fails the rule (nothing is downloaded then)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if not re.fullmatch(r"[A-Za-z0-9._-]+", identifier or ""):
        raise ValueError("not an Internet Archive identifier")
    data = get(META + identifier).json()
    meta = data.get("metadata") or {}
    ok, why = verdict(meta, today)
    if not ok:
        raise NotFree(f"{identifier}: {why}")
    f = _best_file(data.get("files") or [])
    if not f:
        raise NotFree(f"{identifier}: no MP4 file to use")
    title = _clean(str(meta.get("title", identifier)))
    year = _year(meta)
    folder = FILMS / f"{_slug(title)}-{year}"
    if (folder / "meta.json").exists():
        raise FileExistsError(f"{folder.name} is already saved in films/; hand it off with: python run.py film export {folder.name}")
    folder.mkdir(parents=True, exist_ok=True)
    url = f"{DOWNLOAD}{identifier}/{quote(f['name'])}"
    (download or _download)(url, folder / "video.mp4")
    item_url = f"https://archive.org/details/{identifier}"
    description = (f"{title} ({year}). {_clean(str(meta.get('description', '')))[:1500]}\n\n"
                   f"This film was published in {year} and is in the public domain in the United States. Source: Internet Archive, {item_url} "
                   f"(licence: {meta.get('licenseurl')}).").strip()
    record = {
        "title": f"{title} ({year}) | Full Movie", "description": description, "tags": ["classic movie", "public domain", "full movie", str(year)],
        "format": "film", "channel": "movie", "approved": False, "source": "internet_archive",
        "assets": [{"url": item_url, "file": url, "licence": "public_domain", "credit": f"Internet Archive: {identifier}", "date": now.strftime(TS)}],
        "pd_proof": {"item": item_url, "licenseurl": meta.get("licenseurl"), "year": year, "rule": why, "checked_at": now.strftime(TS),
                     "metadata": {k: meta.get(k) for k in ("title", "date", "year", "licenseurl", "rights", "creator", "collection")}},
    }
    _thumbnail(folder / "video.mp4", folder / "thumbnail.jpg")
    if (folder / "thumbnail.jpg").exists():
        record["thumbnail"] = "thumbnail.jpg"
    import records

    records.create(folder, record)
    return folder


def _download(url: str, dest: Path) -> None:
    import requests

    part = dest.with_suffix(".part")
    with requests.get(url, stream=True, timeout=120, headers={"User-Agent": "studio-pdfilms/1.0"}) as r:
        r.raise_for_status()
        with part.open("wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
    part.rename(dest)


def _thumbnail(video: Path, out: Path) -> None:
    """A frame from a tenth of the way in, 1280 wide. Best effort: a film without one is still handed off."""
    try:
        secs = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                                    capture_output=True, text=True, timeout=60).stdout.strip() or 0)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(max(1.0, secs / 10)), "-i", str(video), "-frames:v", "1", "-vf", "scale=1280:-2", str(out)],
                       capture_output=True, timeout=120)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass


def approve_and_export(slug: str, now: dt.datetime | None = None) -> Path:
    """The owner's command: mark the film approved and write its hand-off package."""
    import handoff
    import records

    folder = FILMS / slug
    if not (folder / "meta.json").exists():
        raise FileNotFoundError(f"no film record {slug} in films/")
    records.merge(folder, {"approved": True, "approved_by": "you"})
    return handoff.export(folder, now)
