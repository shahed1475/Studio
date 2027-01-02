"""A daily cap of $0 is a lock (2 Jan 2027, the owner has no money to spend): no path reaches a paid model, and the free paths still do the work."""
import datetime as dt
import json

import pytest

import aiart
import autopilot
import freeart
import freeproviders
import freesetup
import llm
import scriptreview
import secondsources
import unstick
import webcheck

NOW = dt.datetime(2027, 1, 2, 12, tzinfo=dt.timezone.utc)
PAID = {"enabled": True, "ai_art": True, "anthropic_on": True, "free": False, "free_review": False, "free_art": False,
        "models": {"script": "vendor/writer", "review": "vendor/judge", "cheap": "vendor/small"}, "anthropic_models": {"script": "claude-x-5", "cheap": "claude-x-5"}}


@pytest.fixture
def studio(tmp_path, monkeypatch):
    """Every paid switch on, every key saved, and the cap at $0."""
    monkeypatch.setattr(llm, "CONFIG_FILE", tmp_path / "llm.json")
    monkeypatch.setattr(llm, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(llm, "USAGE_FILE", tmp_path / "usage.json")
    for j in freesetup.jobs():
        for e in j["env"]:
            monkeypatch.delenv(e, raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    (tmp_path / "llm.json").write_text(json.dumps({**PAID, "daily_budget_usd": 0}))
    (tmp_path / "settings.json").write_text(json.dumps({"openrouter_key": "sk-or-test-key-123", "anthropic_key": "sk-ant-api-test"}))
    return tmp_path


def test_a_zero_cap_switches_every_paid_path_off_and_every_free_path_on(studio):
    cfg = llm.load_config()
    assert {k: cfg[k] for k in llm.ZERO_DOLLAR} == llm.ZERO_DOLLAR
    assert llm.zero_dollar() and llm.free_only() and not llm.paid_allowed() and llm.anthropic_model("script", cfg) in (None, "")


def test_no_paid_request_leaves_a_zero_dollar_studio(studio, monkeypatch):
    sent = []
    monkeypatch.setattr(llm, "_bounded_post", lambda *a, **k: sent.append(a) or pytest.fail("a paid request was sent"))
    with pytest.raises(llm.ModelUnavailable, match=r"\$0"):
        llm._post({"model": "vendor/writer", "messages": []}, "k")
    with pytest.raises(llm.ModelUnavailable):
        llm._post({"model": "claude-x-5", "messages": []}, "k")
    assert llm.test_call("script")["ok"] is False
    monkeypatch.setattr(freeart, "draw", lambda *a, **k: None)
    assert aiart.generate("a line", "a lighthouse", "sea", now=NOW) is None and aiart.thumbnail_art("a lighthouse", NOW) is None
    assert webcheck.verify("a claim", now=NOW)["verdict"] == "uncertain" and secondsources.llm.load_config()["enabled"] is False
    assert sent == []


def test_the_writer_and_the_judges_are_free_models(studio, monkeypatch):
    asked = []
    monkeypatch.setattr(llm, "_free_chat", lambda *a, **k: asked.append("write") or {"lines": []})
    monkeypatch.setattr(llm, "_free_review", lambda *a, **k: asked.append("judge") or {"ok": True})
    monkeypatch.setattr(llm, "_post", lambda *a, **k: pytest.fail("the paid path was used"))
    assert llm.chat("write", "script", now=NOW) == {"lines": []} and llm.chat("judge", "review", now=NOW, strict=True) == {"ok": True}
    assert asked == ["write", "judge"]


def test_the_cap_never_holds_free_work_back(studio, monkeypatch):
    monkeypatch.setattr(unstick, "llm", llm, raising=False)
    assert llm.budget_open(0.3) and scriptreview.can_spend()
    assert unstick.affordable("no-such-video", "short")
    assert autopilot.can_afford("doc", None)
    llm.save_config({**llm.DEFAULTS, "daily_budget_usd": 0.05})
    assert not llm.budget_open(0.3) and not scriptreview.can_spend()  # a small cap still holds work that may cost money


def test_a_free_model_still_gets_through_the_gate():
    assert all(llm.costs_nothing(m) for m in ("vendor/a:free", "gemini:gemini-flash", "direct:groq/openai/gpt-oss-120b", "extra:auto"))
    assert not llm.costs_nothing("vendor/a") and not llm.costs_nothing("claude-x-5")


def test_the_cap_can_be_set_to_zero_and_raising_it_later_switches_nothing_on(studio):
    assert llm.validate_config({"daily_budget_usd": 0}) == {"daily_budget_usd": 0}
    for bad in (-1, 0.01, 101, True, "0"):
        with pytest.raises(ValueError):
            llm.validate_config({"daily_budget_usd": bad})
    freesetup.turn_on()
    raw = json.loads(llm.CONFIG_FILE.read_text())
    assert raw["daily_budget_usd"] == 0 and raw["enabled"] is False and raw["models"]["script"] == "vendor/writer"  # model choices are kept
    llm.save_config({**llm.load_config(), "daily_budget_usd": 2.0})
    assert not llm.paid_allowed()


def test_keys_saved_in_settings_reach_the_free_services_and_are_never_shown(studio):
    token, acc, groq = "cf-token-0123456789abcdef", "0123456789abcdef" * 2, "gsk_0123456789abcdef"
    assert not freeart.have_keys() and "groq" not in freeproviders.active()
    st = json.loads(llm.SETTINGS_FILE.read_text())
    for env, v in (("CLOUDFLARE_API_TOKEN", token), ("CLOUDFLARE_ACCOUNT_ID", acc), ("GROQ_API_KEY", groq), ("GEMINI_API_KEY", "AIzaSy0123456789abcdef")):
        st = freesetup.put_key(st, env, v)
    llm.SETTINGS_FILE.write_text(json.dumps(st))
    assert freeart.have_keys() and "groq" in freeproviders.active() and llm.gemini_key().startswith("AIza")
    shown = json.dumps(freesetup.view()) + freesetup.text()
    assert freesetup.view()["missing"] == [] and not any(s in shown for s in (token, acc, groq))
    import serverstate
    assert token not in json.dumps(serverstate._hide(st))


@pytest.mark.parametrize("env, value", [("HOME", "x" * 20), ("GROQ_API_KEY", "short"), ("GROQ_API_KEY", "has a space in the middle"), ("CLOUDFLARE_ACCOUNT_ID", "z" * 32)])
def test_a_wrong_key_is_refused_without_repeating_it(studio, env, value):
    with pytest.raises(ValueError) as e:
        freesetup.put_key({}, env, value)
    assert value not in str(e.value)


def test_music_is_ready_only_when_the_tracks_are_there(monkeypatch):
    import musicbed

    music = next(j for j in freesetup.jobs() if j["id"] == "music")
    monkeypatch.setattr(musicbed, "tracks", lambda: [])
    assert freesetup.saved(music) is False
    monkeypatch.setattr(musicbed, "tracks", lambda: [{"file": "a.mp3"}])
    assert freesetup.saved(music) is True


def test_every_channel_profile_spends_nothing():
    import channelconfig

    for f in sorted((llm.config.ROOT / "config" / "channels").glob("*.json")):
        assert json.loads(f.read_text())["limits"]["daily_budget_usd"] == 0, f.name


def test_a_picture_served_again_keeps_the_credit_of_the_service_that_drew_it(studio, tmp_path, monkeypatch):
    monkeypatch.setattr(llm.config, "CACHE", tmp_path / "cache")

    def draw(prompt, kind, dest, style=None, now=None):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"picture")
        return dest, "drawn by the free service"

    monkeypatch.setattr(freeart, "draw", draw)
    first = aiart.generate("a line", "a lighthouse", "sea", now=NOW)
    monkeypatch.setattr(freeart, "draw", lambda *a, **k: pytest.fail("drawn twice"))
    assert aiart.generate("a line", "a lighthouse", "sea", now=NOW) == first and first[1] == "drawn by the free service"
