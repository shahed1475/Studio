"""The narration voice that runs on this PC (localvoice.py) and the change-over in tts.narrate. No model and no network: a small stand-in makes the sound."""
import hashlib
import json

import numpy as np
import pytest

import config
import llm
import localvoice
import tts


class Fake:
    def create(self, text, voice, speed, lang):
        return 0.2 * np.sin(np.arange(24000, dtype=np.float32) * 0.1), 24000


@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setattr(localvoice, "installed", lambda: True)
    monkeypatch.setattr(localvoice, "_kokoro", lambda: Fake())
    monkeypatch.setattr(tts, "LAST_ENGINE", "edge")


def test_word_times_cover_the_line_in_order():
    w = localvoice.word_times("In 1872, a ship's crew vanished. Why?", 3.0)
    assert [x[2] for x in w] == ["In", "1872", "a", "ship's", "crew", "vanished", "Why"]
    assert all(a[1] <= b[0] + 0.002 for a, b in zip(w, w[1:])) and w[0][0] >= 0 and w[-1][1] <= 3.0
    assert w[2][0] - w[1][1] > 0.05  # a pause after the comma
    assert localvoice.word_times("...", 1.0) == []


def test_speed_follows_the_line_style():
    base = localvoice.speed(None)
    assert base == localvoice.spec()["base_speed"]
    assert localvoice.speed("-20%") < base < localvoice.speed("+30%") <= 1.6


def test_one_bad_line_moves_the_whole_video_to_the_local_voice(ready, monkeypatch, tmp_path):
    asked = []

    async def online(text, mp3, pros):
        asked.append(text)
        if len(asked) == 2:
            raise ConnectionError("down")
        return localvoice.line(text, mp3, model=Fake())

    made = []
    real = localvoice.line
    monkeypatch.setattr(localvoice, "line", lambda text, mp3, rate=None, model=None: (model is None and made.append(text)) or real(text, mp3, rate, model or Fake()))
    monkeypatch.setattr(tts, "_synth_line", online)
    _, _, d = tts.narrate(["First line.", "Second line."], tmp_path / "w")
    assert made == ["First line.", "Second line."] and len(d) == 2
    assert tts.voice_used()["voice"] == "kokoro am_michael"


def test_without_the_model_the_real_error_is_shown(monkeypatch, tmp_path):
    async def online(*a):
        raise ConnectionError("down")

    monkeypatch.setattr(localvoice, "installed", lambda: False)
    monkeypatch.setattr(tts, "_synth_line", online)
    with pytest.raises(ConnectionError):
        tts.narrate(["First line."], tmp_path / "w")


def test_the_choice_needs_the_model(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "SETTINGS_FILE", tmp_path / "settings.json")
    llm.SETTINGS_FILE.write_text(json.dumps({"voice_engine": "kokoro"}))
    monkeypatch.setattr(localvoice, "installed", lambda: False)
    assert localvoice.chosen() == "edge"
    monkeypatch.setattr(localvoice, "installed", lambda: True)
    assert localvoice.chosen() == "kokoro"


def test_setup_keeps_only_the_expected_file(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    good = b"voice"
    monkeypatch.setattr(localvoice, "spec", lambda: {"files": [{"name": "a.bin", "bytes": 5, "sha256": hashlib.sha256(good).hexdigest(), "url": "https://example.test/a"}]})

    class Reply:
        def __init__(self, body): self.body = body
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def raise_for_status(self): pass
        def iter_content(self, n): yield self.body

    with pytest.raises(RuntimeError, match="not the file"):
        localvoice.setup(get=lambda *a, **k: Reply(b"other"), say=lambda *_: None)
    assert list(localvoice.folder().iterdir()) == []
    localvoice.setup(get=lambda *a, **k: Reply(good), say=lambda *_: None)
    assert (localvoice.folder() / "a.bin").read_bytes() == good
