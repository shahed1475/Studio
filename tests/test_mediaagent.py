"""The download agent (29 Dec 2026): a plain-words task becomes licensed files with their credits; other people's videos are never fetched. No network."""
import datetime as dt
import json

import pytest

import mediaagent

NOW = dt.datetime(2026, 12, 30, 2, 0, tzinfo=dt.timezone.utc)


@pytest.mark.parametrize("task, kind, count, query, shape", [
    ("8 clips of northern lights", "video", 8, "northern lights", None),
    ("twelve photos of Roman coins", "image", 12, "roman coins", None),
    ("five vertical clips of a volcano for Shorts", "video", 5, "volcano", "vertical"),
    ("the silent film The General", "film", 1, "silent general", None),
    ("500 clips of waves", "video", 30, "waves", None),  # capped
])
def test_a_task_is_read_by_fixed_rules(task, kind, count, query, shape):
    p = mediaagent.plan(task)
    assert (p["kind"], p["count"], p["query"], p["shape"]) == (kind, count, query, shape)


@pytest.mark.parametrize("task", ["download https://www.youtube.com/watch?v=abc", "get this https://www.tiktok.com/@x/video/1",
                                  "https://www.instagram.com/reel/abc", "save https://example.com/film.mp4"])
def test_an_address_to_copy_from_is_refused(task):
    with pytest.raises(mediaagent.Refused):
        mediaagent.plan(task)


def test_a_task_with_no_subject_is_refused():
    with pytest.raises(ValueError):
        mediaagent.plan("download 5 clips")


def test_videos_are_downloaded_up_to_the_count_with_their_credits_and_a_broken_one_is_skipped(tmp_path):
    found = [{"title": f"Aurora {i}", "url": f"https://upload.wikimedia.org/a{i}.webm", "license": "CC BY-SA 4.0", "page": f"https://commons.wikimedia.org/a{i}"} for i in range(5)]
    found.insert(1, {"title": "Bad licence", "url": "https://x/b.webm", "license": "CC BY-NC 4.0", "page": "p"})
    got = []

    def download(url, dest, cap):
        if url.endswith("a1.webm"):
            raise OSError("cut off")
        got.append(url)
        dest.write_bytes(b"video")
        return "sha"

    folder = mediaagent.run("3 clips of northern lights", now=NOW, root=tmp_path, search_videos=lambda q, anchors: found, download=download)
    m = json.loads((folder / "manifest.json").read_text())
    assert [it["title"] for it in m["items"]] == ["Aurora 0", "Aurora 2", "Aurora 3"]
    assert "b.webm" not in " ".join(got)  # a refused licence is never fetched
    assert m["skipped"][0]["title"] == "Aurora 1"
    assert all((folder / it["file"]).exists() for it in m["items"])
    assert "Aurora 0" in (folder / "credits.txt").read_text() and "CC BY-SA 4.0" in (folder / "credits.txt").read_text()


def test_pictures_keep_only_accepted_items_from_each_library(tmp_path, monkeypatch):
    import openmedia
    monkeypatch.setattr(openmedia, "key_present", lambda field: field is None)

    def search(src, q, kind, n):
        if src == "met":
            raise RuntimeError("down")
        return [{"title": f"{src} coin", "url": f"https://{src}.org/c.jpg", "page": "p", "licence": "CC0", "credit": f"{src} credit", "accepted": True},
                {"title": f"{src} nc", "url": f"https://{src}.org/nc.jpg", "page": "p", "licence": "CC BY-NC", "credit": "", "accepted": False}]

    folder = mediaagent.run("2 photos of Roman coins", now=NOW, root=tmp_path, search_images=search, download=lambda u, d, c: d.write_bytes(b"jpg") or "sha")
    m = json.loads((folder / "manifest.json").read_text())
    assert [it["source"] for it in m["items"]] == ["commons", "openverse"] and all(it["licence"] == "CC0" for it in m["items"])


def test_a_film_task_uses_only_films_that_pass_the_public_domain_rule(tmp_path):
    made = []

    class Films:
        @staticmethod
        def search(q):
            return [{"identifier": "new", "title": "New", "free": False, "why": "1999"}, {"identifier": "old", "title": "Old", "free": True, "why": "1926"}]

        @staticmethod
        def make(identifier):
            made.append(identifier)
            return tmp_path / "films" / identifier

    folder = mediaagent.run("the film The General", now=NOW, root=tmp_path, films=Films)
    assert made == ["old"] and json.loads((folder / "manifest.json").read_text())["items"][0]["licence"] == "public_domain"


def test_the_downloader_stops_at_its_size_limit_and_leaves_nothing_half_written(tmp_path, monkeypatch):
    import footage_real

    class R:
        status_code = 200

        def raise_for_status(self):
            pass

        def iter_content(self, n):
            yield b"x" * 600
            yield b"x" * 600

    monkeypatch.setattr(footage_real, "_open", lambda url, get, resolve: R())
    d = tmp_path / "lib"
    d.mkdir()
    with pytest.raises(ValueError, match="larger than"):
        mediaagent._download("https://a.org/v.mp4", d / "v.mp4", 1000)
    assert not list(d.iterdir())
    assert len(mediaagent._download("https://a.org/v.mp4", d / "w.mp4", 5000)) == 64
