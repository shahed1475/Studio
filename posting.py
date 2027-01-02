"""Send finished packages to a scheduler the owner runs (2 Jan 2027, the owner's order: "connect with the schedule task scheduler", at $0).

The studio still posts nothing itself. handoff.py writes a package; this module copies it into the owner's own scheduler (Postiz, open source, on their PC), which
holds the accounts' logins and posts at the time. What a platform needs is in config/posting.json, so a new platform or setting is a config edit.

Rules it keeps:
- Off until the owner saves an address and a key and switches it on (Settings > Posting). The key is never returned, printed or logged.
- Only a package goes out, and a package exists only for an approved video that passed its final check. A video on hold, or one whose package is gone, is refused.
- "draft" (the default) puts the post in the scheduler for the owner to confirm. "schedule" books it for the package's own time; a time that has passed, or none, is a draft.
- One post per platform, ever: what was sent is written to posted.json in the package before and after the request. When the answer never came, the row says
  "unknown" and is not sent again by itself: the scheduler may already have it.

    python run.py post                 the packages and where each one was sent
    python run.py post NAME            send one video's package now
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import config
import handoff

FILE = config.ROOT / "config" / "posting.json"
SENT = "posted.json"
MODES = ("draft", "schedule")
DONE = ("draft", "schedule", "unknown")  # a row in one of these states is never sent again by itself
LEAD = dt.timedelta(minutes=5)  # a time closer than this is treated as passed


class PostingError(Exception):
    """Said to the owner in plain words; never holds the key."""


def services() -> dict:
    return json.loads(FILE.read_text())["services"]


def _settings() -> dict:
    import llm

    try:
        return json.loads(llm.SETTINGS_FILE.read_text()) if llm.SETTINGS_FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> dict:
    """The owner's choices, key included: for this module only."""
    d = _settings().get("posting")
    d = d if isinstance(d, dict) else {}
    name = d.get("service") if d.get("service") in services() else next(iter(services()))
    return {"on": bool(d.get("on")), "service": name, "url": str(d.get("url") or services()[name]["default_url"]), "key": str(d.get("key") or ""),
            "mode": d.get("mode") if d.get("mode") in MODES else "draft", "accounts": d.get("accounts") if isinstance(d.get("accounts"), dict) else {}}


def merged(st: dict, raw: dict) -> dict:
    """The settings with the owner's changes added. Raises ValueError with what is wrong; never repeats the key."""
    import channelconfig
    import llm

    now = load() if not isinstance(st.get("posting"), dict) else {**load(), **st["posting"]}
    new = {k: now[k] for k in ("on", "service", "url", "key", "mode", "accounts")}
    if "service" in raw:
        if raw["service"] not in services():
            raise ValueError("unknown scheduler")
        new["service"] = raw["service"]
    if "url" in raw:
        url = str(raw["url"]).strip().rstrip("/")
        ok, why = llm.extra_url_ok(url, True)
        if not ok:
            raise ValueError(why)
        if url != new["url"] and not str(raw.get("key") or "").strip():
            new["key"] = ""  # a saved key is for the address it was saved with; it is never sent to another one
        new["url"] = url
    if str(raw.get("key") or "").strip():
        key = str(raw["key"]).strip()
        if not 10 <= len(key) <= 300 or re.search(r"\s", key):
            raise ValueError("that does not look like a key: copy it again without spaces")
        new["key"] = key
    if "mode" in raw:
        if raw["mode"] not in MODES:
            raise ValueError("choose draft or schedule")
        new["mode"] = raw["mode"]
    if "accounts" in raw:
        known = {c["id"] for c in channelconfig.load_all() if "error" not in c}
        plats, clean = services()[new["service"]]["platforms"], {}
        for channel, row in (raw["accounts"] or {}).items():
            if channel not in known or not isinstance(row, dict) or set(row) - set(plats):
                raise ValueError("unknown channel or platform")
            ids = {p: str(v).strip() for p, v in row.items() if str(v or "").strip()}
            if any(not re.fullmatch(r"[\w-]{1,80}", v) for v in ids.values()):
                raise ValueError("that is not an account from your scheduler")
            clean[channel] = ids
        new["accounts"] = {**new["accounts"], **clean}
    if "on" in raw:
        new["on"] = bool(raw["on"])
    if new["on"] and not new["key"]:
        raise ValueError("save your scheduler's address and key before switching it on")
    return {**st, "posting": new}


def view() -> dict:
    """For the dashboard. `has_key` only: the key itself never leaves this file."""
    import channelconfig

    c, sv = load(), services()
    rows = []
    for ch in channelconfig.load_all():
        plats = [p["platform"] for p in channelconfig.platforms(ch)] if "error" not in ch else []
        if plats:
            rows.append({"id": ch["id"], "name": ch.get("name") or ch["id"], "platforms": [p for p in plats if p in sv[c["service"]]["platforms"]]})
    return {"on": c["on"], "service": c["service"], "url": c["url"], "has_key": bool(c["key"]), "mode": c["mode"], "accounts": c["accounts"], "channels": rows,
            "services": [{"id": k, "label": v["label"]} for k, v in sv.items()],
            "notes": {p: v["note"] for p, v in sv[c["service"]]["platforms"].items() if v.get("note")}, "packages": packages()}


