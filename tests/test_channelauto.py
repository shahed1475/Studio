"""Each channel's own share of Autopilot (channelauto.py): off by default, its own topics, subject, pace and slots, and never a cost at $0."""
import datetime as dt
import json

import pytest

import autopilot
import channelauto
import config
import llm
import topicqueue

NOW = dt.datetime(2027, 1, 4, 8, 0, tzinfo=dt.timezone.utc)


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUT", tmp_path / "output")
    config.OUT.mkdir()
    monkeypatch.setattr(config, "TOPICS_FILE", tmp_path / "topics.json")
    monkeypatch.setattr(channelauto, "_file", lambda: tmp_path / "data" / "channel_auto.json")
    monkeypatch.setattr(channelauto, "topics_file", lambda c: tmp_path / "data" / "channels" / c / "topics.json")
    monkeypatch.setattr(autopilot, "CONFIG_FILE", tmp_path / "autopilot.json")
    monkeypatch.setattr(llm, "zero_dollar", lambda *a: True)
    (tmp_path / "topics.json").write_text('["The Bell Witch"]')
    return tmp_path


def _on(channel="viral_shorts", **kw):
    channelauto.save(channel, {"on": True, "short": 7, **kw}, autopilot.load_config())


def _cfg(**kw):
    return {**autopilot.load_config(), "enabled": True, **kw}


def _state(**kw):
    return {"videos": [], "busy": False, "queue_len": 5, "news_pending": 0, "spend_ok": True, "cap_left": None, "credit_left": None, "free_only": True, **kw}


def _video(slug, **meta):
    d = config.OUT / slug
    d.mkdir()
    (d / "meta.json").write_text(json.dumps({"title": slug, "format": "short", "made_at": "2027-01-03T00:00:00Z", **meta}))
    return {"slug": slug, "channel": meta.get("channel"), "format": "short", "video_id": None, "exported": False, "hold": bool(meta.get("hold")), "fails": 0, "approved": False, "approved_by": None,
            "verdict": "pass", "source": None, "publish_at": meta.get("publish_at")}


def test_nothing_changes_until_a_channel_is_switched_on(studio):
    assert channelauto.active() == {} and not any(c["on"] for c in channelauto.view()["channels"])
    assert autopilot.plan_all(_state(), _cfg(), NOW) == autopilot.plan_actions(_state(), _cfg(), NOW)


def test_switching_on_gives_the_channel_its_own_topics_and_subject(studio):
    _on()
    assert "Saturn's rings" in channelauto.queue("viral_shorts") and topicqueue.items() == ["The Bell Witch"]
    main = config.niche()["name"]
    with channelauto.acting_for("viral_shorts"):
        assert config.niche()["id"] == "viral_shorts" and not config._owner_niche() and "#Amazing" in config.niche()["hashtags"]
        assert topicqueue.pop_first() == "Saturn's rings"
    assert config.niche()["name"] == main and topicqueue.items() == ["The Bell Witch"] and "Saturn's rings" not in channelauto.queue("viral_shorts")


def test_a_pass_makes_one_new_video_and_the_main_channel_goes_first(studio):
    _on()
    _on("movie_explainer")
    new = lambda acts: [(a["do"], a.get("channel")) for a in acts if a["do"] in autopilot.NEW_WORK]
    assert all(c is None for _, c in new(autopilot.plan_all(_state(), _cfg(), NOW)))
    idle = _cfg(short_slots=autopilot.DEFAULTS["short_slots"])
    _video("old", channel="viral_shorts")
    got = new(autopilot.plan_all(_state(queue_len=0), idle, NOW))
    assert got == [("make_short", "movie_explainer")]  # it has waited longest


def test_a_channels_videos_neither_fill_nor_block_the_main_channels_slots(studio):
    _on()
    at = "2027-01-05T17:30:00Z"
    _video("theirs", channel="viral_shorts", publish_at=at)
    cfg = _cfg()
    assert autopilot.free_slot("mine", "short", cfg, NOW) == dt.datetime(2027, 1, 5, 17, 30, tzinfo=dt.timezone.utc)
    s = channelauto.active()["viral_shorts"]
    ccfg = channelauto.config_for("viral_shorts", s, cfg, channelauto.all_metas(), NOW)
    assert autopilot.free_slot("new", "short", ccfg, NOW) > dt.datetime(2027, 1, 5, 17, 30, tzinfo=dt.timezone.utc)


def test_zero_dollars_waiting_videos_and_limits_stop_new_work(studio, monkeypatch):
    _on()
    s, cfg = channelauto.active()["viral_shorts"], _cfg()
    assert channelauto.config_for("viral_shorts", s, cfg, [], NOW)["make_videos"] is True
    assert "waiting" in channelauto.why_not("viral_shorts", s, [{"hold": True}] * 3)
    monkeypatch.setattr(llm, "zero_dollar", lambda *a: False)
    assert "$0" in channelauto.why_not("viral_shorts", s, []) and not any(a.get("channel") for a in autopilot.plan_all(_state(queue_len=0), cfg, NOW))
    for bad in ({"short": 8}, {"doc": 1}, {"short": True}, {"short": 0}):
        with pytest.raises(ValueError):
            _on(**bad)
    with pytest.raises(ValueError):
        _on("documentary")


def test_the_week_is_spread_evenly(studio):
    _on(short=3)
    c = channelauto.config_for("viral_shorts", channelauto.active()["viral_shorts"], _cfg(), [], NOW)
    assert [s["day"] for s in c["short_slots"]] == ["mon", "wed", "fri"] and c["slots"] == []


def test_the_makers_get_the_channel_and_a_channel_that_waits_for_the_owner_is_reviewed_but_held(studio, monkeypatch):
    import reviewer
    import run

    _on("movie_explainer")
    seen = {}

    def make(topic, extra):
        seen.update(extra=extra, niche=config.niche()["id"], queue=topicqueue.items())
        _video("nosferatu")
        return config.OUT / "nosferatu"

    monkeypatch.setattr(run, "cmd_make", make)
    monkeypatch.setattr(autopilot, "finish_video", lambda f: seen.setdefault("packaged_for", config.niche()["id"]))
    monkeypatch.setattr(reviewer, "review", lambda f: seen.setdefault("reviewed", f.name))
    autopilot._run_action({"do": "make_short", "slug": None, "channel": "movie_explainer"}, _cfg(), NOW)
    assert seen["niche"] == seen["packaged_for"] == "movie_explainer" and seen["queue"][0] == "Nosferatu" and seen["reviewed"] == "nosferatu"
    d = json.loads((config.OUT / "nosferatu" / "meta.json").read_text())
    assert d["channel"] == "movie_explainer" and d["hold"] is True and not d.get("approved")


def test_the_dashboard_routes(studio):
    import dashboard

    r = dashboard.channelauto_route("/api/channelauto/save", {"id": "viral_shorts", "on": True, "short": 2})
    row = next(c for c in r["channels"] if c["id"] == "viral_shorts")
    assert row["on"] and row["short"] == 2
    dashboard.channelauto_route("/api/channelauto/topic", {"id": "viral_shorts", "topic": "  Ball   lightning "})
    assert channelauto.queue("viral_shorts")[-1] == "Ball lightning"
    dashboard.channelauto_route("/api/channelauto/remove", {"id": "viral_shorts", "topic": "Ball lightning"})
    assert "Ball lightning" not in channelauto.queue("viral_shorts")
    for bad in ("../x", "nobody"):
        with pytest.raises(ValueError):
            dashboard.channelauto_route("/api/channelauto/topic", {"id": bad, "topic": "x"})
