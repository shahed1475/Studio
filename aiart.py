"""AI storybook illustrations for scenes that have no real public-domain picture.

Real archive pictures come first. When a scene has none (an obscure topic, or every picture is already used) one illustration is drawn in a
single consistent style, so the video never repeats the same photo or turns into coloured screens. Every illustration is labelled as AI-generated
in the video credits, and the upload is already marked as containing synthetic media.

It goes through the same OpenRouter key, daily dollar cap and cache as the text models. OpenRouter needs a balance of at least $1 for image output:
with less, or when a call fails, nothing is drawn and the caller reuses real pictures instead.
"""
import base64
import datetime as dt
import hashlib
import io
import re

import config
import freeart
import llm
import freeart
import modelcfg
import scene_era

STYLE = ("Antique storybook illustration, muted watercolour and ink, warm candlelit palette, soft paper texture, painterly, "
         "no text, no letters, no captions, no watermark")
STYLES = [  # one per video, chosen by its topic: every video no longer looks like the same template
    STYLE,
    ("Black and white woodcut engraving, fine cross-hatching, aged cream paper, dramatic light and shadow, antique book plate, "
     "no text, no letters, no captions, no watermark"),
    ("Soft gouache and pastel illustration, dusty teal and ochre palette, gentle grain, hand-painted, calm and still, "
     "no text, no letters, no captions, no watermark"),
    ("Dark sepia ink wash and charcoal drawing, moody twilight, rough paper, sketchbook feel, "
     "no text, no letters, no captions, no watermark"),
]
CREDIT = "Illustration: AI-generated storybook art (Google Gemini image model via OpenRouter)"
CREDIT_PHOTO = "Images: AI-generated realistic scenes with invented people, not real photographs (Google Gemini image model via OpenRouter)"
MAX_PER_VIDEO = {"doc": 16, "short": 6}
EXTRA_FOR_VARIETY = 12  # more drawings allowed when a documentary would otherwise show the same pictures again and again
PRICE_EACH = 0.034  # dollars per picture, measured 20 Oct 2026: $3.19 for 95 pictures
_off_until: dict = {}  # a failed call (no credit) pauses drawing for the rest of the day


def paid_enabled(now: dt.datetime | None = None) -> bool:
    """The OpenRouter image model: switched on in Settings, a key, and no 402 today."""
    now = now or llm._now()
    cfg = llm.load_config()
    return bool(cfg.get("ai_art") and llm.api_key() and _off_until.get("day") != now.strftime("%Y-%m-%d"))


def enabled(now: dt.datetime | None = None) -> bool:
    """Any way of drawing: the free Cloudflare account (freeart, tried first) or the paid model."""
    return freeart.available(now=now) or paid_enabled(now)


def _clean(text: str, limit: int = 220) -> str:
    return " ".join(str(text).split())[:limit]


# An image model draws letters as garbled pseudo-text, and the picture check then flags the scene (an "inscription" with fake German, map labels in
# no language): for scenes about writing the picture is told to keep any writing illegible, so there is nothing to garble.
TEXTY = re.compile(r"inscription|manuscript|\bmaps?\b|letter|document|\bsigns?\b|\bbooks?\b|scroll|chronicle|parchment|plaque|tablet|newspaper|register|writing|poster|banner", re.I)
NO_WRITING = " Show it at an angle or from a distance with no legible writing, letters, symbols or map labels: any writing is only a texture."


STYLE_3D = ("Stylized 3D animated film still, soft CGI render like a modern family animated feature, warm volumetric light, rich colour, expressive but dignified characters, "
            "detailed environment, no text, no letters, no numbers, no captions, no logos, no watermark")


# Opt-in realistic look (art_style "photo", owner's request 28 Oct 2026). It is never chosen by style_for, so the default stays an illustration (a compliance test
# keeps that). The people are invented and unnamed; the period rules stop the modern objects the first tests showed (a ballpoint pen, an elastic hair tie).
STYLE_PHOTO = ("Photorealistic documentary photograph, natural light, 35mm lens, shallow depth of field, realistic skin, hands and fabric, costume, tools and buildings correct "
               "for the era of the story. Invented, unnamed ordinary people only: never a portrait of a real, named or famous person. No modern objects, no ballpoint pens, "
               "no plastic, no zips, no elastic hair ties, no electric light, no text, no letters, no numbers, no captions, no logos, no watermark")


SHOTS = ("a wide establishing shot of the place, any people small in the frame", "a close-up on hands and an object, no face", "a medium shot of one person seen from the side",
         "an over-the-shoulder shot", "a low angle looking up", "a view through a window or doorway", "an empty room or landscape with no people", "a silhouette against a window, fire or sky")


