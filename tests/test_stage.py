"""The 3D film maker (stage.py, score.py): a screenplay to shots, sound and captions. Blender itself is not run here."""
import copy
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import formats
import score
import stage

ROOT = Path(__file__).resolve().parent.parent
PLAYS = {n: json.loads((ROOT / "examples" / f"{n}.screenplay.json").read_text()) for n in ("the-last-light", "ugc-ad")}


def tone(text, v, delivery, out):
    """A stand-in voice: a hum as long as the words."""
    n = int(score.HZ * max(0.5, len(text.split()) * 0.3))
    x = 0.4 * np.sin(np.arange(n) / score.HZ * 2 * np.pi * 180)
    words = text.split()
    return x, [(i * n / score.HZ / len(words), (i + 1) * n / score.HZ / len(words), w) for i, w in enumerate(words)]


@pytest.mark.parametrize("name", PLAYS)
def test_the_examples_pass_the_screenplay_checks(name):
    assert formats.ok(formats.lint(PLAYS[name]))


def test_a_character_looks_and_sounds_the_same_every_time():
    c = PLAYS["the-last-light"]["characters"][0]
    assert stage.figure(c) == stage.figure(copy.deepcopy(c)) and stage.voice(c) == stage.voice(copy.deepcopy(c))


@pytest.mark.parametrize("name", PLAYS)
def test_every_shot_is_long_enough_for_its_lines_and_mouths_move_only_then(name, tmp_path):
    shots = stage.plan(PLAYS[name], tmp_path, tone)
    assert sum(len(s["said"]) for s in shots) == len(formats.spoken_lines(PLAYS[name]))
    clock = 0
    for s in shots:
        assert s["start"] == pytest.approx(clock)
        clock += s["secs"]
        assert all(l["at"] + l["secs"] <= s["secs"] + 0.1 for l in s["said"])
        json.dumps(s["job"])  # everything Blender needs is plain data
        for a in s["job"]["actors"]:
            assert not a["mouth"] or len(a["mouth"]) == s["job"]["frames"]
            if a["mouth"]:
                assert max(a["mouth"]) > 0.3 and a["mouth"][0] == 0


def test_the_place_time_and_rain_come_from_the_screenplay():
    at = stage.place({"place": "the lamp room of the lighthouse", "time": "night", "mood": "storm outside"}, {"action": ""})
    assert (at["set"], at["time"], at["rain"]) == ("lamp_room", "night", True)
    assert stage.place({"place": "her home office"}, {})["set"] == "room"
    assert stage.place({"place": "her home office"}, {"stage": {"set": "street"}})["set"] == "street"  # a shot's own word wins


