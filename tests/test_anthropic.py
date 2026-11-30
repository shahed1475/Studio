"""The owner's Anthropic API key (30 Nov 2026): saved hidden, tested free, used for writing and small jobs only, capped, never for a review, never in a
user studio. No test reaches Anthropic: calls are faked, or the real SDK is given a transport that answers in this process."""
import json
from datetime import datetime, timezone

import anthropic
import httpx2
import pytest

import anthropickey
import dashboard
import llm
import risk

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
KEY = "sk-ant-api03-" + "a1B2" * 12  # a stand-in with the real shape, never a real key
MODEL = "claude-sonnet-5-5"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for attr, name in (("CONFIG_FILE", "llm.json"), ("USAGE_FILE", "usage.json"), ("SETTINGS_FILE", "settings.json"), ("ANTHROPIC_STATUS_FILE", "status.json")):
        monkeypatch.setattr(llm, attr, tmp_path / name)
    monkeypatch.setattr(dashboard, "SETTINGS", tmp_path / "settings.json")
    for var in ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "STUDIO_MODE"):
        monkeypatch.delenv(var, raising=False)


def route(path, body=None):
    return dashboard.H.route(None, path, body or {})


def switch_on(**over):
    llm.SETTINGS_FILE.write_text(json.dumps({"anthropic_key": KEY, "openrouter_key": "sk-or-test"}))
    cfg = {**llm.DEFAULTS, "enabled": True, "models": {"script": "vendor/writer", "review": "vendor/checker", "cheap": "vendor/small"},
           "anthropic_on": True, "anthropic_models": {"script": MODEL, "cheap": MODEL}, **over}
    llm.save_config(cfg)


def reply(text='{"from": "claude"}', usd=0.01, model=MODEL):
    return {"choices": [{"message": {"content": text}}], "model": model, "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": usd}}


def wire(monkeypatch, claude=None):
    """Every call recorded; `claude` is a reply or an exception for a claude- model, anything else answers as the usual model."""
    calls = []

    def post(payload, key):
        calls.append((payload["model"], key, payload["max_tokens"]))
        if not llm.is_claude(payload["model"]):
            return reply('{"from": "usual"}', 0.001, payload["model"])
        got = claude if claude is not None else reply()
        got = got(payload) if callable(got) else got
        if isinstance(got, Exception):
            raise got
        return got

    monkeypatch.setattr(llm, "_post", post)
    return calls