PEOPLE = re.compile(r"\b(man|men|woman|women|couples?|people|family|families|child|children|boys?|girls?|crowds?|soldiers?|sheriff|police|king|queen|monks?|priests?|sailors?|crew|workers?|"
                    r"villagers?|witness(?:es)?|farmers?|hunters?|scientists?|biologists?|he|she|they)\b", re.I)
SHOTS_WITHOUT_PEOPLE = {SHOTS[1], SHOTS[6]}  # a hands-only or empty picture cannot show "two couples saw it"
MODERN = 1900  # from here on a picture may hold electric light, cars and zips: the year in the prompt says which
EXACTLY = " Show exactly what the scene says: the same number and kind of people, the same action, place and objects, and nothing that is not in it."


def _photo_style(year: int | None) -> str:
    """The realistic look. Its ban on everything modern is right for an old story and wrong for 1966, where it drew lanterns and long coats."""
    if year is None or year < MODERN:
        return STYLE_PHOTO
    return STYLE_PHOTO.replace("No modern objects, no ballpoint pens, no plastic, no zips, no elastic hair ties, no electric light, no text", "No text")


def style_for(topic: str) -> str:
    return STYLES[int(hashlib.md5(str(topic).lower().encode()).hexdigest(), 16) % len(STYLES)]


def credit_for(style: str | None) -> str:
    return CREDIT_PHOTO if style == "photo" else CREDIT


CASE_PICTURES = (" This is a real case: show no identifiable person at all and no close face; show the place, objects, documents, hands, or people only as small distant figures or seen from "
                 "behind. Nothing violent, bloody or graphic.")


def prompt_for(line: str, visual: str, topic: str, vertical: bool, style: str | None = None, case: bool = False, lines: list[dict] | None = None) -> str:
    """`lines` is the whole script: with it the picture is told the scene's year (scene_era) and to show exactly what the line says. Without it the prompt is the one
    used until 2 Jan 2027, so a picture drawn then is still found."""
    year = scene_era.year_for(line, lines) if lines is not None else None
    shape = "vertical 9:16 composition" if vertical else "16:9 widescreen composition"
    look = STYLE_3D if style == "3d" else _photo_style(year) if style == "photo" else style_for(topic)
    text = f"{look}, {shape}. Story: {_clean(topic, 120)}. Scene: {_clean(line)}. Show: {_clean(visual, 80) or 'the setting of the scene'}."
    if lines is not None:
        text += scene_era.sentence(year) + EXACTLY
    shots = [s for s in SHOTS if s not in SHOTS_WITHOUT_PEOPLE] if lines is not None and not case and PEOPLE.search(str(line)) else SHOTS
    if style == "photo":  # a different camera shot per scene (chosen from the line, so a repeat is a cache hit): the first realistic video drew the same woman by a candle again and again
        text += f" Shot: {shots[int(hashlib.md5(str(line).encode()).hexdigest(), 16) % len(shots)]}."
    return text + (NO_WRITING if TEXTY.search(f"{visual} {line}") else "") + (CASE_PICTURES if case else "")


def _credit_kept(dest, style: str | None) -> str:
    """The credit of a picture already drawn: who drew it then (2 Jan 2027: a picture from the free account was credited to the paid model on a re-render)."""
    try:
        return dest.with_suffix(".credit").read_text().strip() or credit_for(style)
    except OSError:
        return credit_for(style)


def generate(line: str, visual: str, topic: str, vertical: bool = False, now: dt.datetime | None = None, style: str | None = None, case: bool = False, lines: list[dict] | None = None):
    """_draw with the whole script in view (`lines`, see prompt_for). When nothing new can be drawn, the picture an older prompt drew for this line is used
    rather than none: a re-render on a spent day must not lose its pictures."""
    got = _draw(line, visual, topic, vertical, now, style, case, lines)
    if got is None and lines is not None:
        old = _dest(prompt_for(line, visual, topic, vertical, style, case))
        if old.exists():
            return old, _credit_kept(old, style)
    return got


def _dest(prompt: str):
    return config.CACHE / "art" / (hashlib.md5(prompt.encode()).hexdigest()[:16] + ".jpg")


