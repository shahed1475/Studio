#!/usr/bin/env python3
"""Local dashboard for the Shorts/documentary pipeline.  python dashboard.py  ->  http://127.0.0.1:8913

Stdlib only. Binds to localhost; POSTs must come from the dashboard page itself.
"""
import alerts
import audience
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import config
import records
import freeart
import llm
import webauth

PORT = int(os.getenv("DASH_PORT", "8913"))
PY = sys.executable
LOGS = config.ROOT / "logs"
SETTINGS = config.ROOT / "settings.json"
SECRET = config.ROOT / "client_secret.json"
TOKEN = config.ROOT / "token.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"]
JOBS: dict[str, dict] = {}
JOB_LOCK = threading.Lock()
YT_STATE = {"connecting": False, "error": ""}
AI_JOBS = {"make", "doc", "batch", "ideas", "research", "review", "seo", "newsvideo", "agent", "channels", "trends", "redo", "autopilot", "stage", "film"}  # jobs that spend the user's AI key
ALLOWED_JOBS = {"branding", "channels", "trends", "demand", "comments", "subtitles", "newsvideo", "review", "autopilot", "agent", "newswatch", "seo", "thumbs", "ideas", "research", "make", "doc", "batch", "redo", "approve", "export", "fetch", "voice", "stage", "film"}


# ---------- settings ----------
def load_settings() -> dict:
    return json.loads(SETTINGS.read_text()) if SETTINGS.exists() else {}


def save_settings(d: dict) -> None:
    SETTINGS.write_text(json.dumps(d, indent=2))
    SETTINGS.chmod(0o600)


def mask(s: str) -> str:
    return "" if not s else s[:4] + "…" + s[-3:] if len(s) > 10 else "set"


# ---------- data ----------
def review_trail(d: dict) -> dict:
    """What the Reviewer report panel needs to tell a new review from an old one (24 Nov 2026): the current script's fingerprint, earlier reviews
    (newest first, short form) and the last review whose AI part did not answer. Old reviews stored before ids existed show as 'no id'."""
    import reviewer

    hist = [{"at": h.get("at", ""), "id": h.get("id", ""), "verdict": h.get("verdict", ""), "script_sha": h.get("script_sha", ""),
             "findings": [c["name"] for c in h.get("checks", []) if not c.get("ok")]} for h in reversed(d.get("review_history") or []) if isinstance(h, dict)]
    return {"script_sha_now": reviewer.script_fingerprint(d), "review_history": hist[:10], "review_attempt": d.get("review_attempt")}


def videos() -> list[dict]:
    out = []
    for m in config.OUT.glob("*/meta.json"):
        d = json.loads(m.read_text())
        v = m.parent / "video.mp4"
        state = "uploaded" if d.get("video_id") or d.get("exported_at") else "approved" if d.get("approved") else "needs review"
        out.append({
            "slug": m.parent.name, "title": d.get("title", m.parent.name), "format": d.get("format", "short"),
            "state": state, "video_id": d.get("video_id"), "topic": d.get("topic", ""),
            "description": d.get("description", ""), "tags": d.get("tags", []),
            "subtitles": d.get("subtitles"), "has_srt": (m.parent / "captions.srt").exists(), "review": d.get("review"), "approved_by": d.get("approved_by"), "hold": bool(d.get("hold")), "publish_at": d.get("publish_at"), "seo": d.get("seo"), "tags": d.get("tags", []), "thumbs": d.get("thumbnails", []), "thumbnail": d.get("thumbnail", ""), "cover": d.get("cover", ""), "hook": d.get("thumb_hook", ""),
            "thumb_v": int((m.parent / "thumbs").stat().st_mtime) if (m.parent / "thumbs").exists() else 0,
            **review_trail(d),
            "mb": round(v.stat().st_size / 1e6, 1) if v.exists() else 0, "cost": round(__import__("llm").video_cost(m.parent.name), 2),
            "made": time.strftime("%Y-%m-%d %H:%M", time.localtime(v.stat().st_mtime)) if v.exists() else "",
            "mtime": v.stat().st_mtime if v.exists() else 0,
            "made_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(v.stat().st_mtime)) if v.exists() else "",
            "uploaded_at": d.get("uploaded_at"), "exported_at": d.get("exported_at"), "exported_to": d.get("exported_to"),
        })
        made = out[-1]["made_at"]  # the day a video belongs to: when it went up, when it goes public, or when it was made
        out[-1]["when"] = ({"kind": "uploaded", "at": d.get("uploaded_at") or made} if d.get("video_id")
                           else {"kind": "scheduled", "at": d["publish_at"]} if d.get("publish_at") else {"kind": "made", "at": made})
    return sorted(out, key=lambda x: -x["mtime"])


def queue() -> list[str]:
    return json.loads(config.TOPICS_FILE.read_text()) if config.TOPICS_FILE.exists() else []


