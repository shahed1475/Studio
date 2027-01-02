"""Automation per channel (2 Jan 2027, the owner's order: "create automation that makes videos depending on each channel's topics").

Autopilot runs the studio's main channel. This module gives every other channel profile (config/channels/) its own share of the same Autopilot: its own topics, pace,
publish times, limits and voice. Nothing is made twice as a new engine: autopilot.plan_all calls the ordinary planner once per channel, with that channel's videos and
settings, and `acting_for` points the ordinary makers at the channel's topics and subject while they work.

Rules it keeps:
- Every channel is off until the owner switches it on, and it runs only while Autopilot itself is on.
- One new channel video per pass, for the channel that has waited longest, and only when the main channel made nothing in that pass: one PC, one day of free requests.
- A channel whose profile says $0 a day makes nothing new unless the whole studio is locked to $0 (freesetup.py).
- A channel whose profile says human_approval makes videos on hold: they wait for the owner. Three unfinished or waiting videos stop new ones.

Settings: data/channel_auto.json {channel: {"on", "short", "doc"}} (videos a week). Topics: data/channels/<id>/topics.json, the same kind of file as topics.json."""
from __future__ import annotations

import contextlib
import json
from pathlib import Path

import channelconfig
import config

MAX_WAITING = 3
FORMATS = {"short": "short_slots", "doc": "slots"}


def _file() -> Path:
    return config.ROOT / "data" / "channel_auto.json"


def topics_file(channel: str) -> Path:
    return config.ROOT / "data" / "channels" / channel / "topics.json"