def _call(c: dict, method: str, path: str, http=None, timeout: int = 30, **kw):
    """One request to the scheduler. Redirects are refused, so the key is only ever sent to the address the owner saved."""
    import requests

    send = http or requests.request
    try:
        r = send(method, c["url"].rstrip("/") + services()[c["service"]]["api"] + path, headers={"Authorization": c["key"]}, timeout=timeout, allow_redirects=False, **kw)
    except requests.exceptions.ConnectTimeout:
        raise PostingError("your scheduler did not answer: is it running?") from None
    except requests.exceptions.ConnectionError as e:
        if "NewConnectionError" in str(e) or "refused" in str(e).lower():  # nothing was received
            raise PostingError("your scheduler did not answer: is it running?") from None
        raise TimeoutError from None
    except requests.exceptions.RequestException:
        raise TimeoutError from None
    if r.status_code in (401, 403):
        raise PostingError("your scheduler refused the key: save it again")
    if r.status_code == 429:
        raise PostingError("your scheduler's hourly limit is used up: try again in an hour")
    if r.status_code >= 500:
        raise TimeoutError  # it may have saved the post before it failed
    if not 200 <= r.status_code < 300:
        said = " ".join(str(getattr(r, "text", "")).split())[:200].replace(c["key"], "…")
        raise PostingError(f"your scheduler answered {r.status_code}: {said}")
    return r.json()


def accounts(http=None) -> list[dict]:
    """The accounts connected in the scheduler: id, name, and which of the studio's platforms each one is."""
    c = load()
    if not c["key"]:
        raise PostingError("save your scheduler's key first")
    plats = services()[c["service"]]["platforms"]
    try:
        rows = _call(c, "GET", "/integrations", http)
    except TimeoutError:
        raise PostingError("your scheduler did not answer: is it running?") from None
    out = []
    for r in rows if isinstance(rows, list) else []:
        kind = str(r.get("identifier", ""))
        plat = next((p for p, v in plats.items() if kind in v["types"]), None)
        if plat and not r.get("disabled"):
            out.append({"id": str(r.get("id", "")), "name": str(r.get("name") or r.get("profile") or kind)[:80], "platform": plat, "type": kind})
    return out


def _fill(value, words: dict):
    """A settings template with its {words} filled in. A setting whose word is empty is left out."""
    if isinstance(value, dict):
        filled = {k: _fill(v, words) for k, v in value.items()}
        return {k: v for k, v in filled.items() if v not in (None, [], "")}
    m = re.fullmatch(r"\{(\w+)\}", value) if isinstance(value, str) else None
    return words.get(m.group(1)) if m else value


def _when(publish_at: str | None, now: dt.datetime) -> dt.datetime | None:
    try:
        at = dt.datetime.fromisoformat(str(publish_at).replace("Z", "+00:00"))
    except ValueError:
        return None
    at = at if at.tzinfo else at.replace(tzinfo=dt.timezone.utc)
    return at if at > now + LEAD else None


def _sent(package: Path) -> dict:
    try:
        d = json.loads((package / SENT).read_text())
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise PostingError("the list of what was already sent cannot be read, so nothing is sent: look in your scheduler first") from None


def _keep(package: Path, rows: dict) -> None:
    import checkpoint

    checkpoint.write_text_atomic(package / SENT, json.dumps(rows, indent=2, ensure_ascii=False))


def _on_hold(slug: str) -> bool:
    try:
        return bool(json.loads((config.OUT / slug / "meta.json").read_text()).get("hold"))
    except (OSError, ValueError):
        return False  # the record can be archived after the hand-off; the package was made from an approved one


