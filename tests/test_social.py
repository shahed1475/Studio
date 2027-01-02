"""Social manager (25 Dec 2026): many Buffer accounts, TikTok and Instagram, YouTube read-only in the calendar. Everything runs against FakeBuffer, built from
developers.buffer.com as read that day; it refuses requests the reference does not describe."""
import datetime as dt
import json

import pytest

import bufferapi
import socialaccounts
import socialqueue

NOW = dt.datetime(2027, 1, 10, 9, 0, tzinfo=dt.timezone.utc)
KEY = "buf_test_key_0123456789"


class FakeBuffer:
    def __init__(self, key=KEY):
        self.key, self.posts, self.assets, self.calls, self.fail = key, [], {}, [], None

    def __call__(self, method, url, headers, data, timeout):
        assert headers.get("Authorization") == f"Bearer {self.key}" or self.fail == "401", "wrong key sent"
        if self.fail == "401":
            return 401, b"{}"
        if url == "https://uploads.buffer.com/uploads":
            assert method == "POST" and headers["Tus-Resumable"] == "1.0.0" and headers["Content-Type"] == "application/offset+octet-stream"
            assert int(headers["Upload-Length"]) == len(data) and len(data) <= 100 * 1024 * 1024
            names = [p.split(" ")[0] for p in headers["Upload-Metadata"].split(",")]
            assert names == ["filename", "organizationId"]
            if self.fail == "upload":
                raise bufferapi.TransportError("connection lost")
            self.calls.append("upload")
            aid = f"asset{len(self.assets) + 1}"
            self.assets[aid] = len(data)
            return 201, json.dumps({"id": aid, "type": "video", "status": "ready"}).encode()
        assert url == "https://api.buffer.com" and method == "POST" and headers["Content-Type"] == "application/json"
        body = json.loads(data)
        q, v = body["query"], body.get("variables") or {}
        if "organizations" in q:
            out = {"account": {"organizations": [{"id": "org1"}]}}
        elif "channels(" in q:
            assert v["input"] == {"organizationId": "org1"}
            out = {"channels": [{"id": "tt1", "name": "sleeping", "displayName": "Sleeping", "service": "tiktok"},
                                {"id": "ig1", "name": "business", "displayName": "Business", "service": "instagram"},
                                {"id": "fb1", "name": "page", "displayName": "Page", "service": "facebook"}]}
        elif "createPost" in q:
            i = v["input"]
            assert set(i) == {"channelId", "text", "schedulingType", "mode", "dueAt", "assets", "metadata"}
            assert i["schedulingType"] == "automatic" and i["mode"] == "customScheduled" and i["dueAt"].endswith("Z")
            assert len(i["assets"]) == 1 and set(i["assets"][0]) == {"video"} and i["assets"][0]["video"]["id"] in self.assets
            service = {"tt1": "tiktok", "ig1": "instagram"}[i["channelId"]]
            assert set(i["metadata"]) == {service} and isinstance(i["metadata"][service]["isAiGenerated"], bool)
            assert i["metadata"][service]["isAiGenerated"] or socialqueue.NOTE not in i["text"]  # the studio's own videos are always labelled
            if service == "instagram":
                assert i["metadata"][service]["type"] == "reel" and i["metadata"][service]["shouldShareToFeed"] is True
            assert len(i["text"]) <= 2200
            self.calls.append("create")
            assert "__typename" in q
            if self.fail in ("InvalidInputError", "LimitReachedError", "UnauthorizedError"):
                return 200, json.dumps({"data": {"createPost": {"__typename": self.fail, "message": f"no: {self.fail}"}}}).encode()
            post = {"id": f"post{len(self.posts) + 1}", "text": i["text"], "status": "scheduled", "dueAt": i["dueAt"], "channelId": i["channelId"]}
            self.posts.append(post)
            if self.fail == "lost_reply":
                raise bufferapi.TransportError("timed out")
            if self.fail in ("UnexpectedError", "RestProxyError"):
                return 200, json.dumps({"data": {"createPost": {"__typename": self.fail, "message": "something went wrong"}}}).encode()
            out = {"createPost": {"__typename": "PostActionSuccess", "post": post}}
        elif "posts(" in q:
            assert v["input"]["organizationId"] == "org1" and len(v["input"]["filter"]["channelIds"]) == 1
            cid = v["input"]["filter"]["channelIds"][0]
            out = {"posts": {"edges": [{"node": p} for p in self.posts if p["channelId"] == cid]}}
        else:
            raise AssertionError("query the reference does not describe: " + q)
        return 200, json.dumps({"data": out}).encode()