def _load() -> dict:
    try:
        d = json.loads(_file().read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def most(profile: dict, cfg: dict) -> dict:
    """The most videos a week each format may be set to: 0 for a format the channel does not make, and for a profile with no kind (its own way of working is made by hand)."""
    import governor

    formats, limit = profile.get("formats", ["doc", "short"]), profile["limits"]["videos_per_week"]
    return {f: min(len(cfg[slots]), governor.BASE[f], limit) if f in formats and profile.get("kind") else 0 for f, slots in FORMATS.items()}


def active() -> dict[str, dict]:
    """{channel id: its settings} for the channels that are switched on, never the main one. A profile that cannot be read is left out."""
    out = {}
    for cid, s in _load().items():
        if isinstance(s, dict) and s.get("on") and cid != channelconfig.default_id():
            try:
                out[cid] = {**s, "profile": channelconfig.load(cid)}
            except channelconfig.ChannelConfigError:
                continue
    return out


def group(meta: dict, on=None) -> str:
    """The switched-on channel a video record belongs to, or "" for the main plan (which also looks after videos of channels that are off)."""
    cid = str(meta.get("channel") or "")
    return cid if cid in (active() if on is None else on) else ""


def _share(slots: list, n: int) -> list:
    """n of the week's publish times, spread evenly."""
    return [slots[i * len(slots) // n] for i in range(n)] if n > 0 else []


def config_for(cid: str, s: dict, cfg: dict, metas: list[dict], now) -> dict:
    """Autopilot's settings as this channel sees them."""
    import governor

    top = most(s["profile"], cfg)
    want = {f: max(0, min(int(s.get(f, 0)), top[f])) for f in FORMATS}
    return {**cfg, "channel": cid, "slots": _share(cfg["slots"], want["doc"]), "short_slots": _share(cfg["short_slots"], want["short"]), "shorts": want["short"] > 0,
            "news_videos": False, "weekly": {**(cfg.get("weekly") or {}), "enabled": False}, "max_videos_per_week": s["profile"]["limits"]["videos_per_week"],
            "make_videos": cfg["make_videos"] and not why_not(cid, s, metas),
            **({"_caps": governor.caps([(None, m) for m in metas], now, want)} if "_caps" in cfg else {})}


def why_not(cid: str, s: dict, metas: list[dict]) -> str:
    """Why this channel makes nothing new now, in plain words, or ""."""
    import llm

    if s["profile"]["limits"]["daily_budget_usd"] == 0 and not llm.zero_dollar():
        return "This channel may spend $0. Switch the studio to $0 in Settings first."
    waiting = sum(1 for m in metas if not m.get("exported_at") and not m.get("video_id"))
    if waiting >= MAX_WAITING:
        return f"{waiting} of its videos are waiting. Approve or remove one and it goes on."
    return ""


def queue(cid: str) -> list[str]:
    try:
        d = json.loads(topics_file(cid).read_text())
        return [t for t in d if isinstance(t, str)] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


@contextlib.contextmanager
def acting_for(cid: str):
    """Everything inside works for this channel: config.niche() is the channel's subject and the topic queue is the channel's own. "" is the main channel: nothing changes.
    Used only in the one process that holds the Autopilot lock."""
    if not cid:
        yield
        return
    prof = channelconfig.load(cid)
    f = topics_file(cid)
    f.parent.mkdir(parents=True, exist_ok=True)
    old = config.TOPICS_FILE, config.NICHE
    config.TOPICS_FILE, config.NICHE = f, channelconfig.niche(prof)
    try:
        yield
    finally:
        config.TOPICS_FILE, config.NICHE = old


def other_channels_topic(topic: str) -> bool:
    """A half-written film whose topic waits in another channel's queue is not this channel's to finish."""
    return any(topic in queue(cid) for cid in active() if topics_file(cid) != config.TOPICS_FILE)


def extras(cfg: dict, fmt: str) -> dict:
    """What a new video's record gets from its channel: the channel id, its look, and the hold of a channel that waits for the owner. {} for the main channel."""
    if not cfg.get("channel"):
        return {}
    import run

    return run.channel_options(cfg["channel"], fmt)


def save(cid: str, raw: dict, cfg: dict) -> None:
    import filelock

    if cid == channelconfig.default_id():
        raise ValueError("the main channel is run by Autopilot's own settings")
    prof = channelconfig.load(cid)
    top, new = most(prof, cfg), {}
    for f in FORMATS:
        if f in raw:
            n = raw[f]
            if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n <= top[f]:
                raise ValueError(f"choose 0 to {top[f]} a week")
            new[f] = n
    if "on" in raw:
        new["on"] = bool(raw["on"])
    _file().parent.mkdir(parents=True, exist_ok=True)
    with filelock.locked(_file()):
        d = _load()
        row = {"on": False, "short": min(3, top["short"]), "doc": 0, **(d.get(cid) or {}), **new}
        if row["on"] and not (row["short"] or row["doc"]):
            raise ValueError("choose how many videos a week first")
        filelock.write_atomic(_file(), json.dumps({**d, cid: row}, indent=2))
    if row["on"] and not queue(cid):
        add_topics(cid, channelconfig.niche(prof).get("starter_topics", []))


def add_topics(cid: str, topics: list[str]) -> list[str]:
    import topicqueue

    with acting_for(cid):
        return topicqueue.extend([" ".join(str(t).split())[:120] for t in topics if str(t).strip()])


def remove_topic(cid: str, topic: str) -> bool:
    import topicqueue

    with acting_for(cid):
        return topicqueue.remove_topic(topic)


def view() -> dict:
    """For the dashboard's Autopilot page."""
    import autopilot

    cfg, saved, metas, rows = autopilot.load_config(), _load(), all_metas(), []
    for p in channelconfig.load_all():
        if "error" in p or p["id"] == channelconfig.default_id():
            continue
        top = most(p, cfg)
        s = {"on": False, "short": min(3, top["short"]), "doc": 0, **(saved.get(p["id"]) or {}), "profile": p}
        mine = [m for m in metas if m.get("channel") == p["id"]]
        rows.append({"id": p["id"], "name": p.get("name") or p["id"], "about": channelconfig.niche(p)["channel_angle"], "most": top, "on": s["on"], "short": s["short"], "doc": s["doc"],
                     "can": bool(top["short"] or top["doc"]), "waits_for_you": p["human_approval"], "why": why_not(p["id"], s, mine) if s["on"] else "", "topics": queue(p["id"]),
                     "made": len(mine)})
    return {"autopilot": cfg["enabled"], "channels": rows}


def all_metas() -> list[dict]:
    out = []
    for f in sorted(config.OUT.glob("*/meta.json")):
        try:
            out.append({**json.loads(f.read_text()), "slug": f.parent.name})
        except (OSError, ValueError):
            continue
    return out


def last_made(metas: list[dict]) -> str:
    return max((str(m.get("made_at") or "") for m in metas), default="")
