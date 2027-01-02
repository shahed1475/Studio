"""A channel profile: one JSON file per channel under config/channels/, checked when it is loaded (missing or wrong keys stop with a clear message).
It says what a studio may use (sources, visuals, voice, rules) and its limits. Secrets are never in it: only the NAME of an environment variable."""
import json
from pathlib import Path

import config

DIR = config.ROOT / "config" / "channels"
REQUIRED = {"id": str, "audience": str, "made_for_kids": bool, "language": str, "sources": list, "visuals": list, "voice": str, "human_approval": bool,
            "limits": dict, "rules": list, "prompt_template": str, "env": dict}
KNOWN_SOURCES = {"wikipedia", "github_api", "official_data", "wikimedia_commons", "internet_archive", "pixabay", "nasa", "owner_media"}
KNOWN_VISUALS = {"archive_images", "ai_art", "remotion_cards", "cartoon_scenes", "real_footage", "owner_clips", "public_domain_film", "blender_scenes"}
# Optional keys (29 Dec 2026, one studio for several channels on several platforms). A profile without them behaves as before.
KINDS = {"documentary", "movie_explainer", "viral_shorts", "movie", "cartoon", "series", "explainer", "ugc", "gaming"}
FORMATS = {"doc", "short", "film", "episode"}
PLATFORMS = {"youtube", "facebook", "instagram", "tiktok", "x", "threads", "pinterest"}
LICENCES = {"cc0", "public_domain", "cc_by", "cc_by_sa", "nasa", "pixabay", "owner"}  # "owner": the owner's own material, which the owner vouches for


class ChannelConfigError(ValueError):
    pass


def validate(data: dict, name: str = "channel") -> dict:
    for key, typ in REQUIRED.items():
        if key not in data:
            raise ChannelConfigError(f"{name}: missing '{key}'")
        if not isinstance(data[key], typ):
            raise ChannelConfigError(f"{name}: '{key}' must be {typ.__name__}")
    if set(data["sources"]) - KNOWN_SOURCES or set(data["visuals"]) - KNOWN_VISUALS:
        raise ChannelConfigError(f"{name}: unknown source or visual")
    lim = data["limits"]
    if not isinstance(lim.get("videos_per_week"), int) or not isinstance(lim.get("daily_budget_usd"), (int, float)) or lim["daily_budget_usd"] < 0:
        raise ChannelConfigError(f"{name}: limits need videos_per_week (int) and daily_budget_usd (number, not negative)")
    if any(not str(v).isidentifier() or not str(v).isupper() for v in data["env"].values()):
        raise ChannelConfigError(f"{name}: 'env' holds variable NAMES in capitals, never values")
    if not (config.ROOT / data["prompt_template"]).is_file():
        raise ChannelConfigError(f"{name}: prompt template {data['prompt_template']} not found")
    _validate_optional(data, name)
    return data


