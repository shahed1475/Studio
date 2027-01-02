import json

import postkit

PASS_REVIEW = {"verdict": "pass", "checks": [{"name": "invented_facts", "ok": True, "detail": "risk 1/10."}]}


def _video(tmp_path, **meta):
    folder = tmp_path / "doc-test"
    folder.mkdir()
    (folder / "video.mp4").write_bytes(b"\0" * 2048)
    (folder / "thumb1.jpg").write_bytes(b"\xff\xd8")
    (folder / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n")
    base = {"format": "doc", "title": "The Lost Colony of Roanoke", "description": "What happened to the colonists?", "tags": ["roanoke", "lost colony"],
            "thumbnail": "thumb1.jpg", "approved": True, "review": PASS_REVIEW, "publish_at": "2027-01-05T14:00:00Z"}
    (folder / "meta.json").write_text(json.dumps({**base, **meta}))
    return folder


def test_a_passing_approved_video_is_ready_with_files_and_disclosure(tmp_path):
    pkg = postkit.build(_video(tmp_path))
    assert pkg["ready"] and pkg["blockers"] == [] and pkg["schema"] == "studio.postkit/1"
    assert pkg["files"] == {"video": "video.mp4", "thumbnail": "thumb1.jpg", "cover": None, "captions": "captions.srt"} and pkg["aspect"] == "16:9"
    assert pkg["youtube"]["contains_synthetic_media"] and "Narration is AI-generated." in pkg["youtube"]["description"]
    assert not pkg["tiktok"]["usable"] and pkg["publish_at"] == "2027-01-05T14:00:00Z"


def test_the_studio_gates_block_the_package(tmp_path):
    folder = _video(tmp_path, approved=False, hold=True, review={"verdict": "fail", "checks": [
        {"name": "invented_facts_watch", "ok": False}, {"name": "invented_facts", "ok": True, "issues": ["a year the source lacks"]}]})
    (folder / "video.mp4").unlink()
    found = " | ".join(postkit.build(folder)["blockers"])
    for what in ("no video.mp4", "not approved", "fail", "on hold", "invented-facts"):
        assert what in found


def test_realistic_formats_ask_for_every_platforms_ai_label(tmp_path):
    pkg = postkit.build(_video(tmp_path, format="ugc_ad"))
    d = pkg["ai_disclosure"]
    assert d["realistic_people_or_scenes"] and d["ai_presenter"] and d["meta_ai_label"] and d["tiktok_aigc_label"]
    assert pkg["aspect"] == "9:16" and pkg["tiktok"]["usable"] and "AI-generated people" in pkg["instagram"]["caption"]
    assert all(u.startswith("https://") for u in d["pages"].values())


def test_captions_are_cut_to_the_limits(tmp_path):
    pkg = postkit.build(_video(tmp_path, title="T" * 140, description="word " * 3000))
    assert len(pkg["youtube"]["title"]) <= 100
    assert len(pkg["instagram"]["caption"]) <= postkit.LIMITS["instagram_caption"] and len(pkg["tiktok"]["caption"]) <= postkit.LIMITS["tiktok_caption"]


def test_write_is_whole_and_the_cli_reports(tmp_path, monkeypatch, capsys):
    import config

    folder = _video(tmp_path)
    monkeypatch.setattr(config, "OUT", tmp_path)
    assert postkit.main([folder.name]) == 0 and "ready" in capsys.readouterr().out
    assert json.loads((folder / "postkit.json").read_text())["slug"] == "doc-test" and not list(folder.glob("*.tmp"))
    assert postkit.main(["missing"]) == 2


def test_empty_fields_and_a_title_at_the_limit(tmp_path):
    pkg = postkit.build(_video(tmp_path, title="T" * 100, description="", tags=[], thumbnail=None))
    assert pkg["youtube"]["title"] == "T" * 100 and pkg["youtube"]["tags"] == [] and pkg["files"]["thumbnail"] is None
    assert pkg["instagram"]["caption"].startswith("T" * 100)


def test_a_folder_without_a_record_raises_for_build_but_the_cli_reports(tmp_path, monkeypatch):
    import config
    import pytest

    (tmp_path / "empty").mkdir()
    with pytest.raises(postkit.BadRecord, match="no meta.json"):
        postkit.build(tmp_path / "empty")
    monkeypatch.setattr(config, "OUT", tmp_path)
    assert postkit.main(["empty"]) == 2


def test_a_broken_record_is_reported_not_a_crash(tmp_path, monkeypatch, capsys):
    import config
    import pytest

    for name, body in (("broken", "{not json"), ("listy", "[1, 2]")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "meta.json").write_text(body)
        with pytest.raises(postkit.BadRecord):
            postkit.build(tmp_path / name)
    monkeypatch.setattr(config, "OUT", tmp_path)
    assert postkit.main(["broken"]) == 2 and "cannot be read" in capsys.readouterr().out
    assert not (tmp_path / "broken" / "postkit.json").exists()


def test_a_failed_write_keeps_the_old_kit_and_leaves_no_half_file(tmp_path, monkeypatch):
    import pathlib

    import pytest

    folder = _video(tmp_path)
    (folder / "postkit.json").write_text('{"old": true}')
    real = pathlib.Path.write_text

    def full_disk(self, *a, **k):
        if self.name.endswith(".tmp"):
            real(self, '{"par')
            raise OSError(28, "No space left on device")
        return real(self, *a, **k)

    monkeypatch.setattr(pathlib.Path, "write_text", full_disk)
    with pytest.raises(OSError):
        postkit.write(folder)
    monkeypatch.undo()
    assert (folder / "postkit.json").read_text() == '{"old": true}'
    assert not (folder / "postkit.json.tmp").exists()
