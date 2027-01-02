"""Running the studio at $0 (2 Jan 2027, the owner has no money to spend): which free service does each job, which free keys are still missing, and the one switch.

The switch is the daily cap at $0 (llm.ZERO_DOLLAR): every paid model, paid picture and paid clip is refused and every free path is on. The jobs, services, links and
limits are in config/free_setup.json. A key is read from .env first, then from Settings (settings.json); its value is never returned, printed or logged.

    python run.py free        # what is ready and what is missing
    python run.py free on     # set the daily cap to $0
"""
import json
import re
from pathlib import Path

import config
import llm

FILE = config.ROOT / "config" / "free_setup.json"
VALUE = re.compile(r"^[A-Za-z0-9._-]{16,200}$")


def jobs() -> list[dict]:
    return json.loads(Path(FILE).read_text())["jobs"]


def _settings() -> dict:
    try:
        return json.loads(llm.SETTINGS_FILE.read_text()) if llm.SETTINGS_FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def saved(job: dict) -> bool:
    """Every key this job needs is there (or it needs none)."""
    if job["id"] == "music":  # the tracks live on the owner's PC (music/ is not in git), so they are looked for, never assumed
        import musicbed

        return bool(musicbed.tracks())
    keep, st = job.get("keep"), _settings()
    return all(llm.free_key(e) or (keep and st.get(keep)) for e in job["env"])


def view() -> dict:
    """For the Settings card and `run.py free`. No key value is in it."""
    rows = [{**{k: j.get(k, "") for k in ("id", "job", "by", "need", "get", "limit", "source")}, "env": j["env"], "ready": saved(j)} for j in jobs()]
    missing = [r["id"] for r in rows if not r["ready"] and r["need"] in ("required", "recommended")]
    return {"on": llm.zero_dollar(), "can_run": all(r["ready"] for r in rows if r["need"] == "required"), "missing": missing, "jobs": rows}


def turn_on() -> dict:
    """The $0 lock. Nothing else is asked for, and keys are not touched."""
    llm.save_config({**llm.load_config(), **llm.validate_config({"daily_budget_usd": 0})})
    return view()


def put_key(st: dict, env: str, value: str) -> dict:
    """The settings with this free key added where its service reads it. Raises ValueError for an unknown name or a value that is no key (the value is not repeated)."""
    job = next((j for j in jobs() if env in j["env"]), None)
    if not job:
        raise ValueError("unknown key")
    value = str(value or "").strip()
    if not VALUE.match(value):
        raise ValueError("that does not look like a key: copy it again without spaces")
    if env.endswith("ACCOUNT_ID") and not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("a Cloudflare account ID is 32 letters and digits; it is on the Workers AI page of your Cloudflare dashboard")
    if job.get("keep"):
        return {**st, job["keep"]: value}
    return {**st, "free_keys": {**(st.get("free_keys") or {}), env: value}}


def text() -> str:
    v = view()
    lines = [f"The studio is {'locked at $0: nothing can be bought' if v['on'] else 'NOT locked at $0: run `python run.py free on`'}."]
    for r in v["jobs"]:
        lines.append(f"  [{'ready' if r['ready'] else r['need']}] {r['job']}: {r['by']}" + ("" if r["ready"] else f". Get a free key: {r['get']} (save it in Settings)" if r["env"] else f". {r['limit']}"))
    lines.append("It can make videos now." if v["can_run"] else "It cannot write a script yet: the required key above is missing.")
    return "\n".join(lines)
