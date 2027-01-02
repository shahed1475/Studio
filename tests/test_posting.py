"""Finished packages into the owner's own scheduler (posting.py): off by default, one post per platform ever, and the key never leaves the settings file."""
import datetime as dt
import json

import pytest
import requests

import config
import handoff
import llm
import posting

NOW = dt.datetime(2027, 1, 2, 8, 0, tzinfo=dt.timezone.utc)
KEY = "postiz-test-key-0001"
ALL = {"youtube": "acc-yt", "tiktok": "acc-tt", "instagram": "acc-ig", "facebook": "acc-fb"}
KINDS = {"acc-yt": "youtube", "acc-tt": "tiktok", "acc-ig": "instagram-standalone", "acc-fb": "facebook"}


class Reply:
    def __init__(self, body=None, code=200, text=""):
        self.status_code, self._b, self.text = code, body, text

    def json(self):
        return self._b


class Scheduler:
    """Stands in for Postiz: answers its four calls and remembers every one."""

    def __init__(self, posts=None):
        self.calls, self.posts = [], posts or (lambda n: Reply([{"postId": f"p{n}", "integration": "x"}]))

    def __call__(self, method, url, headers, timeout, allow_redirects, **kw):
        assert headers == {"Authorization": KEY} and allow_redirects is False
        self.calls.append((method, url, kw))
        if url.endswith("/integrations"):
            return Reply([{"id": i, "name": f"My {k}", "identifier": k, "disabled": False} for i, k in KINDS.items()] + [{"id": "z", "identifier": "mastodon"}])
        if url.endswith("/upload"):
            return Reply({"id": "m1", "path": "http://localhost:4007/uploads/v.mp4"})
        return self.posts(len(self.sent()))

    def sent(self):
        return [kw["json"] for m, u, kw in self.calls if u.endswith("/posts")]


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUT", tmp_path / "output")
    monkeypatch.setattr(handoff, "HANDOFF", tmp_path / "handoff")
    monkeypatch.setattr(llm, "SETTINGS_FILE", tmp_path / "settings.json")
    return tmp_path


def _save(root, **kw):
    st = {"posting": {"on": True, "service": "postiz", "url": "http://localhost:4007", "key": KEY, "mode": "schedule", "accounts": {"documentary": ALL}, **kw}}
    (root / "settings.json").write_text(json.dumps(st))


def _package(root, publish_at="2027-01-03T14:00:00Z", platforms=None, slug="myth"):
    p = root / "handoff" / "documentary" / f"20270103T140000Z_{slug}"
    p.mkdir(parents=True)
    (p / "video.mp4").write_bytes(b"mp4")
    (p / "thumbnail.jpg").write_bytes(b"jpg")
    rows = platforms or [{"platform": n, "fits": True, "title": f"{n} title", "caption": f"{n} words"} for n in ALL]
    (p / "post.json").write_text(json.dumps({"slug": slug, "title": "The Weeping Woman", "description": "A legend.", "tags": ["legend"], "channel": "documentary",
                                             "platforms": rows, "publish_at": publish_at}))
    return p


def test_it_is_off_until_the_owner_saves_a_key_and_the_key_is_never_shown(studio):
    assert posting.view()["on"] is False and posting.after_handoff(_package(studio)) is None
    with pytest.raises(posting.PostingError):
        posting.send(_package(studio, slug="b"), NOW, Scheduler())
    with pytest.raises(ValueError, match="before switching it on"):
        posting.merged({}, {"on": True})
    st = posting.merged({"other": 1}, {"key": KEY, "on": True})
    assert st["other"] == 1 and st["posting"]["mode"] == "draft"
    (studio / "settings.json").write_text(json.dumps(st))
    v = posting.view()
    assert v["has_key"] is True and v["on"] is True and KEY not in json.dumps(v)


def test_a_new_address_forgets_the_key_and_only_this_pc_may_use_plain_http(studio):
    _save(studio)
    st = json.loads((studio / "settings.json").read_text())
    with pytest.raises(ValueError, match="before switching it on"):  # the old key is not carried to the new address
        posting.merged(st, {"url": "http://127.0.0.1:5000"})
    assert posting.merged(st, {"url": "http://127.0.0.1:5000", "on": False})["posting"]["key"] == ""
    with pytest.raises(ValueError):
        posting.merged(st, {"url": "http://example.com"})
    for bad in ({"accounts": {"nobody": {}}}, {"accounts": {"documentary": {"myspace": "x"}}}, {"accounts": {"documentary": {"youtube": "a/../b"}}}, {"mode": "now"}, {"service": "x"}):
        with pytest.raises(ValueError):
            posting.merged(st, bad)


def test_each_platform_gets_its_own_post_with_its_own_words_and_time(studio):
    _save(studio)
    s, p = Scheduler(), _package(studio)
    rows = posting.send(p, NOW, s)
    assert {n: r["state"] for n, r in rows.items()} == dict.fromkeys(ALL, "schedule")
    sent = {b["posts"][0]["integration"]["id"]: b for b in s.sent()}
    yt, ig, tt = sent["acc-yt"], sent["acc-ig"], sent["acc-tt"]
    assert yt["type"] == "schedule" and yt["date"] == "2027-01-03T14:00:00.000Z"
    assert yt["posts"][0]["settings"]["title"] == "youtube title" and yt["posts"][0]["settings"]["thumbnail"]["id"] == "m1" and yt["posts"][0]["settings"]["tags"] == [{"value": "legend", "label": "legend"}]
    assert ig["posts"][0]["settings"]["__type"] == "instagram-standalone" and ig["posts"][0]["value"][0]["content"] == "instagram words"
    assert tt["posts"][0]["settings"]["video_made_with_ai"] is True
    assert json.loads((p / "posted.json").read_text()) == rows
    again = Scheduler()
    posting.send(p, NOW, again)
    assert again.calls == []  # never twice


