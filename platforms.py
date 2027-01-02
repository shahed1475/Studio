"""Where a finished video fits and what each platform's post says (29 Dec 2026: one studio, several platforms).

The limits live in config/platforms.json, so the owner edits them without a code change. Nothing here posts anything: it only adds, per platform,
whether the video fits (its shape and length), why not, and a caption cut to that platform's size with that channel's hashtags.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import config

FILE = config.ROOT / "config" / "platforms.json"


def specs() -> dict:
    return json.loads(FILE.read_text())["platforms"]


def probe(video: Path) -> dict | None:
    """Width, height and seconds of a video by ffprobe, or None when it cannot be read (the package is still written, without a fit verdict)."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "json", str(video)],
                             capture_output=True, text=True, timeout=60).stdout
        d = json.loads(out)
        s = d["streams"][0]
        return {"width": int(s["width"]), "height": int(s["height"]), "seconds": float(d["format"]["duration"])}
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        return None


def fit(spec: dict, facts: dict | None) -> tuple[bool | None, str]:
    """(fits, reason). None when the video could not be measured."""
    if not facts:
        return None, "the video could not be measured"
    vertical = facts["height"] > facts["width"]
    limit = spec["vertical_max_s"] if vertical else spec["horizontal_max_s"]
    shape = "vertical" if vertical else "horizontal"
    if not limit:
        return False, f"{spec['label']} does not take {shape} videos here; post the vertical cut (a Short of this video) instead"
    if facts["seconds"] > limit:
        return False, f"{round(facts['seconds'])} s is longer than {spec['label']}'s {limit} s for {shape} videos; post a shorter cut"
    return True, f"{shape}, {round(facts['seconds'])} s"


def caption(spec: dict, title: str, description: str, hashtags: list[str]) -> str:
    """Title, then the description, then hashtags, cut to the platform's size. Credit lines live in the description, so a cut keeps the end
    (credits and the AI note) and shortens the middle."""
    tags = " ".join(hashtags[: spec["hashtags_max"]]) if spec["hashtags_max"] else ""
    head = "" if spec["title_max"] else f"{title}\n\n"  # a platform with a title field gets the title there, not in the caption
    room = spec["caption_max"] - len(head) - (len(tags) + 2 if tags else 0)
    body = description
    if len(body) > room:
        keep_end = body[body.find("\n\nFootage and image credits:"):] if "\n\nFootage and image credits:" in body else ""
        if len(keep_end) > room // 2:
            keep_end = ""
        body = body[: max(0, room - len(keep_end) - 1)].rstrip() + "…" + keep_end
    return (head + body + (f"\n\n{tags}" if tags else ""))[: spec["caption_max"]]


def plan(post: dict, video: Path) -> list[dict]:
    """One entry per platform the channel posts to: fits, why, title and caption ready to paste."""
    facts = probe(video)
    table = specs()
    out = []
    for p in post.get("platforms", []):
        spec = table.get(p["platform"])
        if not spec:
            out.append({**p, "fits": None, "why": "no limits known for this platform: add it to config/platforms.json"})
            continue
        ok, why = fit(spec, facts)
        out.append({**p, "fits": ok, "why": why, "title": post["title"][: spec["title_max"]] if spec["title_max"] else "",
                    "caption": caption(spec, post["title"], post["description"], p.get("hashtags", []))})
    return out