@pytest.fixture
def studio(tmp_path, monkeypatch):
    out = tmp_path / "output"
    out.mkdir()
    monkeypatch.setattr(socialaccounts, "FILE", tmp_path / "social" / "accounts.json")
    monkeypatch.setattr(socialaccounts, "SETTINGS", tmp_path / "settings.json")
    monkeypatch.setattr(socialqueue, "FILE", tmp_path / "social" / "queue.json")
    monkeypatch.setattr(socialqueue, "OUT", out)
    told = []
    monkeypatch.setattr(socialqueue, "_tell", lambda title, detail: told.append(title + " " + detail))
    fake = FakeBuffer()
    return type("S", (), {"out": out, "fake": fake, "told": told, "client": staticmethod(lambda key: bufferapi.Client(key, transport=fake)), "root": tmp_path})


def video(studio, slug="ghost-ship", **over):
    meta = {"format": "short", "approved": True, "title": "The empty ship", "description": "A ship found with nobody on board.", "hold": False,
            "review": {"verdict": "pass", "checks": []}, "visual_check": {"ran": True, "ok": True},
            "credits": ["Story source: Wikipedia, CC BY-SA 4.0", "AI-generated pictures"], "assets": []}
    meta.update(over)
    d = studio.out / slug
    d.mkdir(exist_ok=True)
    (d / "meta.json").write_text(json.dumps(meta))
    (d / "video.mp4").write_bytes(b"\0" * 2000)
    return d


def connect(studio, channel="tt1"):
    acc = socialaccounts.add("Story", KEY, studio.client)
    socialaccounts.set_channel(acc["id"], channel, True, "15:00")
    socialaccounts.set_enabled(True)
    return acc


def run(studio, now=NOW):
    return socialqueue.tick(now, studio.client)


def records():
    return list(socialqueue.load().values())


def test_new_account_selects_no_channel_and_never_shows_its_key(studio):
    acc = socialaccounts.add("Business", KEY, studio.client)
    assert [c["on"] for c in acc["channels"]] == [False, False, False]
    assert KEY not in json.dumps(socialaccounts.view()) and KEY not in socialaccounts.FILE.read_text()
    assert oct(socialaccounts.SETTINGS.stat().st_mode & 0o777) == "0o600" and socialaccounts.key(acc["id"]) == KEY
    with pytest.raises(ValueError):
        socialaccounts.add("Again", KEY, studio.client)
    with pytest.raises(ValueError):
        socialaccounts.set_channel(acc["id"], "fb1", True, "15:00")


def test_bad_key_saves_nothing(studio):
    studio.fake.fail = "401"
    with pytest.raises(ValueError) as e:
        socialaccounts.add("x", KEY, studio.client)
    assert KEY not in str(e.value) and socialaccounts.view()["accounts"] == []


def test_removing_an_account_removes_its_key(studio):
    acc = connect(studio)
    socialaccounts.remove(acc["id"])
    assert socialaccounts.key(acc["id"]) == "" and KEY not in socialaccounts.SETTINGS.read_text()


def test_switch_is_off_by_default_and_off_means_nothing_is_sent(studio):
    video(studio)
    acc = socialaccounts.add("Story", KEY, studio.client)
    socialaccounts.set_channel(acc["id"], "tt1", True, "15:00")
    assert run(studio)["skipped"] == "switched off" and studio.fake.calls == []