def test_draft_mode_and_a_passed_time_wait_for_the_owner(studio):
    _save(studio, mode="draft")
    s = Scheduler()
    assert posting.send(_package(studio), NOW, s)["youtube"]["state"] == "draft" and {b["type"] for b in s.sent()} == {"draft"}
    _save(studio)
    for slug, when in (("late", "2027-01-02T07:00:00Z"), ("none", None)):
        row = posting.send(_package(studio, when, slug=slug), NOW, Scheduler())["youtube"]
        assert row["state"] == "draft" and "waits for you" in row["why"]


def test_no_answer_is_kept_as_unknown_and_is_sent_again_only_when_asked(studio):
    _save(studio)

    def lost(n):
        raise requests.exceptions.ReadTimeout

    p, one = _package(studio, platforms=[{"platform": "youtube", "fits": True}]), Scheduler(lost)
    assert posting.send(p, NOW, one)["youtube"]["state"] == "unknown"
    quiet = Scheduler()
    posting.send(p, NOW, quiet)
    assert quiet.calls == []
    assert posting.send(p, NOW, Scheduler(), again=True)["youtube"]["state"] == "schedule"


def test_a_refusal_is_said_plainly_can_be_tried_again_and_never_repeats_the_key(studio):
    _save(studio)
    p = _package(studio, platforms=[{"platform": "youtube", "fits": True}])
    row = posting.send(p, NOW, Scheduler(lambda n: Reply(code=400, text=f"bad\n title for {KEY}")))["youtube"]
    assert row["state"] == "failed" and "400: bad title for …" in row["why"]
    for code, words in ((401, "refused the key"), (429, "hourly limit")):
        assert words in posting.send(p, NOW, Scheduler(lambda n, c=code: Reply(code=c)))["youtube"]["why"]
    assert posting.send(p, NOW, Scheduler(lambda n: Reply(code=502)))["youtube"]["state"] == "unknown"  # it may have saved it


def test_what_does_not_fit_has_no_account_or_is_on_hold_is_not_sent(studio):
    _save(studio, accounts={"documentary": {"youtube": "acc-yt", "facebook": "gone", "tiktok": "acc-tt"}})
    p = _package(studio, platforms=[{"platform": "youtube", "fits": True}, {"platform": "tiktok", "fits": False, "why": "too long"}, {"platform": "instagram", "fits": True}, {"platform": "facebook", "fits": True}])
    rows = posting.send(p, NOW, Scheduler())
    assert [rows[n]["state"] for n in ("youtube", "tiktok", "instagram", "facebook")] == ["schedule", "skipped", "skipped", "failed"]
    assert rows["tiktok"]["why"] == "too long"
    held = _package(studio, slug="held")
    (studio / "output" / "held").mkdir(parents=True)
    (studio / "output" / "held" / "meta.json").write_text('{"hold": true}')
    with pytest.raises(posting.PostingError, match="on hold"):
        posting.send(held, NOW, Scheduler())


def test_an_unreadable_sent_list_stops_everything(studio):
    _save(studio)
    p, s = _package(studio), Scheduler()
    (p / "posted.json").write_text("{broken")
    with pytest.raises(posting.PostingError, match="nothing is sent"):
        posting.send(p, NOW, s)
    assert s.calls == [] and posting.packages()[0]["slug"] == "myth"


def test_a_second_hand_off_remembers_what_was_sent_and_the_hand_off_survives_a_scheduler_that_is_down(studio, monkeypatch):
    _save(studio)
    d = config.OUT / "myth"
    (d / "thumbs").mkdir(parents=True)
    (d / "video.mp4").write_bytes(b"mp4")
    (d / "meta.json").write_text(json.dumps({"title": "T", "description": "D", "tags": [], "format": "doc", "approved": True, "channel": "documentary", "publish_at": "2027-01-03T14:00:00Z"}))

    def down(*a, **k):
        raise requests.exceptions.ConnectionError("NewConnectionError: refused")

    monkeypatch.setattr(requests, "request", down)
    pkg = handoff.export(d, NOW)
    first = json.loads((pkg / "posted.json").read_text())
    assert first and all(r["state"] in ("failed", "skipped") for r in first.values())
    (pkg / "posted.json").write_text(json.dumps({n: {"state": "schedule", "id": "1"} for n in first}))
    assert json.loads((handoff.export(d, NOW, force=True) / "posted.json").read_text())["youtube"]["state"] == "schedule"


def test_every_platform_a_channel_uses_has_scheduler_settings():
    import channelconfig

    used = {p["platform"] for c in channelconfig.load_all() for p in channelconfig.platforms(c)}
    assert used <= set(posting.services()["postiz"]["platforms"])


def test_every_chosen_tool_is_free_and_linked():
    import toolbox

    jobs = toolbox.view()["jobs"]
    assert len(jobs) >= 10 and all(j["pick"] and j["how"] and (not j.get("url") or j["url"].startswith("https://")) for j in jobs)
