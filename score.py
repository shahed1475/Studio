"""Original background music and weather sounds made by code: no library, no licence to check, no model.

A score is a list of moods with their length; each mood has its own chords, speed and instruments (config/stage.json, "music"). The same seed always gives the same music."""
import wave
from pathlib import Path

import numpy as np

HZ = 44100


def _hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _pluck(freq: float, secs: float, bright: float = 0.5) -> np.ndarray:
    """A soft felt-piano note: falling overtones, each fading faster than the one below."""
    t = np.arange(int(secs * HZ)) / HZ
    out = sum((bright ** k) / (k + 1) * np.sin(2 * np.pi * freq * (k + 1) * (1 + 0.0004 * k * k) * t) * np.exp(-t * (1.5 + 1.3 * k)) for k in range(6))
    return out * np.minimum(1, t / 0.006)


def _pad(freq: float, secs: float) -> np.ndarray:
    """A slow string-like note from three slightly detuned voices."""
    t = np.arange(int(secs * HZ)) / HZ
    out = sum(np.sin(2 * np.pi * freq * d * t + p) + 0.35 * np.sin(4 * np.pi * freq * d * t + p) + 0.12 * np.sin(6 * np.pi * freq * d * t) for d, p in ((1, 0), (1.004, 1.3), (0.9965, 2.1)))
    edge = min(1.1, secs / 3)
    return out / 3 * np.minimum(1, t / edge) * np.minimum(1, (secs - t) / edge)


def _add(mix: np.ndarray, at: float, sound: np.ndarray, gain: float, pan: float = 0.0) -> None:
    i = int(at * HZ)
    sound = sound[: max(0, len(mix) - i)]
    if len(sound):
        mix[i:i + len(sound), 0] += sound * gain * (1 - max(0, pan))
        mix[i:i + len(sound), 1] += sound * gain * (1 + min(0, pan))


def _room(mix: np.ndarray, wet: float, seed: int) -> np.ndarray:
    """A hall: the sound folded with two seconds of fading noise."""
    rnd = np.random.default_rng(seed)
    n = int(2.2 * HZ)
    tail = rnd.standard_normal((n, 2)) * np.exp(-np.arange(n) / HZ * 2.9)[:, None]
    tail = np.cumsum(tail, axis=0) * 0.06 + tail * 0.25  # darker than white noise
    tail -= tail.mean(axis=0)
    size = 1 << int(np.ceil(np.log2(len(mix) + n)))
    got = np.fft.irfft(np.fft.rfft(mix, size, axis=0) * np.fft.rfft(tail, size, axis=0), size, axis=0)[: len(mix)]
    return mix + got * wet * (np.abs(mix).max() + 1e-9) / (np.abs(got).max() + 1e-9)


def music(parts: list[tuple[str, float]], moods: dict, seed: int = 1) -> np.ndarray:
    """Stereo samples for [(mood, seconds), ...]; an unknown mood is silence."""
    total = sum(s for _, s in parts)
    mix, rnd, start = np.zeros((int(total * HZ) + 1, 2)), np.random.default_rng(seed), 0.0
    for name, secs in parts:
        m = moods.get(name)
        if m:
            beat, chords, t, n = 60.0 / m["bpm"], m["chords"], 0.0, 0
            while t < secs - 0.05:
                chord = chords[n % len(chords)]
                bar = min(4 * beat, secs - t + 0.9)
                for k, note in enumerate(chord):
                    if m.get("pad"):
                        _add(mix, start + t, _pad(_hz(note), bar + 0.7), m["pad"] * 0.16, (k - 1) * 0.3)
                if m.get("bass"):
                    _add(mix, start + t, _pad(_hz(chord[0] - 12), bar + 0.4), m["bass"] * 0.30)
                if m.get("keys"):
                    steps = m.get("steps", 8)
                    for k in range(steps):
                        at = t + 4 * beat * k / steps
                        if at < secs and rnd.random() < m.get("density", 0.85):
                            note = chord[[0, 2, 1, 2][k % 4]] + 12 * (1 + (k % 4 == 3))
                            _add(mix, start + at, _pluck(_hz(note), 2.2, m.get("bright", 0.45)), m["keys"] * (0.34 if k % 4 == 0 else 0.22) * rnd.uniform(0.85, 1.1), rnd.uniform(-0.35, 0.35))
                if m.get("pulse"):
                    for k in range(8):
                        _add(mix, start + t + beat * k / 2, _pluck(_hz(chord[0] - 24), 0.5, 0.7), m["pulse"] * (0.5 if k % 2 == 0 else 0.3))
                t, n = t + 4 * beat, n + 1
        start += secs
    mix = _room(mix, 0.45, seed)
    fade = int(min(2.0, total / 4) * HZ)
    mix[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return mix / (np.abs(mix).max() + 1e-9) * 0.8


def weather(kind: str, secs: float, seed: int = 2) -> np.ndarray:
    """Rain, wind, sea or a quiet room, from filtered noise with slow swells."""
    shape = {"rain": (900, 9000, 0.10, 0.3), "wind": (90, 520, 0.55, 0.13), "sea": (70, 900, 0.75, 0.16), "room": (60, 260, 0.1, 0.1)}.get(kind)
    n = int(secs * HZ) + 1
    if not shape:
        return np.zeros((n, 2))
    lo, hi, swell, speed = shape
    rnd = np.random.default_rng(seed)
    f = np.fft.rfftfreq(n, 1 / HZ)
    band = 1 / (1 + (lo / np.maximum(f, 1)) ** 4) / (1 + (f / hi) ** 3)
    x = np.stack([np.fft.irfft(np.fft.rfft(rnd.standard_normal(n)) * band, n) for _ in range(2)], axis=1)
    t = np.arange(n) / HZ
    x *= (1 - swell + swell * (0.5 + 0.5 * np.sin(2 * np.pi * speed * t) * np.cos(2 * np.pi * speed * 0.37 * t + 1)))[:, None]
    return x / (np.abs(x).max() + 1e-9) * (0.25 if kind == "room" else 0.8)


def hum(up: bool, secs: float = 1.4) -> np.ndarray:
    """A machine that starts (up) or dies (down)."""
    t = np.arange(int(secs * HZ)) / HZ
    u = t / secs
    f = 55 + (190 * u**0.6 if up else 190 * (1 - u) ** 1.6)
    ph = 2 * np.pi * np.cumsum(f) / HZ
    x = (np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.25 * np.sin(3.01 * ph)) * np.minimum(1, t / 0.05) * np.minimum(1, (secs - t) / 0.5)
    return np.stack([x, x], axis=1) * 0.4


def save(samples: np.ndarray, path: Path, hz: int = HZ) -> Path:
    x = np.clip(samples, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1 if x.ndim == 1 else x.shape[1])
        w.setsampwidth(2)
        w.setframerate(hz)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return path


def load(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
        return (x.reshape(-1, w.getnchannels()).mean(axis=1) if w.getnchannels() > 1 else x), w.getframerate()