def ollama_ok() -> bool:
    try:
        with urllib.request.urlopen(config.OLLAMA_URL + "/api/tags", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def writer_status() -> tuple[bool, str]:
    """Is a model available for the script writer, and what is it? Cloud models first; the local one only when switched on."""
    import freemodels
    import llm

    cfg = llm.load_config()
    if llm.api_key() and cfg["free"]:
        q = freemodels.quota(llm.api_key())
        left = f", {q['remaining']} of {q['limit']} free requests left today" if q else ""
        return True, f"OpenRouter free models{left}"
    if llm.api_key() and cfg["enabled"]:
        return True, "OpenRouter paid models"
    if cfg.get("local_fallback") and ollama_ok():
        return True, f"local {config.MODEL}"
    return False, "no model set up"


def pexels_key() -> str:
    return config.PEXELS_KEY or load_settings().get("pexels_key", "")


def pixabay_key() -> str:
    return config.PIXABAY_KEY or load_settings().get("pixabay_key", "")


def smithsonian_key() -> str:
    return config.SMITHSONIAN_KEY or load_settings().get("smithsonian_key", "")


def extra_llm_status() -> dict:
    """What the Settings card shows about the owner's own model provider. The key is only ever "saved" or empty: it is never sent to a browser."""
    st = load_settings()
    m = st.get("extra_llm_models") or {}
    return {"key": "saved" if st.get("extra_llm_key") else "", "on": bool(st.get("extra_llm_on")), "url": st.get("extra_llm_url", ""), "local": bool(st.get("extra_llm_local")),
            "script": m.get("script", ""), "review": m.get("review", ""), "presets": __import__("llm").extra_presets()}


def yt_status() -> dict:
    s = {"secret": SECRET.exists(), "token": TOKEN.exists(), "connecting": YT_STATE["connecting"], "error": YT_STATE["error"],
         "channel": None}
    if s["token"] and not s["connecting"]:
        try:
            s["channel"] = yt_channel()
        except Exception as e:
            s["error"] = f"{type(e).__name__}: {e}"[:300]
    return s


def yt_creds():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    import upload

    creds = upload.load_creds(TOKEN)
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
        upload.save_token(creds, TOKEN)
    return creds


def yt_channel() -> dict:
    from googleapiclient.discovery import build

    r = build("youtube", "v3", credentials=yt_creds(), cache_discovery=False).channels().list(
        part="snippet,statistics", mine=True).execute()
    if not r.get("items"):
        raise RuntimeError("signed in, but this Google account has no YouTube channel")
    c = r["items"][0]
    st = c["statistics"]
    return {"title": c["snippet"]["title"], "id": c["id"], "subs": st.get("subscriberCount", "hidden"),
            "views": st.get("viewCount", "0"), "videos": st.get("videoCount", "0")}


def yt_connect() -> None:
    """Runs Google's OAuth flow (opens a browser tab on this machine). Blocks, so call from a thread."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    import safety
    import tenantmode

    YT_STATE.update(connecting=True, error="")
    try:
        scopes = SCOPES if tenantmode.is_tenant() else SCOPES + [safety.WRITE_SCOPE, safety.ANALYTICS_SCOPE]  # the owner's login can also change titles (the title test) and read the channel's own analytics
        creds = InstalledAppFlow.from_client_secrets_file(str(SECRET), scopes).run_local_server(port=0, timeout_seconds=300)
        import upload

        upload.save_token(creds, TOKEN)
        import datetime as dt

        import ytlogin

        ytlogin.stamp(dt.datetime.now(dt.timezone.utc))  # the 7-day clock of a Testing-mode login starts here
    except Exception as e:
        YT_STATE["error"] = f"{type(e).__name__}: {e}"[:300]
    finally:
        YT_STATE["connecting"] = False


def llm_view() -> dict:
    """Settings for the AI models panel. The key itself is never included."""
    import aiart
    import autopilot
    import llm

    cfg, now = llm.load_config(), llm._now()
    usage = llm._usage()
    prices = llm.model_prices()
    role_prices = {r: (prices.get(cfg["models"][r]) if cfg["models"][r] else (0.0, 0.0)) for r in llm.ROLES}
    known = all(v is not None for v in role_prices.values())
    ap = autopilot.load_config()
    art = (aiart.MAX_PER_VIDEO["doc"] * aiart.PRICE_EACH, aiart.MAX_PER_VIDEO["short"] * aiart.PRICE_EACH) if cfg.get("ai_art") and not freeart.usable(cfg) else (0.0, 0.0)
    est = llm.estimate({r: v for r, v in role_prices.items() if v}, ap["uploads_per_day"], ap["shorts_per_day"] if ap["shorts"] else 0, art=art) if known else None
    today = usage.get(llm._day(now), {})
    return {
        "config": cfg, "key_set": bool(llm.api_key()), "anthropic_key_set": bool(llm.anthropic_key()), "spent_today": round(llm.spent_today(now), 4), "calls_today": today.get("calls", 0),
        "fallbacks": today.get("fallbacks", [])[-5:], "by_role_today": today.get("by_role", {}),
        "history": [{"day": d, "usd": round(v["usd"], 4), "calls": v["calls"]} for d, v in sorted(usage.items())[-7:]],
        "role_prices": {r: v for r, v in role_prices.items()}, "estimate": est,
        "plan": {"docs_per_day": ap["uploads_per_day"], "shorts_per_day": ap["shorts_per_day"] if ap["shorts"] else 0},
        "free": {"on": cfg["free"], "limit": cfg["free_daily_limit"], "requests_today": __import__("freemodels").requests_today(now),
                 "openrouter": __import__("freemodels").quota(llm.api_key()) if llm.api_key() else None,
                 "chain": __import__("freemodels").choose("cheap", now)},
        "anthropic": __import__("anthropickey").summary(load_settings(), now),  # no key in it; None in a user studio
        "models": sorted(({"id": k, "in": round(v[0], 3), "out": round(v[1], 3)} for k, v in prices.items()
                          if v[0] > 0 and not any(t in k for t in (":free", ":batch", "image", "audio", "embed"))), key=lambda m: m["id"]),
    }


def autopilot_cfg() -> dict:
    import autopilot

    return autopilot.load_config()


def state() -> dict:
    vids = videos()
    return {
        "videos": vids, "queue": queue(), "songs": __import__("stage").songs(), "niche": config.niche(),
        "counts": {k: sum(v["state"] == k for v in vids) for k in ("needs review", "approved", "uploaded")},
        "health": {
            "ollama": writer_status()[0], "model": writer_status()[1], "ffmpeg": bool(shutil.which("ffmpeg")),
            "pexels": bool(pexels_key()), "voice": config.VOICE, "disk_free_gb": round(shutil.disk_usage(config.ROOT).free / 1e9, 1),
        },
        "youtube": {"secret": SECRET.exists(), "token": TOKEN.exists(), "connecting": YT_STATE["connecting"], "error": YT_STATE["error"], "web": __import__("ytweb").available()},
        "jobs": state_jobs(),
        "autopilot": {"enabled": autopilot_cfg().get("enabled", False), "needs_you": len(autopilot_view()["needs_you"]), "next": next_slot_view(), "busy": __import__("autopilot").is_running()},
        "agent": {"unread": __import__("agentlog").unread(attention_only=True)},  # the menu's Growth count: errors and alerts only, like the bell
        "tenant": __import__("tenantmode").is_tenant(), "niche_confirmed": __import__("niche").current()["brief"] is not None and bool((__import__("niche").current()["brief"] or {}).get("confirmed")),
        "auth": {"on": webauth.enabled(), "email": webauth.owner_email()},
        "settings": {"pexels_key": "saved" if load_settings().get("pexels_key") else "", "pixabay_key": "saved" if pixabay_key() else "", "smithsonian_key": "saved" if smithsonian_key() else "", "youtube_key": "saved" if __import__("commentinsights").api_key() else "", "kaggle_key": None if __import__("tenantmode").is_tenant() else ("saved" if __import__("kagglekey").saved(load_settings()) else ""), "gemini_key": "saved" if load_settings().get("gemini_api_key") else ("env" if os.getenv("GEMINI_API_KEY") else ""), "extra_llm": extra_llm_status(), "alerts": None if __import__("tenantmode").is_tenant() else alerts.status()},
    }


def thumb_option(folder: Path, meta: dict, n) -> str | None:
    """The n-th (1 is the first) entry of a video's `thumbnails` list as a path inside its thumbs folder, or None when n is not a whole number in the list or the file is missing
    or outside the folder. (The page lists options by position; the old routes read `thumb-<n>.jpg` instead, so a drawn thumbnail could never be seen or chosen.)"""
    try:
        i = int(n) - 1
        entries = meta.get("thumbnails", [])
        rel = entries[i] if 0 <= i < len(entries) else None
        if not rel:
            return None
        f = (Path(folder) / rel).resolve()
        if (Path(folder) / "thumbs").resolve() not in f.parents or not f.is_file():
            return None
        return rel
    except (TypeError, ValueError, IndexError):
        return None


def safe_slug(raw: str) -> str:
    """Video folder names are lowercase letters, digits, hyphens and underscores, never a path."""
    if not isinstance(raw, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", raw):
        raise ValueError("bad video name")
    return raw


def set_hold(meta: dict, hold: bool) -> None:
    meta["hold"] = hold
    if not hold:  # a released video gets a fresh slot instead of a stale or shared one
        meta.pop("publish_at", None)
        meta["autopilot_fails"] = 0


# ---------- autopilot ----------
def validate_autopilot_config(raw: dict) -> dict:
    """Accepts a partial settings dict; raises ValueError for anything out of range."""
    import scheduler

    rules = {"uploads_per_day": (1, 2), "review_window_hours": (2, 168), "upload_lead_hours": (1, 12),
             "min_queue": (1, 20), "prepare_hours": (0, 72), "max_waiting": (1, 5), "max_videos_per_week": (0, 30), "shorts_per_day": (1, 2), "max_waiting_shorts": (1, 10)}
    out = {}
    for k, v in raw.items():
        if k in rules:
            lo, hi = rules[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise ValueError(f"{k} must be a whole number from {lo} to {hi}")
        elif k in ("enabled", "auto_approve", "news_videos", "shorts", "make_videos"):
            if not isinstance(v, bool):
                raise ValueError(f"{k} must be on or off")
        elif k in ("slots", "short_slots"):
            if not isinstance(v, list) or not 1 <= len(v) <= 7:
                raise ValueError("choose between 1 and 7 publish slots")
            for sl in v:
                if sl.get("day") not in scheduler.DAYS or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(sl.get("time", ""))):
                    raise ValueError("each slot needs a weekday and a time like 18:00")
            v = [{"day": sl["day"], "time": sl["time"]} for sl in v]
        else:
            raise ValueError(f"unknown setting: {k}")
        out[k] = v
    return out


def timer_installed(unit: str) -> bool:
    import worker

    return worker.alive() or (Path.home() / ".config/systemd/user" / unit).exists()


_RISK = {"at": 0.0, "data": None}


def risk_view() -> dict:
    """The risk monitor's rows and summary, recomputed at most once a minute (it reads files and the OpenRouter balance)."""
    import risk

    if time.time() - _RISK["at"] > 60 or _RISK["data"] is None:
        rows = risk.assess()
        _RISK.update(at=time.time(), data={"rows": rows, "summary": risk.summary(rows)})
    return _RISK["data"]


def notifications_view() -> dict:
    """Everything that wants the owner's attention, from every source, each read on its own so one that fails leaves the rest."""
    import notifyview

    def safe(fn, default):
        try:
            return fn()
        except Exception:
            return default

    failed = [{"id": j["id"], "cmd": j["cmd"]} for j in JOBS.values() if j["status"] == "failed" and time.time() - (j.get("ended") or 0) < 86400]
    return notifyview.build(risks=safe(lambda: risk_view()["rows"], []), needs_you=safe(lambda: len(autopilot_view()["needs_you"]), 0),
                            growth=safe(lambda: __import__("growthview").view(), {}), failed_jobs=failed)


def growth_view() -> dict:
    """Everything the Growth page shows, each source read on its own so one that fails leaves the rest (growthpage.py shapes it)."""
    import growth
    import growthdata
    import growthpage
    import growthview

    def safe(fn, default):
        try:
            return fn()
        except Exception:
            return default

    return growthpage.build(safe(agent_view, {}), safe(lambda: growth.load_snapshots(60), []), safe(growthview.view, {}), safe(growthdata.load, {}),
                            safe(lambda: __import__("actionlog").actions(500), []))


def agent_view() -> dict:
    import agent
    import agentlog
    import channelwatch
    import discover
    import editprofile
    import growth
    import strategy

    import datetime as dt

    import monetization

    own = growth.load_snapshots(1)
    return {"monetization": monetization.progress(own[-1], dt.datetime.now(dt.timezone.utc), monetization.ready_count()) if own else None,
            "config": agent.load_config(), "events": agentlog.recent(50), "unread": agentlog.unread(), "strategies": strategy.load()[::-1],
            "report": agent.latest_report(), "discovered": discover.load(), "refs": channelwatch.load_refs(), "own": own[-1] if own else None,
            "profile": editprofile.load(), "timer_installed": timer_installed("story-agent.timer"),
            "refs_meta": channelwatch.load_meta()}


def agent_config(b: dict) -> dict:
    import agent

    cfg = agent.load_config()
    cfg.update({k: b[k] for k in ("mode", "auto_channels", "auto_per_day", "max_auto", "auto_topics", "topics_per_day") if k in b})
    return agent.save_config(cfg)


def agent_strategy(b: dict) -> dict:
    import strategy

    action = b.get("action")
    if action == "apply":
        return strategy.apply(b["id"])
    if action in ("dismiss", "restore"):
        return strategy.set_status(b["id"], "dismissed" if action == "dismiss" else "proposed")
    raise ValueError("unknown action")


def agent_profile(b: dict) -> dict:
    import editprofile

    clean = editprofile.validate(b)
    if not clean or set(clean) != set(b):
        raise ValueError("that is not a valid setting")
    return editprofile.update(clean)


def agent_read() -> dict:
    import agentlog

    agentlog.mark_read()
    return {"ok": True}


_NEXT = {"at": 0.0, "data": None}


def next_slot_view() -> dict | None:
    """The next slot that is not already too close, for the Home card; recomputed at most every 30 seconds."""
    import autopilot

    if time.time() - _NEXT["at"] > 30:
        rows = [r for r in autopilot.plan_view()["rows"] if r["status"] != "too_soon"]
        _NEXT.update(at=time.time(), data={k: rows[0][k] for k in ("us", "bd", "format", "status", "title", "starts_us", "at")} if rows else None)
    return _NEXT["data"]


DOC_LENGTH_LIMITS = (5, 30)  # minutes the owner may choose; 30 is the reviewer's hard limit (rules.json limits.doc_duration_s, 1,800 s)


def doc_length_view() -> dict:
    """The documentary length new videos are written for (rules.json benchmarks, approved changes included) and what it means in lines and words."""
    import rulesfile
    import scriptgen

    lo, hi = float(rulesfile.get("benchmarks", "long_min_minutes")), float(rulesfile.get("benchmarks", "long_max_minutes"))
    b = scriptgen.doc_budget(lo, hi)
    return {"min": lo, "max": hi, "lines": [b["min_lines"], b["max_lines"]], "words": b["words"], "chapters": list(b["chapters"]), "limits": list(DOC_LENGTH_LIMITS)}


def set_doc_length(b: dict) -> dict:
    """The owner sets the documentary length on the Autopilot page. One owner action, kept in the rules file's own proposal and approval history
    (rulesfile.propose then resolve), so it survives a restart and every new job reads it: scriptgen.DOC_MINUTES for the writer, the reviewer's
    doc_length warning, craftlearn. Shorts keep their own length (shorts_min_seconds, shorts_max_seconds). Videos already made are not touched."""
    import rulesfile

    lo, hi = b.get("min"), b.get("max")
    a, z = DOC_LENGTH_LIMITS
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (lo, hi)) or not a <= lo < hi <= z:
        raise ValueError(f"the length must be two numbers of minutes from {a} to {z}, the shortest below the longest")
    patch = {"benchmarks": {"long_min_minutes": lo, "long_max_minutes": hi}}
    pid = rulesfile.propose(patch, f"the owner set the documentary length to {lo:g} to {hi:g} minutes on the Autopilot page", "owner (dashboard)")
    if not pid:
        raise ValueError("the rules file refused that length")
    return {"ok": True, "result": rulesfile.resolve(pid, approve=True), **doc_length_view()}


