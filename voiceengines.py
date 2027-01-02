"""Which voice engines the studio may use, and how a screenplay line's emotion becomes each engine's own control.

The narration today is edge-tts (tts.py), which uses Microsoft Edge's read-aloud service without an official API: free, but it can stop without notice. This
module is the register the next voice is chosen from. Each entry records the licence of the code AND the weights, whether a monetised channel may use the output,
what hardware it needs and how emotion is controlled, each with the page it was read from and the date. `usable()` refuses an engine whose weights are
non-commercial, or whose licence stops at a revenue threshold or a hosted service the studio would cross, so a free-for-research model never reaches a paid
video by accident. Licences change: re-read the source page before switching an engine on.

Nothing here changes the running narration: tts.py still uses edge-tts. The one local engine with an adapter is Kokoro (Apache-2.0 weights, CPU), behind an optional
import that is not in requirements.txt (a new dependency is the owner's call).
"""
from dataclasses import dataclass, field
from pathlib import Path

CHECKED = "2026-12-30"


@dataclass(frozen=True)
class Engine:
    name: str
    weights_licence: str
    commercial: bool                 # may a monetised channel use the output, under the conditions below
    conditions: str = ""             # revenue cap, attribution, watermark and the like
    revenue_cap_usd: float | None = None
    hosted_service_allowed: bool = True  # may the studio run it for OTHER people (user studios, a SaaS)
    cloning: bool = False
    emotion: str = ""                # how emotion is controlled
    cpu_ok: bool = False             # usable at a sensible speed without a GPU
    vram_gb: float | None = None
    languages: str = ""
    source: str = ""
    notes: str = ""
    tags: tuple = field(default_factory=tuple)


ENGINES: dict[str, Engine] = {e.name: e for e in [
    Engine("edge", "Microsoft service terms (no licence for this use)", True, "unofficial use of Edge read-aloud: no API, no key, no promise it keeps working",
           emotion="rate and pitch only", cpu_ok=True, languages="100+", source="https://github.com/rany2/edge-tts", notes="today's narration voice (tts.py)"),
    Engine("kokoro", "Apache-2.0", True, "none", emotion="none (style by voice choice and speed)", cpu_ok=True, vram_gb=0,
           languages="8 languages, 54 voices", source="https://huggingface.co/hexgrad/Kokoro-82M", notes="82M parameters; ranked 9-10 among open weights on Artificial Analysis (30 Dec 2026)"),
    Engine("chatterbox", "MIT", True, "output carries Resemble's inaudible watermark", cloning=True, emotion="exaggeration 0 to 2, tags such as [laugh] (Turbo)",
           cpu_ok=False, vram_gb=6, languages="23", source="https://huggingface.co/ResembleAI/chatterbox", notes="one listing calls it retired in Aug 2026; the model repo was updated Jun 2026"),
    Engine("qwen3-tts", "Apache-2.0", True, "none", cloning=True, emotion="natural-language instructions (CustomVoice)", vram_gb=8, languages="10",
           source="https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"),
    Engine("indextts2", "bilibili Model Use License", True, "a separate licence above 100 million monthly users or RMB 1 billion revenue", revenue_cap_usd=130_000_000,
           cloning=True, emotion="separate emotion reference audio, emotion vector or text; exact duration control", vram_gb=8, languages="Chinese, English",
           source="https://huggingface.co/IndexTeam/IndexTTS-2", notes="duration control suits lip-synced dubbing"),
    Engine("fish-drama-3", "Fish Audio Community License 1.0", True, "commercial use only while yearly revenue is under USD 500,000; any hosted service needs a written licence",
           revenue_cap_usd=500_000, hosted_service_allowed=False, cloning=True, emotion="natural-language and inline tags (laughs, whispers), up to 16 speakers",
           vram_gb=24, languages="80+", source="https://huggingface.co/fishaudio/drama-3", notes="ranked 1st among open weights on Artificial Analysis (30 Dec 2026); 35B MoE, 3B active"),
    Engine("dia", "Apache-2.0", True, "none", cloning=True, emotion="nonverbal tags such as (laughs); [S1]/[S2] dialogue", vram_gb=10, languages="English",
           source="https://www.cartesia.ai/learn/open-source-tts"),
    Engine("f5-tts", "CC BY-NC 4.0", False, "non-commercial weights", cloning=True, source="https://www.cartesia.ai/learn/open-source-tts"),
    Engine("xtts-v2", "Coqui Public Model License", False, "non-commercial weights", cloning=True, languages="17", source="https://www.cartesia.ai/learn/open-source-tts"),
    Engine("omnivoice", "CC BY-NC (default weights)", False, "the VoiceStudio app is AGPL-3.0, its default OmniVoice weights are non-commercial",
           source="https://github.com/debpalash/VoiceStudio", notes="VoiceStudio is a desktop app around many engines; choose a commercial engine inside it"),
    Engine("fish-s2-pro", "Fish Audio Research License", False, "research only", source="https://www.cartesia.ai/learn/open-source-tts"),
    Engine("vibevoice", "MIT, research use only", False, "Microsoft does not recommend commercial use; TTS code removed Sep 2025", source="https://www.cartesia.ai/learn/open-source-tts"),
]}


