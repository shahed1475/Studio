"""The download agent (29 Dec 2026, owner's ask: "download anything based on its need and task", without the owner doing anything).

A task in plain words, such as "8 clips of northern lights", "12 photos of Roman coins" or "the film The General", becomes a folder in library/ with the files,
a manifest (address, licence, credit, hash and date of every file) and credits.txt ready to paste into a description. No model is asked: the task is read
by fixed rules, so it costs nothing.

Where it looks: the free libraries the studio already trusts, through their own search systems, not a browser (faster, and it does not break when a page
changes): Wikimedia Commons, NASA, Pixabay (with a key), Openverse and the museums for pictures, and public-domain films on the Internet Archive (pdfilms.py).
Every file must pass the studio's licence check (licences.py: public domain, CC0, CC BY, CC BY-SA, NASA, Pixabay; never non-commercial, no-derivatives,
all rights reserved or "fair use") before it is downloaded.

What it refuses, whatever the task says: videos from YouTube, TikTok, Instagram, Facebook, X or streaming services, and any address it is given to copy
from. Those belong to other people; downloading them breaks the platforms' terms (YouTube's forbids it) and re-posting them earns copyright strikes.
Nothing here hides, changes or strips anything to get past a platform's copyright matching.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path

import requests

import config

LIBRARY = config.ROOT / "library"
TS = "%Y-%m-%dT%H:%M:%SZ"
MAX_ITEMS = 30
REFUSED_HOSTS = re.compile(r"(youtube\.com|youtu\.be|tiktok\.com|instagram\.com|facebook\.com|fb\.watch|twitter\.com|\bx\.com|netflix\.com|primevideo\.com|"
                           r"disneyplus\.com|hulu\.com|hbomax\.com|max\.com|dailymotion\.com|vimeo\.com|twitch\.tv|snapchat\.com)", re.I)
URL = re.compile(r"https?://\S+", re.I)
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
           "fifteen": 15, "twenty": 20, "thirty": 30, "dozen": 12}
FILLER = {"a", "an", "the", "of", "about", "for", "on", "some", "me", "get", "find", "download", "fetch", "please", "free", "copyright", "royalty", "no", "without",
          "clip", "clips", "video", "videos", "footage", "shot", "shots", "b-roll", "broll", "photo", "photos", "picture", "pictures", "image", "images", "film", "films",
          "movie", "movies", "full", "vertical", "portrait", "horizontal", "landscape", "hd", "4k", "and", "with", "from", "some", "few", "in"}
IMAGE_WORDS = re.compile(r"\b(photos?|pictures?|images?|stills?|paintings?|illustrations?)\b", re.I)
FILM_WORDS = re.compile(r"\b(films?|movies?|feature|silent film|cartoon serial)\b", re.I)
IMAGE_SOURCES = ("commons", "openverse", "nasa", "met", "aic", "cleveland", "smithsonian", "pixabay")


class Refused(ValueError):
    """The task asks for something the agent never downloads."""


def plan(task: str) -> dict:
    """What the task asks for: kind (video, image or film), how many, the search words and any wanted shape. Fixed rules, no model."""
    text = " ".join(str(task or "").split())
    if not text:
        raise ValueError("an empty task")
    if URL.search(text):
        if REFUSED_HOSTS.search(text):
            raise Refused("that address is another creator's or a streaming service's video. Downloading it breaks the platform's terms and "
                          "re-posting it earns copyright strikes, so the agent never fetches it. Give it a subject instead, like '8 clips of northern lights'.")
        raise Refused("the agent searches the free libraries by subject; it does not fetch an address it is given. Describe what you need instead.")
    low = text.lower()
    count = None
    m = re.search(r"\b(\d{1,3})\b", low)
    if m:
        count = int(m.group(1))
    else:
        for word, n in NUMBERS.items():
            if re.search(rf"\b{word}\b", low):
                count = n
                break
    kind = "film" if FILM_WORDS.search(low) else "image" if IMAGE_WORDS.search(low) else "video"
    shape = "vertical" if re.search(r"\b(vertical|portrait|9:16|shorts?|reels?|tiktok)\b", low) else "horizontal" if re.search(r"\b(horizontal|landscape|16:9)\b", low) else None
    words = [w for w in re.findall(r"[a-z0-9'-]+", re.sub(r"\b\d{1,3}\b", " ", low)) if w not in FILLER and w not in NUMBERS and w not in ("shorts", "short", "reels", "reel", "tiktok")]
    query = " ".join(words).strip()
    if not query:
        raise ValueError("the task names no subject: say what the files should show")
    return {"task": text, "kind": kind, "count": max(1, min(count or (1 if kind == "film" else 6), MAX_ITEMS)), "query": query, "shape": shape}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] or "task"


def _download(url: str, dest: Path, max_bytes: int, get=requests.get, resolve=None) -> str:
    """Stream one public https file to dest (written aside, then renamed), refusing anything over max_bytes. Returns its sha256."""
    import footage_real
    import realmedia

    r = footage_real._open(url, get, resolve or realmedia.default_resolve)
    r.raise_for_status()
    part, h, size = dest.with_name(dest.name + ".part"), hashlib.sha256(), 0
    try:
        with part.open("wb") as fh:
            for chunk in r.iter_content(1 << 16):
                size += len(chunk)
                if size > max_bytes:
                    raise ValueError(f"larger than {max_bytes // 1_000_000} MB")
                h.update(chunk)
                fh.write(chunk)
        part.rename(dest)
    finally:
        part.unlink(missing_ok=True)
    return h.hexdigest()


def _videos(p: dict, search=None) -> list[dict]:
    import footage_real

    found = (search or footage_real.all_candidates)(p["query"], p["query"].split())
    return [{"title": c["title"], "url": c["url"], "page": c.get("page", ""), "licence": c["license"], "credit": footage_real.credit_text(c), "source": c.get("source", "")}
            for c in found if footage_real.licence_ok(c["license"])]


def _images(p: dict, search=None) -> list[dict]:
    import openmedia

    out, seen = [], set()
    for src in IMAGE_SOURCES:
        if not openmedia.key_present(openmedia.SOURCES[src][2]):
            continue
        try:
            hits = (search or openmedia.search)(src, p["query"], "image", 10)
        except Exception:  # a library that fails is skipped, not fatal
            continue
        for h in hits:
            if h.get("accepted") and h.get("url") and h["url"] not in seen:
                seen.add(h["url"])
                out.append({"title": h["title"], "url": h["url"], "page": h.get("page", ""), "licence": h["licence"], "credit": h["credit"], "source": src})
    return out


def run(task: str, now: dt.datetime | None = None, root: Path | None = None, search_videos=None, search_images=None, download=None, films=None) -> Path:
    """Do one task and return its folder in library/. Raises Refused for what it never fetches."""
    now = now or dt.datetime.now(dt.timezone.utc)
    p = plan(task)
    folder = (root or LIBRARY) / f"{now.strftime('%Y%m%d-%H%M')}-{_slug(p['query'])}"
    folder.mkdir(parents=True, exist_ok=True)
    items, skipped = [], []
    if p["kind"] == "film":
        import pdfilms

        pd = films or pdfilms
        for row in [r for r in pd.search(p["query"]) if r["free"]][: p["count"]]:
            try:
                rec = pd.make(row["identifier"])
                items.append({"file": str(rec), "title": row["title"], "page": f"https://archive.org/details/{row['identifier']}", "licence": "public_domain",
                              "credit": f"Internet Archive: {row['identifier']}", "source": "archive", "why": row["why"]})
            except Exception as e:
                skipped.append({"title": row["title"], "why": str(e)[:200]})
    else:
        import footage_real
        import realmedia

        found = _videos(p, search_videos) if p["kind"] == "video" else _images(p, search_images)
        cap = footage_real.MAX_BYTES if p["kind"] == "video" else realmedia.MAX_BYTES
        for i, c in enumerate(found):
            if len(items) >= p["count"]:
                break
            ext = (re.search(r"\.([a-z0-9]{2,4})(?:$|\?)", c["url"].lower()) or [None, "mp4" if p["kind"] == "video" else "jpg"])[1]
            dest = folder / f"{len(items) + 1:02d}-{_slug(c['title'])[:40]}.{ext}"
            try:
                sha = (download or _download)(c["url"], dest, cap)
            except Exception as e:  # one broken file is noted and the next one tried
                skipped.append({"title": c["title"], "why": f"{type(e).__name__}: {str(e)[:150]}"})
                continue
            items.append({**c, "file": dest.name, "sha256": sha, "downloaded_at": now.strftime(TS)})
    manifest = {"task": p["task"], "plan": p, "made_at": now.strftime(TS), "items": items, "skipped": skipped,
                "note": "Every item passed the studio's licence check before it was downloaded. Items with CC BY, CC BY-SA, NASA or Pixabay licences need their credit in the post."}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    (folder / "credits.txt").write_text("Footage and image credits:\n" + "\n".join(f"{it['credit']}" for it in items if it.get("credit")) + "\n")
    return folder