def test_a_finished_film_is_a_held_labelled_draft(tmp_path, monkeypatch):
    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg")
    play = {**copy.deepcopy(PLAYS["ugc-ad"]), "slug": "t"}
    monkeypatch.setattr(stage, "blender_command", lambda script: ["fake"])
    monkeypatch.setattr(stage, "plan", lambda p, w, _plan=stage.plan: _plan(p, w, tone))

    def run(cmd, **k):
        job = json.loads(Path(cmd[-1]).read_text())
        im = Image.new("RGB", (job["width"] // 8, job["height"] // 8), (90, 120, 160))
        for f in range(job["frames"]):
            im.save(Path(job["out_dir"]) / f"f_{f:04d}.png", compress_level=1)
        return subprocess.CompletedProcess(cmd, 0, "STAGE_DONE", "")

    monkeypatch.setattr(stage, "draw", lambda shots, work, only_middle=False, _draw=stage.draw: _draw(shots, work, only_middle, run=run, say=lambda *a: None))
    folder = stage.film(play, tmp_path)
    meta = json.loads((folder / "meta.json").read_text())
    assert meta.get("hold") is True and meta["ai_disclosure"] is True and meta["built_by"] == "stage" and meta["format"] == "short"
    got = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-show_entries", "format=duration", "-of", "json", str(folder / "video.mp4")], capture_output=True, text=True)
    info = json.loads(got.stdout)
    assert {s["codec_type"] for s in info["streams"]} == {"video", "audio"} and [s for s in info["streams"] if s["codec_type"] == "video"][0]["height"] == 1920
    assert float(info["format"]["duration"]) == pytest.approx(meta["seconds"], abs=0.5)
    with pytest.raises(FileExistsError):
        stage.film(play, tmp_path)


def test_a_shot_that_was_not_drawn_stops_the_film(tmp_path, monkeypatch):
    monkeypatch.setattr(stage, "blender_command", lambda script: ["fake"])
    shots = stage.plan(PLAYS["ugc-ad"], tmp_path, tone)
    with pytest.raises(RuntimeError, match="was not drawn"):
        stage.draw(shots[:1], tmp_path, run=lambda c, **k: subprocess.CompletedProcess(c, 1, "", "out of memory"))


def test_an_idea_becomes_a_film_and_a_bad_screenplay_becomes_nothing(monkeypatch):
    monkeypatch.setattr(stage, "blender_command", lambda script: ["fake"])
    made, asked = [], []
    monkeypatch.setattr(stage, "film", lambda play, **k: made.append(play) or Path("x"))
    stage.make("a desk lamp", "ugc", lambda p: asked.append(p) or copy.deepcopy(PLAYS["ugc-ad"]))
    assert len(made) == 1 and len(asked) == 1 and "a small boat at sea" in asked[0] and "United Kingdom" in asked[0]
    with pytest.raises(ValueError, match="did not pass"):
        stage.make("a desk lamp", "ugc", lambda p: {"format": "ugc_ad"})
    with pytest.raises(ValueError):
        stage.make(" ", "ugc", lambda p: {})
    assert len(made) == 1


def test_no_blender_means_no_model_call(monkeypatch):
    def none(script):
        raise FileNotFoundError("Blender is not installed")
    monkeypatch.setattr(stage, "blender_command", none)
    with pytest.raises(FileNotFoundError):
        stage.make("x", "ugc", lambda p: pytest.fail("the model was asked"))


def test_the_music_is_ours_repeatable_and_never_clips():
    parts = [("wonder", 4.0), ("tense", 3.0), ("hope", 4.0)]
    a, b = (score.music(parts, stage.cfg()["music"], 5) for _ in range(2))
    assert np.array_equal(a, b) and len(a) >= 11 * score.HZ and 0.01 < np.abs(a).max() <= 1.0


def test_the_browser_can_start_only_these_makers():
    import dashboard

    for cmd, args in (("stage", ["x.json"]), ("stage", []), ("film", ["make", "x"]), ("film", ["export", "x"]), ("film", [])):
        with pytest.raises(ValueError, match="unknown job"):
            dashboard.start_job(cmd, args)


def test_a_cast_does_not_share_one_voice_and_every_voice_exists():
    cast = [{"id": n, "voice": "calm woman"} for n in "abc"] + [{"id": n, "voice": "friendly"} for n in "de"] + [{"id": "m", "voice": "old man"}, {"id": "v", "role": "villain", "voice": "cold"}]
    got = stage.voices(cast)
    assert len({v["voice"] for v in got.values()}) == len(cast) and got["a"]["voice"] == stage.voice(cast[0])["voice"] and got == stage.voices(copy.deepcopy(cast))
    for v in [*stage.cfg()["voices"], stage.cfg()["default_voice"]]:
        for name, edge in [(v["voice"], v["edge"]), *v.get("also", [])]:
            assert name[:3] in ("af_", "am_", "bf_", "bm_") and edge.startswith(("en-US-", "en-GB-")) and edge.endswith("Neural")


def test_one_song_can_be_chosen_for_the_whole_film(monkeypatch):
    assert len(stage.songs()) >= 12 and all(label for _, label in stage.songs())
    for name, _ in stage.songs():
        x = score.music([(name, 3.0)], stage.cfg()["music"], 3)
        assert 0.05 < np.abs(x).max() <= 1.0
    assert stage.song({}) == "" and stage.song({"music": "funny"}) == "funny"
    monkeypatch.setattr(stage, "blender_command", lambda script: ["fake"])
    made = []
    monkeypatch.setattr(stage, "film", lambda play, **k: made.append(play) or Path("x"))
    with pytest.raises(ValueError, match="no song"):
        stage.make("a lamp", "ugc", lambda p: pytest.fail("the model was asked"), music="../x")
    stage.make("a lamp", "ugc", lambda p: copy.deepcopy(PLAYS["ugc-ad"]), music="light")
    assert made[0]["music"] == "light"
