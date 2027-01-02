"""The voice service drops connections in bursts; a render waits them out (30 Nov 2026: edge-tts 7.4.1 named the common closure by a subclass that the
old name test missed, so one burst would have lost a whole film)."""
import asyncio

import edge_tts.exceptions as voice_errors
import pytest

import tts


class Closed(voice_errors.NoAudioReceived):
    """Stands for any subclass of NoAudioReceived, as ConnectionClosedBeforeAudio is in edge-tts 7.4.1."""

    def __init__(self):
        Exception.__init__(self, "closed before any audio")


def real(name):
    cls = getattr(voice_errors, name, None)
    if cls is None:
        pytest.skip(f"this edge-tts has no {name}")
    return cls("stand-in", close_code=1006, received=("turn.start",))


def failing(monkeypatch, errors):
    """_synth_line fails with each error in turn, then speaks; the waits are recorded, never slept."""
    calls, waits = [], []

    async def synth(text, mp3, prosody=None):
        calls.append(text)
        if errors:
            raise errors.pop(0)
        return [(0.0, 0.5, "hello")]

    monkeypatch.setattr(tts, "_synth_line", synth)
    monkeypatch.setattr(tts.time, "sleep", waits.append)
    return calls, waits


@pytest.mark.parametrize("error", [lambda: Closed(), lambda: real("ConnectionClosedBeforeAudio"), lambda: real("IncompleteAudio"), lambda: voice_errors.NoAudioReceived("none")])
def test_a_dropped_or_cut_off_line_waits_and_is_asked_again(tmp_path, monkeypatch, error):
    calls, waits = failing(monkeypatch, [error(), error()])
    assert tts._voice_line("hello", tmp_path / "a.mp3", None) == [(0.0, 0.5, "hello")]
    assert len(calls) == 3 and waits == [5, 10]


def test_it_gives_up_after_five_tries_with_the_service_s_own_error(tmp_path, monkeypatch):
    calls, waits = failing(monkeypatch, [Closed() for _ in range(9)])
    with pytest.raises(Closed):
        tts._voice_line("hello", tmp_path / "a.mp3", None)
    assert len(calls) == 5 and waits == [5, 10, 15, 20]


def test_another_kind_of_error_is_not_retried_here(tmp_path, monkeypatch):
    calls, waits = failing(monkeypatch, [ValueError("bad voice name")])
    with pytest.raises(ValueError):
        tts._voice_line("hello", tmp_path / "a.mp3", None)
    assert len(calls) == 1 and waits == []


def test_subtitles_for_an_existing_video_use_the_same_retry(tmp_path, monkeypatch):
    calls, waits = failing(monkeypatch, [Closed()])
    monkeypatch.setattr(tts, "_duration", lambda p: 1.0)
    got = tts.timings(["hello"], tmp_path)
    assert len(calls) == 2 and waits == [5] and got[0]["w"] == "hello"
