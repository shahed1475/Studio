"""The owner's own edit in place of a video: streamed to disk, checked, the old file kept, and every earlier approval dropped."""
import http.client
import io
import json
import subprocess
import threading
from http.server import ThreadingHTTPServer

import pytest

import config
import dashboard


def _clip(path, size="90x160", seconds=1):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=10:duration={seconds}", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path.read_bytes()


@pytest.fixture
def video(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUT", tmp_path / "out")
    d = tmp_path / "out" / "short-one"
    d.mkdir(parents=True)
    _clip(d / "video.mp4")
    (d / "captions.srt").write_text("1")
    (d / "meta.json").write_text(json.dumps({"title": "One", "approved": True, "publish_at": "2027-01-03T14:00:00Z"}))
    return d


def test_the_edit_takes_the_place_and_needs_a_new_approval(video, tmp_path):
    old, new = (video / "video.mp4").read_bytes(), _clip(tmp_path / "edit.mp4", seconds=2)
    assert dashboard.replace_video("short-one", io.BytesIO(new), len(new)) == {"ok": True, "captions_set_aside": True}
    assert (video / "video.mp4").read_bytes() == new and (video / "video.before_edit.mp4").read_bytes() == old
    d = json.loads((video / "meta.json").read_text())
    assert not d["approved"] and "publish_at" not in d and d["edited_by_hand"] and not (video / "captions.srt").exists()
    third = _clip(tmp_path / "e3.mp4", seconds=3)
    dashboard.replace_video("short-one", io.BytesIO(third), len(third))
    assert (video / "video.before_edit.mp4").read_bytes() == old  # the studio's own cut stays the one kept


@pytest.mark.parametrize("make,words", [(lambda t: b"not a video", "not a video"), (lambda t: _clip(t / "w.mp4", "160x90"), "different shape")])
def test_a_wrong_file_changes_nothing(video, tmp_path, make, words):
    old, bad = (video / "video.mp4").read_bytes(), make(tmp_path)
    with pytest.raises(ValueError, match=words):
        dashboard.replace_video("short-one", io.BytesIO(bad), len(bad))
    with pytest.raises(ValueError, match="stopped before the end"):
        dashboard.replace_video("short-one", io.BytesIO(bad), len(bad) + 5)
    assert (video / "video.mp4").read_bytes() == old and json.loads((video / "meta.json").read_text())["approved"] is True
    assert not list(video.glob(".edit-*"))


def test_a_handed_off_video_and_a_path_are_refused(video):
    (video / "meta.json").write_text('{"exported_at": "2027-01-01T00:00:00Z"}')
    for slug in ("short-one", "../out/short-one"):
        with pytest.raises(ValueError):
            dashboard.replace_video(slug, io.BytesIO(b"x"), 1)


def test_the_upload_keeps_the_host_origin_and_login_checks(video, tmp_path, monkeypatch):
    new = _clip(tmp_path / "edit.mp4")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.H)
    port = srv.server_address[1]
    monkeypatch.setattr(dashboard, "PORT", port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def put(path="/api/video/replace?slug=short-one", **h):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        try:
            c.request("PUT", path, new, {"Host": f"127.0.0.1:{port}", **h})
            r = c.getresponse()
            return r.status, json.loads(r.read())
        except (BrokenPipeError, ConnectionResetError):  # refused before the body was read
            return 0, {}
        finally:
            c.close()
    try:
        monkeypatch.setattr(dashboard.H, "_authed", lambda self: False)
        assert put()[0] in (0, 401)
        monkeypatch.setattr(dashboard.H, "_authed", lambda self: True)
        assert put(Origin="https://evil.example")[0] in (0, 403) and put("/api/settings")[0] in (0, 404)
        assert json.loads((video / "meta.json").read_text())["approved"] is True
        assert put(Origin=f"http://127.0.0.1:{port}") == (200, {"ok": True, "captions_set_aside": False})
    finally:
        srv.shutdown()
        srv.server_close()
