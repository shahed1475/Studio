"""The studio's last step since 29 Dec 2026: a package for the owner's publishing platform, never an upload."""
import datetime as dt
import json

import pytest

import config
import handoff

NOW = dt.datetime(2026, 12, 30, 8, 0, tzinfo=dt.timezone.utc)


def _video(root, slug="myth", **meta):
    d = root / slug
    (d / "thumbs").mkdir(parents=True)
    (d / "video.mp4").write_bytes(b"mp4")
    (d / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n")
    (d / "thumbs" / "a.jpg").write_bytes(b"jpg")
    base = {"title": "The Weeping Woman", "description": "A legend.", "tags": ["legend"], "format": "doc", "approved": True,
            "thumbnail": "thumbs/a.jpg", "publish_at": "2026-12-31T14:00:00Z"}
    (d / "meta.json").write_text(json.dumps({**base, **meta}))
    return d


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUT", tmp_path / "output")
    monkeypatch.setattr(handoff, "HANDOFF", tmp_path / "handoff")
    monkeypatch.setattr(handoff, "post_data", lambda folder, meta: {"title": meta["title"], "description": meta["description"], "publish_at": meta.get("publish_at")})
    return config.OUT


def test_an_approved_video_becomes_one_complete_package(out):
    d = _video(out)
    pkg = handoff.export(d, NOW)
    assert sorted(p.name for p in pkg.iterdir()) == ["captions.srt", "post.json", "thumbnail.jpg", "video.mp4"]
    assert json.loads((pkg / "post.json").read_text())["title"] == "The Weeping Woman"
    assert pkg.name == "20261231T140000Z_myth"
    meta = json.loads((d / "meta.json").read_text())
    assert meta["exported_at"] == "2026-12-30T08:00:00Z" and meta["exported_to"] == str(pkg)
    assert not any(p.name.startswith(".") for p in pkg.parent.iterdir())  # no half-written folder left behind


def test_unapproved_held_or_missing_videos_are_refused(out):
    with pytest.raises(handoff.NotReady):
        handoff.export(_video(out, "a", approved=False), NOW)
    with pytest.raises(handoff.NotReady):
        handoff.export(_video(out, "b", hold=True), NOW)
    d = _video(out, "c")
    (d / "video.mp4").unlink()
    with pytest.raises(handoff.NotReady):
        handoff.export(d, NOW)


def test_a_second_export_does_nothing_unless_forced(out):
    d = _video(out)
    first = handoff.export(d, NOW)
    (first / "video.mp4").write_bytes(b"edited by the platform")
    assert handoff.export(d, NOW + dt.timedelta(hours=1)) == first
    assert (first / "video.mp4").read_bytes() == b"edited by the platform"
    handoff.export(d, NOW, force=True)
    assert (first / "video.mp4").read_bytes() == b"mp4"


def test_exported_today_counts_only_this_day(out):
    handoff.export(_video(out, "today"), NOW)
    handoff.export(_video(out, "yesterday"), NOW - dt.timedelta(days=1))
    assert handoff.exported_today(out, NOW) == 1


def test_the_post_text_keeps_the_licence_credits_and_the_ai_note(tmp_path, monkeypatch):
    import compliance
    monkeypatch.setattr(compliance, "final_description", lambda meta: meta["description"] + "\n\nFootage and image credits:\nA by B (CC BY 4.0)\n\nNarration is AI-generated.")
    d = _video(tmp_path)
    post = handoff.post_data(d, json.loads((d / "meta.json").read_text()))
    assert "Footage and image credits:" in post["description"] and post["made_with_ai"] is True and post["format"] == "doc"


def test_a_package_goes_into_its_channels_folder_and_names_the_platforms(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUT", tmp_path / "output")
    monkeypatch.setattr(handoff, "HANDOFF", tmp_path / "handoff")
    import compliance
    monkeypatch.setattr(compliance, "final_description", lambda meta: meta["description"])
    pkg = handoff.export(_video(config.OUT, "film", channel="viral_shorts"), NOW)
    assert pkg.parent.name == "viral_shorts"
    post = json.loads((pkg / "post.json").read_text())
    assert post["channel"] == "viral_shorts" and {p["platform"] for p in post["platforms"]} == {"youtube", "facebook", "instagram", "tiktok"}
    assert all(t.startswith("#") for p in post["platforms"] for t in p["hashtags"])


def test_an_index_lists_every_package_for_the_scheduler(out):
    handoff.export(_video(out, "b", publish_at="2027-01-02T14:00:00Z"), NOW)
    handoff.export(_video(out, "a", publish_at="2027-01-01T14:00:00Z"), NOW)
    idx = json.loads((handoff.HANDOFF / "index.json").read_text())
    assert idx["version"] == handoff.SCHEMA_VERSION
    assert [r["slug"] if r["slug"] else r["package"] for r in idx["packages"]] and [r["publish_at"] for r in idx["packages"]] == ["2027-01-01T14:00:00Z", "2027-01-02T14:00:00Z"]
    assert "video.mp4" in idx["packages"][0]["files"]


def test_the_webhook_is_called_only_when_set_signed_and_never_blocks():
    import hashlib
    import hmac
    sent = []

    def post_fn(url, data, headers, timeout):
        sent.append((url, data, headers))
        return type("R", (), {"status_code": 204})()

    assert handoff.notify(handoff.HANDOFF / "x", {"title": "t"}, post_fn=post_fn, env={}) is None and not sent
    assert handoff.notify(handoff.HANDOFF / "x", {}, post_fn=post_fn, env={"STUDIO_HANDOFF_WEBHOOK": "http://evil.example/hook"})["ok"] is False and not sent
    res = handoff.notify(handoff.HANDOFF / "x", {"title": "t"}, post_fn=post_fn, env={"STUDIO_HANDOFF_WEBHOOK": "http://localhost:3000/api/studio", "STUDIO_HANDOFF_SECRET": "s"})
    url, body, headers = sent[0]
    assert res == {"ok": True, "status": 204} and json.loads(body)["event"] == "package.ready"
    assert headers["X-Studio-Signature"] == "sha256=" + hmac.new(b"s", body, hashlib.sha256).hexdigest()
    boom = handoff.notify(handoff.HANDOFF / "x", {}, post_fn=lambda *a, **k: (_ for _ in ()).throw(OSError("down")), env={"STUDIO_HANDOFF_WEBHOOK": "https://s.example/h"})
    assert boom == {"ok": False, "error": "OSError"}
