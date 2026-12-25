"""Which finished Short goes to which ticked TikTok or Instagram channel, and when. YouTube is only read for the calendar: it is uploaded by upload.py alone.
One record per video and channel. `sending` is written before anything leaves; a post whose answer was lost is looked up in Buffer and is never sent again by itself."""
import contextlib
import datetime as dt
import fcntl
import json

import bufferapi
import config
import socialaccounts
import tenantmode

FILE = config.ROOT / "data" / "social" / "queue.json"
OUT = config.OUT
DAYS_AHEAD = 3
MAX_WAITING = 10  # Buffer's free plan, per channel
MAX_TRIES = 2
MAX_CAPTION = 2200  # TikTok and Instagram (developers.buffer.com, character limits)
NOTE = "Made with AI voice and pictures."


def _iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _when(text) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def load() -> dict:
    try:
        return json.loads(FILE.read_text())
    except FileNotFoundError:
        return {}


def _save(q: dict) -> None:
    socialaccounts._write(FILE, q)


@contextlib.contextmanager
def _locked():
    """One tick at a time: two would send the same video twice."""
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(FILE.with_suffix(".lock"), "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


def _tell(title: str, detail: str) -> None:
    import agentlog

    agentlog.event("error", title, detail, notify=True)


def _meta(slug: str) -> dict:
    try:
        return json.loads((OUT / slug / "meta.json").read_text())
    except (OSError, ValueError):
        return {}


def gates(slug: str, meta: dict) -> list[str]:
    """Why this video may not be posted; empty means it may."""
    import autopilot
    import records
    import studiochecks

    review = meta.get("review") or {}
    by_owner = meta.get("approved_by") == "you"
    video = OUT / slug / "video.mp4"
    why = []
    if records.format_of(meta, slug) != "short":
        why.append("not a Short")
    if not meta.get("approved"):
        why.append("not approved")
    if meta.get("hold"):
        why.append("on hold")
    if not (review.get("verdict") == "pass" or (by_owner and review.get("verdict") != "fail")):
        why.append("the review did not pass")
    if not autopilot.pictures_passed(meta):
        why.append("the pictures were not read as good")
    if not by_owner and any(c.get("name") == "invented_facts_watch" and not c.get("ok") for c in review.get("checks", [])):  # the warning itself, with or without listed details
        why.append("an open fact warning")
    if not all(row.get("ok") for row in studiochecks.check_licenses(meta)):
        why.append("a licence check fails")
    if not video.is_file():
        why.append("no video file")
    elif video.stat().st_size > bufferapi.MAX_UPLOAD:
        why.append("larger than 100 MB")
    return why


def caption(meta: dict) -> str | None:
    """Title, description, credits and the AI note. The description is dropped when space is short; the credits never are (None = they do not fit)."""
    import footage

    credits = footage.credit_lines(meta.get("credits") or [], meta.get("assets") or [])
    title = str(meta.get("title") or "").strip()
    tail = "\n".join((["Credits:"] + credits) if credits else []) + ("\n" if credits else "") + NOTE
    for body in ([title, str(meta.get("description") or "").strip()], [title]):
        text = "\n\n".join([p for p in body if p] + [tail])
        if len(text) <= MAX_CAPTION:
            return text
    return None


def _post_input(rec: dict, text: str, asset: str) -> dict:
    ai = rec.get("ai", True)  # the studio's videos always; the owner says for their own
    metadata = {"tiktok": {"isAiGenerated": ai}} if rec["platform"] == "tiktok" else {"instagram": {"type": "reel", "shouldShareToFeed": True, "isAiGenerated": ai}}
    return {"channelId": rec["channel_id"], "text": text, "schedulingType": "automatic", "mode": "customScheduled", "dueAt": rec["due"],
            "assets": [{"video": {"id": asset}}], "metadata": metadata}


def _channels() -> list[tuple[dict, dict]]:
    return [(a, c) for a in socialaccounts.load()["accounts"] for c in a["channels"] if c["on"] and c["service"] in socialaccounts.PLATFORMS]


def troubles() -> dict:
    """channel id -> why nothing can be sent to it right now."""
    return socialaccounts._read(FILE.with_name("trouble.json"), {})


def _trouble(channel: dict, why: str | None) -> None:
    """Told once when a channel starts failing, cleared when it works again."""
    t = troubles()
    if why is None:
        if t.pop(channel["id"], None) is None:
            return
    else:
        if channel["id"] not in t:
            _tell("Social posting is stuck", f"{channel['service']} {channel['name']}: {why}. No video is lost; it is tried again.")
        t[channel["id"]] = why[:300]
    socialaccounts._write(FILE.with_name("trouble.json"), t)


def _once(rec: dict, flag: str, title: str, detail: str) -> None:
    if not rec.get(flag):
        rec[flag] = True
        _tell(title, detail)


def _look(q: dict, account: dict, channel: dict, client, now: dt.datetime) -> None:
    """Settle records of one channel against what Buffer really holds."""
    open_ = [r for r in q.values() if r["channel_id"] == channel["id"] and (r["state"] in ("sending", "unknown") or (r["state"] == "scheduled" and _when(r["due"]) <= now))]
    if not open_:
        return
    try:
        posts = client.posts(account["org_id"], channel["id"])
    except (bufferapi.Refused, bufferapi.Trouble, bufferapi.TransportError) as e:
        _trouble(channel, str(e))
        return
    by_id = {p["id"]: p for p in posts}
    by_text = {p["text"]: p for p in posts}
    for r in open_:
        p = by_id.get(r.get("post_id")) or by_text.get(r.get("caption"))
        status = p and p["status"]
        if status in ("scheduled", "sending", "sent", "error"):
            r["state"] = "scheduled" if status == "sending" else status
            r["post_id"] = p["id"]
            if status == "error":
                _once(r, "told_error", "A social post failed in Buffer", f"{r['slug']} on {r['platform']}: open Buffer to see why.")
        elif p or r["state"] in ("sending", "unknown"):
            r["state"] = "unknown"
            _once(r, "told_unknown", "A social post is unclear", f"{r['slug']} on {r['platform']}: check the channel in Buffer; the studio will not send it again by itself.")


def dead(rec: dict | None) -> bool:
    """A record that will never be sent."""
    return bool(rec) and (rec["state"] == "missed" or (rec["state"] == "failed" and rec["tries"] >= MAX_TRIES))


def _slot(q: dict, channel: dict, now: dt.datetime) -> dt.datetime | None:
    mine = [r for r in q.values() if r["channel_id"] == channel["id"] and r["state"] not in ("failed", "missed")]
    queued = [r for r in mine if r["state"] in ("sending", "scheduled", "unknown")]
    if queued and not any(r["state"] == "sent" for r in mine):
        return None  # one test post first: nothing more until Buffer says a post really went out on this channel
    if sum(1 for r in queued if _when(r["due"]) > now) >= MAX_WAITING:
        return None
    times = channel["time"].split(",")
    taken = {r["due"][:16] for r in mine}
    for d in range(DAYS_AHEAD + 1):
        day = now + dt.timedelta(days=d)
        if sum(1 for r in mine if not r.get("own") and r["due"][:10] == day.strftime("%Y-%m-%d")) >= len(times):
            continue  # this day has its share, even if the times were changed since
        for hm in times:
            hour, minute = map(int, hm.split(":"))
            t = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if now + dt.timedelta(minutes=30) < t <= now + dt.timedelta(days=DAYS_AHEAD) and _iso(t)[:16] not in taken:
                return t
    return None


def _eligible():
    """Finished Shorts that pass the gates and whose caption fits, oldest first."""
    folders = sorted((p for p in OUT.glob("*") if (p / "meta.json").is_file()), key=lambda p: (p.stat().st_mtime, p.name))
    for folder in folders:
        meta = _meta(folder.name)
        if not gates(folder.name, meta) and (text := caption(meta)):
            yield folder.name, meta, text


def _next_video(q: dict, channel: dict) -> tuple[str, dict, str] | None:
    skip = socialaccounts.skipped()
    for slug, meta, text in _eligible():
        rec = q.get(f"{slug}|{channel['id']}")
        if f"{slug}|{channel['id']}" not in skip and (not rec or (rec["state"] == "failed" and rec["tries"] < MAX_TRIES)):
            return slug, meta, text
    return None


def next_up(limit: int = 15) -> list[dict]:
    """What would be sent next, so the owner can untick a video for a channel before anything leaves."""
    q, skip, out = load(), socialaccounts.skipped(), []
    channels = _channels()
    for slug, meta, _text in _eligible():
        wanted = [{"id": c["id"], "name": c["name"], "platform": c["service"], "on": f"{slug}|{c['id']}" not in skip} for _a, c in channels if f"{slug}|{c['id']}" not in q]
        if wanted:
            out.append({"slug": slug, "title": meta.get("title", ""), "channels": wanted})
        if len(out) >= limit:
            break
    return out


def waiting(now: dt.datetime | None = None) -> int:
    """Posts already handed to Buffer that will go out whatever the switch says."""
    now = now or dt.datetime.now(dt.timezone.utc)
    return sum(1 for r in load().values() if r["state"] in ("scheduled", "sending", "unknown") and _when(r["due"]) > now)


def _send(q: dict, key_: str, account: dict, channel: dict, client, video, still_wanted, text: str, before: dict | None) -> str:
    rec = q[key_]

    def not_sent(why: str) -> str:  # the channel is at fault, not the video: no try is counted
        if before:
            q[key_] = before
        else:
            del q[key_]
        _trouble(channel, why)
        return "trouble"

    try:
        asset = client.upload(account["org_id"], video)
    except bufferapi.Refused as e:
        rec.update(state="failed", why=str(e)[:200])
        return "failed"
    except (bufferapi.Trouble, bufferapi.TransportError, OSError) as e:
        return not_sent(str(e)[:200])  # no post can exist yet
    if not still_wanted() or not socialaccounts.load()["enabled"]:  # looked at again just before sending
        del q[key_]
        return "stopped"
    try:
        post = client.create_post(_post_input(rec, text, asset))
    except bufferapi.Unknown as e:
        rec.update(state="unknown", why=str(e)[:200])
        return "unknown"
    except bufferapi.Trouble as e:
        return not_sent(str(e)[:200])
    except bufferapi.Refused as e:
        rec.update(state="failed", why=str(e)[:200])
        return "failed"
    rec.update(state="scheduled", post_id=post["id"], why="")
    _trouble(channel, None)
    return "scheduled"


def _own_rec(item: dict, account: dict, channel: dict) -> dict:
    return {"slug": f"own-{item['id']}", "own": True, "media": item["media"], "ai": item["ai"], "account": account["id"], "channel_id": channel["id"],
            "channel": channel["name"], "platform": channel["service"], "title": item["caption"].split("\n")[0][:80], "due": item["due"], "caption": item["caption"]}


def _all_channels() -> dict:
    return {c["id"]: (a, c) for a in socialaccounts.load()["accounts"] for c in a["channels"]}


def _missed(q: dict, now: dt.datetime) -> None:
    import socialown

    channels = _all_channels()
    for item in socialown.items():
        if _when(item["due"]) > now + dt.timedelta(minutes=10):
            continue
        for cid in item["channels"]:
            key_ = f"own-{item['id']}|{cid}"
            rec = q.get(key_)
            if cid not in channels or (rec and not (rec["state"] == "failed" and rec["tries"] < MAX_TRIES)):
                continue
            q[key_] = {**_own_rec(item, *channels[cid]), "state": "failed" if rec else "missed", "tries": MAX_TRIES,
                       "why": rec["why"] if rec else "its time passed: posting was off or stuck, or the channel's test post had not gone out yet"}
            _tell("Your social post was not sent", f"{q[key_]['title']} on {q[key_]['platform']}: {q[key_]['why']}. Schedule it again.")


def _send_own(q: dict, now: dt.datetime, client_factory) -> tuple[list[dict], set]:
    """The owner's posts, earliest first, handed over only when they are near. Returns what happened and the channels in trouble."""
    import socialown

    sent, stuck = [], set()
    for item in sorted(socialown.items(), key=lambda i: i["due"]):
        if not now + dt.timedelta(minutes=10) < _when(item["due"]) <= now + dt.timedelta(days=DAYS_AHEAD):
            continue
        for account, channel in _channels():
            key_ = f"own-{item['id']}|{channel['id']}"
            before = q.get(key_)
            if channel["id"] not in item["channels"] or channel["id"] in stuck or (before and not (before["state"] == "failed" and before["tries"] < MAX_TRIES)):
                continue
            mine = [r for r in q.values() if r["channel_id"] == channel["id"]]
            queued = [r for r in mine if r["state"] in ("sending", "scheduled", "unknown")]
            if (queued and not any(r["state"] == "sent" for r in mine)) or sum(1 for r in queued if _when(r["due"]) > now) >= MAX_WAITING:
                continue  # one test post first, and Buffer's limit
            tries = (before or {}).get("tries", 0) + 1
            q[key_] = {**_own_rec(item, account, channel), "state": "sending", "tries": tries, "at": _iso(now)}
            _save(q)
            result = _send(q, key_, account, channel, client_factory(socialaccounts.key(account["id"])), socialown.path(item["media"]),
                           lambda i=item["id"]: any(r["id"] == i for r in socialown.items()), item["caption"], dict(before) if before else None)
            _save(q)
            sent.append({"slug": f"own-{item['id']}", "platform": channel["service"], "state": result})
            if result == "trouble":
                stuck.add(channel["id"])
            if result == "failed" and tries >= MAX_TRIES:
                _tell("A social post could not be sent", f"{q[key_]['title']} on {channel['service']}: {q[key_]['why']}")
    return sent, stuck


def tick(now: dt.datetime | None = None, client_factory=bufferapi.Client) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    if tenantmode.is_tenant():
        return {"skipped": "not available in a user studio"}
    import socialown

    sent = []
    with _locked() as mine:
        if not mine:
            return {"skipped": "already running"}
        q = load()
        accounts = socialaccounts.load()
        for account in accounts["accounts"]:  # settling happens with the switch off and for unticked channels: posts already in Buffer still go out
            for channel in account["channels"]:
                if any(r["channel_id"] == channel["id"] and r["state"] in ("sending", "unknown", "scheduled") for r in q.values()):
                    _look(q, account, channel, client_factory(socialaccounts.key(account["id"])), now)
        _missed(q, now)
        for r in q.values():
            if not r.get("own") and r["state"] in ("scheduled", "unknown") and _when(r["due"]) > now:
                meta = _meta(r["slug"])
                if meta.get("hold") or not meta.get("approved"):
                    _once(r, "told_held", "Remove a queued social post", f"{r['slug']} is now held but waits in Buffer for {r['platform']} at {r['due']}. Delete it in Buffer.")
        _save(q)
        socialown.clean(q, set(_all_channels()), now)
        if not accounts["enabled"]:
            return {"skipped": "switched off"}
        mine_sent, stuck = _send_own(q, now, client_factory)
        sent += mine_sent
        for account, channel in _channels():
            if channel["id"] in stuck:
                continue
            client = client_factory(socialaccounts.key(account["id"]))
            tried = set()
            while (due := _slot(q, channel, now)) and (pick := _next_video(q, channel)) and pick[0] not in tried:
                slug, meta, text = pick
                tried.add(slug)
                key_ = f"{slug}|{channel['id']}"
                before = q.get(key_)
                tries = (before or {}).get("tries", 0) + 1
                q[key_] = {"slug": slug, "account": account["id"], "channel_id": channel["id"], "channel": channel["name"], "platform": channel["service"],
                           "title": meta.get("title", ""), "due": _iso(due), "caption": text, "state": "sending", "tries": tries, "at": _iso(now)}
                _save(q)  # written before anything leaves: a power cut here is looked up, not repeated
                result = _send(q, key_, account, channel, client, OUT / slug / "video.mp4",
                               lambda: not gates(slug, _meta(slug)) and key_ not in socialaccounts.skipped(), text, dict(before) if before else None)
                _save(q)
                sent.append({"slug": slug, "platform": channel["service"], "state": result})
                if result == "failed" and tries >= MAX_TRIES:
                    _tell("A social post could not be sent", f"{slug} on {channel['service']}: {q[key_]['why']}")
                if result != "scheduled":
                    break  # something is wrong right now: not the next video too
    return {"posts": sent}


def calendar(now: dt.datetime | None = None) -> list[dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    import socialown

    q = load()
    rows = [{k: r.get(k) for k in ("slug", "title", "platform", "channel", "due", "state", "why")} for r in q.values()]
    channels = _all_channels()
    for item in socialown.items():
        for cid in item["channels"]:
            if f"own-{item['id']}|{cid}" not in q and cid in channels:
                rows.append({**{k: v for k, v in _own_rec(item, *channels[cid]).items() if k in ("slug", "title", "platform", "channel", "due")},
                             "state": "waiting", "why": "", "cancel": item["id"], "many": len(item["channels"]) > 1})
    for meta_file in OUT.glob("*/meta.json"):
        meta = _meta(meta_file.parent.name)
        due = _when(meta.get("publish_at"))
        if meta.get("video_id") and due:
            state = "on hold" if meta.get("hold") else ("scheduled" if due > now else "sent")
            rows.append({"slug": meta_file.parent.name, "title": meta.get("title", ""), "platform": "youtube", "channel": "studio", "due": _iso(due), "state": state, "why": ""})
    since = _iso(now - dt.timedelta(days=62))
    return sorted((r for r in rows if r["due"] >= since), key=lambda r: r["due"])
