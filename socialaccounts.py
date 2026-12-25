"""Buffer accounts and which channels the studio may post to. Nothing is selected until the owner ticks it, so a new account can never receive a video by itself.
Channels live in data/social/accounts.json; keys live in settings.json (`social_keys`, owner-only, never sent to a browser)."""
import json
import os
import re
import secrets
from pathlib import Path

import bufferapi
import config

FILE = config.ROOT / "data" / "social" / "accounts.json"
SETTINGS = config.ROOT / "settings.json"
PLATFORMS = ("tiktok", "instagram")
MAX_TIMES = 4  # posts a day per channel


def _read(path: Path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def _write(path: Path, data) -> None:
    """Atomic and owner-only; no .prev copy, because settings.json holds keys."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(data, indent=2))
    os.replace(tmp, path)


def load() -> dict:
    return _read(FILE, {"enabled": False, "accounts": []})


def view() -> dict:
    d = load()
    return {**d, "accounts": [{**a, "key_saved": bool(key(a["id"])), "channels": [{**c, "supported": c["service"] in PLATFORMS} for c in a["channels"]]} for a in d["accounts"]]}


def key(account_id: str) -> str:
    return (_read(SETTINGS, {}).get("social_keys") or {}).get(account_id, "")


def _account(d: dict, account_id: str) -> dict:
    for a in d["accounts"]:
        if a["id"] == account_id:
            return a
    raise ValueError("unknown account")


def _channels(client, org_id: str, old: list[dict]) -> list[dict]:
    kept = {c["id"]: c for c in old}
    return [{"id": c["id"], "name": c.get("displayName") or c.get("name") or c["id"], "service": c["service"],
             "on": bool(kept.get(c["id"], {}).get("on")), "time": kept.get(c["id"], {}).get("time", "15:00")} for c in client.channels(org_id)]


def _ask(fn):
    try:
        return fn()
    except (bufferapi.Refused, bufferapi.Trouble, bufferapi.TransportError) as e:
        raise ValueError(f"Buffer: {e}") from None


def add(name: str, value: str, client_factory=bufferapi.Client) -> dict:
    name, value = str(name).strip()[:40], str(value).strip()
    if not name:
        raise ValueError("give the account a name")
    if not 10 <= len(value) <= 300 or re.search(r"\s", value):
        raise ValueError("that does not look like an API key")
    settings = _read(SETTINGS, {})
    if value in (settings.get("social_keys") or {}).values() or value in [v for k, v in settings.items() if k != "social_keys" and isinstance(v, str)]:
        raise ValueError("this key is already saved")
    client = client_factory(value)
    orgs = _ask(client.organizations)
    if not orgs:
        raise ValueError("Buffer: this key has no organization")
    account = {"id": secrets.token_hex(4), "name": name, "org_id": orgs[0], "channels": _ask(lambda: _channels(client, orgs[0], []))}
    settings.setdefault("social_keys", {})[account["id"]] = value
    _write(SETTINGS, settings)
    d = load()
    d["accounts"].append(account)
    _write(FILE, d)
    return account


def refresh(account_id: str, client_factory=bufferapi.Client) -> dict:
    d = load()
    a = _account(d, account_id)
    a["channels"] = _ask(lambda: _channels(client_factory(key(account_id)), a["org_id"], a["channels"]))
    _write(FILE, d)
    return a


def remove(account_id: str) -> None:
    d = load()
    _account(d, account_id)
    d["accounts"] = [a for a in d["accounts"] if a["id"] != account_id]
    _write(FILE, d)
    settings = _read(SETTINGS, {})
    if (settings.get("social_keys") or {}).pop(account_id, None) is not None:
        _write(SETTINGS, settings)


def set_channel(account_id: str, channel_id: str, on: bool, time: str) -> None:
    d = load()
    for c in _account(d, account_id)["channels"]:
        if c["id"] == channel_id:
            if on and c["service"] not in PLATFORMS:
                raise ValueError("only TikTok and Instagram channels can be selected")
            times = sorted({t.strip() for t in time.split(",") if t.strip()})
            if not 1 <= len(times) <= MAX_TIMES or not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in times):
                raise ValueError(f"give 1 to {MAX_TIMES} times as HH:MM (UTC), with commas between")
            c["on"], c["time"] = bool(on), ",".join(times)
            _write(FILE, d)
            return
    raise ValueError("unknown channel")


def set_enabled(on: bool) -> None:
    d = load()
    d["enabled"] = bool(on)
    _write(FILE, d)


def skipped() -> set:
    """"video|channel" pairs the owner unticked. Only the dashboard writes this file."""
    return set(_read(FILE.with_name("skip.json"), []))


def set_skip(slug: str, channel_id: str, skip: bool) -> None:
    pairs = skipped()
    (pairs.add if skip else pairs.discard)(f"{slug}|{channel_id}")
    _write(FILE.with_name("skip.json"), sorted(pairs))
