"""Hand finished videos to the owner's own publishing platform (29 Dec 2026, the owner's order).

The studio no longer sends anything to YouTube or any other site. When a video is approved and has passed its final check, Autopilot
copies it into `handoff/<channel>/<publish time>_<slug>/` with everything a publisher needs:

    video.mp4        the finished video
    thumbnail.jpg    the 16:9 thumbnail, when the video has one
    cover.jpg        the vertical 9:16 cover of a Short, when it has one
    captions.srt     the captions, when the video has them
    post.json        title, description (with the licence credits the footage needs), tags, format, publish time, AI-narration note

The owner's platform reads that folder and posts. posting.py can also copy a package into the owner's own scheduler, once they switch it on. A package is written once per video:
`exported_at` and `exported_to` go into the record, and a second export refuses unless `force=True`.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from pathlib import Path

import config
import records

SCHEMA_VERSION = 1  # docs/HANDOFF.md: bumped when a field of post.json or index.json changes meaning
HANDOFF = config.ROOT / "handoff"
TS = "%Y-%m-%dT%H:%M:%SZ"
FILES = (("video.mp4", "video.mp4"), ("captions.srt", "captions.srt"))


class NotReady(Exception):
    """The video cannot be handed off yet (not approved, on hold, no video file)."""


def _package_name(slug: str, publish_at: str | None) -> str:
    when = (publish_at or "unscheduled").replace(":", "").replace("-", "")
    return f"{when}_{slug}"


def post_data(folder: Path, meta: dict) -> dict:
    """The words a publisher needs, exactly as YouTube used to receive them (credits and the AI note included)."""
    import compliance

    try:
        description = compliance.final_description(meta)
    except Exception:  # a niche file that cannot be read must not lose the package: the plain description still carries the record's text
        description = str(meta.get("description", ""))
    import channelconfig

    profile = channelconfig.for_meta(meta)
    return {
        "slug": folder.name,
        "title": str(meta.get("title", "")),
        "description": description,
        "tags": [str(t) for t in meta.get("tags", [])],
        "format": meta["format"] if meta.get("format") in ("film", "episode") else records.format_of(meta, folder.name),
        "kind": meta.get("kind"),
        "channel": meta.get("channel") or channelconfig.default_id(),
        "channel_name": (profile or {}).get("name", ""),
        "platforms": channelconfig.platforms(profile),  # where the owner's platform posts it, with each platform's account label and hashtags
        "publish_at": meta.get("publish_at"),
        "made_with_ai": True,  # honest synthetic-media disclosure: every platform asks for it
        "credits": meta.get("credits") or [],
    }


def export(folder: Path, now: dt.datetime | None = None, force: bool = False, dest: Path | None = None) -> Path:
    """Write the package for one approved video and return its folder."""
    now = now or dt.datetime.now(dt.timezone.utc)
    meta = json.loads((folder / "meta.json").read_text())
    if not meta.get("approved"):
        raise NotReady(f"{folder.name} is not approved")
    if meta.get("hold"):
        raise NotReady(f"{folder.name} is on hold")
    if not (folder / "video.mp4").exists():
        raise NotReady(f"{folder.name} has no video.mp4")
    if meta.get("exported_at") and not force:
        return Path(meta.get("exported_to") or "")
    import channelconfig

    base = (dest or HANDOFF) / str(meta.get("channel") or channelconfig.default_id())  # one folder per channel
    out = base / _package_name(folder.name, meta.get("publish_at"))
    tmp = base / f".{out.name}.part"  # written aside, then renamed: a publisher never sees half a package
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    for src, name in FILES:
        if (folder / src).exists():
            shutil.copy2(folder / src, tmp / name)
    for key, name in (("thumbnail", "thumbnail.jpg"), ("cover", "cover.jpg")):
        if meta.get(key) and (folder / meta[key]).exists():
            shutil.copy2(folder / meta[key], tmp / name)
    post = post_data(folder, meta)
    try:
        import platforms

        post["platforms"] = platforms.plan(post, tmp / "video.mp4")  # per platform: does it fit, and its caption cut to size
    except (OSError, ValueError, KeyError):
        pass  # an unreadable limits file must not stop the hand-off: the plain platform list stays
    (tmp / "post.json").write_text(json.dumps(post, indent=2, ensure_ascii=False))
    for old in {out, Path(meta.get("exported_to") or out)}:  # a second hand-off of a video remembers where the first one was already sent (posting.py)
        if (old / "posted.json").is_file():
            shutil.copy2(old / "posted.json", tmp / "posted.json")
    if out.exists():
        shutil.rmtree(out)
    tmp.rename(out)
    records.merge(folder, {"exported_at": now.strftime(TS), "exported_to": str(out)})
    write_index(dest or HANDOFF)
    notify(out, post)
    if dest is None:  # the real hand-off folder only
        import posting

        posting.after_handoff(out)  # into the owner's own scheduler, when they have switched it on
    return out


def write_index(base: Path | None = None) -> Path:
    """handoff/index.json: every package, newest publish time last, so a scheduler reads one file instead of walking the folders."""
    import checkpoint

    base = base or HANDOFF
    rows = []
    for p in sorted(base.glob("*/*/post.json")):
        if p.parent.name.startswith("."):
            continue
        try:
            post = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        rows.append({"package": str(p.parent.relative_to(base)), "channel": post.get("channel"), "slug": post.get("slug"), "title": post.get("title"),
                     "format": post.get("format"), "publish_at": post.get("publish_at"),
                     "files": sorted(f.name for f in p.parent.iterdir() if f.is_file()),
                     "platforms": [{"platform": x.get("platform"), "fits": x.get("fits")} for x in post.get("platforms", [])]})
    rows.sort(key=lambda r: r["publish_at"] or "9999")
    path = base / "index.json"
    checkpoint.write_text_atomic(path, json.dumps({"version": SCHEMA_VERSION, "packages": rows}, indent=2, ensure_ascii=False))
    return path


def notify(package: Path, post: dict, post_fn=None, env=None) -> dict | None:
    """Tell the owner's scheduler that a package is ready, when STUDIO_HANDOFF_WEBHOOK names its address. Signed with STUDIO_HANDOFF_SECRET when set
    (header X-Studio-Signature: sha256=<hex HMAC of the body>). Never blocks the hand-off: a failure is logged and the package is still in the folder."""
    import hashlib
    import hmac
    import os

    env = env if env is not None else os.environ
    url = (env.get("STUDIO_HANDOFF_WEBHOOK") or "").strip()
    if not url:
        return None
    if not re.match(r"^(https://|http://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?/)", url):
        return {"ok": False, "error": "STUDIO_HANDOFF_WEBHOOK must be https, or http on this computer"}
    body = json.dumps({"event": "package.ready", "version": SCHEMA_VERSION, "package": str(package), "post": post}, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json"}
    secret = env.get("STUDIO_HANDOFF_SECRET") or ""
    if secret:
        headers["X-Studio-Signature"] = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    try:
        if post_fn is None:
            import requests

            post_fn = requests.post
        r = post_fn(url, data=body, headers=headers, timeout=15)
        ok = 200 <= getattr(r, "status_code", 0) < 300
        return {"ok": ok, "status": getattr(r, "status_code", None)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}"}


def exported_today(out_dir: Path, now: dt.datetime) -> int:
    """Packages handed off on this UTC day (shown on the dashboard; publishing pace is the owner's platform's job)."""
    day = now.astimezone(dt.timezone.utc).strftime("%Y-%m-%d")
    n = 0
    for m in out_dir.glob("*/meta.json"):
        try:
            if str(json.loads(m.read_text()).get("exported_at", "")).startswith(day):
                n += 1
        except (OSError, ValueError):
            continue
    return n