@pytest.mark.parametrize("channel", ["tt1", "ig1"])
def test_a_good_short_is_scheduled_once_with_label_and_credits(studio, channel):
    video(studio)
    connect(studio, channel)
    run(studio)
    run(studio)
    assert studio.fake.calls == ["upload", "create"]
    post = studio.fake.posts[0]
    assert post["dueAt"] == "2027-01-10T15:00:00.000Z" and "Wikipedia, CC BY-SA" in post["text"] and "AI voice" in post["text"]
    assert records()[0]["state"] == "scheduled"


@pytest.mark.parametrize("over", [{"approved": False}, {"hold": True}, {"format": "doc"}, {"visual_check": {"ran": False}}, {"review": {"verdict": "fail", "checks": []}},
                                  {"review": {"verdict": "pass", "checks": [{"name": "invented_facts_watch", "ok": False, "detail": "a claim"}]}},
                                  {"credits": ["Photo: all rights reserved"]}])
def test_gates_keep_a_bad_video_out(studio, over):
    video(studio, **over)
    connect(studio)
    run(studio)
    assert studio.fake.calls == []


def test_credits_that_do_not_fit_stop_the_post(studio):
    video(studio, credits=["Photo by " + "A" * 2300 + ", CC BY 4.0"])
    connect(studio)
    run(studio)
    assert studio.fake.calls == []


def test_one_test_post_first_then_one_a_day_at_most_three_days_ahead(studio):
    for n in range(6):
        video(studio, f"v{n}", title=f"Story {n}")
    connect(studio)
    run(studio)
    run(studio)
    assert len(studio.fake.posts) == 1  # nothing more until Buffer says one was really sent
    studio.fake.posts[0]["status"] = "sent"
    later = NOW + dt.timedelta(days=1)
    run(studio, later)
    run(studio, later)
    assert [p["dueAt"][:10] for p in studio.fake.posts] == ["2027-01-10", "2027-01-11", "2027-01-12", "2027-01-13"]


def test_a_lost_reply_is_looked_up_and_never_sent_twice(studio):
    video(studio)
    connect(studio)
    studio.fake.fail = "lost_reply"
    run(studio)
    assert records()[0]["state"] == "unknown"
    studio.fake.fail = None
    run(studio)
    assert records()[0]["state"] == "scheduled" and studio.fake.calls.count("create") == 1


def test_an_unknown_post_that_buffer_does_not_have_is_told_and_not_resent(studio):
    video(studio)
    connect(studio)
    studio.fake.fail = "lost_reply"
    run(studio)
    studio.fake.posts.clear()
    studio.fake.fail = None
    run(studio)
    run(studio)
    assert records()[0]["state"] == "unknown" and studio.fake.calls.count("create") == 1 and len(studio.told) == 1


def test_content_buffer_rejects_is_tried_at_most_twice(studio):
    video(studio)
    connect(studio)
    studio.fake.fail = "InvalidInputError"
    for _ in range(5):
        run(studio)
    assert studio.fake.calls.count("create") == 2 and records()[0]["state"] == "failed"
    assert len(studio.told) == 1 and "InvalidInputError" in studio.told[0]


@pytest.mark.parametrize("fail", ["upload", "401", "LimitReachedError", "UnauthorizedError"])
def test_an_outage_a_bad_key_or_a_limit_never_costs_a_video(studio, fail):
    """25 Dec 2026: two nights offline would have skipped every video for good."""
    video(studio, "first")
    video(studio, "second")
    connect(studio)
    studio.fake.fail = fail
    for _ in range(5):
        run(studio)
    assert records() == [] and len(studio.told) == 1 and socialqueue.troubles()
    studio.fake.fail = None
    run(studio)
    assert records()[0]["state"] == "scheduled" and records()[0]["slug"] == "first" and records()[0]["tries"] == 1 and not socialqueue.troubles()


@pytest.mark.parametrize("fail", ["UnexpectedError", "RestProxyError"])
def test_an_unclear_refusal_is_looked_up_not_resent(studio, fail):
    video(studio)
    connect(studio)
    studio.fake.fail = fail
    run(studio)
    assert records()[0]["state"] == "unknown"
    studio.fake.fail = None
    run(studio)
    assert records()[0]["state"] == "scheduled" and studio.fake.calls.count("create") == 1