def autopilot_view() -> dict:
    import datetime as dt

    import scheduler

    scheduled, needs, repairing = [], [], []
    for m in sorted(config.OUT.glob("*/meta.json")):
        d = json.loads(m.read_text())
        rv = d.get("review") or {}
        base = {"slug": m.parent.name, "format": d.get("format", "short"), "title": d.get("title", m.parent.name), "verdict": rv.get("verdict"), "source": d.get("source"),
                "hold": bool(d.get("hold")), "approved": bool(d.get("approved")), "approved_by": d.get("approved_by"),
                "fails": d.get("autopilot_fails", 0)}
        you_ok = d.get("approved") and d.get("approved_by") == "you" and rv.get("verdict") != "fail"
        if rv.get("verdict") in ("needs_human", "fail") and not d.get("video_id") and not you_ok:
            item = {**base, "why": [c["detail"] for c in rv.get("checks", []) if not c["ok"] and c["severity"] in ("block", "human")][:3]}
            stale = any(c["name"] == "llm_review" and not c["ok"] for c in rv.get("checks", []))  # the AI part never ran: it is simply not reviewed yet
            still_fixable = not (d.get("fix_gave_up") or d.get("fix_attempts", 0) >= 2 or d.get("source") == "news" or d.get("hold"))  # a held video is waiting for your decision
            (repairing if (still_fixable or stale) and d.get("source") != "news" else needs).append(item)  # only what Autopilot cannot repair waits for you
        if d.get("publish_at"):
            when = dt.datetime.fromisoformat(d["publish_at"].replace("Z", "+00:00"))
            scheduled.append({**base, "publish_at": d["publish_at"], "uploaded": bool(d.get("video_id")), "final_check": ("passed" if (d.get("prelaunch") or {}).get("ok") else "failed" if d.get("prelaunch") else "pending"),
                              "bd": scheduler.fmt_local(when, "Asia/Dhaka"), "us": scheduler.fmt_local(when, audience.zone()), "viewers": audience.clocks(when)})
    scheduled.sort(key=lambda x: x["publish_at"])
    return {"scheduled": scheduled, "needs_you": needs, "repairing": repairing}


# ---------- jobs ----------
def start_job(cmd: str, args: list[str]) -> str:
    if cmd not in ALLOWED_JOBS:
        raise ValueError("unknown job")
    if cmd == "film" and (args[:1] + [""])[0] not in ("explain", "mix") or cmd == "stage" and (args[:1] + [""])[0] not in ("ugc", "cartoon", "film"):
        raise ValueError("unknown job")  # from the browser: a film explained (free to use, or with the owner's own clips), or a 3D film from an idea; never a file name
    if any(j["status"] == "running" for j in JOBS.values()):
        raise RuntimeError("another job is still running")
    import autopilot

    if cmd != "autopilot" and autopilot.is_running():
        raise RuntimeError("autopilot is working right now, try again in a few minutes")
    LOGS.mkdir(exist_ok=True)
    jid = time.strftime("%H%M%S") + "-" + cmd
    log = LOGS / f"{jid}.log"
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    if pexels_key():
        env["PEXELS_API_KEY"] = pexels_key()
    if pixabay_key():
        env["PIXABAY_API_KEY"] = pixabay_key()
    if smithsonian_key():
        env["SMITHSONIAN_API_KEY"] = smithsonian_key()
    before = sorted(x.name for x in config.OUT.iterdir()) if config.OUT.exists() else []  # what exists now: a stopped job sets aside only what it began
    # its own process group, so stopping it reaches what it started too (ffmpeg, downloads)
    proc = subprocess.Popen([PY, "run.py", cmd, *args], cwd=config.ROOT, stdout=log.open("w"), stderr=subprocess.STDOUT, env=env, start_new_session=True)
    job = {"id": jid, "cmd": f"{cmd} {' '.join(args)}".strip(), "status": "running", "started": time.time(), "ended": None, "proc": proc, "before": before}
    JOBS[jid] = job
    if cmd != "autopilot":  # tells the autopilot timer to stay out of the way
        autopilot.JOB_FILE.write_text(str(proc.pid))

    def watch():
        rc = proc.wait()
        if autopilot.JOB_FILE.exists() and autopilot.JOB_FILE.read_text().strip() == str(proc.pid):
            autopilot.JOB_FILE.unlink(missing_ok=True)
        job.update(status="stopped" if job.get("stopping") else "done" if rc == 0 else "failed", ended=time.time())

    threading.Thread(target=watch, daemon=True).start()
    return jid


def state_jobs() -> list[dict]:
    """The jobs for the page: never the process object or the bookkeeping."""
    return sorted(({k: v for k, v in j.items() if k not in ("proc", "before", "stopping")} for j in JOBS.values()), key=lambda j: -j["started"])[:30]


def stop_job(jid: str) -> dict:
    """Stop a job the dashboard started: its whole process group gets SIGTERM (then SIGKILL after a few seconds), Autopilot is released, and a video the job began but
    did not finish is moved to output_old (never deleted). {"ok": True, "archived": [slug, ...]}."""
    import signal

    import fixer

    job = JOBS.get(jid)
    if not job or job["status"] != "running":
        raise ValueError("that job is not running")
    proc, job["stopping"] = job["proc"], True
    try:
        pgid = os.getpgid(proc.pid)
    except ProcessLookupError:
        pgid = None
    shared = pgid == os.getpgrp()  # a job that shares the dashboard's own group: signalling the group would stop the dashboard too, so only the job's process is signalled
    for sig, wait in ((signal.SIGTERM, 8), (signal.SIGKILL, 5)):
        if pgid is None or proc.poll() is not None:
            break
        try:
            os.kill(proc.pid, sig) if shared else os.killpg(pgid, sig)
        except ProcessLookupError:
            break
        try:
            proc.wait(timeout=wait)
        except subprocess.TimeoutExpired:
            continue
    job.update(status="stopped", ended=time.time())
    import autopilot

    if autopilot.JOB_FILE.exists() and autopilot.JOB_FILE.read_text().strip() == str(proc.pid):
        autopilot.JOB_FILE.unlink(missing_ok=True)
    archived = []
    before = set(job.get("before") or [])
    for d in sorted(config.OUT.iterdir()) if config.OUT.exists() else []:
        if d.name in before or not d.is_dir():
            continue
        try:
            meta = json.loads((d / "meta.json").read_text()) if (d / "meta.json").exists() else {}
        except ValueError:
            meta = {}
        if not (d / "video.mp4").exists() and not meta.get("video_id"):
            fixer.archive(d)
            archived.append(d.name)
    try:
        with (LOGS / f"{jid}.log").open("a") as f:
            f.write("\nStopped by you." + (f" The unfinished video was set aside in output_old: {', '.join(archived)}." if archived else "") + "\n")
    except OSError:
        pass
    return {"ok": True, "archived": archived}


