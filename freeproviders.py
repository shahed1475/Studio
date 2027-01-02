"""Free LLM providers asked directly through their OpenAI-compatible APIs (config/freeproviders.json), as more free tiers for llm.py's free path.

A provider is used only when it is enabled in the file AND its key is in the environment (.env) or saved in Settings (llm.free_key): GROQ_API_KEY, and for the optional ones
CLOUDFLARE_API_TOKEN with CLOUDFLARE_ACCOUNT_ID, or VAAYA_API_KEY. With no key set nothing changes anywhere. Ids look like
direct:groq/openai/gpt-oss-120b. Keys are sent only in the Authorization header by llm.py, and taken out of any error text.

    python freeproviders.py      # which providers are on, which env var each needs, and their free limits
"""
import json
import sys
from functools import lru_cache

import config

FILE = config.ROOT / "config" / "freeproviders.json"
PREFIX = "direct:"
TIMEOUT = 120


@lru_cache(maxsize=1)
def _load() -> dict:
    try:
        raw = json.loads(FILE.read_text())
        return {k: v for k, v in (raw.get("providers") or {}).items() if isinstance(v, dict) and v.get("base_url") and v.get("key_env")}
    except (OSError, ValueError, AttributeError):
        return {}


def providers() -> dict:
    return dict(_load())


def _env(name: str) -> str:
    import llm

    return llm.free_key(name) if name else ""


def key(name: str) -> str:
    p = _load().get(name) or {}
    return _env(str(p.get("key_env", ""))) if p else ""


def base_url(name: str) -> str | None:
    """The provider's base URL with any {ENV} placeholder filled from the environment, or None when a part is missing."""
    p = _load().get(name) or {}
    url = str(p.get("base_url", ""))
    for var in p.get("url_env") or []:
        val = _env(var)
        if not val or "/" in val or "?" in val:
            return None
        url = url.replace("{" + var + "}", val)
    return url if url.startswith("https://") and "{" not in url else None


def active() -> list[str]:
    """Providers that are enabled and have their key (and URL parts) in the environment."""
    return [n for n, p in _load().items() if p.get("enabled") and key(n) and base_url(n)]


def models(role: str) -> list[str]:
    """direct: ids for this role from the active providers, in the file's order."""
    out = []
    for n in active():
        for m in (_load()[n].get("models") or {}).get(role) or []:
            out.append(f"{PREFIX}{n}/{m}")
    return list(dict.fromkeys(out))


def split(mid: str) -> tuple[str, str]:
    """(provider, model) from a direct: id."""
    rest = str(mid)[len(PREFIX):] if str(mid).startswith(PREFIX) else str(mid)
    name, _, model = rest.partition("/")
    return name, model


def provider_name(mid: str) -> str:
    return split(mid)[0]


def secrets() -> list[str]:
    return [s for s in (key(n) for n in _load()) if s]


def request(payload: dict, timeout: float) -> tuple[str, dict, dict, float]:
    """(base URL, headers, body, timeout) for one chat request. llm.py sends it (the one module that calls model hosts, tests/test_model_routing.py)
    and appends the OpenAI-compatible path. Raises when the key or a URL part is missing."""
    name, model = split(payload["model"])
    url, k = base_url(name), key(name)
    if not url or not k:
        raise RuntimeError(f"{name}: no key or URL in the environment ({(_load().get(name) or {}).get('key_env', '?')})")
    body = {kk: v for kk, v in payload.items() if kk not in ("usage", "reasoning", "provider") and not kk.startswith("_")}
    body["model"] = model
    return url, {"Authorization": f"Bearer {k}", "Content-Type": "application/json"}, body, min(float(timeout or TIMEOUT), TIMEOUT)


def main() -> int:
    on = set(active())
    for n, p in _load().items():
        need = [p["key_env"], *(p.get("url_env") or [])]
        state = "on" if n in on else ("off in the file" if not p.get("enabled") else "waiting for " + ", ".join(v for v in need if not os.getenv(v)))
        print(f"{n}: {state}. Set {', '.join(need)} in .env. {p.get('limits', '')}. Source: {p.get('source', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main() if len(sys.argv) < 2 else 2)