def test_switched_off_still_settles_and_warns_but_sends_nothing(studio):
    video(studio)
    video(studio, "second")
    acc = connect(studio)
    run(studio)
    socialaccounts.set_enabled(False)
    socialaccounts.set_channel(acc["id"], "tt1", False, "15:00")
    video(studio, hold=True)
    assert run(studio)["skipped"] == "switched off" and len(studio.told) == 1
    assert socialqueue.waiting(NOW) == 1
    studio.fake.posts[0]["status"] = "sent"
    run(studio, NOW + dt.timedelta(days=1))
    assert records()[0]["state"] == "sent" and studio.fake.calls.count("create") == 1


def test_an_unclear_post_found_later_still_warns_when_the_video_is_held(studio):
    video(studio)
    connect(studio)
    studio.fake.fail = "lost_reply"
    run(studio)
    saved, studio.fake.posts[:] = list(studio.fake.posts), []
    studio.fake.fail = None
    run(studio)
    studio.fake.posts[:] = saved
    run(studio)
    video(studio, hold=True)
    run(studio)
    assert len(studio.told) == 2 and "held" in studio.told[1]


def test_a_skipped_video_is_not_sent_to_that_channel(studio):
    video(studio, "no-thanks")
    video(studio, "yes-please", title="Another")
    connect(studio)
    assert [r["slug"] for r in socialqueue.next_up()] == ["no-thanks", "yes-please"]
    socialaccounts.set_skip("no-thanks", "tt1", True)
    run(studio)
    assert [r["slug"] for r in records()] == ["yes-please"]


def test_a_skip_made_during_the_upload_stops_the_post(studio):
    video(studio)
    connect(studio)
    real = studio.fake.__call__

    def skip_during_upload(method, url, *a):
        if url.endswith("/uploads"):
            socialaccounts.set_skip("ghost-ship", "tt1", True)
        return real(method, url, *a)

    socialqueue.tick(NOW, lambda key: bufferapi.Client(key, transport=skip_during_upload))
    assert "create" not in studio.fake.calls


def test_the_record_says_sending_before_anything_leaves(studio, monkeypatch):
    video(studio)
    connect(studio)
    seen = []
    real = studio.fake.__call__

    def spy(method, url, *a):
        if url.endswith("/uploads"):
            seen.append(records()[0]["state"])
        return real(method, url, *a)

    socialqueue.tick(NOW, lambda key: bufferapi.Client(key, transport=spy))
    assert seen == ["sending"]


def test_a_video_held_after_queueing_is_told_once(studio):
    d = video(studio)
    connect(studio)
    run(studio)
    video(studio, hold=True)
    run(studio)
    run(studio)
    assert len(studio.told) == 1 and "ghost-ship" in studio.told[0] and d.exists()


def test_status_becomes_sent(studio):
    video(studio)
    connect(studio)
    run(studio)
    studio.fake.posts[0]["status"] = "sent"
    run(studio, NOW + dt.timedelta(days=1))
    assert records()[0]["state"] == "sent"


def test_calendar_shows_youtube_without_touching_it(studio):
    video(studio, "yt-one", video_id="abc123", publish_at="2027-01-11T23:00:00Z")
    connect(studio)
    run(studio)
    rows = socialqueue.calendar(NOW)
    assert {r["platform"] for r in rows} == {"youtube", "tiktok"}
    assert "import upload" not in open(socialqueue.__file__).read()


def test_not_in_a_user_studio(studio, monkeypatch):
    video(studio)
    connect(studio)
    monkeypatch.setenv("STUDIO_MODE", "tenant")
    assert run(studio)["skipped"] == "not available in a user studio" and studio.fake.calls == []


def test_the_key_is_not_sent_across_a_redirect():
    assert bufferapi.NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://elsewhere.example") is None


def test_saving_another_setting_keeps_the_social_keys_and_the_dashboard_never_returns_them(studio, monkeypatch):
    import dashboard

    acc = socialaccounts.add("Story", KEY, studio.client)
    monkeypatch.setattr(dashboard, "SETTINGS", socialaccounts.SETTINGS)
    st = dashboard.load_settings()
    st["pexels_key"] = "pexels-0123456789"
    dashboard.save_settings(st)
    assert socialaccounts.key(acc["id"]) == KEY and KEY not in json.dumps(dashboard.state())


