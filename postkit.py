"""A finished video's posting kit for an outside scheduler (the owner's own posting software for YouTube, Facebook, Instagram and TikTok).

`build(folder)` reads `output/<slug>/meta.json` and returns one JSON manifest: the files (video, thumbnail or Short cover, captions), the title, the description
exactly as YouTube receives it (credits and the AI note included, `compliance.final_description`), per-platform captions cut to each platform's limit, the
publish time if one is set, and an AI-disclosure block that names the label each platform asks for. `write(folder)` saves it as `postkit.json` next to the video.

The package never says a video is ready unless the studio's own gates say so: approved, reviewed as a pass, no open invented-facts warning, no hold, the file
present. A blocked package is still written, with `ready` false and the reasons, so the scheduler can show why. Nothing is uploaded or posted from here.

    python postkit.py <video folder name>       # writes output/<name>/postkit.json and prints where
"""
import datetime as dt
import json
import sys
from pathlib import Path

SCHEMA = "studio.postkit/1"
# Caption limits: YouTube title 100 characters and description 5000 bytes (compliance.py). The other captions are cut conservatively; check each platform before raising them.
LIMITS = {"youtube_title": 100, "instagram_caption": 2200, "tiktok_caption": 2200, "facebook_caption": 5000}
DISCLOSURE_PAGES = {
    "youtube": "https://support.google.com/youtube/answer/14328491",
    "meta": "https://transparency.meta.com/governance/tracking-impact/labeling-ai-content",
    "tiktok": "https://support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content",
}


def _cut(text: str, limit: int) -> str:
    text = str(text or "")
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    return (cut[: cut.rfind(" ")] if " " in cut[-40:] else cut).rstrip() + "…"


def disclosure(meta: dict) -> dict:
    """What the video contains that platforms ask to label, and which label to set. Narration is always synthetic in this studio; realistic people or scenes
    (the photo look, a realistic short film, a UGC ad with an AI presenter) need the AI label on every platform. The storybook look still sets YouTube's flag,
    as the uploads do (compliance.RULES ai_disclosure)."""
    assets = meta.get("assets") or []
    ai_images = any(str(a.get("licence") or a.get("license") or "").lower().startswith(("ai", "labelled ai")) or a.get("ai") for a in assets if isinstance(a, dict)) \
        or bool(meta.get("art_style") or meta.get("ai_art"))
    look = str(((meta.get("house_style") or {}).get("look")) or meta.get("look") or "")
    realistic = bool(meta.get("realistic_people")) or look == "photo" or meta.get("format") in ("short_film", "ugc_ad")
    ai_presenter = meta.get("format") == "ugc_ad" or bool(meta.get("ai_presenter"))
    note = "Narration is AI-generated."
    if realistic:
        note = "This video uses AI-generated people, voices and scenes."
    elif ai_images:
        note = "Narration and illustrations are AI-generated."
    return {
        "synthetic_voice": True,
        "ai_images": ai_images,
        "realistic_people_or_scenes": realistic,
        "ai_presenter": ai_presenter,
        "youtube_contains_synthetic_media": True,
        "meta_ai_label": realistic,
        "tiktok_aigc_label": realistic or ai_images,
        "viewer_note": note,
        "pages": DISCLOSURE_PAGES,
    }


def blockers(meta: dict, folder: Path) -> list[str]:
    out = []
    if not (folder / "video.mp4").is_file():
        out.append("no video.mp4 in the folder")
    if not meta.get("approved"):
        out.append("not approved")
    if (meta.get("review") or {}).get("verdict") != "pass":
        out.append(f"review verdict is {(meta.get('review') or {}).get('verdict') or 'missing'}, not pass")
    if meta.get("hold"):
        out.append("on hold")
    try:
        import fixer

        if meta.get("approved_by") != "you" and fixer.watch_problems((meta.get("review") or {}).get("checks", [])):
            out.append("an invented-facts warning is still open")
    except Exception as e:  # the package must still be written; the scheduler shows the reason
        out.append(f"the facts check could not be read ({type(e).__name__})")
    if meta.get("rejected") or meta.get("country_blocked"):
        out.append("rejected or country-blocked")
    return out