def usable(name: str, revenue_usd: float = 0.0, hosted_service: bool = False) -> tuple[bool, str]:
    """(may the studio use this engine's output on a monetised channel now, why). `hosted_service`: the engine would run for other people (user studios)."""
    e = ENGINES.get(name)
    if e is None:
        return False, f"{name!r} is not in the register; add it with its licence and source first"
    if not e.commercial:
        return False, f"{e.name}: {e.weights_licence}, {e.conditions or 'not for commercial use'}"
    if e.revenue_cap_usd is not None and revenue_usd >= e.revenue_cap_usd:
        return False, f"{e.name}: the licence stops at USD {e.revenue_cap_usd:,.0f} a year ({e.conditions})"
    if hosted_service and not e.hosted_service_allowed:
        return False, f"{e.name}: running it for other people needs a written licence ({e.conditions})"
    return True, f"{e.name}: {e.weights_licence}" + (f" ({e.conditions})" if e.conditions and e.conditions != "none" else "")


def choose(need_emotion: bool = False, need_cloning: bool = False, gpu_vram_gb: float = 0.0, revenue_usd: float = 0.0, hosted_service: bool = False) -> list[str]:
    """Allowed engines that meet the needs on this hardware, best first by the order of the register (which puts the strongest open engines first among equals)."""
    order = ["fish-drama-3", "indextts2", "qwen3-tts", "chatterbox", "dia", "kokoro", "edge"]
    out = []
    for name in order:
        e = ENGINES[name]
        fits = e.cpu_ok or (e.vram_gb is not None and gpu_vram_gb >= e.vram_gb)
        if not fits or not usable(name, revenue_usd, hosted_service)[0]:
            continue
        if need_emotion and (not e.emotion.strip() or e.emotion.startswith(("none", "rate and pitch"))):
            continue
        if need_cloning and not e.cloning:
            continue
        out.append(name)
    return out


# A screenplay line's emotion (config/formats.json) as each engine's own control. Only fields the engine documents; anything else is left at the engine's default.
_EDGE = {"excited": ("+10%", "+4Hz"), "happy": ("+5%", "+2Hz"), "amused": ("+4%", "+2Hz"), "sad": ("-10%", "-4Hz"), "tender": ("-8%", "-2Hz"), "worried": ("+3%", "+1Hz"),
         "afraid": ("+8%", "+5Hz"), "angry": ("+6%", "-2Hz"), "frustrated": ("+4%", "-1Hz"), "surprised": ("+6%", "+6Hz"), "determined": ("+2%", "-1Hz"), "confident": ("+2%", "+0Hz")}
_CHATTERBOX = {"neutral": 0.5, "sad": 0.4, "tender": 0.35, "excited": 0.9, "angry": 0.9, "afraid": 0.8, "surprised": 0.8, "happy": 0.7, "amused": 0.7}
_TAGS = {"laugh": "(laughs)", "sigh": "(sighs)", "whisper": "(whispers)", "gasp": "(gasps)", "cry": "(crying)", "shout": "(shouting)"}


def controls(name: str, emotion: str = "neutral", delivery: str = "normal") -> dict:
    """Per-line settings for an engine, from a screenplay line's emotion and delivery."""
    if name == "edge":
        rate, pitch = _EDGE.get(emotion, ("+0%", "+0Hz"))
        if delivery == "slow":
            rate = "-12%"
        elif delivery == "fast":
            rate = "+15%"
        return {"rate": rate, "pitch": pitch}
    if name == "chatterbox":
        return {"exaggeration": _CHATTERBOX.get(emotion, 0.5), "cfg_weight": 0.3 if emotion in ("excited", "angry", "afraid") else 0.5}
    if name == "qwen3-tts":
        return {"instruct": f"Speak in a {emotion} way" + ("" if delivery == "normal" else f", {delivery}") + "."}
    if name == "indextts2":
        return {"emo_text": emotion if emotion != "neutral" else "", "emo_alpha": 0.8 if emotion != "neutral" else 0.0}
    if name in ("fish-drama-3", "dia"):
        return {"prefix": _TAGS.get(delivery, ""), "style": emotion}
    return {}


class EngineMissing(RuntimeError):
    """The engine's package is not installed here."""


def kokoro_line(text: str, out_wav: Path, voice: str = "am_michael", speed: float = 1.0, lang: str = "en-us", model=None) -> Path:
    """One line with Kokoro on the CPU (kokoro-onnx). Needs `pip install kokoro-onnx soundfile` and the model files, which are not part of the studio yet:
    the owner decides on the dependency. `model` is a ready kokoro_onnx.Kokoro (tests pass a fake)."""
    if model is None:
        try:
            from kokoro_onnx import Kokoro
        except ImportError as e:
            raise EngineMissing("kokoro-onnx is not installed (pip install kokoro-onnx soundfile, plus kokoro-v1.0.onnx and voices-v1.0.bin)") from e
        root = Path(__file__).resolve().parent / "models" / "kokoro"
        files = [root / "kokoro-v1.0.onnx", root / "voices-v1.0.bin"]
        missing = [f.name for f in files if not f.is_file()]
        if missing:
            raise EngineMissing(f"Kokoro model files missing in {root}: {', '.join(missing)}")
        try:
            model = Kokoro(*map(str, files))
        except Exception as e:  # a damaged or wrong-version model file: say which, never a raw stack from the runtime
            raise EngineMissing(f"Kokoro could not load its model files in {root}: {type(e).__name__}") from e
    samples, rate = model.create(text, voice=voice, speed=speed, lang=lang)
    try:
        import soundfile
    except ImportError as e:
        raise EngineMissing("soundfile is not installed") from e
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    try:
        soundfile.write(str(out_wav), samples, rate)
    except (OSError, RuntimeError):
        out_wav.unlink(missing_ok=True)  # a refused or cut-off write leaves no half file for the renderer to pick up
        raise
    return out_wav