def _validate_optional(data: dict, name: str) -> None:
    refs = data.get("reference_channels", [])
    if not isinstance(refs, list) or any(not isinstance(r, str) for r in refs):
        raise ChannelConfigError(f"{name}: 'reference_channels' is a list of YouTube channels (@name, a youtube.com/@name link or a UC... id)")
    if refs:
        import channelwatch

        for r in refs:
            try:
                channelwatch.parse_ref(r)
            except ValueError:
                raise ChannelConfigError(f"{name}: {r!r} is not a YouTube channel (@name, a youtube.com/@name link or a UC... id)") from None
    nc = data.get("niche", {})
    if not isinstance(nc, dict) or set(nc) - {"channel_angle", "style", "starter_topics", "search_seeds"} or any(not isinstance(nc.get(k, ""), str) for k in ("channel_angle", "style")) \
            or any(not isinstance(nc.get(k, []), list) or any(not isinstance(t, str) for t in nc.get(k, [])) for k in ("starter_topics", "search_seeds")):
        raise ChannelConfigError(f"{name}: 'niche' holds channel_angle and style (texts), starter_topics and search_seeds (lists of texts)")
    if "look" in data and not (isinstance(data["look"], str) and data["look"].strip()):
        raise ChannelConfigError(f"{name}: 'look' must name a look (run.LOOKS)")
    if "name" in data and not (isinstance(data["name"], str) and data["name"].strip()):
        raise ChannelConfigError(f"{name}: 'name' must be a non-empty text")
    if "kind" in data and data["kind"] not in KINDS:
        raise ChannelConfigError(f"{name}: unknown kind {data['kind']!r} (one of {', '.join(sorted(KINDS))})")
    if "formats" in data and (not isinstance(data["formats"], list) or not data["formats"] or set(data["formats"]) - FORMATS):
        raise ChannelConfigError(f"{name}: 'formats' must list some of {', '.join(sorted(FORMATS))}")
    if "licences" in data and (not isinstance(data["licences"], list) or set(data["licences"]) - LICENCES):
        raise ChannelConfigError(f"{name}: 'licences' may only list {', '.join(sorted(LICENCES))}")
    plats = data.get("platforms", {})
    if not isinstance(plats, dict) or set(plats) - PLATFORMS:
        raise ChannelConfigError(f"{name}: 'platforms' maps platform names ({', '.join(sorted(PLATFORMS))}) to their settings")
    for plat, cfg in plats.items():
        if not isinstance(cfg, dict) or not isinstance(cfg.get("enabled", True), bool):
            raise ChannelConfigError(f"{name}: platform {plat} needs a settings object with enabled true or false")
        tags = cfg.get("hashtags", [])
        if not isinstance(tags, list) or any(not (isinstance(t, str) and t.startswith("#") and " " not in t) for t in tags):
            raise ChannelConfigError(f"{name}: hashtags for {plat} must be words starting with #")
    brand = data.get("brand", {})
    if not isinstance(brand, dict) or any(not isinstance(c, str) or not c.startswith("#") for c in brand.get("colors", [])):
        raise ChannelConfigError(f"{name}: 'brand' is an object; its colors are hex codes like #14121C")


def default_id() -> str:
    """The channel a video belongs to when its record names none: STUDIO_CHANNEL, else "documentary" (the studio's original channel)."""
    import os

    return (os.getenv("STUDIO_CHANNEL") or "documentary").strip() or "documentary"


def for_meta(meta: dict) -> dict | None:
    """The profile of the channel a video record belongs to, or None when it cannot be read (a hand-off never fails on a profile)."""
    try:
        return load(str(meta.get("channel") or default_id()))
    except ChannelConfigError:
        return None


def platforms(profile: dict | None) -> list[dict]:
    """The platforms this channel posts to, enabled ones only: [{"platform", "account", "hashtags"}]."""
    if not profile:
        return []
    return [{"platform": p, "account": str(c.get("account", "")), "hashtags": list(c.get("hashtags", []))}
            for p, c in sorted((profile.get("platforms") or {}).items()) if c.get("enabled", True)]


def niche(profile: dict) -> dict:
    """What the channel is about, in the shape of niche.json: the writer, the topic finder, the reviewer and the packaging all read it (config.niche)."""
    nc = profile.get("niche", {})
    tags = [t for p in platforms(profile) if p["platform"] == "youtube" for t in p["hashtags"]]
    return {"id": profile["id"], "name": profile.get("name") or profile["id"], "audience": profile["audience"],
            "style": nc.get("style") or "clear, warm narrator, plain American English, vivid but honest",
            "channel_angle": nc.get("channel_angle") or f"Well-documented subjects for {profile['audience']}", "hashtags": ["#Shorts", *[t for t in tags if t != "#Shorts"]],
            "starter_topics": list(nc.get("starter_topics", [])), **({"search_seeds": list(nc["search_seeds"])} if nc.get("search_seeds") else {})}


def load(channel_id: str) -> dict:
    p = DIR / f"{channel_id}.json"
    if not p.is_file():
        raise ChannelConfigError(f"no channel profile named {channel_id}")
    try:
        data = json.loads(p.read_text())
    except OSError as e:
        raise ChannelConfigError(f"{channel_id}: cannot be read ({type(e).__name__})")
    except ValueError as e:
        raise ChannelConfigError(f"{channel_id}: not valid JSON ({e})")
    return validate(data, channel_id)


def load_all() -> list[dict]:
    """Every profile file, sorted by name. A broken one is returned as {"id": name, "error": reason}, never raised, so a page listing them cannot fail on one bad file."""
    rows = []
    for p in sorted(DIR.glob("*.json")):
        try:
            rows.append(load(p.stem))
        except ChannelConfigError as e:
            rows.append({"id": p.stem, "error": str(e)})
    return rows


def prompt(data: dict, **values) -> str:
    return (config.ROOT / data["prompt_template"]).read_text().format(**values)