def send(package: Path, now: dt.datetime | None = None, http=None, again: bool = False) -> dict:
    """Put one package into the scheduler, one post per platform. Returns {platform: {"state", "why", ...}}. `again` also sends the rows whose answer never came."""
    now = now or dt.datetime.now(dt.timezone.utc)
    package, c = Path(package), load()
    if not c["on"] or not c["key"]:
        raise PostingError("posting is off: switch it on in Settings")
    try:
        post = json.loads((package / "post.json").read_text())
    except (OSError, ValueError):
        raise PostingError("this package cannot be read: hand the video off again") from None
    if not (package / "video.mp4").is_file():
        raise PostingError("this package has no video")
    if _on_hold(str(post.get("slug", ""))):
        raise PostingError("this video is on hold")
    rows, mine, sv = _sent(package), c["accounts"].get(str(post.get("channel")), {}), services()[c["service"]]["platforms"]
    todo = []
    for p in post.get("platforms", []):
        name, old = p.get("platform"), rows.get(p.get("platform"), {})
        if old.get("state") in DONE and not (again and old["state"] == "unknown"):
            continue
        if name not in sv:
            rows[name] = {"state": "skipped", "why": "your scheduler has no settings for it in config/posting.json"}
        elif p.get("fits") is False:
            rows[name] = {"state": "skipped", "why": str(p.get("why", ""))}
        elif not mine.get(name):
            rows[name] = {"state": "skipped", "why": "no account chosen for this channel in Settings"}
        else:
            todo.append(p)
    _keep(package, rows)
    if not todo:
        return rows
    try:
        kinds = {a["id"]: a["type"] for a in accounts(http)}
        video = _upload(c, package / "video.mp4", "video/mp4", http)
        thumb = _upload(c, package / "thumbnail.jpg", "image/jpeg", http) if (package / "thumbnail.jpg").is_file() and any("thumbnail" in sv[p["platform"]]["settings"] for p in todo) else None
    except (PostingError, TimeoutError) as e:  # nothing was posted yet, so trying again is safe
        why = str(e) or "the video did not reach your scheduler"
        for p in todo:
            rows[p["platform"]] = {"state": "failed", "why": why}
        _keep(package, rows)
        return rows
    at = _when(post.get("publish_at"), now)
    for p in todo:
        name, acc = p["platform"], mine[p["platform"]]
        if acc not in kinds:
            rows[name] = {"state": "failed", "why": "the account chosen for it is not connected in your scheduler any more"}
            _keep(package, rows)
            continue
        state = "schedule" if c["mode"] == "schedule" and at else "draft"
        words = {"title": p.get("title") or str(post.get("title", ""))[:100], "tags": [{"value": t, "label": t} for t in post.get("tags", [])][:15], "thumbnail": thumb,
                 "made_for_kids": "yes" if _for_kids(post.get("channel")) else "no", "type": kinds[acc]}
        body = {"type": state, "date": (at or now + dt.timedelta(days=1)).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "shortLink": False, "tags": [],
                "posts": [{"integration": {"id": acc}, "value": [{"content": p.get("caption") or post.get("description", ""), "image": [video]}], "settings": _fill(sv[name]["settings"], words)}]}
        rows[name] = {"state": "unknown", "why": "sent, but no answer came back. Look in your scheduler before you send it again.", "at": now.strftime(handoff.TS)}
        _keep(package, rows)  # written first: if the studio stops here, the post is never sent twice
        try:
            r = _call(c, "POST", "/posts", http, json=body)
            first = r[0] if isinstance(r, list) and r and isinstance(r[0], dict) else {}
            why = "" if state == c["mode"] or c["mode"] == "draft" else "its planned time has passed, so it waits for you as a draft"
            rows[name] = {"state": state, "id": str(first.get("postId", "")), "for": body["date"] if state == "schedule" else None, "why": why, "at": now.strftime(handoff.TS)}
        except PostingError as e:
            rows[name] = {"state": "failed", "why": str(e)}
        except (TimeoutError, ValueError):
            pass  # stays "unknown"
        _keep(package, rows)
    return rows


def _for_kids(channel) -> bool:
    import channelconfig

    return bool((channelconfig.for_meta({"channel": channel}) or {}).get("made_for_kids"))


def _upload(c: dict, path: Path, mime: str, http=None) -> dict:
    with open(path, "rb") as f:
        r = _call(c, "POST", "/upload", http, timeout=900, files={"file": (path.name, f, mime)})
    if not isinstance(r, dict) or not r.get("id") or not r.get("path"):
        raise PostingError("your scheduler did not take the file")
    return {"id": r["id"], "path": r["path"]}


def after_handoff(package: Path) -> dict | None:
    """Called by handoff.export when a package is ready. Never stops a hand-off: every problem is a row in posted.json or a None here."""
    try:
        return send(package) if load()["on"] else None
    except (PostingError, OSError, ValueError, KeyError):
        return None


def packages(limit: int = 30) -> list[dict]:
    """The newest packages and where each one went."""
    out = []
    for p in sorted(handoff.HANDOFF.glob("*/*/post.json"), key=lambda q: q.stat().st_mtime, reverse=True)[:limit]:
        if p.parent.name.startswith("."):
            continue
        try:
            d = json.loads(p.read_text())
            rows = _sent(p.parent)
        except (OSError, ValueError):
            continue
        except PostingError as e:
            rows = {"all": {"state": "failed", "why": str(e)}}
        out.append({"slug": d.get("slug"), "title": d.get("title"), "channel": d.get("channel"), "publish_at": d.get("publish_at"),
                    "platforms": [{"platform": x.get("platform"), "fits": x.get("fits"), "why": x.get("why", ""), **rows.get(x.get("platform"), {})} for x in d.get("platforms", [])]})
    return out


def find(slug: str) -> Path:
    for p in sorted(handoff.HANDOFF.glob("*/*/post.json"), reverse=True):
        if not p.parent.name.startswith(".") and p.parent.name.endswith("_" + slug):
            return p.parent
    raise PostingError("this video has not been handed off yet")