# ---------- http ----------
def allowed_hosts() -> set[str]:
    """Names the browser may use. Others (a rebinding page, a stray proxy) are refused. STUDIO_HOSTS adds e.g. the Tailscale address."""
    extra = {h.strip() for h in os.getenv("STUDIO_HOSTS", "").split(",") if h.strip()}
    named = {h for h in extra} | {f"{h}:{PORT}" for h in extra if ":" not in h}  # a name alone is what a browser sends on the standard HTTPS port, behind the proxy
    return {f"127.0.0.1:{PORT}", f"localhost:{PORT}", f"studio.localhost:{PORT}"} | named


# ---------- niche page (user studios) ----------
NICHE_JOB = {"state": "idle", "step": "", "error": "", "fit": None}


def _niche_yt():
    """A YouTube client for niche research when the user has connected their channel, else None (the research then skips the trend study)."""
    try:
        import upload

        return upload._service() if TOKEN.exists() else None
    except Exception:
        return None


def niche_view() -> dict:
    import niche

    return {"presets": [{k: p[k] for k in ("id", "name", "audience", "channel_angle", "starter_topics")} for p in niche.PRESETS],
            "current": niche.current(), "job": dict(NICHE_JOB), "setup": {"key": bool(llm.api_key()), "youtube": TOKEN.exists()}}


def _niche_start(build) -> None:
    """Research a chosen niche in the background: the subjects are checked against Wikipedia and screened, then the niche and its brief are saved for the user to read."""
    import niche
    import topicrank

    if not llm.api_key():
        raise ValueError("Add your OpenRouter key in Settings first: the niche research uses your own key.")
    if NICHE_JOB["state"] == "working":
        raise ValueError("The niche research is already running.")
    NICHE_JOB.update(state="working", step="checking the subjects in Wikipedia and what viewers watch", error="")

    def work():
        try:
            n = build()
            brief = niche.research(n, yt=_niche_yt(), premise_of=lambda t, a: topicrank.premise_check(t, a))
            niche.apply(n, brief)
            NICHE_JOB.update(state="done", step="")
        except Exception as e:
            NICHE_JOB.update(state="error", error=f"{type(e).__name__}: {e}"[:300], step="")

    threading.Thread(target=work, daemon=True).start()