def _draw(line: str, visual: str, topic: str, vertical: bool = False, now: dt.datetime | None = None, style: str | None = None, case: bool = False, lines: list[dict] | None = None):
    """(file, credit) for a new illustration of this scene, or None when drawing is off, over the dollar cap, or failed. style "3d": a 3D animated-film look
    (its own, better model: these pictures become the first frames of animated clips)."""
    now = now or llm._now()
    prompt = prompt_for(line, visual, topic, vertical, style, case, lines)
    dest = _dest(prompt)
    if dest.exists():  # a picture already drawn costs nothing, so it is served even when drawing is off or the day's budget is spent (a re-render at the cap found no pictures)
        return dest, _credit_kept(dest, style)
    got = freeart.draw(prompt, "short" if vertical else "film", dest, style, now=now)  # the free account first: no money
    if got:
        dest.with_suffix(".credit").write_text(got[1])
        return got
    if not paid_enabled(now):
        return None
    cfg = llm.load_config()
    if llm.spent_today(now) >= cfg["daily_budget_usd"]:
        return None
    try:
        model = modelcfg.get("scene_art_3d" if style == "3d" else "scene_art")
        body = llm._post({"model": model, "modalities": ["image", "text"], "messages": [{"role": "user", "content": prompt}]}, llm.api_key())
        url = body["choices"][0]["message"]["images"][0]["image_url"]["url"]
        raw = base64.b64decode(url.split(",", 1)[1])
        from PIL import Image

        im = Image.open(io.BytesIO(raw)).convert("RGB")
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, "JPEG", quality=92)
        llm._account(now, "art", model, body)
    except Exception as e:  # no credit (402), a refused prompt, a network error: draw nothing
        if "402" in str(e):
            _off_until["day"] = now.strftime("%Y-%m-%d")
        return None
    return dest, credit_for(style)


THUMB_STYLE = ("YouTube thumbnail illustration, 16:9 widescreen. Dramatic cinematic lighting, high contrast, rich saturated colours (deep teal shadows with warm amber light), "
               "painterly digital illustration with a subtle storybook texture, ONE clear focal subject with a strong mood, subject in the right two thirds, "
               "darker uncluttered space on the left and bottom. Do not invent architecture or details that are not in the scene description. "
               "No text, no letters, no numbers, no logos, no watermark, no real person likeness.")


THUMB_3D = ("YouTube thumbnail, 16:9 widescreen. Stylized 3D animated film still, soft CGI render like a modern family animated feature, warm volumetric golden-hour light, rich saturated colour, "
            "ONE clear focal character with an expressive face in the right two thirds, darker uncluttered space on the left and bottom. Do not invent details that are not in the scene "
            "description. No text, no letters, no numbers, no logos, no watermark, no real person likeness.")


THUMB_PHOTO = ("YouTube thumbnail, 16:9 widescreen. Photorealistic cinematic still, dramatic natural light, ONE clear focal subject in the right two thirds, an invented unnamed "
               "person or an object, never a portrait of a real or famous person, darker uncluttered space on the left and bottom, costume and setting correct for the era, "
               "no modern objects. Do not invent details that are not in the scene description. No text, no letters, no numbers, no logos, no watermark.")


def thumbnail_prompt(scene: str, style: str | None = None, case: bool = False) -> str:
    return f"{THUMB_3D if style == '3d' else THUMB_PHOTO if style == 'photo' else THUMB_STYLE} Subject: {_clean(scene, 220)}." + (CASE_PICTURES if case else "")


def thumbnail_art(scene: str, now: dt.datetime | None = None, style: str | None = None, case: bool = False):
    """(file, credit) for a 1280x720 thumbnail picture of one scene, or None when drawing is off, over the dollar cap, or failed. Competitors' best thumbnails
    show one clear subject with a strong mood, which archive photos and old maps rarely do; the picture is always labelled as AI art (the credit)."""
    now = now or llm._now()
    prompt = thumbnail_prompt(scene, style, case)
    dest = config.CACHE / "art" / ("thumb-" + hashlib.md5(prompt.encode()).hexdigest()[:16] + ".jpg")
    if dest.exists():  # already drawn: served for free whatever the budget
        return dest, _credit_kept(dest, style)
    got = freeart.draw(prompt, "thumb", dest, style, now=now)
    if got:
        dest.with_suffix(".credit").write_text(got[1])
        return got
    if not paid_enabled(now) or llm.spent_today(now) >= llm.load_config()["daily_budget_usd"]:
        return None
    try:
        model = modelcfg.get("thumbnail_art")
        body = llm._post({"model": model, "modalities": ["image", "text"], "messages": [{"role": "user", "content": prompt}]}, llm.api_key())
        raw = base64.b64decode(body["choices"][0]["message"]["images"][0]["image_url"]["url"].split(",", 1)[1])
        from PIL import Image, ImageOps

        im = ImageOps.fit(Image.open(io.BytesIO(raw)).convert("RGB"), (1280, 720), method=Image.LANCZOS, centering=(0.6, 0.5))
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, "JPEG", quality=92)
        llm._account(now, "art", model, body)
    except Exception as e:  # no credit (402), a refused prompt, a network error: the thumbnail keeps using the video's own frames
        if "402" in str(e):
            _off_until["day"] = now.strftime("%Y-%m-%d")
        return None
    return dest, credit_for(style)
