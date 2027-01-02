import json
from datetime import datetime, timedelta, timezone

import pytest

import autopilot
import config
import dashboard
import run
import tts

NOW = datetime(2026, 10, 19, 12, 0, tzinfo=timezone.utc)
CFG = {**autopilot.DEFAULTS, "enabled": True, "prepare_hours": 72,  # four documentary slots are due at the fixed test time
       "slots": [{"day": d, "time": "18:00"} for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")]}


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def vid(slug="v", fmt="short", **kw):
    base = {"slug": slug, "format": fmt, "source": None, "approved": True, "approved_by": "reviewer-agent", "verdict": "pass",
            "hold": False, "video_id": None, "publish_at": None, "fails": 0, "prelaunch_ok": True}
    return {**base, **kw}


def state(videos=(), **kw):
    return {"queue_len": 5, "connected": True, "busy": False, "uploads_today": 0, "uploads_by_format": {}, "news_pending": 0,
            "videos": list(videos), **kw}


def plan(st, cfg=None):
    return [(a["do"], a.get("slug")) for a in autopilot.plan_actions(st, cfg or CFG, NOW)]


def test_defaults_have_us_short_slots_and_are_valid():
    d = autopilot.DEFAULTS
    assert d["shorts"] is True and d["shorts_per_day"] == 1 and d["max_waiting_shorts"] == 3
    assert {"day": "fri", "time": "16:00"} in d["short_slots"] and {"day": "tue", "time": "12:30"} in d["short_slots"]
    assert dashboard.validate_autopilot_config({k: d[k] for k in ("shorts", "shorts_per_day", "max_waiting_shorts", "short_slots")})


def test_short_made_when_enabled_and_few_waiting():
    assert ("make_short", None) in plan(state([]))
    assert ("make_short", None) not in plan(state([]), {**CFG, "shorts": False})


def test_short_waiting_limit_is_separate_from_doc_limit():
    three = [vid(f"s{i}", verdict="pass", approved=True) for i in range(3)]  # three ready Shorts cover the next three Short slots
    assert ("make_short", None) not in plan(state(three))
    assert ("make", None) in plan(state(three))  # shorts waiting do not block documentaries


def test_every_checked_format_is_handed_off_without_a_daily_upload_cap():
    near = iso(NOW + timedelta(hours=1))
    s, d = vid("s", publish_at=near), vid("d", fmt="doc", publish_at=near)
    acts = plan(state([s, d], uploads_today=1, uploads_by_format={"short": 1}))
    assert ("export", "s") in acts and ("export", "d") in acts


def test_short_scheduled_into_short_slots_and_only_against_same_format(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUT", tmp_path)
    for name, fmt, pub in (("doc1", "doc", "2026-10-23T20:00:00Z"), ("s1", "short", None)):
        d = tmp_path / name
        d.mkdir()
        meta = {"format": fmt, "review": {"verdict": "pass"}}
        if pub:
            meta["publish_at"] = pub
        (d / "meta.json").write_text(json.dumps(meta))
    cfg = {**CFG, "short_slots": [{"day": "fri", "time": "16:00"}], "review_window_hours": 24}
    autopilot.do_schedule("s1", cfg, NOW)
    # Friday 16:00 ET = 20:00Z, same instant as the doc slot: allowed because only same-format videos block a slot
    assert json.loads((tmp_path / "s1" / "meta.json").read_text())["publish_at"] == "2026-10-23T20:00:00Z"


def test_finish_short_skips_thumbnail_but_sets_seo_title(tmp_path, monkeypatch):
    import seo, thumbnail
    f = tmp_path / "s"
    f.mkdir()
    (f / "meta.json").write_text(json.dumps({"title": "Old", "format": "short"}))
    calls = []
    monkeypatch.setattr(thumbnail, "make", lambda x: calls.append("thumb"))
    def fake_seo(x):
        calls.append("seo")
        m = json.loads((x / "meta.json").read_text()); m["seo"] = {"titles": ["Where Did They Go?"]}; (x / "meta.json").write_text(json.dumps(m))
    monkeypatch.setattr(seo, "make", fake_seo)
    autopilot.finish_video(f)
    assert calls == ["seo"] and json.loads((f / "meta.json").read_text())["title"] == "Where Did They Go?"


def test_do_make_short_runs_pipeline_then_finish(tmp_path, monkeypatch):
    f = tmp_path / "s"
    f.mkdir()
    (f / "meta.json").write_text(json.dumps({"title": "T"}))
    seen = []
    monkeypatch.setattr(run, "cmd_make", lambda *a: seen.append("make") or f)
    monkeypatch.setattr(autopilot, "finish_video", lambda p, *a, **k: seen.append("finish"))
    autopilot.do_make_short(None, CFG, NOW)
    assert seen == ["make", "finish"]


def test_tick_makes_short_and_doc_but_only_one_doc(tmp_path, monkeypatch):
    monkeypatch.setattr(autopilot, "STATE_FILE", tmp_path / "s.json")
    monkeypatch.setattr(autopilot, "LOCK_FILE", tmp_path / "l")
    monkeypatch.setattr(autopilot, "CONFIG_FILE", tmp_path / "c.json")
    autopilot.save_config({**CFG})
    calls = []
    monkeypatch.setattr(autopilot, "build_state", lambda now, cfg: state([], news_pending=1))
    monkeypatch.setattr(autopilot, "EXECUTORS", {k: (lambda k: lambda slug, cfg, now: calls.append(k))(k) for k in ("make_short", "make", "make_news", "ideas")})
    autopilot.tick(NOW)
    assert calls.count("make_short") == 1 and (calls.count("make") + calls.count("make_news")) == 1


def test_caption_groups_never_run_wider_than_the_screen():
    import tts
    ws = "Minos ordered Daedalus to build a vast Labyrinth Theseus volunteered to sail".split()
    spans = tts.caption_spans(ws)
    assert spans[0][0] == 0 and spans[-1][1] == len(ws) and all(a < b for a, b in spans)
    assert all(b - a <= 3 for a, b in spans)
    assert all(len(" ".join(ws[a:b])) <= tts.MAX_CAPTION_CHARS or b - a == 1 for a, b in spans)
    assert (0, 2) == spans[0]  # "Minos ordered" (13) + "Daedalus" would be 22
    assert tts.caption_spans(["Extraordinarily"]) == [(0, 1)]


def _caption_ink_width(ass, tmp_path):
    """Width in pixels of what libass really draws for the caption at 0.5 s on a 1080x1920 frame, and whether it touches a side."""
    import subprocess

    from PIL import Image

    (tmp_path / "c.ass").write_text(ass)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=1080x1920:d=1:r=10", "-vf", "ass=c.ass", "-ss", "0.5", "-frames:v", "1", "f.png"],
                   check=True, cwd=tmp_path)
    return Image.open(tmp_path / "f.png").convert("L").point(lambda v: 255 if v > 40 else 0).getbbox()


@pytest.mark.parametrize("motion", [0, 1])
def test_a_long_hyphenated_word_stays_inside_the_frame(tmp_path, motion):
    """2 Jan 2027: "non-English-language" in a real sample Short ran off both sides of the screen."""
    box = _caption_ink_width(tts._ass([(0.0, 1.0, "non-English-language", 1)], motion), tmp_path)
    assert box and box[0] >= 40 and box[2] <= 1040


def test_a_caption_that_fits_keeps_its_size():
    assert tts.fit_size("IN THE END", 92) == "" and "\\fs" not in tts._ass([(0.0, 0.5, "hello", 1)], 0).replace("\\fscx", "")