def own(studio, when_hours=5, caption="My own clip", channels=("tt1",), now=NOW, ai=True):
    import io

    import socialown

    data = b"\x00\x00\x00\x18ftypmp42" + b"0" * 100
    media = socialown.save_media(io.BytesIO(data), len(data))
    return socialown.add(media, caption, (now + dt.timedelta(hours=when_hours)).isoformat(), list(channels), ai, now=now)


def test_two_posting_times_give_two_posts_a_day(studio):
    for n in range(12):
        video(studio, f"v{n:02}", title=f"Story {n}")
    acc = connect(studio)
    socialaccounts.set_channel(acc["id"], "tt1", True, "18:00, 15:00")
    run(studio)
    studio.fake.posts[0]["status"] = "sent"
    run(studio, NOW + dt.timedelta(days=1))
    due = sorted(p["dueAt"][:16] for p in studio.fake.posts)
    assert due[:5] == ["2027-01-10T15:00", "2027-01-11T15:00", "2027-01-11T18:00", "2027-01-12T15:00", "2027-01-12T18:00"]
    assert len(set(due)) == len(due) <= socialqueue.MAX_WAITING + 1


@pytest.mark.parametrize("bad", ["", "25:00", "09:00;10:00", "01:00,02:00,03:00,04:00,05:00"])
def test_bad_posting_times_are_refused(studio, bad):
    acc = connect(studio)
    with pytest.raises(ValueError):
        socialaccounts.set_channel(acc["id"], "tt1", True, bad)


def test_an_own_post_waits_while_posting_is_off_then_goes_once(studio):
    connect(studio)
    socialaccounts.set_enabled(False)
    own(studio, ai=False)
    run(studio)
    assert studio.fake.calls.count("create") == 0
    assert [r["state"] for r in socialqueue.calendar(NOW)] == ["waiting"]
    socialaccounts.set_enabled(True)
    run(studio)
    run(studio)
    assert studio.fake.calls.count("create") == 1 and studio.fake.posts[0]["text"] == "My own clip"
    assert records()[0]["state"] == "scheduled" and records()[0]["ai"] is False and studio.told == []


def test_an_own_post_whose_time_passed_is_not_sent_late_and_the_owner_is_told(studio):
    connect(studio)
    socialaccounts.set_enabled(False)
    own(studio)
    run(studio, NOW + dt.timedelta(hours=6))
    socialaccounts.set_enabled(True)
    run(studio, NOW + dt.timedelta(hours=7))
    assert "create" not in studio.fake.calls and records()[0]["state"] == "missed" and len(studio.told) == 1


def test_a_cancelled_own_post_is_never_sent(studio):
    import socialown

    connect(studio)
    item = own(studio)
    socialown.cancel(item["id"])
    run(studio)
    assert "create" not in studio.fake.calls and socialqueue.calendar(NOW) == [] and not socialown.path(item["media"]).exists()


def test_a_cancel_during_the_upload_stops_the_post(studio):
    import socialown

    connect(studio)
    item = own(studio)
    real = studio.fake.__call__

    def cancel_during_upload(method, url, *a):
        out = real(method, url, *a)
        if url.endswith("/uploads"):
            socialown.cancel(item["id"])
        return out

    socialqueue.tick(NOW, lambda key: bufferapi.Client(key, transport=cancel_during_upload))
    assert "create" not in studio.fake.calls


@pytest.mark.parametrize("change", [{"when_hours": 0.2}, {"when_hours": 24 * 40}, {"caption": "  "}, {"caption": "x" * 2201}, {"channels": ()}, {"channels": ("nope",)}])
def test_a_bad_own_post_is_refused(studio, change):
    connect(studio)
    with pytest.raises(ValueError):
        own(studio, **change)


def test_two_own_posts_cannot_share_a_caption_on_one_channel(studio):
    connect(studio)
    own(studio)
    with pytest.raises(ValueError):
        own(studio, when_hours=6)


