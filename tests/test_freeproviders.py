import json

import pytest

import freeproviders as fp
import llm


@pytest.fixture(autouse=True)
def _no_keys(monkeypatch):
    for var in ("GROQ_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "VAAYA_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    fp._load.cache_clear()
    yield
    fp._load.cache_clear()


def test_with_no_key_nothing_is_offered():
    assert fp.active() == [] and fp.models("script") == [] and fp.models("review") == [] and fp.secrets() == []


def test_a_key_turns_on_only_its_enabled_provider(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_123")
    monkeypatch.setenv("VAAYA_API_KEY", "v_test")  # off in the file: stays off
    assert fp.active() == ["groq"]
    assert fp.models("script")[0] == "direct:groq/openai/gpt-oss-120b"
    assert fp.split("direct:groq/openai/gpt-oss-120b") == ("groq", "openai/gpt-oss-120b")


def test_a_url_placeholder_must_be_filled_with_a_plain_value(monkeypatch, tmp_path):
    cfg = json.loads(fp.FILE.read_text())
    cfg["providers"]["cloudflare"]["enabled"] = True
    f = tmp_path / "fp.json"
    f.write_text(json.dumps(cfg))
    monkeypatch.setattr(fp, "FILE", f)
    fp._load.cache_clear()
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "cf_tok")
    assert "cloudflare" not in fp.active()  # no account id yet
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "abc/../evil")
    assert fp.base_url("cloudflare") is None
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "abc123")
    assert fp.base_url("cloudflare") == "https://api.cloudflare.com/client/v4/accounts/abc123/ai/v1" and "cloudflare" in fp.active()


class _Resp:
    def __init__(self, code=200, body=None):
        self.status_code, self._body, self.text = code, body or {}, json.dumps(body or {})

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(f"{self.status_code}", response=self)

    def json(self):
        return self._body


def test_llm_routes_direct_ids_with_the_env_key_and_strips_private_fields(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_123")
    sent = {}

    def fake_post(url, *, timeout, **kw):
        sent.update(url=url, timeout=timeout, **kw)
        return _Resp(200, {"choices": [{"message": {"content": "{}"}}]})

    monkeypatch.setattr(llm, "_bounded_post", fake_post)
    out = llm._post({"model": "direct:groq/openai/gpt-oss-120b", "messages": [], "usage": {"include": True}, "reasoning": {"max_tokens": 9}, "_timeout_s": 50}, "or-key")
    assert out["choices"] and sent["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer gsk_test_123" and sent["json"]["model"] == "openai/gpt-oss-120b"
    assert "usage" not in sent["json"] and "reasoning" not in sent["json"] and sent["allow_redirects"] is False and sent["timeout"] == 50


def test_a_missing_key_raises_and_the_key_never_reaches_error_text(monkeypatch):
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        fp.request({"model": "direct:groq/openai/gpt-oss-20b"}, 30)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secret_value")
    cleaned = llm.scrub("failed with key gsk_secret_value")
    assert "gsk_secret_value" not in cleaned
    assert "***" in cleaned


def test_unknown_roles_providers_and_ids_give_nothing(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_123")
    assert fp.models("") == []
    assert fp.models("no-such-role") == []
    assert fp.key("no-such-provider") == ""
    assert fp.base_url("no-such-provider") is None
    assert fp.split("direct:groq") == ("groq", "")
    with pytest.raises(RuntimeError):
        fp.request({"model": "direct:no-such-provider/x"}, 30)


def test_an_http_error_from_the_provider_is_raised_for_the_free_path_to_handle(monkeypatch):
    import requests

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_123")
    monkeypatch.setattr(llm, "_bounded_post", lambda url, *, timeout, **kw: _Resp(429, {"error": "rate"}))
    with pytest.raises(requests.HTTPError):
        llm._post({"model": "direct:groq/openai/gpt-oss-20b", "messages": []}, "or-key")


def test_the_timeout_is_capped_and_a_missing_one_uses_the_default(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_123")
    assert fp.request({"model": "direct:groq/openai/gpt-oss-20b"}, 999)[3] == fp.TIMEOUT
    assert fp.request({"model": "direct:groq/openai/gpt-oss-20b"}, None)[3] == fp.TIMEOUT
    assert fp.request({"model": "direct:groq/openai/gpt-oss-20b"}, 30)[3] == 30


def test_free_path_asks_groq_before_openrouter_and_spends_none_of_openrouters_allowance(tmp_path, monkeypatch):
    import datetime as dt

    import freemodels

    now = dt.datetime(2026, 12, 30, 9, 0, tzinfo=dt.timezone.utc)
    (tmp_path / "settings.json").write_text("{}")
    monkeypatch.setattr(llm, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(llm, "USAGE_FILE", tmp_path / "llm_usage.json")
    monkeypatch.setattr(llm, "gemini_key", lambda: "")
    monkeypatch.setattr(freemodels, "refresh", lambda now: None)
    monkeypatch.setattr(freemodels, "choose", lambda role, now, avoid=None, n=4: ["or/a:free"])
    monkeypatch.setattr(freemodels, "remaining", lambda *a, **k: 500)
    monkeypatch.setattr(freemodels, "requests_today", lambda *a, **k: 0)
    counted = []
    monkeypatch.setattr(freemodels, "count_request", lambda *a, **k: counted.append(a))
    monkeypatch.setattr(freemodels, "available", lambda mid, now: True)
    monkeypatch.setattr(freemodels, "record", lambda *a, **k: None)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = []

    def fake_post(payload, key):
        calls.append(payload["model"])
        return {"choices": [{"message": {"content": '{"lines": ["ok"]}'}}], "usage": {}}

    monkeypatch.setattr(llm, "_post", fake_post)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_123")
    assert llm._free_chat("p", "cheap", llm.load_config(), "sk-or-x", now) == {"lines": ["ok"]}
    assert calls[0].startswith("direct:groq/")
    assert counted == []  # Groq's own free tier: OpenRouter's daily count is untouched
    monkeypatch.delenv("GROQ_API_KEY")
    calls.clear()
    llm._free_chat("p", "cheap", llm.load_config(), "sk-or-x", now)
    assert calls == ["or/a:free"]  # with no key the path is exactly as before


def test_a_missing_or_broken_provider_file_turns_every_direct_provider_off(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_123")
    for body in (None, "{not json", "[1, 2]"):
        f = tmp_path / "fp.json"
        if body is None:
            f.unlink(missing_ok=True)
        else:
            f.write_text(body)
        monkeypatch.setattr(fp, "FILE", f)
        fp._load.cache_clear()
        assert fp.active() == []
        assert fp.models("script") == []