def client_ip(handler) -> str:
    """The visitor's address. Behind the studio's own web proxy (it connects from this machine) the proxy's X-Forwarded-For names the real visitor, so wrong
    passwords are counted per visitor and not for everybody at once; from anywhere else the header is not believed."""
    ip = handler.client_address[0]
    fwd = (handler.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()  # the last entry is the one our proxy added; earlier ones came from the visitor
    return fwd if _is_proxy(ip) and fwd else ip


def _is_proxy(ip: str) -> bool:
    """Our own web proxy: this machine, or (in a user studio, which runs in a container) the gateway of the container's network, which is how Docker shows
    a connection that came through the published port. Nothing else is believed about who the visitor is."""
    if ip in ("127.0.0.1", "::1"):
        return True
    import ipaddress

    import tenantmode

    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return tenantmode.is_tenant() and a.version == 4 and a in ipaddress.ip_network("172.16.0.0/12") and int(a) % 256 == 1


def listen_addresses(claimed: bool) -> list[str]:
    """Where the dashboard listens. The owner's studio: loopback, plus STUDIO_BIND once a login exists. A user studio (in a container behind a published port): only
    STUDIO_BIND, from the start, because the invite page has to be reachable; until the login exists the studio answers nothing else."""
    import tenantmode

    bind = os.getenv("STUDIO_BIND", "").strip()
    if tenantmode.is_tenant() and bind:
        return [bind]
    return ["127.0.0.1"] + ([bind] if bind and claimed else [])


def _tenant_unclaimed() -> bool:
    import tenantmode

    return tenantmode.is_tenant() and not webauth.enabled()


KEY_FIELDS = {"openrouter_key": "OpenRouter", "extra_llm_key": "extra model provider", "gemini_api_key": "Gemini", "pexels_key": "Pexels",
              "pixabay_key": "Pixabay", "smithsonian_key": "Smithsonian", "youtube_api_key": "YouTube", "kaggle_api_token": "Kaggle", "anthropic_key": "Anthropic"}


def _check_key_field(st: dict, field: str, value: str) -> None:
    """A key goes only into its own service's field (22 Nov 2026: the FreeLLMAPI key was saved as the OpenRouter key; a saved key wins over .env,
    so every OpenRouter model answered 401 for a day). OpenRouter keys start with sk-or-; the same key is never saved under two services."""
    if field == "openrouter_key" and not value.startswith("sk-or-"):
        raise ValueError("that is not an OpenRouter key: OpenRouter keys start with sk-or- (a key from another service belongs in its own card)")
    for other, name in KEY_FIELDS.items():
        if other != field and st.get(other) and st.get(other) == value:
            raise ValueError(f"this key is already saved as the {name} key; each service needs its own key")


MAX_EDIT_BYTES = 4 * 1024**3


def replace_video(slug: str, stream, size: int) -> dict:
    """Put the owner's hand edit in place of a video. The new file must be a video of the same shape; the old one is kept beside it (video.before_edit.mp4).
    Every earlier check and approval is dropped: what they checked is not this file."""
    import shutil
    import tempfile

    import platforms
    import reviewer

    folder = config.OUT / safe_slug(slug)
    d = json.loads((folder / "meta.json").read_text())
    if d.get("video_id") or d.get("exported_at"):
        raise ValueError("this video has already been handed off")
    if not 0 < size <= MAX_EDIT_BYTES:
        raise ValueError("choose an MP4 of up to 4 GB")
    if shutil.disk_usage(folder).free < size + 1024**3:
        raise ValueError("there is not enough free disk space for this file")
    fd, name = tempfile.mkstemp(dir=folder, prefix=".edit-", suffix=".mp4")
    part = Path(name)
    try:
        with open(fd, "wb") as f:
            left = size
            while left:
                chunk = stream.read(min(1 << 20, left))
                if not chunk:
                    raise ValueError("the upload stopped before the end")
                f.write(chunk)
                left -= len(chunk)
        new, old = platforms.probe(part), platforms.probe(folder / "video.mp4")
        if not new:
            raise ValueError("this file is not a video the studio can read")
        if old and (new["height"] > new["width"]) != (old["height"] > old["width"]):
            raise ValueError("your edit has a different shape: export it upright for a Short, wide for a long video")
        keep = folder / "video.before_edit.mp4"
        if old and not keep.exists():
            (folder / "video.mp4").replace(keep)
        part.chmod(0o644)
        part.replace(folder / "video.mp4")
    finally:
        part.unlink(missing_ok=True)
    srt = folder / "captions.srt"
    moved = not old or abs(new["seconds"] - old["seconds"]) > 0.5
    if moved and srt.exists():
        srt.replace(folder / "captions.before_edit.srt")  # its times belong to the old cut

    def drop(r):
        reviewer.invalidate(r)
        r["approved"] = False
        for k in ("approved_by", "publish_at"):
            r.pop(k, None)
        r["edited_by_hand"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    records.update(folder, drop)
    return {"ok": True, "captions_set_aside": moved}


def channelauto_route(path: str, b: dict) -> dict:
    import autopilot
    import channelauto

    if __import__("tenantmode").is_tenant():
        raise ValueError("not available in a user studio")
    cid = safe_slug(str(b.get("id", "")))
    channelauto.channelconfig.load(cid)
    if path == "/api/channelauto/save":
        channelauto.save(cid, {k: b[k] for k in ("on", "short", "doc") if k in b}, autopilot.load_config())
    elif path == "/api/channelauto/topic":
        channelauto.add_topics(cid, [str(b.get("topic", ""))])
    elif path == "/api/channelauto/remove":
        channelauto.remove_topic(cid, str(b.get("topic", "")))
    else:
        raise ValueError("unknown action")
    return channelauto.view()


def posting_route(path: str, b: dict) -> dict:
    import posting

    if __import__("tenantmode").is_tenant():
        raise ValueError("not available in a user studio")
    if path == "/api/posting/save":
        st = load_settings()
        new = posting.merged(st, b)
        if str(b.get("key") or "").strip():
            _check_key_field(st, "posting", new["posting"]["key"])
        save_settings(new)
        return posting.view()
    if path == "/api/posting/accounts":
        return {"accounts": posting.accounts()}
    if path == "/api/posting/send":
        return {"platforms": posting.send(posting.find(safe_slug(str(b.get("slug", "")))), again=b.get("again") is True)}
    raise ValueError("unknown action")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _authed(self) -> bool:
        if _tenant_unclaimed():
            return False  # a user studio that nobody has claimed yet is never open
        return not webauth.enabled() or webauth.check_token(webauth.cookie_from(self.headers.get("Cookie", ""))) is not None

    def _page(self, b, code=200, extra=()):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def _redirect(self, where, extra=()):
        self.send_response(303)
        self.send_header("Location", where)
        self.send_header("Content-Length", "0")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()

    def _login(self):
        ip = client_ip(self)
        n = int(self.headers.get("Content-Length") or 0)
        form = parse_qs(self.rfile.read(min(n, 4096)).decode(errors="replace"))
        if not webauth.LIMITER.reserve(ip):  # the slot is taken before the check; a right password gives it back
            return self._page(webauth.login_page("Too many wrong attempts. Wait ten minutes and try again."), 429)
        if webauth.verify(form.get("email", [""])[0], form.get("password", [""])[0]):
            webauth.LIMITER.clear(ip)
            secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            cookie = f"{webauth.COOKIE}={webauth.make_token(webauth.owner_email())}; HttpOnly; SameSite=Strict; Path=/; Max-Age={webauth.SESSION_DAYS * 86400}{secure}"
            return self._redirect("/", [("Set-Cookie", cookie)])
        time.sleep(0.6)
        self._page(webauth.login_page("That email or password is not right."), 401)

    def _claim(self):
        ip = client_ip(self)
        n = int(self.headers.get("Content-Length") or 0)
        form = parse_qs(self.rfile.read(min(n, 4096)).decode(errors="replace"))
        tok, email = form.get("token", [""])[0], form.get("email", [""])[0]
        pw, pw2 = form.get("password", [""])[0], form.get("password2", [""])[0]
        if not webauth.CLAIM_LIMITER.reserve(ip):
            return self._page(webauth.claim_page(tok, "Too many tries. Wait ten minutes."), 429)
        if pw != pw2:
            return self._page(webauth.claim_page(tok, "The two passwords are different."), 400)
        try:
            webauth.claim(tok, email, pw)
        except ValueError as e:
            return self._page(webauth.claim_page(tok, str(e)), 400)
        webauth.CLAIM_LIMITER.clear(ip)
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        cookie = f"{webauth.COOKIE}={webauth.make_token(webauth.owner_email())}; HttpOnly; SameSite=Strict; Path=/; Max-Age={webauth.SESSION_DAYS * 86400}{secure}"
        return self._redirect("/", [("Set-Cookie", cookie)])

    def do_GET(self):
        if self.headers.get("Host", "") not in allowed_hosts():
            return self.send_error(403)
        u = urlparse(self.path)
        if u.path == "/healthz":
            return self.send_bytes(b"ok", "text/plain")
        if u.path == "/oauth/callback":
            if not self._authed():
                return self._redirect("/login")
            import ytweb

            q = parse_qs(u.query)
            if q.get("error"):
                return self._page(b'<p>Google sign-in was not allowed or was cancelled.</p><p><a href="/#youtube">Back to the YouTube page</a></p>', 400)
            try:
                ytweb.finish((q.get("code") or [""])[0], (q.get("state") or [""])[0], ytweb.redirect_uri() or "")
            except Exception as e:
                import html

                return self._page(f'<p>{html.escape(str(e))}</p><p><a href="/#youtube">Back to the YouTube page</a></p>'.encode(), 400)
            return self._redirect("/#youtube")
        if u.path == "/claim":
            tok = (parse_qs(u.query).get("token") or [""])[0]
            if webauth.enabled() or not webauth.invite_valid(tok):
                return self._page(b"This invite link is not valid any more. Ask for a new one.", 400)
            return self._page(webauth.claim_page(tok))
        if _tenant_unclaimed() and not u.path.startswith("/static/"):
            return self._page(b"This studio is not set up yet. Open the invite link you were sent.", 403)
        if u.path == "/login":
            return self._redirect("/") if self._authed() else self._page(webauth.login_page())
        if not u.path.startswith("/static/") and not self._authed():
            if u.path.startswith("/api/"):
                return self.send_json({"error": "sign in again"}, 401)
            return self._redirect("/login")
        try:
            self._get()
        except ValueError:  # a malformed video name is just not found
            self.send_error(404)

    def _get(self):
        u = urlparse(self.path)
        if u.path == "/":
            b = (config.ROOT / "dashboard.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif u.path == "/monitor":
            self.send_page_file("monitor.html")
        elif u.path == "/compute":  # the owner's own models across this PC, a VPS and Kaggle (computerouter.py); read only
            self.send_page_file("compute.html")
        elif u.path == "/api/compute":
            import tenantmode

            if tenantmode.is_tenant():  # a user studio never sees the owner's models, paths or GPU
                return self.send_json({"error": "only in the owner's studio"}, 404)
            import computerouter

            self.send_json(computerouter.view())
        elif u.path == "/notifications":
            self.send_page_file("notifications.html")
        elif u.path == "/mail":  # a small page just for the Gmail and Telegram settings (alerts.py), behind the same login as everything else
            self.send_page_file("mail.html")
        elif u.path == "/api/notifications":
            self.send_json(notifications_view())
        elif u.path == "/api/desk":
            import ownerdesk

            self.send_json(ownerdesk.view())
        elif u.path == "/api/reports":  # the Reports page (reportsview.py): read only, the owner's studio only, a listed name or the list
            import reportsview
            import tenantmode

            if tenantmode.is_tenant():
                return self.send_json({"error": "only in the owner's studio"}, 404)
            name = parse_qs(u.query).get("name", [""])[0]
            if not name:
                return self.send_json(reportsview.listing())
            r = reportsview.read(name)
            self.send_json(r) if r else self.send_json({"error": "no such report"}, 404)
        elif u.path == "/api/growth":
            self.send_json(growth_view())
        elif u.path in ("/api/tools", "/api/posting"):  # the owner's own tools (toolbox.py) and scheduler (posting.py); the view never holds the key
            import tenantmode

            if tenantmode.is_tenant():
                return self.send_json({"error": "only in the owner's studio"}, 404)
            self.send_json(__import__("toolbox" if u.path == "/api/tools" else "posting").view())
        elif u.path in ("/api/library", "/api/films") or u.path.startswith("/library/file/"):  # the Downloads page (libraryview.py): read only, the owner's studio only
            import libraryview
            import tenantmode

            if tenantmode.is_tenant():
                return self.send_json({"error": "only in the owner's studio"}, 404)
            if u.path == "/api/library":
                return self.send_json(libraryview.view())
            if u.path == "/api/films":
                try:
                    return self.send_json(libraryview.films(parse_qs(u.query).get("q", [""])[0]))
                except ValueError as e:
                    return self.send_json({"error": str(e)}, 400)
                except Exception:  # the Internet Archive did not answer
                    return self.send_json({"error": "The Internet Archive did not answer. Try again in a minute."}, 502)
            parts = [unquote(x) for x in u.path[len("/library/file/"):].split("/")]
            f = libraryview.file_path(*parts) if len(parts) == 2 else None
            self.send_ranged(f, libraryview.KINDS[f.suffix.lower()]) if f else self.send_error(404)
        elif u.path == "/now":
            self.send_page_file("now.html")
        elif u.path == "/api/now":
            import nowview

            self.send_json(nowview.build())
        elif u.path == "/channels":
            self.send_page_file("channels.html")
        elif u.path == "/api/social":
            import socialweb

            try:
                self.send_json(socialweb.view())
            except ValueError as e:
                self.send_json({"error": str(e)}, 400)
        elif u.path == "/api/channels":
            import channelsview

            self.send_json(channelsview.build())
        elif u.path == "/footage":
            self.send_page_file("footage.html")
        elif u.path == "/api/footage":
            import footageview

            self.send_json(footageview.build())
        elif u.path.startswith("/footage/file/"):
            self.serve_footage(u.path[len("/footage/file/"):])
        elif u.path == "/api/state":
            self.send_json(state())
        elif u.path == "/api/voice":
            self.send_json(__import__("localvoice").view())
        elif u.path == "/api/channelauto":
            if __import__("tenantmode").is_tenant():
                return self.send_json({"error": "only in the owner's studio"}, 404)
            self.send_json(__import__("channelauto").view())
        elif u.path == "/api/autopilot":
            import autopilot
            import newswatch

            self.send_json({**autopilot_view(), "config": autopilot.load_config(), "status": autopilot.status(), "doc_length": doc_length_view(),
                            "news": newswatch.latest_digest(), "trends": __import__("trendwatch").latest(), "taking_off": __import__("trendinbox").taking_off(),
                            "growth": __import__("growthview").view(),
                            "demand": __import__("searchdemand").latest(),
                            "comments": __import__("commentinsights").latest(),
                            "agent_config": __import__("agent").load_config(),
                            "channels": {"refs": __import__("channelwatch").load_refs(), "digest": __import__("channelwatch").latest(),
                                         "meta": __import__("channelwatch").load_meta(), "max": __import__("channelwatch").MAX_REFS,
                                         "suggestions": __import__("channelwatch").suggest(__import__("trendwatch").latest())},
                            "free_only": __import__("llm").free_only(),  # paid models off: Autopilot makes videos with free models and free pictures
                            "timer_installed": timer_installed("story-autopilot.timer"),
                            "proposals": [t for t in (json.loads(newswatch.TOPICS_FILE.read_text()) if newswatch.TOPICS_FILE.exists() else []) if t["status"] == "proposed"],
                            "news_queue": [t for t in (json.loads(newswatch.NEWS_QUEUE.read_text()) if newswatch.NEWS_QUEUE.exists() else []) if t["status"] == "queued"]})
        elif u.path == "/api/risk":
            self.send_json(risk_view())
        elif u.path == "/api/agent":
            self.send_json(agent_view())
        elif u.path == "/api/free":
            self.send_json(__import__("freesetup").view())
        elif u.path == "/api/llm":
            self.send_json(llm_view())
        elif u.path == "/api/youtube":
            self.send_json(yt_status())
        elif u.path == "/api/niche":
            import tenantmode

            self.send_json(niche_view()) if tenantmode.is_tenant() else self.send_json({"error": "only in a user studio"}, 404)
        elif u.path == "/api/log":
            jid = parse_qs(u.query).get("id", [""])[0]
            f = LOGS / f"{re.sub(r'[^A-Za-z0-9_-]', '', jid)}.log"
            self.send_json({"text": f.read_text(errors="replace")[-8000:] if f.exists() else ""})
        elif u.path.startswith("/branding/") and u.path[10:] in ("avatar.png", "banner.png", "description.txt"):
            f = config.ROOT / "branding" / u.path[10:]
            if not f.exists():
                return self.send_error(404)
            self.send_bytes(f.read_bytes(), "image/png" if f.suffix == ".png" else "text/plain; charset=utf-8")
        elif u.path.startswith("/captions/") and u.path.endswith(".srt"):
            f = config.OUT / safe_slug(u.path[10:-4]) / "captions.srt"
            if not f.exists():
                return self.send_error(404)
            b = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/x-subrip; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{f.parent.name}.srt"')
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        elif u.path.startswith("/static/"):
            self.serve_static(u.path[8:])
        elif u.path.startswith("/thumbopt/"):
            slug, _, n = u.path[10:].partition("/")
            vf = config.OUT / safe_slug(slug)
            try:
                rel = thumb_option(vf, json.loads((vf / "meta.json").read_text()), re.sub(r"[^0-9]", "", n))
            except (OSError, ValueError):
                rel = None
            self.send_bytes((vf / rel).read_bytes(), "image/jpeg") if rel else self.send_error(404)
        elif u.path.startswith("/cover/"):
            self.serve_cover(u.path[7:])
        elif u.path.startswith("/thumb/"):
            self.serve_thumb(u.path[7:])
        elif u.path.startswith("/video/"):
            self.serve_video(u.path[7:])
        else:
            self.send_error(404)

    def serve_static(self, name):
        p = (config.ROOT / "static" / name).resolve()
        if not p.is_file() or config.ROOT / "static" not in p.parents:
            return self.send_error(404)
        kind = {".svg": "image/svg+xml", ".woff2": "font/woff2", ".css": "text/css", ".png": "image/png", ".webmanifest": "application/manifest+json"}.get(p.suffix, "application/octet-stream")
        self.send_bytes(p.read_bytes(), kind)

    def serve_cover(self, slug):
        """The picture chosen for the video as YouTube will show it: a Short's vertical cover, or a documentary's chosen thumbnail. Only a file inside its thumbs folder."""
        try:
            folder = config.OUT / safe_slug(slug)
            meta = json.loads((folder / "meta.json").read_text())
            f = (folder / (meta.get("cover") if meta.get("format", "short") == "short" and meta.get("cover") else meta.get("thumbnail") or "x")).resolve()
        except (ValueError, OSError):
            return self.send_error(404)
        if not f.is_file() or (folder / "thumbs").resolve() not in f.parents:
            return self.send_error(404)
        self.send_bytes(f.read_bytes(), "image/png" if f.suffix == ".png" else "image/jpeg")

    def serve_thumb(self, slug):
        """First-seconds frame of the video, cached as a small jpg."""
        slug = safe_slug(slug)
        video, out = config.OUT / slug / "video.mp4", config.CACHE / "thumbs" / f"{slug}.jpg"
        if not video.exists():
            return self.send_error(404)
        if not out.exists() or out.stat().st_mtime < video.stat().st_mtime:
            out.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "8", "-i", str(video), "-frames:v", "1", "-vf", "scale=640:-2", str(out)])
            if not out.exists():  # clip shorter than 8 s
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-frames:v", "1", "-vf", "scale=640:-2", str(out)])
        if not out.exists():
            return self.send_error(404)
        self.send_bytes(out.read_bytes(), "image/jpeg")

    def send_page_file(self, name):
        """One of the small pages (now, footage, channels): a file that cannot be read is a clean 500, not a dropped connection."""
        try:
            data = (config.ROOT / name).read_bytes()
        except OSError:
            return self.send_error(500, "page file missing")
        self.send_bytes(data, "text/html; charset=utf-8")

    def send_bytes(self, b, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-cache" if kind == "text/css" else "max-age=3600")
        self.end_headers()
        self.wfile.write(b)

    def serve_footage(self, rest):
        """/footage/file/<scope>/<run_id>/<kind>: only a file that the run's own record lists, and only of a known kind."""
        import footagestore

        parts = rest.split("/")
        p = footagestore.file_path(*parts) if len(parts) == 3 else None
        if p is None:
            return self.send_error(404)
        kind = {".mp4": "video/mp4", ".jpg": "image/jpeg", ".json": "application/json", ".log": "text/plain; charset=utf-8"}.get(p.suffix, "application/octet-stream")
        self.send_ranged(p, kind)

    def serve_video(self, slug):
        p = (config.OUT / safe_slug(slug) / "video.mp4")
        if not p.exists():
            return self.send_error(404)
        self.send_ranged(p, "video/mp4")

    def send_ranged(self, p, content_type):
        size = p.stat().st_size
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m and not (m.group(1) or m.group(2)):
            m = None
        if m:
            if not m.group(1):  # bytes=-N: the last N bytes
                start = max(size - int(m.group(2)), 0)
            else:
                start = int(m.group(1))
                if m.group(2):
                    end = min(int(m.group(2)), size - 1)
            if start >= size or start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(end - start + 1))
        if m:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with p.open("rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin", "")
        if host not in allowed_hosts() or (origin and urlparse(origin).netloc != host):
            return self.send_json({"error": "forbidden"}, 403)
        path = urlparse(self.path).path
        if path == "/claim":
            return self._claim()
        if path == "/login":
            return self._login()
        if path == "/logout":
            webauth.revoke(webauth.cookie_from(self.headers.get("Cookie", "")))
            return self._redirect("/login", [("Set-Cookie", f"{webauth.COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")])
        if not self._authed():
            return self.send_json({"error": "sign in again"}, 401)
        n = int(self.headers.get("Content-Length") or 0)
        if path == "/api/social/upload":  # the raw mp4 of a post the owner writes (socialown.py); not JSON
            import socialown
            import tenantmode

            try:
                if tenantmode.is_tenant():
                    raise ValueError("not available in a user studio")
                return self.send_json({"id": socialown.save_media(self.rfile, n)})
            except Exception as e:
                self.close_connection = True  # the body may be half read
                return self.send_json({"error": f"{e}"}, 400)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            self.send_json(self.route(urlparse(self.path).path, body))
        except Exception as e:
            self.send_json({"error": f"{e}"}, 400)

    def do_PUT(self):
        """Two uses: the owner's own edit of a video (replace_video) and the owner's own clips (myclips.add). The same host, origin and login checks as do_POST; the file is streamed to disk, never held in memory."""
        host, origin, u = self.headers.get("Host", ""), self.headers.get("Origin", ""), urlparse(self.path)
        self.close_connection = True  # a refused upload is not read to its end
        if host not in allowed_hosts() or (origin and urlparse(origin).netloc != host):
            return self.send_json({"error": "forbidden"}, 403)
        if not self._authed():
            return self.send_json({"error": "sign in again"}, 401)
        if u.path == "/api/library/add":
            import myclips
            import tenantmode

            if tenantmode.is_tenant():
                return self.send_json({"error": "only in the owner's studio"}, 404)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                return self.send_json(myclips.add(self.rfile, int(self.headers.get("Content-Length") or 0), q.get("set", ""), q.get("name", ""), q.get("basis", ""), q.get("note", ""), q.get("shows", "")))
            except Exception as e:
                return self.send_json({"error": f"{e}"}, 400)
        if u.path != "/api/video/replace":
            return self.send_json({"error": "not found"}, 404)
        try:
            self.send_json(replace_video(parse_qs(u.query).get("slug", [""])[0], self.rfile, int(self.headers.get("Content-Length") or 0)))
        except Exception as e:
            self.send_json({"error": f"{e}"}, 400)

    def route(self, path, b):
        if path.startswith("/api/posting/"):  # the owner's own scheduler (posting.py): off until they save a key and switch it on
            return posting_route(path, b)
        if path == "/api/voice":
            import localvoice

            if b.get("engine") not in localvoice.ENGINES:
                raise ValueError("choose one of the two voices")
            if b["engine"] == "kokoro" and not localvoice.installed():
                raise ValueError("download the voice first")
            st = load_settings()
            st["voice_engine"] = b["engine"]
            save_settings(st)
            return localvoice.view()
        if path.startswith("/api/channelauto/"):  # each channel's own share of Autopilot (channelauto.py)
            return channelauto_route(path, b)
        if path.startswith("/api/desk/"):  # the owner's task bar and standing advice (ownerdesk.py): notes and advice only, never a switch
            import ownerdesk

            return ownerdesk.handle(path, b)
        if path.startswith("/api/social/"):  # Buffer accounts and channel ticks (socialweb.py); a key goes in and never comes back
            import socialweb

            return socialweb.handle(path, b)
        if path == "/api/job/stop":
            return stop_job(str(b.get("id", "")))
        if path == "/api/job":
            import tenantmode

            if tenantmode.is_tenant() and b.get("cmd") in AI_JOBS and not sys.modules["llm"].api_key():
                raise ValueError("Add your own OpenRouter key in Settings first: this uses your key.")
            args = [str(a) for a in b.get("args", [])]
            return {"id": start_job(b["cmd"], args)}
        if path == "/api/queue/add":
            t = b["topic"].strip()
            if t:
                import topicqueue

                topicqueue.append_unique(t)
            return {"ok": True}
        if path == "/api/queue/remove":
            import topicqueue

            topicqueue.remove(b["index"])
            return {"ok": True}
        if path == "/api/rules/doc-length":
            return set_doc_length(b)
        if path == "/api/autopilot/config":
            import autopilot

            cfg = autopilot.load_config()
            new = validate_autopilot_config(b)
            if new.get("enabled") and __import__("tenantmode").is_tenant():  # a user studio starts only with the user's own key and a plan they have confirmed
                if not sys.modules["llm"].api_key():
                    raise ValueError("Add your own OpenRouter key in Settings before turning Autopilot on.")
                if not __import__("niche").current()["brief"] or not __import__("niche").current()["brief"].get("confirmed"):
                    raise ValueError("Choose your niche and confirm the plan on the Niche page before turning Autopilot on.")
            cfg.update(new)
            autopilot.save_config(cfg)
            return {"ok": True}
        if path == "/api/agent/config":
            return {"config": agent_config(b)}
        if path == "/api/agent/strategy":
            return {"strategy": agent_strategy(b)}
        if path == "/api/agent/profile":
            return {"profile": agent_profile(b)}
        if path in ("/api/agent/read", "/api/notifications/read"):
            return agent_read()
        if path == "/api/autopilot/hold":
            p = config.OUT / safe_slug(b["slug"]) / "meta.json"
            d = json.loads(p.read_text())
            if d.get("video_id") and b["hold"]:
                raise ValueError("already uploaded: change or delete it in YouTube Studio")
            records.update(p.parent, lambda r: set_hold(r, bool(b["hold"])))
            return {"ok": True}
        if path == "/api/llm/config":
            import llm

            b = dict(b)
            key = b.pop("key", None)
            clear = b.pop("clear_key", False)
            akey = b.pop("anthropic_key", None)
            aclear = b.pop("clear_anthropic_key", False)
            clean = llm.validate_config(b)
            cfg = llm.load_config()
            cfg.update({k: v for k, v in clean.items() if k != "models"})
            cfg["models"].update(clean.get("models", {}))
            if not llm.zero_dollar(cfg) and (cfg["enabled"] or cfg["free"]) and not (llm.api_key() or llm.anthropic_key() or (key or "").strip() or (akey or "").strip()):
                raise ValueError("save your OpenRouter or Anthropic key before turning it on")
            llm.save_config(cfg)
            st = load_settings()
            if aclear:
                st.pop("anthropic_key", None)
                save_settings(st)
            elif akey and akey.strip():
                akey = __import__("anthropickey").check_format(akey)  # the same checks as /api/key/save (30 Nov 2026: this path skipped them)
                _check_key_field(st, "anthropic_key", akey)
                changed = st.get("anthropic_key") != akey
                st["anthropic_key"] = akey
                save_settings(st)
                if changed:
                    __import__("llm").anthropic_clear_state()
            if clear:
                st.pop("openrouter_key", None)
                save_settings(st)
            elif key and key.strip():
                key = key.strip()
                if not 10 <= len(key) <= 300 or re.search(r"\s", key):
                    raise ValueError("that does not look like an API key")
                _check_key_field(st, "openrouter_key", key)
                st["openrouter_key"] = key
                save_settings(st)
            return {"ok": True}
        if path in ("/api/free/on", "/api/free/key"):  # the studio at $0 (freesetup.py); the view never holds a key
            import freesetup

            if __import__("tenantmode").is_tenant():
                raise ValueError("not available in a user studio")
            if path == "/api/free/on":
                return freesetup.turn_on()
            st, env, value = load_settings(), str(b.get("env", "")), str(b.get("value", "")).strip()
            new = freesetup.put_key(st, env, value)
            field = next((k for k in new if k != "free_keys" and new.get(k) != st.get(k)), None)
            if field:
                _check_key_field(st, field, value)
            save_settings(new)  # owner-only file
            return freesetup.view()
        if path == "/api/llm/test":
            import llm

            return llm.test_call(str(b.get("role", "cheap")))
        if path == "/api/channels/add":
            import channelwatch

            channelwatch.add_ref(str(b["ref"]))
            return {"ok": True}
        if path == "/api/channels/remove":
            import channelwatch

            channelwatch.remove_ref(str(b["ref"]))
            return {"ok": True}
        if path == "/api/news/queue":
            import newswatch

            newswatch.queue_news_topic(str(b["topic"]), [str(x) for x in b.get("sources", [])], str(b.get("week", "")))
            topics = json.loads(newswatch.TOPICS_FILE.read_text()) if newswatch.TOPICS_FILE.exists() else []
            for t in topics:
                if t["topic"] == b["topic"]:
                    t["status"] = "queued"
            newswatch.TOPICS_FILE.write_text(json.dumps(topics, indent=2))
            return {"ok": True}
        if path == "/api/video/approve":
            p = config.OUT / safe_slug(b["slug"]) / "meta.json"
            d = json.loads(p.read_text())
            records.merge(p.parent, {"approved": True, "approved_by": "you"})
            return {"ok": True}
        if path == "/api/thumbs/choose":
            p = config.OUT / safe_slug(b["slug"]) / "meta.json"
            d = json.loads(p.read_text())
            chosen = thumb_option(p.parent, d, b.get("n"))
            if not chosen:
                raise ValueError("no such thumbnail")
            import reviewer

            def pick_thumb(r):
                r["thumbnail"] = chosen
                reviewer.invalidate(r)

            records.update(p.parent, pick_thumb)
            return {"ok": True}
        if path == "/api/video/update":
            p = config.OUT / safe_slug(b["slug"]) / "meta.json"
            d = json.loads(p.read_text())
            if d.get("video_id"):
                raise ValueError("already uploaded")
            edits = {k: b[k] for k in ("title", "description") if k in b}
            import reviewer

            def apply_edits(r):
                r.update(edits)
                reviewer.invalidate(r)

            records.update(p.parent, apply_edits)
            return {"ok": True}
        if path == "/api/sources/test":  # read-only: one live search per library; keys are used, never returned
            import openmedia

            return {"ok": True, "rows": openmedia.selftest(str(b.get("query") or "pyramids")[:60])}
        if path == "/api/extra-llm/save":  # the owner's own OpenAI-compatible provider: address, model names and switches (the key goes through /api/key/save)
            if __import__("tenantmode").is_tenant():
                raise ValueError("not available in a user studio")
            import llm

            url, local, on = str(b.get("url", "")).strip(), bool(b.get("local")), bool(b.get("on"))
            ok, why = llm.extra_url_ok(url, local)
            if not ok:
                raise ValueError(why)
            names = {}
            for role in ("script", "review"):
                raw = str(b.get(role, "")).strip()[:300]
                parts = [x.strip() for x in raw.split(",") if x.strip()]
                if len(parts) > 6 or any(not llm._MODEL_NAME.match(x) for x in parts):
                    raise ValueError(f"the {role} model names may hold letters, digits and . _ : / - only, separated by commas (at most 6)")
                names[role] = ", ".join(parts)
            why = llm.judge_names_problem(llm._extra_models_of(names["script"]), llm._extra_models_of(names["review"]))
            if why:  # the model that wrote a script is never its judge
                raise ValueError(why)
            st = load_settings()
            st.update(extra_llm_on=on, extra_llm_url=url, extra_llm_local=local, extra_llm_models=names)
            save_settings(st)
            llm._url_cache.clear()
            llm._catalog.clear()
            return {"ok": True, "status": extra_llm_status()}
        if path == "/api/extra-llm/test":  # one tiny question to the first model: reports whether it answered and how fast; never the key
            if __import__("tenantmode").is_tenant():
                raise ValueError("not available in a user studio")
            import time as _t

            import llm

            if not (llm.extra_models("script") or llm.extra_models("review")):
                return {"ok": False, "detail": "Switch the provider on, save a key, an address your rules accept, and at least one model name first."}
            # 20 Nov 2026: the test asked only the first script model, which the proxy had marked "exhausted" for hours, and showed a bare
            # "429 Too Many Requests". Now: the provider's own status for every saved model (no request), then one small question to the first
            # usable writer and the first usable judge, with the provider's reason and the time to try again when it refuses.
            llm._catalog.clear()
            rows, first = [], None
            for role in ("script", "review"):
                mids = llm.extra_models(role)
                if not mids:
                    rows.append({"role": role, "model": "", "ok": False, "detail": "no usable model on this list (a judge cannot be a script model or a router such as auto)"})
                    continue
                for mid in mids:
                    name, st = mid[len(llm.EXTRA_PREFIX):], llm.extra_status(mid)
                    if st in llm.UNUSABLE:
                        rows.append({"role": role, "model": name, "ok": False, "detail": f"the provider says {st}; not asked"})
                        continue
                    t0 = _t.monotonic()
                    try:
                        text = llm.extra_ping(mid)
                        row = {"role": role, "model": name, "ok": bool(text.strip()), "seconds": round(_t.monotonic() - t0, 1), "detail": "answered" if text.strip() else "empty answer"}
                    except Exception as e:
                        row = {"role": role, "model": name, "ok": False, "seconds": round(_t.monotonic() - t0, 1), "detail": llm.extra_error(e)[:200]}
                    rows.append(row)
                    first = first or row
                    break
            top = first or rows[0]
            out = {"ok": any(r["ok"] for r in rows if r.get("seconds") is not None) and all(r["ok"] for r in rows if r.get("seconds") is not None),
                   "model": top.get("model", ""), "detail": top["detail"], "rows": rows}
            if top.get("seconds") is not None:
                out["seconds"] = top["seconds"]
            return out
        if path == "/api/key/save":
            which, value = str(b.get("which", "")), str(b.get("value", "")).strip()
            field = {"openrouter": "openrouter_key", "pexels": "pexels_key", "pixabay": "pixabay_key", "smithsonian": "smithsonian_key", "extra_llm": "extra_llm_key", "youtube": "youtube_api_key",
                     "kaggle": "kaggle_api_token", "gemini": "gemini_api_key", "anthropic": "anthropic_key"}.get(which)
            if which == "extra_llm" and __import__("tenantmode").is_tenant():
                raise ValueError("not available in a user studio")
            if not field:
                raise ValueError("unknown key")
            if which == "kaggle":
                value = __import__("kagglekey").check_format(value)  # KGAT_ tokens only; refused in a user studio (kagglekey.py)
            if which == "gemini":
                value = __import__("geminikey").check_format(value)  # Google AI Studio keys only (AIza...), geminikey.py
            if which == "anthropic":
                value = __import__("anthropickey").check_format(value)  # sk-ant-api keys only: no Admin key, no Claude.ai token, not in a user studio (anthropickey.py)
            if not 10 <= len(value) <= 300 or re.search(r"\s", value):
                raise ValueError("that does not look like an API key")
            st = load_settings()
            _check_key_field(st, field, value)
            changed = st.get(field) != value
            st[field] = value
            save_settings(st)  # owner-only file; the key is never sent back to a browser
            if which == "anthropic" and changed:
                __import__("llm").anthropic_clear_state()  # the old key's status and model list say nothing about the new one
            if which == "openrouter" and __import__("tenantmode").is_tenant():
                __import__("tenantmode").on_key_saved()
            return {"ok": True}
        if path in ("/api/anthropic/test", "/api/anthropic/remove", "/api/anthropic/config"):  # the owner's Anthropic key (anthropickey.py): a free read-only test, removal, or Claude's switch, cap and models; the key is never returned
            import anthropickey
            import llm

            if __import__("tenantmode").is_tenant():
                raise ValueError("not available in a user studio")
            st = load_settings()
            if path == "/api/anthropic/remove":
                save_settings(anthropickey.remove(st))
                return {"ok": True, "detail": "The Anthropic key was removed from Settings and Claude was switched off (an ANTHROPIC_API_KEY in .env, if any, still applies)."}
            if path == "/api/anthropic/test":
                return anthropickey.test(llm.anthropic_key())
            upd = {k: b[k] for k in ("anthropic_on", "anthropic_daily_usd", "anthropic_models") if k in b}
            clean = llm.validate_config(upd)
            if clean.get("anthropic_on") and not llm.anthropic_key():
                raise ValueError("save and test an Anthropic key before switching Claude on")
            cfg = llm.load_config()
            cfg.update({k: v for k, v in clean.items() if k != "anthropic_models"})
            cfg["anthropic_models"].update(clean.get("anthropic_models", {}))
            if cfg["anthropic_on"] and not any(cfg["anthropic_models"].values()):
                raise ValueError("pick a Claude model for at least one job before switching Claude on")
            llm.save_config(cfg)
            return {"ok": True, "detail": "Claude settings saved."}
        if path in ("/api/gemini/test", "/api/gemini/remove"):  # the owner's Gemini key (geminikey.py): read-only test or removal; the key is never returned
            import geminikey

            st = load_settings()
            if path == "/api/gemini/remove":
                st.pop(geminikey.FIELD, None)
                save_settings(st)
                return {"ok": True, "detail": "The Gemini key was removed from Settings (a GEMINI_API_KEY in .env, if any, still applies)."}
            return geminikey.test(st.get(geminikey.FIELD, ""))
        if path in ("/api/kaggle/test", "/api/kaggle/remove"):  # the owner's Kaggle token (kagglekey.py): read-only test or removal; the token is never returned
            import kagglekey

            if __import__("tenantmode").is_tenant():
                raise ValueError("not available in a user studio")
            st = load_settings()
            if path == "/api/kaggle/remove":
                st.pop(kagglekey.FIELD, None)
                save_settings(st)
                return {"ok": True, "detail": "The Kaggle token was removed from this studio."}
            return kagglekey.test(st.get(kagglekey.FIELD, ""))
        if path == "/api/alerts":  # (the owner's studio only) Gmail for the hub's sign-in codes, Telegram for studio alerts: secrets in, never out (alerts.py)
            if __import__("tenantmode").is_tenant():
                raise ValueError("not available in a user studio")
            act, which = str(b.get("action", "")), str(b.get("which", ""))
            if (act, which) == ("save", "gmail"):
                alerts.save_gmail(b.get("address"), b.get("password"))
                msg = "Gmail saved and hidden. Press Send a test email."
            elif (act, which) == ("save", "telegram"):
                name = alerts.save_telegram(b.get("token"))
                msg = f"Saved. Now open @{name} in Telegram, press Start, send it any word, then press Find my chat." if name else "Saved. Open your bot in Telegram, press Start and send it any word."
            elif (act, which) == ("find", "telegram"):
                msg = alerts.find_chat()
            elif (act, which) == ("test", "gmail"):
                msg = alerts.test_gmail()
            elif (act, which) == ("test", "telegram"):
                msg = alerts.test_telegram()
            elif (act, which) == ("remove", "gmail"):
                alerts.remove_gmail()
                msg = "Gmail removed."
            elif (act, which) == ("remove", "telegram"):
                alerts.remove_telegram()
                msg = "Telegram removed."
            else:
                raise ValueError("unknown action")
            return {"ok": True, "message": msg, "alerts": alerts.status()}
        if path == "/api/settings":
            s = load_settings()
            if b.get("pexels_key"):
                s["pexels_key"] = b["pexels_key"].strip()
            save_settings(s)
            return {"ok": True}
        if path == "/api/youtube/secret":
            try:
                d = json.loads(b["json"])
            except ValueError:
                raise ValueError("that text is not valid JSON; paste the whole downloaded file")
            if not ({"installed", "web"} & d.keys()):
                raise ValueError("this is not an OAuth client JSON (expected an 'installed' or 'web' section; create a Desktop app client)")
            if "installed" not in d:
                raise ValueError("the client type must be 'Desktop app', but this one is 'Web application'")
            SECRET.write_text(json.dumps(d, indent=2))
            SECRET.chmod(0o600)
            TOKEN.unlink(missing_ok=True)
            return {"ok": True}
        if path == "/api/youtube/connect":
            if __import__("tenantmode").is_tenant():
                raise ValueError("Use Sign in with Google on this page: the desktop sign-in would open a browser on the server, not on your device.")
            if not SECRET.exists():
                raise ValueError("save client_secret.json first")
            if YT_STATE["connecting"]:
                raise ValueError("already waiting for Google sign-in")
            threading.Thread(target=yt_connect, daemon=True).start()
            return {"ok": True}
        if path.startswith("/api/niche/"):
            import niche
            import tenantmode

            if not tenantmode.is_tenant():
                raise ValueError("only in a user studio")
            if path == "/api/niche/choose":
                chosen = niche.preset(str(b.get("id", "")))
                if not chosen:
                    raise ValueError("unknown niche")
                _niche_start(lambda: chosen)
                return {"ok": True}
            if path == "/api/niche/custom":
                desc = str(b.get("description", ""))
                if not sys.modules["llm"].api_key():  # `llm` is imported inside other branches of this function, so the module is reached by name
                    raise ValueError("Add your OpenRouter key in Settings first: the niche check uses your own key.")
                fit = niche.fit_check(desc)
                NICHE_JOB["fit"] = fit
                if not fit["fit"]:
                    return {"ok": True, **fit}
                _niche_start(lambda: niche.build_custom(desc, fit))
                return {"ok": True, **fit}
            if path == "/api/niche/confirm":
                return {"ok": True, "brief": niche.confirm()}
        if path == "/api/youtube/web-start":
            import ytweb

            uri = ytweb.redirect_uri()
            if not uri:
                raise ValueError("This studio has no public address set, so Google cannot send you back to it.")
            return {"url": ytweb.start(uri)}
        if path == "/api/youtube/disconnect":
            TOKEN.unlink(missing_ok=True)
            if __import__("tenantmode").is_tenant():
                __import__("ytweb").release()  # the channel can then be connected to the studio that really owns it
            return {"ok": True}
        raise ValueError("unknown endpoint")



if __name__ == "__main__":
    import tenantmode

    if tenantmode.is_tenant():
        tenantmode.apply_defaults()
        webauth.LIMITER.global_max = 30  # guessing from many addresses at once is stopped too (a sign-in that works gives its slot back; a signed-in session is not affected)
        webauth.CLAIM_LIMITER.global_max = 30
    print(f"Dashboard: http://studio.localhost:{PORT}   (also http://127.0.0.1:{PORT})")
    addrs = listen_addresses(webauth.enabled())
    if os.getenv("STUDIO_BIND", "").strip() and len(addrs) == 1 and addrs[0] == "127.0.0.1":
        print("STUDIO_BIND ignored: set a password first with python set_password.py")
    for extra in addrs[1:]:
        threading.Thread(target=ThreadingHTTPServer((extra, PORT), H).serve_forever, daemon=True).start()
        print(f"Also listening on {extra}:{PORT} behind the login")
    ThreadingHTTPServer((addrs[0], PORT), H).serve_forever()