def test_only_a_real_mp4_of_allowed_size_is_kept(studio):
    import io

    import socialown

    with pytest.raises(ValueError):
        socialown.save_media(io.BytesIO(b"<html>not a video</html>"), 24)
    with pytest.raises(ValueError):
        socialown.save_media(io.BytesIO(b""), socialown.MAX_BYTES + 1)
    with pytest.raises(ValueError):
        socialown.save_media(io.BytesIO(b"\x00\x00\x00\x18ftypmp42"), 500)  # the upload was cut off
    folder = socialaccounts.FILE.with_name("media")
    assert not folder.exists() or not list(folder.iterdir())


def test_own_posts_keep_the_one_test_post_rule_earliest_first(studio):
    connect(studio)
    own(studio, when_hours=30, caption="second")
    own(studio, when_hours=5, caption="first")
    run(studio)
    run(studio)
    assert [p["text"] for p in studio.fake.posts] == ["first"]
    studio.fake.posts[0]["status"] = "sent"
    run(studio, NOW + dt.timedelta(hours=8))
    assert [p["text"] for p in studio.fake.posts] == ["first", "second"]


def test_a_far_off_own_post_stays_here_and_does_not_stop_the_daily_shorts(studio):
    video(studio)
    connect(studio)
    own(studio, when_hours=24 * 20)
    run(studio)
    assert [p["text"] == "My own clip" for p in studio.fake.posts] == [False]
    assert [r["state"] for r in socialqueue.calendar(NOW) if r.get("cancel")] == ["waiting"]


def test_a_missed_post_can_be_scheduled_again(studio):
    connect(studio)
    socialaccounts.set_enabled(False)
    own(studio)
    later = NOW + dt.timedelta(hours=6)
    run(studio, later)
    own(studio, now=later)
    socialaccounts.set_enabled(True)
    run(studio, later)
    assert [p["text"] for p in studio.fake.posts] == ["My own clip"]


def test_an_own_post_refused_once_and_then_late_is_reported_once(studio):
    connect(studio)
    own(studio)
    studio.fake.fail = "InvalidInputError"
    run(studio)
    studio.fake.fail = None
    run(studio, NOW + dt.timedelta(hours=6))
    run(studio, NOW + dt.timedelta(hours=7))
    assert records()[0]["state"] == "failed" and records()[0]["tries"] >= socialqueue.MAX_TRIES and len(studio.told) == 1
    assert studio.fake.calls.count("create") == 1


def test_trouble_stops_the_channel_for_the_whole_pass(studio):
    video(studio)
    connect(studio)
    own(studio, caption="one")
    own(studio, when_hours=6, caption="two")
    studio.fake.fail = "upload"
    real, uploads = studio.fake.__call__, []

    def counting(method, url, *args):
        uploads.extend([url] if url.endswith("/uploads") else [])
        return real(method, url, *args)

    socialqueue.tick(NOW, lambda key: bufferapi.Client(key, transport=counting))
    assert len(uploads) == 1


def test_cancel_says_when_the_post_is_already_in_buffer(studio):
    import socialown

    connect(studio)
    item = own(studio)
    assert socialown.cancel(item["id"]) == []
    item = own(studio, caption="again")
    run(studio)
    assert socialown.cancel(item["id"]) == ["tiktok"]


def test_uploaded_videos_are_removed_once_nothing_needs_them(studio):
    import os

    import socialown

    connect(studio)
    sent, waiting = own(studio, caption="sent"), own(studio, when_hours=24 * 20, caption="waiting")
    orphan = socialown.path("0" * 32)
    orphan.write_bytes(b"x")
    for f in orphan.parent.iterdir():
        os.utime(f, (NOW.timestamp(), NOW.timestamp()))  # just uploaded, as the test's clock sees it
    run(studio)
    assert socialown.path(sent["media"]).exists() and orphan.exists()  # too fresh to judge
    for f in orphan.parent.iterdir():
        old = (NOW - dt.timedelta(days=2)).timestamp()
        os.utime(f, (old, old))
    run(studio)
    assert not socialown.path(sent["media"]).exists() and not orphan.exists() and socialown.path(waiting["media"]).exists()
