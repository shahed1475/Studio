"""The owner's Anthropic API key (30 Nov 2026, the owner's approval): saved from Settings, kept hidden, tested with one free read-only call.

The key lives in settings.json `anthropic_key` (mode 0600, not in git, never sent to a browser); llm.anthropic_key() reads it (a saved key wins over
ANTHROPIC_API_KEY in .env). The test is the Models API (GET /v1/models through the official SDK, llm.anthropic_models): it costs nothing, proves the
key and returns the models the account may use, which are the only ones Settings offers. Every model host lives in llm.py.
Not in a user studio. API use is billed by Anthropic separately from any Claude.ai plan; the account balance cannot be read with an ordinary key, so the
studio's own caps (llm.json `anthropic_daily_usd`, the studio's daily cap, autopilot.MAX_VIDEO_COST) are the guard, plus a spend limit in the Console.
"""
import re
import time

import llm

FIELD = "anthropic_key"
KEY = re.compile(r"^sk-ant-api\d{2}-[A-Za-z0-9_-]{20,250}$")  # Anthropic API keys look like sk-ant-api03-...


def _tenant() -> bool:
    try:
        import tenantmode

        return tenantmode.is_tenant()
    except Exception:
        return False


def check_format(value: str) -> str:
    """The key, trimmed, or ValueError with a plain reason. The value itself is never put in the message."""
    v = str(value or "").strip()
    if _tenant():
        raise ValueError("not available in a user studio")
    if v.startswith("sk-ant-admin"):
        raise ValueError("that is an Anthropic Admin key: it manages the organisation and must not run the studio. Make an ordinary API key at console.anthropic.com > API keys")
    if v.startswith("sk-ant-oat") or v.startswith("sk-ant-ort"):
        raise ValueError("that is a Claude.ai sign-in token, not an API key: make an API key at console.anthropic.com > API keys (API use is billed separately from a Claude plan)")
    if not KEY.match(v):
        raise ValueError("that is not an Anthropic API key: it should start with sk-ant-api (console.anthropic.com > API keys)")
    return v


def saved(settings: dict) -> str:
    """"saved" (in Settings), "env" (only ANTHROPIC_API_KEY in .env) or ""."""
    import os

    if _tenant():
        return ""
    if settings.get(FIELD):
        return "saved"
    return "env" if os.getenv("ANTHROPIC_API_KEY") else ""


def test(key: str, list_models=None) -> dict:
    """{"ok", "status", "label", "detail", "seconds", "models"}: one free read-only request. Never returns or logs the key."""
    if not key:
        llm.anthropic_set_state("not_configured", "No Anthropic key is saved yet.", models=[])
        return {"ok": False, "status": "not_configured", "label": llm.ANTHROPIC_LABELS["not_configured"], "detail": "No Anthropic key is saved yet."}
    t0 = time.monotonic()
    try:
        models = (list_models or llm.anthropic_models)(key)
    except Exception as e:  # the SDK's typed errors, mapped to a status
        status, said = llm.anthropic_error(e)
        said = llm.scrub(said).replace(key, "***")
        llm.anthropic_set_state(status, said)
        return {"ok": False, "status": status, "label": llm.ANTHROPIC_LABELS.get(status, status), "detail": said, "seconds": round(time.monotonic() - t0, 1)}
    secs = round(time.monotonic() - t0, 1)
    claude = sorted({m for m in models if llm.ANTHROPIC_ID.match(str(m))})
    detail = f"Anthropic accepted the key ({secs} s) and lists {len(claude)} Claude models for this account. Nothing was charged."
    llm.anthropic_set_state("connected", detail, models=claude)
    return {"ok": True, "status": "connected", "label": llm.ANTHROPIC_LABELS["connected"], "detail": detail, "seconds": secs, "models": claude}


def remove(settings: dict) -> dict:
    """Takes the key out of Settings and switches Claude off; the status and model list are forgotten. A key in .env, if any, still applies."""
    settings.pop(FIELD, None)
    cfg = llm.load_config()
    if cfg.get("anthropic_on"):
        cfg["anthropic_on"] = False
        llm.save_config(cfg)
    llm.anthropic_clear_state()
    return settings


def summary(settings: dict, now=None) -> dict | None:
    """What the Settings card shows. Holds no key. None in a user studio (the card is hidden there)."""
    if _tenant():
        return None
    cfg = llm.load_config()
    st = llm.anthropic_state()
    key = saved(settings)
    status = st.get("status") or ("not_configured" if not key else "")
    return {"key": key, "on": bool(cfg.get("anthropic_on")), "cap": cfg.get("anthropic_daily_usd"), "models": dict(cfg.get("anthropic_models") or {}),
            "roles": list(llm.ANTHROPIC_ROLES), "available": list(st.get("models") or []), "status": status,
            "label": llm.ANTHROPIC_LABELS.get(status, "Not tested yet") if status else "Not tested yet", "detail": st.get("detail", ""), "checked_at": st.get("checked_at", ""),
            "spent_today": round(llm.anthropic_spent_today(now), 4), "prices": {m: list(p) for m, p in llm.ANTHROPIC_PRICES.items()}}
