"""A narration voice that runs on this PC: Kokoro (Apache-2.0 weights, on the processor, no graphics card, no account).

tts.py's usual voice is edge-tts, a free online service without any promise that it keeps working. When it is down, a video is made again from its first line with this
voice, so one video never has two voices; the owner can also choose it for everything (Settings > Voice). Nothing here runs until the model is downloaded once
(`python run.py voice setup`, about 115 MB into data/models/kokoro, checked against the fingerprints in config/local_voice.json).

Kokoro's public model gives no word times, so the captions' times are worked out from the length of each word and the pauses at punctuation."""
from __future__ import annotations

import json
import re
import subprocess
import wave
from pathlib import Path

import config

FILE = config.ROOT / "config" / "local_voice.json"
ENGINES = ("edge", "kokoro")
_model = None


def spec() -> dict:
    return json.loads(FILE.read_text())


def folder() -> Path:
    return config.ROOT / "data" / "models" / "kokoro"


def installed() -> bool:
    """The package is here and both files are whole (by size; setup() compared the fingerprints)."""
    import importlib.util

    return importlib.util.find_spec("kokoro_onnx") is not None and all((folder() / f["name"]).is_file() and (folder() / f["name"]).stat().st_size == f["bytes"] for f in spec()["files"])


def chosen() -> str:
    """The engine the owner chose, "edge" unless the local voice was chosen and is ready."""
    import llm

    try:
        want = json.loads(llm.SETTINGS_FILE.read_text()).get("voice_engine") if llm.SETTINGS_FILE.exists() else None
    except (OSError, ValueError):
        want = None
    return "kokoro" if want == "kokoro" and installed() else "edge"


def view() -> dict:
    return {"engine": chosen(), "installed": installed(), "voice": spec()["voice"], "megabytes": round(sum(f["bytes"] for f in spec()["files"]) / 1e6)}


def setup(get=None, say=print) -> Path:
    """Download the two files once. Each is written aside, compared with its fingerprint and only then put in place."""
    import checkpoint
    import requests

    get = get or requests.get
    folder().mkdir(parents=True, exist_ok=True)
    for f in spec()["files"]:
        out = folder() / f["name"]
        if out.is_file() and checkpoint.sha256(out) == f["sha256"]:
            say(f"{f['name']}: already here")
            continue
        part = out.with_name(out.name + ".part")
        try:
            with get(f["url"], stream=True, timeout=60) as r, part.open("wb") as w:
                r.raise_for_status()
                for chunk in r.iter_content(1 << 20):
                    w.write(chunk)
            if checkpoint.sha256(part) != f["sha256"]:
                raise RuntimeError(f"{f['name']} is not the file the studio expects, so it was not kept")
            part.replace(out)
        finally:
            part.unlink(missing_ok=True)
        say(f"{f['name']}: downloaded")
    return folder()


def _kokoro():
    global _model
    if _model is None:
        from kokoro_onnx import Kokoro

        _model = Kokoro(*(str(folder() / f["name"]) for f in spec()["files"]))
    return _model


def speed(rate: str | None) -> float:
    """A line's edge-tts rate ("+18%") as Kokoro's speed: the same change from the studio's usual pace, which base_speed matches."""
    def factor(r: str) -> float:
        m = re.fullmatch(r"([+-]\d+)%", r or "")
        return 1 + int(m.group(1)) / 100 if m else 1.0

    return round(min(1.6, max(0.7, spec()["base_speed"] * factor(rate or config.VOICE_RATE) / factor(config.VOICE_RATE))), 3)


def word_times(text: str, seconds: float) -> list[tuple[float, float, str]]:
    """(start, end, word) for every spoken word: each takes its share of the line by length, and punctuation inside the line takes a pause."""
    words = re.findall(r"[\w'’-]*\w[\w'’%-]*[^\w\s]*", text)
    if not words:
        return []
    pause = lambda w: 3.5 if w[-1] in ".?!:;" else 2.0 if w[-1] == "," else 0.0
    cost = [len(re.sub(r"\W", "", w)) + 2.0 for w in words]
    gaps = [pause(w) for w in words[:-1]] + [0.0]
    unit, t, out = max(seconds - 0.1, 0.05) / (sum(cost) + sum(gaps)), 0.05, []
    for w, c, g in zip(words, cost, gaps):
        out.append((round(t, 3), round(t + c * unit, 3), re.sub(r"[^\w]+$", "", w)))
        t += (c + g) * unit
    return out


def line(text: str, mp3: Path, rate: str | None = None, model=None) -> list[tuple[float, float, str]]:
    """One narration line into `mp3`; returns its word times."""
    samples, hz = (model or _kokoro()).create(text, voice=spec()["voice"], speed=speed(rate), lang="en-us")
    wav = mp3.with_suffix(".wav")
    try:
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(hz)
            w.writeframes((samples.clip(-1, 1) * 32767).astype("<i2").tobytes())
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-b:a", "96k", str(mp3)], check=True)
    finally:
        wav.unlink(missing_ok=True)
    return word_times(text, len(samples) / hz)
