import numpy as np
import pytest

import voiceengines as v


def test_non_commercial_engines_are_refused_and_every_entry_names_its_source():
    for name in ("f5-tts", "xtts-v2", "omnivoice", "fish-s2-pro", "vibevoice"):
        assert not v.usable(name)[0]
    for e in v.ENGINES.values():
        assert e.source.startswith("https://") and e.weights_licence


def test_revenue_caps_and_hosted_services_are_respected():
    assert v.usable("fish-drama-3", revenue_usd=10_000)[0]
    assert not v.usable("fish-drama-3", revenue_usd=600_000)[0]
    assert not v.usable("fish-drama-3", hosted_service=True)[0]  # user studios count as running it for other people
    assert v.usable("kokoro", revenue_usd=10**9, hosted_service=True)[0]
    assert not v.usable("no-such-engine")[0]


def test_choose_fits_the_hardware_and_the_needs():
    assert v.choose() == ["kokoro", "edge"]  # no GPU: only the CPU engines
    assert "kokoro" not in v.choose(need_emotion=True, gpu_vram_gb=8)
    assert v.choose(need_emotion=True, gpu_vram_gb=24)[0] == "fish-drama-3"
    assert "fish-drama-3" not in v.choose(need_emotion=True, gpu_vram_gb=24, hosted_service=True)
    assert all(v.ENGINES[n].cloning for n in v.choose(need_cloning=True, gpu_vram_gb=48))


def test_controls_map_emotion_to_each_engines_own_fields():
    assert v.controls("edge", "sad") == {"rate": "-10%", "pitch": "-4Hz"}
    assert v.controls("edge", "neutral", "fast")["rate"] == "+15%"
    assert 0 <= v.controls("chatterbox", "excited")["exaggeration"] <= 2
    assert "angry" in v.controls("qwen3-tts", "angry")["instruct"]
    assert v.controls("fish-drama-3", "amused", "laugh")["prefix"] == "(laughs)"
    assert v.controls("kokoro", "sad") == {}


def test_kokoro_without_its_package_says_what_to_install(tmp_path, monkeypatch):
    import builtins

    real = builtins.__import__

    def no_kokoro(name, *a, **k):
        if name == "kokoro_onnx":
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_kokoro)
    with pytest.raises(v.EngineMissing, match="kokoro-onnx"):
        v.kokoro_line("hello", tmp_path / "a.wav")


def test_kokoro_with_a_model_writes_the_wav(tmp_path):
    pytest.importorskip("soundfile")

    class Fake:
        def create(self, text, voice, speed, lang):
            return np.zeros(2400, dtype="float32"), 24000

    out = v.kokoro_line("hello", tmp_path / "x" / "a.wav", model=Fake())
    assert out.is_file() and out.stat().st_size > 1000


def test_the_revenue_cap_is_exclusive_and_empty_names_are_refused():
    assert v.usable("fish-drama-3", revenue_usd=499_999.99)[0]
    assert not v.usable("fish-drama-3", revenue_usd=500_000)[0]  # "only while Your Annual Revenue is less than USD 500,000"
    assert not v.usable("")[0] and not v.usable(None)[0]



def test_a_failed_kokoro_write_leaves_no_half_file(tmp_path, monkeypatch):
    soundfile = pytest.importorskip("soundfile")

    class Fake:
        def create(self, text, voice, speed, lang):
            return np.zeros(2400, dtype="float32"), 24000

    def full_disk(path, *a, **k):
        open(path, "wb").write(b"RIFF")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(soundfile, "write", full_disk)
    with pytest.raises(OSError):
        v.kokoro_line("hello", tmp_path / "a.wav", model=Fake())
    assert not (tmp_path / "a.wav").exists()



def test_missing_or_broken_kokoro_model_files_are_reported(tmp_path, monkeypatch):
    import sys
    import types

    calls = []

    class Broken:
        def __init__(self, *a):
            calls.append(a)
            raise ValueError("bad onnx")

    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=Broken))
    monkeypatch.setattr(v, "__file__", str(tmp_path / "voiceengines.py"))
    with pytest.raises(v.EngineMissing, match="files missing"):
        v.kokoro_line("hello", tmp_path / "a.wav")
    assert calls == []
    root = tmp_path / "models" / "kokoro"
    root.mkdir(parents=True)
    (root / "kokoro-v1.0.onnx").write_bytes(b"x")
    (root / "voices-v1.0.bin").write_bytes(b"x")
    with pytest.raises(v.EngineMissing, match="could not load"):
        v.kokoro_line("hello", tmp_path / "a.wav")
