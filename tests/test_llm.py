import json
import os
from datetime import datetime, timezone

import pytest

import config
import llm

NOW = datetime(2026, 10, 19, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "CONFIG_FILE", tmp_path / "llm.json")
    monkeypatch.setattr(llm, "USAGE_FILE", tmp_path / "usage.json")
    monkeypatch.setattr(llm, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


def enable(monkeypatch, **over):
    cfg = {**llm.DEFAULTS, "enabled": True, "models": {"script": "vendor/writer", "review": "vendor/checker", "cheap": "vendor/small"}, **over}
    llm.save_config(cfg)
    llm.SETTINGS_FILE.write_text(json.dumps({"openrouter_key": "sk-test"}))


def reply(content, cost=0.002, tin=1000, tout=200):
    return {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": tin, "completion_tokens": tout, "cost": cost}}


LOCAL = lambda prompt: {"from": "local"}


def test_defaults_are_off_and_local():
    assert llm.load_config()["enabled"] is False
    assert llm.chat("hi", "script", fallback=LOCAL, now=NOW) == {"from": "local"}


def test_uses_openrouter_when_enabled_and_records_spend(monkeypatch):
    enable(monkeypatch)
    sent = []
    monkeypatch.setattr(llm, "_post", lambda payload, key: sent.append((payload, key)) or reply('{"ok": 1}'))
    assert llm.chat("write it", "script", fallback=LOCAL, now=NOW) == {"ok": 1}
    payload, key = sent[0]
    assert payload["model"] == "vendor/writer" and payload["max_tokens"] == 6000 and payload["response_format"] == {"type": "json_object"}
    assert key == "sk-test"
    assert llm.spent_today(NOW) == pytest.approx(0.002)
    day = json.loads(llm.USAGE_FILE.read_text())["2026-10-19"]
    assert day["calls"] == 1 and day["by_role"]["script"]["usd"] == pytest.approx(0.002)


def test_local_when_key_missing_or_role_model_empty(monkeypatch):
    enable(monkeypatch)
    llm.SETTINGS_FILE.write_text("{}")
    monkeypatch.setattr(llm, "_post", lambda *a: pytest.fail("must not call"))
    assert llm.chat("x", "script", fallback=LOCAL, now=NOW) == {"from": "local"}
    enable(monkeypatch, models={"script": "", "review": "b", "cheap": "c"})
    assert llm.chat("x", "script", fallback=LOCAL, now=NOW) == {"from": "local"}


def test_budget_reached_uses_local_without_calling(monkeypatch):
    enable(monkeypatch, daily_budget_usd=0.05)
    monkeypatch.setattr(llm, "_post", lambda *a: reply("{}", cost=0.05))
    llm.chat("x", "cheap", fallback=LOCAL, now=NOW)
    monkeypatch.setattr(llm, "_post", lambda *a: pytest.fail("cap reached, must not call"))
    assert llm.chat("x", "cheap", fallback=LOCAL, now=NOW) == {"from": "local"}


def test_new_day_starts_at_zero(monkeypatch):
    enable(monkeypatch)
    monkeypatch.setattr(llm, "_post", lambda *a: reply("{}", cost=0.5))
    llm.chat("x", "cheap", fallback=LOCAL, now=NOW)
    assert llm.spent_today(NOW.replace(day=20)) == 0


def test_parses_json_in_code_fences_and_chatter(monkeypatch):
    enable(monkeypatch)
    monkeypatch.setattr(llm, "_post", lambda *a: reply('Sure!\n```json\n{"a": [1, 2]}\n```\nDone.'))
    assert llm.chat("x", "cheap", fallback=LOCAL, now=NOW) == {"a": [1, 2]}


def test_bad_json_twice_falls_back_and_records_reason(monkeypatch):
    enable(monkeypatch)
    calls = []
    monkeypatch.setattr(llm, "_post", lambda *a: calls.append(1) or reply("not json at all"))
    assert llm.chat("x", "cheap", fallback=LOCAL, now=NOW) == {"from": "local"}
    assert len(calls) == 2
    assert "invalid JSON" in json.loads(llm.USAGE_FILE.read_text())["2026-10-19"]["fallbacks"][0]


def test_http_error_falls_back_never_raises(monkeypatch):
    enable(monkeypatch)
    def boom(*a):
        raise ConnectionError("network down")
    monkeypatch.setattr(llm, "_post", boom)
    assert llm.chat("x", "cheap", fallback=LOCAL, now=NOW) == {"from": "local"}
    assert "network down" in json.loads(llm.USAGE_FILE.read_text())["2026-10-19"]["fallbacks"][0]


def test_missing_cost_is_estimated_from_prices(monkeypatch):
    enable(monkeypatch)
    monkeypatch.setattr(llm, "model_prices", lambda: {"vendor/small": (1.0, 5.0)})
    body = {"choices": [{"message": {"content": "{}"}}], "usage": {"prompt_tokens": 1_000_000, "completion_tokens": 100_000}}
    monkeypatch.setattr(llm, "_post", lambda *a: body)
    llm.chat("x", "cheap", fallback=LOCAL, now=NOW)
    assert llm.spent_today(NOW) == pytest.approx(1.5)


def test_validate_config_rules():
    ok = llm.validate_config({"enabled": True, "daily_budget_usd": 2.5, "models": {"script": "anthropic/claude-sonnet-5.5"}})
    assert ok["models"]["script"] == "anthropic/claude-sonnet-5.5"
    assert llm.validate_config({"daily_budget_usd": 0})["daily_budget_usd"] == 0  # a $0 studio is a valid choice (2 Jan 2027)
    for bad in ({"daily_budget_usd": 0.01}, {"daily_budget_usd": 1000}, {"enabled": "yes"}, {"max_output_tokens": 10},
                {"models": {"script": "has spaces"}}, {"models": {"nope": "a/b"}}, {"surprise": 1}):
        with pytest.raises(ValueError):
            llm.validate_config(bad)


def test_review_model_must_differ_from_writer():
    llm.save_config({**llm.DEFAULTS, "models": {"script": "a/b", "review": "", "cheap": ""}})
    with pytest.raises(ValueError, match="differ"):
        llm.validate_config({"models": {"review": "a/b"}})


def test_api_key_from_env_or_settings(monkeypatch):
    assert llm.api_key() == ""
    llm.SETTINGS_FILE.write_text(json.dumps({"openrouter_key": "from-file"}))
    assert llm.api_key() == "from-file"
    monkeypatch.setenv("OPENROUTER_API_KEY", "from-env")
    assert llm.api_key() == "from-file"  # the dashboard's saved key wins
    llm.SETTINGS_FILE.write_text("{}")
    assert llm.api_key() == "from-env"


def test_estimate_costs_from_prices():
    prices = {"script": (2.0, 10.0), "review": (4.0, 20.0), "cheap": (0.1, 0.5)}
    e = llm.estimate(prices, docs_per_day=1, shorts_per_day=1, days=30)
    doc = e["per_doc_usd"]
    t = llm.TOKENS["doc"]
    assert doc == pytest.approx(t["script"][0] * 2 / 1e6 + t["script"][1] * 10 / 1e6 + t["review"][0] * 4 / 1e6 + t["review"][1] * 20 / 1e6 + t["cheap"][0] * 0.1 / 1e6 + t["cheap"][1] * 0.5 / 1e6)
    with_art = llm.estimate(prices, docs_per_day=1, shorts_per_day=1, days=30, art=(0.544, 0.204))
    assert with_art["per_doc_usd"] == pytest.approx(doc + 0.544) and with_art["art_per_doc_usd"] == 0.544 and with_art["per_day_usd"] > e["per_day_usd"]
    assert e["per_month_usd"] == pytest.approx((e["per_doc_usd"] + e["per_short_usd"]) * 30 + e["weekly_usd"] * 30 / 7)
    assert set(e["by_role"]) == {"script", "review", "cheap"}


def test_decide_normalises_probabilities(monkeypatch):
    monkeypatch.setattr(llm, "chat", lambda prompt, role="cheap", fallback=None, now=None: {"probs": {"yes": 3, "no": 1, "extra": 5}})
    d = llm.decide("Does the title match?", "state", ["yes", "no"])
    assert d["choice"] == "yes" and d["probs"] == {"yes": 0.75, "no": 0.25} and d["confidence"] == 0.75


def test_test_call_shows_real_error_without_fallback(monkeypatch):
    enable(monkeypatch)
    def boom(*a):
        raise ConnectionError("401 unauthorized")
    monkeypatch.setattr(llm, "_post", boom)
    r = llm.test_call("cheap")
    assert r["ok"] is False and "401" in r["error"]
    monkeypatch.setattr(llm, "_post", lambda *a: reply('{"ok": true}', cost=0.0001))
    r = llm.test_call("cheap")
    assert r["ok"] is True and r["model"] == "vendor/small" and r["usd"] == pytest.approx(0.0001)


def test_env_file_is_read_without_overriding_real_environment(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text('# comment\nOPENROUTER_API_KEY="sk-or-test"\nOTHER=keep\nexport YT_X = spaced \n\nbad line\n')
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("OTHER", "already")
    monkeypatch.delenv("YT_X", raising=False)
    config.load_env(f)
    assert os.environ["OPENROUTER_API_KEY"] == "sk-or-test"
    assert os.environ["OTHER"] == "already"          # a real environment variable wins
    assert os.environ["YT_X"] == "spaced"
    config.load_env(tmp_path / "missing")            # no file: no error


class _FakeClaude:
    """Stands in for anthropic.Anthropic: records what was sent, never touches the network."""

    def __init__(self, sent, stop="end_turn", text='{"ok": 1}'):
        from types import SimpleNamespace as NS

        def create(**kw):
            sent.update(kw)
            return NS(stop_reason=stop, stop_details=None, model=kw["model"], id="msg_1", content=[NS(type="thinking", thinking=""), NS(type="text", text=text)],
                      usage=NS(input_tokens=12, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0))

        self.messages = NS(create=create)
        self.beta = NS(messages=NS(create=create))


def test_claude_ids_go_to_anthropic_through_the_sdk_without_temperature_and_come_back_openrouter_shaped(monkeypatch):
    sent, keys = {}, []
    monkeypatch.setattr(llm, "_anthropic_client", lambda key, **k: keys.append(key) or _FakeClaude(sent))
    payload = llm._payload("claude-sonnet-5-5", "hi", 50, role="script")
    body = llm._post(payload, "sk-ant-test")
    assert keys == ["sk-ant-test"] and "temperature" not in sent and sent["output_config"] == {"effort": "medium"}  # Claude 5.5 models refuse temperature
    assert sent["fallbacks"] == "default" and sent["betas"] == ["server-side-fallback-2026-07-01"]
    assert "JSON" in sent["messages"][0]["content"]
    assert body["choices"][0]["message"]["content"] == '{"ok": 1}' and body["usage"]["prompt_tokens"] == 12 and body["usage"]["completion_tokens"] == 5
    assert body["usage"]["cost"] == pytest.approx((12 * 2.0 + 5 * 10.0) / 1e6)  # Sonnet 5.5 list price


def test_a_cut_off_claude_reply_raises_with_its_billed_usage(monkeypatch):
    monkeypatch.setattr(llm, "_anthropic_client", lambda key, **k: _FakeClaude({}, stop="max_tokens"))
    with pytest.raises(llm.ClaudeCutOff) as e:
        llm._post(llm._payload("claude-haiku-5-5", "hi", 50, role="cheap"), "sk-ant-test")
    assert e.value.body["usage"]["completion_tokens"] == 5


def test_claude_model_uses_anthropic_key_and_openrouter_ids_do_not(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant-key-123456")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key-123456")
    assert llm.key_for("claude-sonnet-5-5") == "ant-key-123456"
    assert llm.key_for("anthropic/claude-sonnet-4.5") == "or-key-123456"
    assert llm.is_claude("claude-opus-5-5") and not llm.is_claude("anthropic/claude-opus-5-5")


def test_claude_price_lookup_matches_openrouter_dots(monkeypatch):
    monkeypatch.setattr(llm, "model_prices", lambda: {"anthropic/claude-sonnet-4.5": (3.0, 15.0)})
    assert llm._usd("claude-sonnet-4-5", 1_000_000, 0) == 3.0
    assert llm._usd("claude-unknown-9", 1_000_000, 0) == llm.UNKNOWN_PRICE[0]  # an unknown model is priced high on purpose


def test_no_local_model_by_default_raises_model_unavailable(monkeypatch):
    monkeypatch.setitem(llm.DEFAULTS, "local_fallback", False)
    monkeypatch.setattr(llm, "CONFIG_FILE", llm.CONFIG_FILE)
    with pytest.raises(llm.ModelUnavailable):
        llm.chat("hi", "script", fallback=lambda p: {"from": "local"}, now=NOW)


def test_local_model_only_when_switched_on(monkeypatch):
    monkeypatch.setitem(llm.DEFAULTS, "local_fallback", True)
    assert llm.chat("hi", "script", fallback=lambda p: {"from": "local"}, now=NOW) == {"from": "local"}


def test_the_fact_checker_is_asked_with_no_randomness_and_the_writer_with_some(monkeypatch):
    enable(monkeypatch)
    sent = []
    monkeypatch.setattr(llm, "_post", lambda payload, key: sent.append(payload) or reply('{"ok": 1}'))
    for role in ("review", "script", "cheap"):
        llm.chat(f"prompt for {role}", role, fallback=LOCAL, now=NOW)
    assert {p["model"]: p["temperature"] for p in sent} == {"vendor/checker": 0.0, "vendor/writer": 0.7, "vendor/small": 0.3}


def test_spend_inside_a_cost_scope_is_added_to_that_video_and_the_outer_scope_wins(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    enable(monkeypatch)
    monkeypatch.setattr(llm, "_post", lambda payload, key: reply('{"ok": 1}', cost=0.25))
    llm.chat("outside any video", "script", fallback=LOCAL, now=NOW)
    assert llm.video_cost("doc-a") == 0.0
    with llm.cost_scope("doc-a"):
        llm.chat("one", "script", fallback=LOCAL, now=NOW)
        with llm.cost_scope("doc-b"):  # a nested job (a review inside a repair) is part of the repair's video
            llm.chat("two", "review", fallback=LOCAL, now=NOW)
    assert llm.video_cost("doc-a") == pytest.approx(0.5) and llm.video_cost("doc-b") == 0.0
    assert llm.spent_today(NOW) == pytest.approx(0.75)  # the daily total still counts everything


def test_two_writers_of_the_usage_file_do_not_lose_each_others_calls(monkeypatch):
    import threading
    enable(monkeypatch)
    threads = [threading.Thread(target=lambda: [llm.record(NOW, "script", "m", 1, 1, 0.01) for _ in range(20)]) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert json.loads(llm.USAGE_FILE.read_text())["2026-10-19"]["calls"] == 80


def test_charges_to_decorator_and_merge_cost(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    enable(monkeypatch)
    monkeypatch.setattr(llm, "_post", lambda payload, key: reply('{"ok": 1}', cost=0.1))

    @llm.charges_to(lambda slug, *a, **k: slug)
    def job(slug):
        llm.chat("x", "script", fallback=LOCAL, now=NOW)

    job("doc-z")
    assert llm.video_cost("doc-z") == pytest.approx(0.1)
    with llm.cost_scope("pending:The Topic"):
        llm.chat("script", "script", fallback=LOCAL, now=NOW)
    llm.merge_cost("pending:The Topic", "doc-z")
    assert llm.video_cost("doc-z") == pytest.approx(0.2) and llm.video_cost("pending:The Topic") == 0.0


def test_a_make_function_charges_its_spend_to_the_new_videos_folder(monkeypatch, tmp_path):
    import run
    monkeypatch.setattr(config, "ROOT", tmp_path)
    enable(monkeypatch)
    monkeypatch.setattr(llm, "_post", lambda payload, key: reply('{"ok": 1}', cost=0.3))

    def make(topic):
        llm.chat("write the script", "script", fallback=LOCAL, now=NOW)
        return tmp_path / "output" / "doc-new-video"

    folder = run._charged(make, "A topic")
    assert folder.name == "doc-new-video" and llm.video_cost("doc-new-video") == pytest.approx(0.3)


# ---- prompt caching (28 Oct 2026) ----
BIG = "SOURCE ARTICLE. " * 200  # about 3,200 characters: over the cache minimum


def test_a_long_repeated_part_is_sent_as_a_cache_block_with_the_rest_after_it(monkeypatch):
    enable(monkeypatch, models={"script": "anthropic/claude-sonnet-5.5", "review": "anthropic/claude-haiku-5.5", "cheap": "anthropic/claude-haiku-5.5"})
    sent = []
    monkeypatch.setattr(llm, "_post", lambda payload, key: sent.append(payload) or reply('{"ok": 1}'))
    assert llm.chat(llm.cached(BIG, "Write chapter 3."), "script", fallback=LOCAL, now=NOW) == {"ok": 1}
    blocks = sent[0]["messages"][0]["content"]
    assert blocks[0] == {"type": "text", "text": BIG, "cache_control": {"type": "ephemeral"}}
    assert blocks[1]["text"].endswith("Write chapter 3.") and "cache_control" not in blocks[1]
    assert llm.CACHE_MARK not in json.dumps(blocks)


def test_the_acting_agents_playbook_goes_after_the_cached_part_so_every_agent_shares_one_cache(monkeypatch):
    import playbook
    enable(monkeypatch, models={"script": "anthropic/claude-sonnet-5.5", "review": "anthropic/claude-haiku-5.5", "cheap": "anthropic/claude-haiku-5.5"})
    sent = []
    monkeypatch.setattr(llm, "_post", lambda payload, key: sent.append(payload) or reply('{"ok": 1}'))
    for agent in ("seo", "fixer"):
        with playbook.acting_as(agent):
            llm.chat(llm.cached(BIG, "task"), "script", fallback=LOCAL, now=NOW)
    first, second = (s["messages"][0]["content"] for s in sent)
    assert first[0] == second[0] == {"type": "text", "text": BIG, "cache_control": {"type": "ephemeral"}}
    assert "Playbook of the" in first[1]["text"] and first[1]["text"] != second[1]["text"]


def test_a_short_part_or_a_model_that_is_not_anthropic_is_sent_as_plain_text(monkeypatch):
    enable(monkeypatch)  # vendor/writer
    sent = []
    monkeypatch.setattr(llm, "_post", lambda payload, key: sent.append(payload) or reply('{"ok": 1}'))
    llm.chat(llm.cached(BIG, "rest"), "script", fallback=LOCAL, now=NOW)
    assert sent[-1]["messages"][0]["content"] == BIG + "rest"
    enable(monkeypatch, models={"script": "anthropic/claude-sonnet-5.5", "review": "b/x", "cheap": "c/x"})
    llm.chat(llm.cached("short", "rest"), "script", fallback=LOCAL, now=NOW)
    assert sent[-1]["messages"][0]["content"] == "shortrest"


def test_the_mark_never_reaches_the_local_model_or_the_free_models(monkeypatch):
    seen = []
    assert llm.chat(llm.cached(BIG, "rest"), "script", fallback=lambda p: seen.append(p) or {"from": "local"}, now=NOW) == {"from": "local"}
    assert seen == [BIG + "rest"]
    enable(monkeypatch, free=True, models={"script": "", "review": "", "cheap": ""})
    free = []
    monkeypatch.setattr(llm, "_free_chat", lambda prompt, *a: free.append(prompt) or {"free": 1})
    llm.chat(llm.cached(BIG, "rest"), "cheap", now=NOW)
    assert free == [BIG + "rest"]


def test_cached_input_tokens_are_counted_next_to_the_real_cost(monkeypatch):
    enable(monkeypatch, models={"script": "anthropic/claude-sonnet-5.5", "review": "b/x", "cheap": "c/x"})
    body = reply('{"ok": 1}', cost=0.01)
    body["usage"]["prompt_tokens_details"] = {"cached_tokens": 800}
    monkeypatch.setattr(llm, "_post", lambda payload, key: body)
    llm.chat(llm.cached(BIG, "rest"), "script", fallback=LOCAL, now=NOW)
    day = json.loads(llm.USAGE_FILE.read_text())["2026-10-19"]
    assert day["by_role"]["script"]["cached_in"] == 800 and day["usd"] == pytest.approx(0.01)


# ---- free review (13 Nov 2026): the owner runs the whole studio on free models; a review is then two free models, the strictest answer counts ----
GLM, QWEN = "extra:glm-4.7-flash", "extra:qwen-3.8-27b"  # two families (Zhipu, Qwen), both answering on 23 Nov 2026


def _free_pair(monkeypatch, answers, judges=(GLM, QWEN), served=None, **over):
    """Free models on, paid off. `answers` is what each free model says in turn (None = nobody answered). `judges` are the models that may answer, in order;
    like the real _free_chat the fake never answers with a model it was told to avoid or one of an avoided family (CLAUDE.md: fakes refuse what the real
    thing refuses). `served`: what the provider says answered an id (a router's real model)."""
    enable(monkeypatch, enabled=False, free=True, models={"script": "", "review": "", "cheap": ""}, **over)
    asked, pool = [], list(judges)
    monkeypatch.setattr(llm, "_served", {})  # what a provider "served" never leaks into the next test

    def fake(prompt, role, cfg, key, now, avoid=None, avoid_families=frozenset()):
        asked.append((role, avoid, avoid_families))
        out = answers.pop(0) if answers else None
        ok = [m for m in pool if m not in (avoid or ()) and not (avoid_families and (llm.is_router(m) or llm.model_family(m) & avoid_families))]
        if out is None or not ok:
            return None
        pool.remove(ok[0])
        llm._last_free[role] = ok[0]
        if served and ok[0] in served:
            llm._served[ok[0]] = served[ok[0]]
        return out

    monkeypatch.setattr(llm, "_free_chat", fake)
    return asked


def test_a_review_never_uses_free_models_unless_the_owner_switched_free_review_on(monkeypatch):
    asked = _free_pair(monkeypatch, [{"invented_facts_risk": 0}])
    with pytest.raises(llm.ModelUnavailable):
        llm.chat("check this", "review", now=NOW, strict=True)
    assert asked == []  # the default stays: free models never judge a video


def test_free_review_asks_two_different_models_and_keeps_the_strictest_answer(monkeypatch):
    asked = _free_pair(monkeypatch, [{"invented_facts_risk": 2, "misleading_title": False, "issues": ["a"]},
                                     {"invented_facts_risk": 6, "misleading_title": True, "issues": ["b"]}], free_review=True)
    got = llm.chat("check this", "review", now=NOW, strict=True)
    assert got == {"invented_facts_risk": 6, "misleading_title": True, "issues": ["a", "b"]}
    assert len(asked) == 2 and asked[1][1] and GLM in asked[1][1]  # the second opinion avoids the first model
    assert asked[1][2] == {"zhipu"}  # ... and the first model's whole family
    assert llm.LAST_REVIEW == {"mode": "free", "models": [GLM, QWEN], "served": [GLM, QWEN], "families": [["zhipu"], ["qwen"]],
                               "providers": ["owner-provider", "owner-provider"], "at": NOW.isoformat(timespec="seconds"),
                               "answers": [{"invented_facts_risk": 2, "misleading_title": False, "issues": ["a"]},
                                           {"invented_facts_risk": 6, "misleading_title": True, "issues": ["b"]}]}  # each judge's own answer is kept


# ---- 24 Nov 2026: two models of one family are one opinion (the Seven Sleepers script was "checked" by two NVIDIA Nemotron models) ----
def test_two_judges_of_one_family_are_one_opinion_and_the_review_is_blocked(monkeypatch):
    asked = _free_pair(monkeypatch, [{"unsupported": []}, {"unsupported": []}], judges=("extra:nemotron-3-ultra-550b", "nvidia/nemotron-3.5-lightning:free"), free_review=True)
    with pytest.raises(llm.ModelUnavailable, match="blocked"):
        llm.chat("check this", "review", now=NOW, strict=True)
    assert asked[1][2] == {"nvidia"}  # the second judge was asked for another family; only NVIDIA could answer, so nobody did
    assert llm.LAST_REVIEW["mode"] == "blocked" and "nvidia" in llm.LAST_REVIEW["why"]


def test_a_second_judge_the_provider_served_with_the_first_family_is_refused(monkeypatch):
    _free_pair(monkeypatch, [{"unsupported": []}, {"unsupported": []}], served={QWEN: "@cf/zai-org/glm-4.7-flash"}, free_review=True)
    with pytest.raises(llm.ModelUnavailable, match="blocked"):  # asked as Qwen, answered by GLM: the same family as the first judge
        llm.chat("check this", "review", now=NOW, strict=True)
    assert llm.LAST_REVIEW["mode"] == "blocked" and "zhipu" in llm.LAST_REVIEW["why"]


def test_a_router_that_does_not_say_who_answered_cannot_be_a_judge(monkeypatch):
    asked = _free_pair(monkeypatch, [{"unsupported": []}, {"unsupported": []}], judges=("openrouter/free", QWEN), free_review=True)
    with pytest.raises(llm.ModelUnavailable, match="did not say which model answered"):
        llm.chat("check this", "review", now=NOW, strict=True)
    assert len(asked) == 1  # no second judge is asked: none could be shown to be of another family


def test_a_router_that_named_its_model_counts_as_that_models_family(monkeypatch):
    _free_pair(monkeypatch, [{"unsupported": []}, {"unsupported": [{"n": 3}]}], judges=("openrouter/free", "extra:gemma-4-31b", QWEN),
               served={"openrouter/free": "google/gemini-3.6-flash"}, free_review=True)
    assert llm.chat("check this", "review", now=NOW, strict=True) == {"unsupported": [{"n": 3}]}
    assert llm.LAST_REVIEW["models"] == ["openrouter/free", QWEN]  # Gemma is Google's too: skipped for the second judge


def test_a_blocked_judge_prompt_never_falls_back_to_one_local_model(monkeypatch):
    _free_pair(monkeypatch, [{"unsupported": []}, None], free_review=True, local_fallback=True)
    used = []
    with pytest.raises(llm.ModelUnavailable):
        llm.chat("check this", "review", now=NOW, strict=True, fallback=lambda p: used.append(p) or {"unsupported": []})
    assert used == []  # one local model's word is no review; a missing second judge is never an approval


def test_the_second_judge_search_never_asks_or_waits_for_the_first_family(monkeypatch, tmp_path):
    import freemodels

    cfg = _race_setup(monkeypatch, tmp_path, [], free_review=True)
    monkeypatch.setattr(llm, "extra_models", lambda role: ["extra:nemotron-3-ultra-550b", "extra:auto", GLM])
    monkeypatch.setattr(llm, "judge_extra_models", lambda: [QWEN, "extra:nemotron-3-ultra-550b"])
    monkeypatch.setattr(llm, "gemini_key", lambda: "")
    monkeypatch.setattr(llm, "openrouter_refused", lambda now, key: True)
    asked = []
    monkeypatch.setattr(llm, "_race", lambda models, *a: asked.append(("race", list(models))) or None)
    monkeypatch.setattr(llm, "_ask_free", lambda mid, *a: asked.append(mid) or None)
    waited = []
    monkeypatch.setattr(freemodels, "soonest_free", lambda ids, now: waited.append(list(ids)) or None)
    assert llm._free_chat("p", "review", cfg, "k", NOW, avoid_families=frozenset({"nvidia"})) is None
    flat = [m for a in asked for m in (a[1] if isinstance(a, tuple) else [a])]
    assert flat and set(flat) <= {GLM, QWEN}  # never Nemotron, never the router "auto"
    assert all(not (set(ids) & {"extra:nemotron-3-ultra-550b", "extra:auto"}) for ids in waited)


def test_the_script_fact_check_may_ask_the_cascade_judges_of_the_owners_provider(monkeypatch, tmp_path):
    import config

    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "judges.json").write_text(json.dumps({"slot_a": {"models": ["gemini:gemini-3.5-flash-lite", GLM, "extra:auto", "extra:writer-1"]},
                                                                 "slot_b": {"models": [QWEN, GLM]}}))
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(llm, "extra_cfg", lambda: None)
    assert llm.judge_extra_models() == []  # without the owner's provider there is nobody to ask
    monkeypatch.setattr(llm, "extra_cfg", lambda: {"script": ["writer-1"], "review": []})
    assert llm.judge_extra_models() == [GLM, QWEN]  # in order, once each; never a router, never a writer
    assert llm.gemini_models() == ["gemini:gemini-3.5-flash-lite"]
    assert llm.provider_of(GLM) == "owner-provider" and llm.provider_of("gemini:x") == "google-ai-studio" and llm.provider_of("a/b:free") == "openrouter"


def test_free_review_needs_both_models_to_answer(monkeypatch):
    _free_pair(monkeypatch, [{"invented_facts_risk": 0}, None], free_review=True)
    with pytest.raises(llm.ModelUnavailable):
        llm.chat("check this", "review", now=NOW, strict=True)  # one opinion is not a review: it is asked again later
    _free_pair(monkeypatch, [{}, {"invented_facts_risk": 0}], free_review=True)
    with pytest.raises(llm.ModelUnavailable):
        llm.chat("check this", "review", now=NOW, strict=True)  # an empty answer is no answer


def test_free_review_is_only_used_when_the_paid_review_could_not_answer(monkeypatch):
    asked = _free_pair(monkeypatch, [], free_review=True)
    enable(monkeypatch, enabled=True, free=True, free_review=True, models={"script": "vendor/writer", "review": "vendor/checker", "cheap": "vendor/small"})
    monkeypatch.setattr(llm, "_post", lambda payload, key: reply('{"invented_facts_risk": 1}'))
    assert llm.chat("check this", "review", now=NOW, strict=True) == {"invented_facts_risk": 1}
    assert asked == [] and llm.LAST_REVIEW == {"mode": "paid"}


def test_strictest_merge_takes_the_worse_of_every_value():
    s = llm.strictest
    assert s({"n": 2, "ok": False, "t": ""}, {"n": 5, "ok": True, "t": "x"}) == {"n": 5, "ok": True, "t": "x"}
    assert s({"u": [1, 2]}, {"u": [2, 3]}) == {"u": [1, 2, 3]}
    assert s({"u": [{"n": 1, "why": "a"}]}, {"u": [{"n": 1, "why": "a"}, {"n": 4, "why": "b"}]}) == {"u": [{"n": 1, "why": "a"}, {"n": 4, "why": "b"}]}
    assert s({"only_a": 1}, {"only_b": 2}) == {"only_a": 1, "only_b": 2}


def test_free_only_means_paid_off_free_on_and_free_review_on(monkeypatch):
    assert llm.free_only() is False
    enable(monkeypatch, enabled=False, free=True, free_review=True)
    assert llm.free_only() is True
    enable(monkeypatch, enabled=True, free=True, free_review=True)
    assert llm.free_only() is False  # paid models on: money can be spent, the credit floors apply
    enable(monkeypatch, enabled=False, free=True, free_review=False)
    assert llm.free_only() is False
    enable(monkeypatch, enabled=False, free=True, free_review=True, ai_art=True)
    assert llm.free_only() is False  # a paid picture model is on


def test_free_review_must_be_a_switch():
    assert llm.validate_config({"free_review": True}) == {"free_review": True}
    with pytest.raises(ValueError):
        llm.validate_config({"free_review": "yes"})


def test_a_review_prompt_that_is_not_a_judge_never_goes_to_free_models(monkeypatch):
    asked = _free_pair(monkeypatch, [{"relevance": 9}, {"relevance": 9}], free_review=True)
    with pytest.raises(llm.ModelUnavailable):
        llm.chat("pick the best passage", "review", now=NOW)  # strict is not set: a score where higher is BETTER must never meet the larger-wins merge
    assert asked == []


def test_strictest_reads_numbers_and_flags_that_arrive_as_text():
    s = llm.strictest
    assert s({"risk": "7", "bad": "true"}, {"risk": 2, "bad": False}) == {"risk": 7, "bad": True}
    assert s({"risk": 8.5}, {"risk": "3"}) == {"risk": 8.5}
    assert s({"u": []}, {"u": [1]}) == {"u": [1]} and s({"risk": 0}, {"risk": ""}) == {"risk": 0}


def test_strictest_refuses_answers_that_cannot_be_reconciled():
    for a, b in (({"x": "high"}, {"x": 3}), ({"x": True}, {"x": 3}), ({"x": [1]}, {"x": "a"}), ({"x": {"a": 1}}, {"x": 5}), ({"x": "yes"}, {"x": False})):
        with pytest.raises(ValueError):
            llm.strictest(a, b)


def test_two_judges_that_disagree_in_shape_give_no_review(monkeypatch):
    _free_pair(monkeypatch, [{"invented_facts_risk": 2}, {"invented_facts_risk": "very low"}], free_review=True)
    with pytest.raises(llm.ModelUnavailable):
        llm.chat("check this", "review", now=NOW, strict=True)


# ---- 17 Nov 2026, free-quality plan Task 2: the top two free models raced for a script or a review ----

def _race_setup(monkeypatch, tmp_path, ids, **over):
    import freemodels

    monkeypatch.setattr(freemodels, "FILE", tmp_path / "free_models.json")
    monkeypatch.setattr(freemodels, "refresh", lambda now: None)
    monkeypatch.setattr(freemodels, "choose", lambda *a, **k: list(ids))
    monkeypatch.setattr(freemodels, "remaining", lambda *a, **k: 500)
    monkeypatch.setattr(freemodels, "requests_today", lambda *a, **k: 0)
    monkeypatch.setattr(llm, "extra_models", lambda role: [])
    return {**llm.DEFAULTS, "free": True, "free_timeout_s": 7, **over}


def test_race_returns_the_first_valid_answer_and_counts_both_requests(monkeypatch, tmp_path):
    import threading

    import freemodels

    cfg = _race_setup(monkeypatch, tmp_path, ["a/fast:free", "b/slow:free"])
    counted = []
    monkeypatch.setattr(freemodels, "count_request", lambda now, role: counted.append(role))
    started, release = threading.Event(), threading.Event()  # the loser never answers during the race (tests do not sleep: conftest stops time.sleep)

    def post(payload, key):
        if payload["model"] == "b/slow:free":
            started.set()
            release.wait(10)
        return {"choices": [{"message": {"content": '{"who": "%s"}' % payload["model"]}}], "usage": {}}

    monkeypatch.setattr(llm, "_post", post)
    try:
        got = llm._race(["a/fast:free", "b/slow:free"], "p", "script", cfg, "sk-x", NOW)
        assert got == {"who": "a/fast:free"}
        assert llm._last_free["script"] == "a/fast:free"  # the loser never claims the role
        assert started.wait(5) and len(counted) == 2  # both requests were sent and count against the allowance
    finally:
        release.set()


def test_race_survives_one_model_failing(monkeypatch, tmp_path):
    import requests

    cfg = _race_setup(monkeypatch, tmp_path, ["a/bad:free", "b/good:free"])

    def post(payload, key):
        if payload["model"] == "a/bad:free":
            raise requests.ConnectionError("no route to host")
        return {"choices": [{"message": {"content": '{"who": "good"}'}}], "usage": {}}

    monkeypatch.setattr(llm, "_post", post)
    assert llm._race(["a/bad:free", "b/good:free"], "p", "script", cfg, "sk-x", NOW) == {"who": "good"}


def test_race_returns_none_when_both_fail(monkeypatch, tmp_path):
    cfg = _race_setup(monkeypatch, tmp_path, ["a/x:free", "b/y:free"])
    monkeypatch.setattr(llm, "_post", lambda p, k: {"choices": [{"message": {"content": "not json at all"}}], "usage": {}})
    assert llm._race(["a/x:free", "b/y:free"], "p", "script", cfg, "sk-x", NOW) is None


def test_free_timeout_comes_from_config(monkeypatch, tmp_path):
    cfg = _race_setup(monkeypatch, tmp_path, ["a/one:free"], free_timeout_s=7)
    seen = []

    class Reply:
        status_code = 200
        headers = {}

        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": '{"ok": 1}'}}], "usage": {}}

    monkeypatch.setattr(llm.requests, "post", lambda url, **kw: seen.append(kw.get("timeout")) or Reply())
    assert llm._free_chat("p", "script", cfg, "sk-x", NOW) == {"ok": 1}
    assert seen == [7]  # the free model got the configured 7 seconds, not the fixed 240


# ---- 17 Nov 2026: a free reasoning model spends the output cap on thinking, so the JSON is cut off (`finish_reason: length`) ----

def test_a_reply_cut_off_by_the_output_limit_is_asked_again_with_a_larger_cap(monkeypatch, tmp_path):
    import freemodels

    cfg = _race_setup(monkeypatch, tmp_path, ["a/m1:free"], max_output_tokens=6000)
    counted = []
    monkeypatch.setattr(freemodels, "count_request", lambda now, role: counted.append(role))
    caps, calls = [], []

    def post(payload, key):
        caps.append(payload["max_tokens"])
        calls.append(payload["model"])
        if len(calls) == 1:
            return {"choices": [{"message": {"content": '{"lines": [{"n": 1'}, "finish_reason": "length"}], "usage": {}}
        return {"choices": [{"message": {"content": '{"ok": 1}'}}], "usage": {}}

    monkeypatch.setattr(llm, "_post", post)
    assert llm._ask_free("a/m1:free", "p", "review", cfg, "k", NOW) == {"ok": 1}
    assert caps == [6000, 12000]                       # the same model was asked once more with twice the room
    assert len(counted) == 2                           # and both requests count against the free allowance
    h = freemodels.failure_report()["a/m1:free"]["review"]
    assert h["finish"] == {"length": 1} and h["json_bad"] == 1 and h["ok"] == 1


def test_the_larger_cap_never_passes_the_owners_maximum_and_the_retry_is_only_one(monkeypatch, tmp_path):
    import freemodels

    cfg = _race_setup(monkeypatch, tmp_path, ["a/m1:free"], max_output_tokens=12000)
    monkeypatch.setattr(freemodels, "count_request", lambda now, role: None)
    caps = []

    def post(payload, key):
        caps.append(payload["max_tokens"])
        return {"choices": [{"message": {"content": '{"cut'}, "finish_reason": "length"}], "usage": {}}

    monkeypatch.setattr(llm, "_post", post)
    assert llm._ask_free("a/m1:free", "p", "review", cfg, "k", NOW) is None
    assert caps == [12000, 16000]                      # 16,000 is llm.validate_config's ceiling; no third try


def test_a_rambling_reply_that_was_not_cut_off_is_not_retried(monkeypatch, tmp_path):
    import freemodels

    cfg = _race_setup(monkeypatch, tmp_path, ["a/m1:free"], max_output_tokens=6000)
    monkeypatch.setattr(freemodels, "count_request", lambda now, role: None)
    calls = []

    def post(payload, key):
        calls.append(payload["max_tokens"])
        return {"choices": [{"message": {"content": "Sure! Here is the review:"}, "finish_reason": "stop"}], "usage": {}}

    monkeypatch.setattr(llm, "_post", post)
    assert llm._ask_free("a/m1:free", "p", "review", cfg, "k", NOW) is None
    assert calls == [6000]                             # a paid request is not spent on a model that simply cannot follow the format


# ---- 20 Nov 2026: OpenRouter's free reasoning models thought until the cap (6,000 of 6,000 tokens) even at effort "low"; a thinking budget lets them answer ----

def test_a_free_openrouter_model_gets_a_thinking_budget_by_role_and_the_owners_provider_does_not(monkeypatch, tmp_path):
    import freemodels

    cfg = _race_setup(monkeypatch, tmp_path, ["a/m1:free"], max_output_tokens=6000)
    monkeypatch.setattr(freemodels, "count_request", lambda now, role: None)
    sent = []
    monkeypatch.setattr(llm, "_post", lambda payload, key: sent.append(dict(payload)) or {"choices": [{"message": {"content": '{"ok": 1}'}}], "usage": {}})
    for role in ("script", "review", "cheap"):
        llm._ask_free("a/m1:free", "p", role, cfg, "k", NOW)
    assert [s_["reasoning"] for s_ in sent] == [{"max_tokens": 1024}, {"max_tokens": 3000}, {"max_tokens": 512}]
    monkeypatch.setattr(llm, "_pace_extra", lambda mid: None)
    llm._ask_free("extra:gemini-3.5-flash", "p", "script", cfg, "k", NOW)
    assert "reasoning" not in sent[-1]  # the owner's provider is sent exactly what it was sent before


def test_a_cut_off_writer_is_asked_again_without_thinking_and_a_judge_with_a_small_budget(monkeypatch, tmp_path):
    import freemodels

    cfg = _race_setup(monkeypatch, tmp_path, ["a/m1:free"], max_output_tokens=6000)
    monkeypatch.setattr(freemodels, "count_request", lambda now, role: None)
    for role, second in (("script", {"enabled": False}), ("review", {"max_tokens": 1024})):
        sent = []

        def post(payload, key):
            sent.append(dict(payload))
            if len(sent) == 1:
                return {"choices": [{"message": {"content": '{"lines": [{"n": 1'}, "finish_reason": "length"}], "usage": {}}
            return {"choices": [{"message": {"content": '{"ok": 1}'}}], "usage": {}}

        monkeypatch.setattr(llm, "_post", post)
        assert llm._ask_free("a/m1:free", "p", role, cfg, "k", NOW) == {"ok": 1}
        assert sent[1]["reasoning"] == second and sent[1]["max_tokens"] == 12000


def test_a_model_that_refuses_the_thinking_budget_is_asked_again_as_before(monkeypatch, tmp_path):
    import freemodels
    import requests

    cfg = _race_setup(monkeypatch, tmp_path, ["a/m1:free"], max_output_tokens=6000)
    monkeypatch.setattr(freemodels, "count_request", lambda now, role: None)
    sent = []

    def post(payload, key):
        sent.append(dict(payload))
        if "reasoning" in payload:
            r = requests.Response()
            r.status_code = 400
            raise requests.HTTPError("400: unknown parameter 'reasoning'", response=r)
        return {"choices": [{"message": {"content": '{"ok": 1}'}}], "usage": {}}

    monkeypatch.setattr(llm, "_post", post)
    assert llm._ask_free("a/m1:free", "p", "script", cfg, "k", NOW) == {"ok": 1}
    assert len(sent) == 2 and "reasoning" not in sent[1] and sent[1]["response_format"] == {"type": "json_object"}  # JSON mode kept: only the budget was refused


@pytest.mark.parametrize("reply, expected", [
    ('{"lines": [{"text": "He wrote a closing } by mistake"}]}', {"lines": [{"text": "He wrote a closing } by mistake"}]}),
    ('{"ok": true} I checked every line.', {"ok": True}),
    ('Here it is:\n```json\n{"ok": true, "note": "a { in text"}\n```', {"ok": True, "note": "a { in text"}),
    ('Thinking about {the set} first. {"ok": true}', {"ok": True}),
    ('{"text": "a } b"} done', {"text": "a } b"}),
    ('[1, 2] then {"ok": 1}', {"ok": 1}),
], ids=["brace-in-string", "reasoning-after", "fenced-with-brace", "brace-in-reasoning", "brace-in-string-then-words", "array-first"])
def test_parse_json_reads_the_first_object_whatever_surrounds_it(reply, expected):
    """20 Nov 2026: a brace counter that ignored strings rejected fenced replies whose text held a lone brace."""
    assert llm.parse_json(reply) == expected


def test_parse_json_still_refuses_a_reply_with_no_object():
    with pytest.raises(ValueError):
        llm.parse_json("no json here {not json}")


# ---- 20 Nov 2026: a free judge held a request 600.8 s against a 120 s limit (OpenRouter keeps slow requests alive with whitespace) ----

class _Trickle:
    """An answer that sends a byte of whitespace every 50 ms and never finishes, like a keep-alive on a slow model."""
    status_code = 200
    headers = {}

    def __init__(self, seconds=5.0, end=b""):
        self.seconds, self.end, self.closed = seconds, end, False

    def iter_content(self, n):
        import time as _t

        t0 = _t.monotonic()
        while _t.monotonic() - t0 < self.seconds:
            _t.sleep(0.05)
            yield b" "
        if self.end:
            yield self.end

    def close(self):
        self.closed = True

    def raise_for_status(self):
        pass

    def json(self):
        import json as _j

        return _j.loads(self._content)


def test_a_request_kept_alive_with_whitespace_is_dropped_at_the_total_limit(monkeypatch):
    import time as _t

    import requests

    reply = _Trickle(seconds=5.0)
    monkeypatch.setattr(llm.requests, "post", lambda url, **kw: reply)
    t0 = _t.monotonic()
    with pytest.raises(requests.Timeout):
        llm._post({"model": "a/m1:free", "messages": [], "max_tokens": 10, "_timeout_s": 0.3}, "k")
    assert _t.monotonic() - t0 < 1.5 and reply.closed  # dropped soon after 0.3 s, not after the 5 s the model kept talking


def test_an_answer_that_ends_in_time_is_read_whole(monkeypatch):
    reply = _Trickle(seconds=0.1, end=b'{"choices": [{"message": {"content": "{}"}}]}')
    monkeypatch.setattr(llm.requests, "post", lambda url, **kw: reply)
    assert llm._post({"model": "a/m1:free", "messages": [], "max_tokens": 10, "_timeout_s": 5}, "k") == {"choices": [{"message": {"content": "{}"}}]}


def test_a_routers_earlier_served_name_never_names_a_later_reply(monkeypatch, tmp_path):
    """24 Nov 2026 review: _served kept what openrouter/free said last time, so a later reply without "model" looked like a named model."""
    cfg = _race_setup(monkeypatch, tmp_path, [])
    llm._served["openrouter/free"] = "google/gemini-3.6-flash"
    monkeypatch.setattr(llm, "_post", lambda payload, key: {"choices": [{"message": {"content": '{"ok": 1}'}}], "usage": {}})
    assert llm._ask_free("openrouter/free", "p", "review", cfg, "k", NOW) == {"ok": 1}
    assert llm.answer_family("openrouter/free") is None  # unknown again: it cannot be shown independent


def test_judges_on_the_picture_account_are_asked_last_and_never_once_it_is_spent(monkeypatch, tmp_path):
    """24 Nov 2026 (owner: "create a routing system"): GLM and Qwen judges run on the Cloudflare account that draws the free pictures. They go after every
    other judge, and are not asked at all while Cloudflare says the account's day is spent."""
    import freeart

    cfg = _race_setup(monkeypatch, tmp_path, ["or/a:free", "or/b:free"])
    monkeypatch.setattr(llm, "extra_models", lambda role: [GLM, "extra:gemini-3.6-flash"])
    monkeypatch.setattr(llm, "judge_extra_models", lambda: [QWEN])
    monkeypatch.setattr(llm, "picture_sharing_models", lambda: [GLM, QWEN])
    monkeypatch.setattr(llm, "gemini_key", lambda: "")
    monkeypatch.setattr(llm, "openrouter_refused", lambda now, key: False)
    order = []
    monkeypatch.setattr(llm, "_race", lambda models, *a: order.extend(models) or None)
    monkeypatch.setattr(llm, "_ask_free", lambda mid, *a, **k: order.append(mid) or None)
    monkeypatch.setattr(llm, "ROUNDS", 1)
    monkeypatch.setattr(freeart, "account_exhausted", lambda now=None: False)
    llm._free_chat("p", "review", cfg, "k", NOW)
    assert order == ["extra:gemini-3.6-flash", "or/a:free", "or/b:free", GLM, QWEN]  # the picture account's judges last
    order.clear()
    monkeypatch.setattr(freeart, "account_exhausted", lambda now=None: True)
    llm._free_chat("p", "review", cfg, "k", NOW)
    assert order == ["extra:gemini-3.6-flash", "or/a:free", "or/b:free"]  # spent: never asked (each try would fail and cost nothing but time)
