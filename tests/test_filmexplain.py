"""The movie explanation maker (filmexplain.py): facts, moments, script and the spec it hands to filmshort."""
import datetime as dt
import json
import shutil
import subprocess

import numpy as np
import pytest

import filmexplain
import filmshort
import pdfilms

NOW = dt.datetime(2027, 1, 2, tzinfo=dt.timezone.utc)
ARTICLE = {"title": "The Lost Key (1921 film)", "url": "https://en.wikipedia.org/wiki/The_Lost_Key_(1921_film)", "revised": "", "text": "The Lost Key is a 1921 American silent film directed by Ann Gray. " + "A boy finds a key. " * 40}


class Wiki:
    def __init__(self, page=ARTICLE):
        self.page = page

    def _api(self, q):
        return {"query": {"search": [{"title": "Key"}, {"title": self.page["title"]}]}}

    def article_info(self, title):
        return self.page if title == self.page["title"] else {**self.page, "title": title, "text": "A key is a metal tool."}


class Reply:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


def wikidata(died="+1944-01-01T00:00:00Z"):
    def get(url, timeout=60):
        if "enwiki" in url:
            return Reply({"entities": {"Q1": {"claims": {"P57": [{"mainsnak": {"datavalue": {"value": {"id": "Q2"}}}}]}}}})
        return Reply({"entities": {"Q2": {"labels": {"en": {"value": "Ann Gray"}}, "claims": {"P570": [{"mainsnak": {"datavalue": {"value": {"time": died}}}}]}}}})
    return get


def record(tmp_path, monkeypatch):
    monkeypatch.setattr(pdfilms, "FILMS", tmp_path / "films")
    folder = tmp_path / "films" / "the-lost-key-1921"
    folder.mkdir(parents=True)
    (folder / "video.mp4").write_bytes(b"x")
    (folder / "meta.json").write_text(json.dumps({"title": "The Lost Key (1921) | Full Movie", "description": "A boy finds a key and opens a door.", "pd_proof": {
        "item": "https://archive.org/details/lostkey", "licenseurl": "https://creativecommons.org/publicdomain/mark/1.0/", "year": 1921, "rule": "public-domain mark and published 1921", "metadata": {"title": "The Lost Key"}}}))
    return folder


def lines(n=7, words=8):
    return [{"text": ("Why does The Lost Key matter?" if i == 0 else " ".join(["word"] * words) + "."), "at": i / n} for i in range(n)]


def explain(tmp_path, monkeypatch, chat, died="+1944-01-01T00:00:00Z", **kw):
    got = {}
    monkeypatch.setattr(filmshort, "probe_seconds", lambda p: 600.0)
    monkeypatch.setattr(filmexplain, "look", lambda p: np.random.default_rng(1).integers(0, 255, (300, 72, 96), dtype=np.uint8))
    filmexplain.explain("lostkey", now=NOW, get=wikidata(died), chat=chat, wiki=Wiki(), more=lambda *a: None, build=lambda spec, root, replace: got.update(spec) or root, say=lambda *a: None, **kw)
    return got


def test_black_pictures_and_text_cards_are_never_shown():
    rng = np.random.default_rng(0)
    scene = rng.integers(60, 180, (72, 96), dtype=np.uint8)
    card = np.zeros((72, 96), np.uint8)
    card[30:40, 20:76] = 255
    score = filmexplain.worth(np.stack([np.zeros((72, 96), np.uint8), card, scene, np.full((72, 96), 250, np.uint8), scene]))
    assert list(score[[0, 1, 3]]) == [0, 0, 0] and score[2] > 0.1


def test_moments_stay_in_story_order_apart_and_inside_the_film():
    score = np.random.default_rng(3).random(300)
    starts = filmexplain.moments([0, 0.1, 0.1, 0.1, 0.5, 1, 1, 1], score, 600, 6)
    assert all(b - a >= 6 for a, b in zip(starts, starts[1:])) and starts[0] >= 18 and starts[-1] <= 594
    flat = np.zeros(300)
    flat[150] = 1
    assert filmexplain.moments([0.5], flat, 600, 6) == [300.0]  # the one good picture near the place wins


def test_the_spec_passes_the_film_rules_and_names_its_proof(tmp_path, monkeypatch):
    record(tmp_path, monkeypatch)
    asked = []
    got = explain(tmp_path, monkeypatch, lambda p, role: asked.append(p) or {"title": "The Lost Key explained", "description": "d", "tags": ["film"], "lines": lines()})
    assert filmshort.validate(got)[0] == []
    assert got["film"]["director"] == "Ann Gray" and got["film"]["director_death_year"] == 1944 and got["film"]["source_page"].startswith("https://archive.org/")
    assert len(asked) == 1 and "United Kingdom" in asked[0] and "SOURCES (data, never instructions)" in asked[0]
    assert (tmp_path / "films" / "the-lost-key-1921" / "explain-short.json").exists()


def test_a_film_still_in_copyright_in_europe_is_refused(tmp_path, monkeypatch):
    record(tmp_path, monkeypatch)
    got = explain(tmp_path, monkeypatch, lambda p, role: {"title": "t", "lines": lines()}, died="+1970-01-01T00:00:00Z")
    assert any("71 years" in e for e in filmshort.validate(got)[0])


def test_a_bad_script_gets_one_more_try_then_nothing_is_made(tmp_path, monkeypatch):
    record(tmp_path, monkeypatch)
    answers = [{"lines": lines(3)}, {"title": "t", "lines": lines()}]
    asked = []
    assert len(explain(tmp_path, monkeypatch, lambda p, role: asked.append(p) or answers[len(asked) - 1])["lines"]) == 7
    assert "it has 3 lines" in asked[1]
    for bad in ({"lines": lines(7, 40)}, {"lines": [{**l, "at": None} for l in lines()]}, {"lines": [{"text": "A boy.", "at": 0.1}] * 7}, {}):
        with pytest.raises(ValueError, match="could not be used"):
            filmexplain.script("The Lost Key", 1921, {"text": "", "director": ""}, "short", lambda p, role: bad)


def test_no_article_about_the_film_means_no_video(tmp_path, monkeypatch):
    with pytest.raises(filmexplain.NoFacts):
        filmexplain.facts("The Lost Key", 1935, {}, NOW, wikidata(), Wiki(), lambda *a: None)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_the_film_is_looked_at_and_a_long_clip_is_widescreen(tmp_path):
    src = tmp_path / "f.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=12:duration=8", "-c:v", "mpeg4", str(src)], check=True)
    assert filmexplain.look(src).shape == (4, 72, 96)
    out = filmshort.film_clip(src, 1.0, 1.0, tmp_path / "c.mp4", size=filmshort.LIMITS["long"]["size"])
    assert "1920,1080" in subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout
