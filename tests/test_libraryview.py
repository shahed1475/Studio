"""The Downloads page: saved files are shown with their credits, only files a manifest lists are served, and films come with their verdict. No network."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

import dashboard
import libraryview
import mediaagent
import pdfilms
import tenantmode
import webauth


@pytest.fixture
def library(tmp_path, monkeypatch):
    lib = tmp_path / "library"
    d = lib / "20270102-1500-northern-lights"
    d.mkdir(parents=True)
    (d / "01-aurora.webm").write_bytes(b"0123456789")
    (d / "secret.mp4").write_bytes(b"not listed")
    (d / "page.svg").write_text("<svg/>")
    (d / "manifest.json").write_text(json.dumps({"task": "2 clips of northern lights", "made_at": "2027-01-02T15:00:00Z", "skipped": [{"title": "x", "why": "y"}], "items": [
        {"file": "01-aurora.webm", "title": "Aurora", "page": "https://commons.wikimedia.org/a", "licence": "CC BY 4.0", "credit": "Aurora by Kai (CC BY 4.0)"},
        {"file": "page.svg", "title": "Drawing", "page": "javascript:alert(1)", "licence": "CC0", "credit": ""},
        {"file": "../../settings.json", "title": "Bad", "licence": "CC0", "credit": "Aurora by Kai (CC BY 4.0)"}]}))
    (lib / "broken").mkdir()
    (lib / "broken" / "manifest.json").write_text("{")
    monkeypatch.setattr(mediaagent, "LIBRARY", lib)
    return lib


def test_saved_files_are_listed_with_their_credits_once(library):
    v = libraryview.view()
    assert [r["id"] for r in v["rows"]] == ["20270102-1500-northern-lights"]
    r = v["rows"][0]
    assert (r["task"], r["skipped"], r["credits"]) == ("2 clips of northern lights", 1, "Aurora by Kai (CC BY 4.0)")
    assert [i["here"] for i in r["items"]] == [True, False, False] and r["items"][0]["kind"] == "video"
    assert r["items"][1]["page"] == ""  # only a web address becomes a link


def test_an_empty_studio_has_no_downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(mediaagent, "LIBRARY", tmp_path / "none")
    assert libraryview.view()["rows"] == []


@pytest.mark.parametrize("folder, name", [("20270102-1500-northern-lights", "secret.mp4"), ("20270102-1500-northern-lights", "page.svg"), ("20270102-1500-northern-lights", "manifest.json"),
                                          ("20270102-1500-northern-lights", "../../settings.json"), ("..", "01-aurora.webm"), ("", ""), ("broken", "a.mp4")])
def test_only_a_listed_picture_or_video_is_served(library, folder, name):
    assert libraryview.file_path(folder, name) is None


def test_a_link_to_another_file_is_not_served(library, tmp_path):
    f = library / "20270102-1500-northern-lights" / "01-aurora.webm"
    (tmp_path / "other").write_text("private")
    f.unlink()
    f.symlink_to(tmp_path / "other")
    assert libraryview.file_path(f.parent.name, f.name) is None


def test_films_are_searched_by_plain_words_only():
    asked = []

    def search(q, rows):
        asked.append(q)
        return [{"identifier": "TheGeneral", "title": "The General", "year": 1926, "free": True, "why": "w"}, {"identifier": "bad id'", "title": "x", "year": 1, "free": True, "why": "w"}]

    d = libraryview.films('the general") OR (mediatype:*', search)
    assert asked == ["the general OR mediatype"] and [f["identifier"] for f in d["films"]] == ["TheGeneral"]
    assert libraryview.films(" () ", search)["films"] == []


@pytest.fixture
def server(library, tmp_path, monkeypatch):
    monkeypatch.setattr(webauth, "DATA", tmp_path)
    monkeypatch.setattr(webauth, "AUTH_FILE", tmp_path / "auth.json")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.H)
    monkeypatch.setattr(dashboard, "PORT", srv.server_address[1])
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _get(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, r.headers.get("Content-Type"), r.read()
    except urllib.error.HTTPError as e:
        return e.code, None, e.read()


def test_the_page_gets_the_list_the_file_and_the_films(server, monkeypatch):
    assert json.loads(_get(server + "/api/library")[2])["rows"][0]["task"] == "2 clips of northern lights"
    assert _get(server + "/library/file/20270102-1500-northern-lights/01-aurora.webm") == (200, "video/webm", b"0123456789")
    assert _get(server + "/library/file/20270102-1500-northern-lights/..%2F..%2Fsettings.json")[0] == 404
    assert _get(server + "/library/file/20270102-1500-northern-lights/secret.mp4")[0] == 404
    monkeypatch.setattr(pdfilms, "search", lambda q, n: [{"identifier": "a", "title": q, "year": 1926, "free": True, "why": ""}])
    assert json.loads(_get(server + "/api/films?q=buster%20keaton")[2])["films"][0]["title"] == "buster keaton"
    assert json.loads(_get(server + "/api/films?q=")[2])["films"] == []

    def down(*a):
        raise OSError("no")

    monkeypatch.setattr(pdfilms, "search", down)
    assert _get(server + "/api/films?q=x")[0] == 502


def test_a_user_studio_never_gets_it(server, monkeypatch):
    monkeypatch.setattr(tenantmode, "is_tenant", lambda: True)
    for path in ("/api/library", "/api/films?q=x", "/library/file/20270102-1500-northern-lights/01-aurora.webm"):
        assert _get(server + path)[0] != 200