def status_error(cls, code, message="no", headers=None):
    response = httpx2.Response(code, headers=headers, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    return cls(message, response=response, body=None)


# ---- the key ----
def test_only_an_ordinary_api_key_is_accepted_and_a_refused_value_is_never_echoed():
    assert anthropickey.check_format(f"  {KEY}  ") == KEY
    for bad in ("sk-ant-admin01-" + "a" * 40, "sk-ant-oat01-" + "a" * 40, "sk-ant-ort01-" + "a" * 40, "sk-or-v1-" + "a" * 40, "sk-ant-api03-short"):
        for path, body in (("/api/key/save", {"which": "anthropic", "value": bad}), ("/api/llm/config", {"anthropic_key": bad})):  # both save paths
            with pytest.raises(ValueError) as e:
                route(path, body)
            assert bad not in str(e.value)
    assert not llm.SETTINGS_FILE.exists() or "anthropic_key" not in json.loads(llm.SETTINGS_FILE.read_text())


def test_the_saved_key_is_hidden_wins_over_env_and_is_scrubbed_from_errors(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "env-key-987654321")
    assert route("/api/key/save", {"which": "anthropic", "value": KEY}) == {"ok": True}
    assert (llm.SETTINGS_FILE.stat().st_mode & 0o777) == 0o600 and llm.anthropic_key() == KEY
    view = anthropickey.summary(dashboard.load_settings(), NOW)
    assert view["key"] == "saved" and view["on"] is False and KEY not in json.dumps(view)
    assert KEY not in json.dumps(dashboard.state(), default=str)
    assert llm.scrub(f"failed {KEY} env-key-987654321") == "failed *** ***"


def test_a_user_studio_never_gets_the_card_the_key_or_the_routes(monkeypatch):
    switch_on()
    monkeypatch.setenv("STUDIO_MODE", "tenant")
    assert llm.anthropic_key() == "" and llm.anthropic_model("script") == "" and anthropickey.summary({}) is None
    for path, body in (("/api/key/save", {"which": "anthropic", "value": KEY}), ("/api/anthropic/test", {}), ("/api/anthropic/remove", {}), ("/api/anthropic/config", {"anthropic_on": False})):
        with pytest.raises(ValueError, match="user studio"):
            route(path, body)


@pytest.mark.parametrize("path, body", [("/api/key/save", lambda k: {"which": "anthropic", "value": k}), ("/api/llm/config", lambda k: {"anthropic_key": k})])
def test_a_new_key_forgets_the_old_keys_status_and_the_same_key_does_not(path, body):
    route(path, body(KEY))
    llm.anthropic_set_state("invalid_key", "old", models=[MODEL])
    route(path, body(KEY))
    assert llm.anthropic_state()["status"] == "invalid_key"
    route(path, body(KEY[:-1] + "Z"))
    assert llm.anthropic_state() == {} and anthropickey.summary(dashboard.load_settings())["label"] == "Not tested yet"


# ---- the test button, the settings and removal ----
def test_the_connection_test_keeps_only_claude_ids():
    got = anthropickey.test(KEY, list_models=lambda key: [MODEL, "claude-haiku-5-5", "other-model"])
    assert got["ok"] and got["models"] == ["claude-haiku-5-5", MODEL] and llm.anthropic_listed() == got["models"]
    assert KEY not in json.dumps(got) + llm.ANTHROPIC_STATUS_FILE.read_text()
    assert anthropickey.test("")["status"] == "not_configured"


@pytest.mark.parametrize("error, status", [
    (lambda: status_error(anthropic.AuthenticationError, 401), "invalid_key"),
    (lambda: status_error(anthropic.PermissionDeniedError, 403), "invalid_key"),
    (lambda: status_error(anthropic.RateLimitError, 429, headers={"retry-after": "7"}), "rate_limited"),
    (lambda: status_error(anthropic.InternalServerError, 529), "unavailable"),
    (lambda: status_error(anthropic.BadRequestError, 400, "Your credit balance is too low"), "no_credit"),
    (lambda: anthropic.APIConnectionError(request=httpx2.Request("GET", "https://api.anthropic.com")), "failed"),
])
def test_each_failure_has_its_own_status_and_never_shows_the_key(error, status):
    def fail(key):
        raise error()

    got = anthropickey.test(KEY, list_models=fail)
    assert not got["ok"] and got["status"] == status and KEY not in json.dumps(got) and llm.anthropic_state()["status"] == status


def test_claude_needs_a_key_a_listed_model_and_a_writing_job_before_it_can_be_on():
    with pytest.raises(ValueError, match="save and test"):
        route("/api/anthropic/config", {"anthropic_on": True})
    route("/api/key/save", {"which": "anthropic", "value": KEY})
    with pytest.raises(ValueError, match="at least one job"):
        route("/api/anthropic/config", {"anthropic_on": True})
    with pytest.raises(ValueError, match="Test connection"):
        route("/api/anthropic/config", {"anthropic_models": {"script": MODEL}})  # not on the account's list yet
    llm.anthropic_set_state("connected", "ok", models=[MODEL])
    with pytest.raises(ValueError, match="never judges"):
        route("/api/anthropic/config", {"anthropic_models": {"review": MODEL}})
    for cap in (0, 51, True, "1"):
        with pytest.raises(ValueError, match="cap"):
            route("/api/anthropic/config", {"anthropic_daily_usd": cap})
    assert route("/api/anthropic/config", {"anthropic_on": True, "anthropic_daily_usd": 2, "anthropic_models": {"script": MODEL}})["ok"]
    assert llm.anthropic_model("script") == MODEL and llm.anthropic_model("cheap") == "" and llm.anthropic_model("review") == ""


def test_remove_takes_the_key_out_and_switches_claude_off():
    switch_on()
    llm.anthropic_set_state("connected", "ok", models=[MODEL])
    assert route("/api/anthropic/remove")["ok"]
    assert "anthropic_key" not in dashboard.load_settings() and llm.load_config()["anthropic_on"] is False and llm.anthropic_state() == {}


# ---- which job goes where ----
@pytest.mark.parametrize("role", ["script", "cheap"])
def test_writing_and_small_jobs_go_to_claude_and_are_counted(monkeypatch, role):
    switch_on(enabled=False, free=True)  # free mode and OpenRouter off: Claude has its own switch
    calls = wire(monkeypatch)
    llm.begin_script()
    assert llm.chat("write", role, now=NOW) == {"from": "claude"}
    assert [c[:2] for c in calls] == [(MODEL, KEY)]
    assert llm.anthropic_spent_today(NOW) == pytest.approx(0.01) == pytest.approx(llm.spent_today(NOW))
    assert llm.writers() == ([MODEL] if role == "script" else [])  # a judge must be able to avoid the writer


def test_a_review_never_goes_to_claude(monkeypatch):
    switch_on()
    calls = wire(monkeypatch)
    assert llm.chat("judge", "review", now=NOW) == {"from": "usual"}
    assert [c[0] for c in calls] == ["vendor/checker"]


@pytest.mark.parametrize("over, spent", [({"anthropic_daily_usd": 0.5}, 0.5), ({"daily_budget_usd": 0.4, "anthropic_daily_usd": 5.0}, 0.45)])
def test_at_either_daily_cap_claude_is_not_asked(monkeypatch, over, spent):
    switch_on(**over)
    llm.record(NOW, "script", MODEL, 1, 1, spent)
    calls = wire(monkeypatch)
    try:
        llm.chat("write", "script", now=NOW)
    except llm.ModelUnavailable:
        pass  # the studio's own cap stops the paid usual model too
    assert not [c for c in calls if llm.is_claude(c[0])]


@pytest.mark.parametrize("failure", [
    lambda: status_error(anthropic.RateLimitError, 429), lambda: status_error(anthropic.AuthenticationError, 401),
    lambda: llm.ClaudeRefused("category x", reply()), lambda: RuntimeError("anything"),
])
def test_when_claude_fails_the_usual_model_does_the_job(monkeypatch, failure):
    switch_on()
    calls = wire(monkeypatch, claude=failure())
    assert llm.chat("write", "script", now=NOW) == {"from": "usual"}
    assert [c[0] for c in calls] == [MODEL, "vendor/writer"]


def test_a_refusal_is_billed_and_leaves_the_status_alone(monkeypatch):
    switch_on()
    llm.anthropic_set_state("connected", "ok", models=[MODEL])
    wire(monkeypatch, claude=llm.ClaudeRefused("category x", reply(usd=0.03)))
    llm.chat("write", "script", now=NOW)
    assert llm.anthropic_spent_today(NOW) == pytest.approx(0.03) and llm.anthropic_state()["status"] == "connected"


def test_a_cut_off_reply_is_billed_asked_again_with_more_room_and_stops_at_the_limit(monkeypatch):
    switch_on()
    calls = wire(monkeypatch, claude=lambda p: llm.ClaudeCutOff("max_tokens", reply(usd=0.02)))
    assert llm.chat("write", "script", now=NOW) == {"from": "usual"}
    rooms = [c[2] for c in calls if llm.is_claude(c[0])]
    assert rooms == [6000, 12000, llm.ANTHROPIC_MAX_TOKENS] and llm.anthropic_spent_today(NOW) == pytest.approx(0.06)


def test_a_failure_shows_on_the_card_until_a_call_works_again(monkeypatch):
    switch_on()
    llm.anthropic_set_state("connected", "ok", models=[MODEL])
    wire(monkeypatch, claude=status_error(anthropic.RateLimitError, 429))
    llm.chat("write", "script", now=NOW)
    assert llm.anthropic_state()["status"] == "rate_limited"
    wire(monkeypatch)
    llm.chat("write", "script", now=NOW)
    assert llm.anthropic_state()["status"] == "connected" and llm.anthropic_listed() == [MODEL]


# ---- the real SDK, answered in this process ----
def test_the_real_sdk_sends_what_the_api_takes(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx2.Response(200, json={"id": "msg_1", "type": "message", "role": "assistant", "model": MODEL, "content": [{"type": "text", "text": '{"ok": 1}'}],
                                          "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 100}})

    client = anthropic.Anthropic(api_key=KEY, max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))
    body = llm._post_anthropic(llm._payload(MODEL, "write", 500, role="script"), KEY, client=client)
    sent = json.loads(seen[0].content)
    assert seen[0].url.host == "api.anthropic.com" and seen[0].headers["x-api-key"] == KEY
    assert "server-side-fallback-2026-07-01" in seen[0].headers["anthropic-beta"] and sent["fallbacks"] == "default"
    assert set(sent) == {"model", "max_tokens", "messages", "output_config", "fallbacks"} and sent["output_config"] == {"effort": "medium"}
    assert body["usage"]["cost"] == pytest.approx((1000 * 2.0 + 100 * 10.0) / 1e6)


# ---- the Risks card ----
def test_the_money_row_never_says_nothing_is_spent_while_claude_is_on():
    switch_on(enabled=False, free=True, free_review=True, ai_art=False)
    llm.record(llm._now(), "script", MODEL, 1, 1, 0.25)
    row = risk.money(5.0, 0.5)
    assert "Claude" in row["evidence"] and "$0.25" in row["evidence"] and "nothing is being spent" not in row["evidence"]
    llm.save_config({**llm.load_config(), "anthropic_on": False})
    row = risk.money(5.0, 0.5)
    assert "Claude" not in row["evidence"] and "nothing is being spent" in row["evidence"]