def _description(meta: dict) -> str:
    try:
        import compliance

        return compliance.final_description(meta)
    except Exception:
        return str(meta.get("description", "")) + "\n\nNarration is AI-generated."


class BadRecord(ValueError):
    """The folder has no readable meta.json, so no package can be made."""


def read_meta(folder: Path) -> dict:
    path = Path(folder) / "meta.json"
    try:
        meta = json.loads(path.read_text())
    except FileNotFoundError as e:
        raise BadRecord(f"no meta.json in {Path(folder).name}") from e
    except (OSError, ValueError) as e:
        raise BadRecord(f"meta.json in {Path(folder).name} cannot be read: {type(e).__name__}: {str(e)[:120]}") from e
    if not isinstance(meta, dict):
        raise BadRecord(f"meta.json in {Path(folder).name} is not a JSON object")
    return meta


def build(folder: Path, now: dt.datetime | None = None) -> dict:
    folder = Path(folder)
    meta = read_meta(folder)
    vertical = meta.get("format") in ("short", "ugc_ad") or str(meta.get("aspect", "")) == "9:16"
    video = folder / "video.mp4"
    desc = _description(meta)
    tags = [str(t) for t in meta.get("tags") or []]
    hashtags = " ".join(t if t.startswith("#") else "#" + "".join(ch for ch in t.title() if ch.isalnum()) for t in tags[:5] if t.strip())
    title = _cut(meta.get("title", ""), LIMITS["youtube_title"])
    short_caption = f"{title}\n\n{_cut(meta.get('description', ''), 600)}\n\n{hashtags}".strip()
    found = blockers(meta, folder)
    dis = disclosure(meta)
    files = {"video": "video.mp4" if video.is_file() else None,
             "thumbnail": meta.get("thumbnail") if meta.get("thumbnail") and (folder / meta["thumbnail"]).is_file() else None,
             "cover": meta.get("cover") if meta.get("cover") and (folder / meta["cover"]).is_file() else None,
             "captions": "captions.srt" if (folder / "captions.srt").is_file() else None}
    return {
        "schema": SCHEMA,
        "slug": folder.name,
        "made_at": (now or dt.datetime.now(dt.timezone.utc)).isoformat(timespec="seconds"),
        "ready": not found,
        "blockers": found,
        "format": meta.get("format") or ("short" if vertical else "doc"),
        "aspect": "9:16" if vertical else "16:9",
        "files": files,
        "video_bytes": video.stat().st_size if video.is_file() else 0,
        "publish_at": meta.get("publish_at"),
        "youtube": {"video_id": meta.get("video_id"), "title": title, "description": desc, "tags": tags, "privacy_until_publish": "private",
                    "contains_synthetic_media": dis["youtube_contains_synthetic_media"], "made_for_kids": False},
        "facebook": {"caption": _cut(f"{title}\n\n{desc}", LIMITS["facebook_caption"]), "ai_label": dis["meta_ai_label"]},
        "instagram": {"caption": _cut(short_caption + "\n\n" + dis["viewer_note"], LIMITS["instagram_caption"]), "ai_label": dis["meta_ai_label"], "reel": vertical},
        "tiktok": {"caption": _cut(short_caption, LIMITS["tiktok_caption"]), "aigc_label": dis["tiktok_aigc_label"], "vertical_only": True, "usable": vertical},
        "ai_disclosure": dis,
        "credits_in_description": "Footage and image credits:" in desc,
        "note": "Post only the files named here. Credits for CC BY, CC BY-SA, NASA and Pixabay items are in the description: keep them on every platform.",
    }


def write(folder: Path) -> Path:
    folder = Path(folder)
    out = folder / "postkit.json"
    tmp = out.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(build(folder), ensure_ascii=False, indent=1))
        tmp.replace(out)  # written whole or not at all: the scheduler never reads half a file
    except OSError:
        tmp.unlink(missing_ok=True)  # a full disk or a refused write leaves no half file behind; the old package stays as it was
        raise
    return out


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    import config

    folder = config.OUT / argv[0]
    try:
        path = write(folder)
    except BadRecord as e:
        print(f"no package: {e}")
        return 2
    pkg = json.loads(path.read_text())
    print(f"{path}: {'ready' if pkg['ready'] else 'not ready: ' + '; '.join(pkg['blockers'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
