"""Posts the owner writes (their own video and caption). Only the dashboard writes own.json; socialqueue.tick sends them, and only while posting is on."""
import datetime as dt
import re
import threading
import uuid
from pathlib import Path

import socialaccounts
import socialqueue

MAX_BYTES = 100 * 1024 * 1024  # one upload request to Buffer
AHEAD_MIN = dt.timedelta(hours=3)  # the worker runs one job at a time and a render may take two hours
AHEAD_MAX = dt.timedelta(days=30)
_lock = threading.Lock()


def path(media: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", str(media)):
        raise ValueError("unknown video")
    return socialaccounts.FILE.with_name("media") / f"{media}.mp4"


def save_media(stream, length: int) -> str:
    if not 12 <= length <= MAX_BYTES:
        raise ValueError("the video must be an mp4 of at most 100 MB")
    media = uuid.uuid4().hex
    out = path(media)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(".part")
    left, ok = length, False
    try:
        with open(part, "wb") as f:
            while left and (chunk := stream.read(min(left, 1 << 20))):
                f.write(chunk)
                left -= len(chunk)
        with open(part, "rb") as f:
            ok = not left and f.read(12)[4:8] == b"ftyp"
        if not ok:
            raise ValueError("that is not a whole mp4 video")
        part.rename(out)
    finally:
        part.unlink(missing_ok=True)
    return media


def items() -> list[dict]:
    return socialaccounts._read(socialaccounts.FILE.with_name("own.json"), [])


def _save(rows: list) -> None:
    socialaccounts._write(socialaccounts.FILE.with_name("own.json"), rows)


def add(media: str, caption: str, when: str, channel_ids: list, ai: bool, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    caption = str(caption).strip()
    due = socialqueue._when(when)
    if not path(media).is_file():
        raise ValueError("choose a video first")
    if not 1 <= len(caption) <= socialqueue.MAX_CAPTION:
        raise ValueError(f"the caption must be 1 to {socialqueue.MAX_CAPTION} characters")
    if not due or not now + AHEAD_MIN <= due <= now + AHEAD_MAX:
        raise ValueError("pick a time between 3 hours and 30 days from now")
    ticked = {c["id"] for _a, c in socialqueue._channels()}
    if not channel_ids or not set(channel_ids) <= ticked:
        raise ValueError("pick at least one ticked channel")
    with _lock:
        rows = items()
        q = socialqueue.load()
        used = {(c, r["caption"]) for r in rows for c in r["channels"] if not socialqueue.dead(q.get(f"own-{r['id']}|{c}"))}
        used |= {(r["channel_id"], r["caption"]) for r in q.values() if not socialqueue.dead(r)}
        if any((c, caption) in used for c in channel_ids):
            raise ValueError("a post with this caption already exists on that channel; change the caption")
        item = {"id": uuid.uuid4().hex[:12], "media": media, "caption": caption, "due": socialqueue._iso(due), "channels": list(dict.fromkeys(channel_ids)),
                "ai": bool(ai)}
        _save(rows + [item])
    return item


def cancel(item_id: str) -> list[str]:
    """Stops what has not been handed to Buffer yet. Returns the platforms where it is (or may be) there already: it is deleted in Buffer."""
    with _lock:
        rows = items()
        gone = [r for r in rows if r["id"] == item_id]
        if not gone:
            raise ValueError("unknown post")
        _save([r for r in rows if r["id"] != item_id])
    q = socialqueue.load()
    there = sorted({r["platform"] for r in q.values() if r["slug"] == f"own-{item_id}" and r["state"] in ("sending", "scheduled", "unknown", "sent")})
    if not there:
        path(gone[0]["media"]).unlink(missing_ok=True)
    return there


def clean(q: dict, channel_ids: set, now: dt.datetime) -> None:
    """Remove uploaded copies no waiting or open post needs, a day after they arrived (so a fresh upload is never taken)."""
    needed = set()
    for item in items():
        for cid in item["channels"]:
            rec = q.get(f"own-{item['id']}|{cid}")
            if cid in channel_ids and (not rec or rec["state"] == "sending" or (rec["state"] == "failed" and rec["tries"] < socialqueue.MAX_TRIES)):
                needed.add(item["media"])
    folder = socialaccounts.FILE.with_name("media")
    for f in folder.iterdir() if folder.is_dir() else []:
        if f.stem not in needed and f.suffix in (".mp4", ".part") and f.stat().st_mtime < (now - dt.timedelta(days=1)).timestamp():
            f.unlink(missing_ok=True)
