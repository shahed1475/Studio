"""The movie channel takes only films that are provably public domain in the US (29 Dec 2026). No network: the Internet Archive is faked."""
import datetime as dt
import json
import subprocess

import pytest

import pdfilms

TODAY = dt.date(2026, 12, 30)
NOW = dt.datetime(2026, 12, 30, 8, 0, tzinfo=dt.timezone.utc)
PDM = "http://creativecommons.org/publicdomain/mark/1.0/"


class R:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


def fake(metadata, files):
    def get(url):
        if url.startswith(pdfilms.SEARCH):
            return R({"response": {"docs": [{"identifier": "new", "title": "New", "year": "1999", "licenseurl": PDM},
                                            {"identifier": "old", "title": "Old", "year": "1925", "licenseurl": PDM}]}})
        return R({"metadata": metadata, "files": files})
    return get


@pytest.mark.parametrize("meta, ok", [
    ({"licenseurl": PDM, "year": "1925"}, True),
    ({"licenseurl": PDM, "date": "1930-05-01"}, True),                                   # 1930 works became public domain on 1 Jan 2026
    ({"licenseurl": PDM, "year": "1931"}, False),                                        # not until 1 Jan 2027
    ({"licenseurl": "http://creativecommons.org/publicdomain/zero/1.0/", "year": "1922"}, True),
    ({"licenseurl": "http://creativecommons.org/licenses/by-nc/3.0/", "year": "1922"}, False),
    ({"year": "1922"}, False),                                                           # an old year alone is not proof
    ({"licenseurl": PDM}, False),                                                        # nor is the uploader's mark alone
])
def test_both_the_mark_and_the_year_are_needed(meta, ok):
    assert pdfilms.verdict(meta, TODAY)[0] is ok


def test_the_cutoff_moves_one_year_each_new_year():
    assert pdfilms.pd_cutoff_year(dt.date(2026, 12, 31)) == 1930 and pdfilms.pd_cutoff_year(dt.date(2027, 1, 1)) == 1931


def test_search_lists_the_free_films_first():
    rows = pdfilms.search("comedy", get=fake({}, []), today=TODAY)
    assert [r["identifier"] for r in rows] == ["old", "new"] and rows[0]["free"] and not rows[1]["free"]


def test_a_film_that_fails_the_rule_is_never_downloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(pdfilms, "FILMS", tmp_path / "films")
    got = []
    with pytest.raises(pdfilms.NotFree):
        pdfilms.make("modern", get=fake({"title": "Modern", "year": "1999", "licenseurl": PDM}, [{"name": "m.mp4", "source": "original"}]),
                     today=TODAY, download=lambda url, dest: got.append(url))
    assert got == [] and not (tmp_path / "films").exists()


def test_a_free_film_is_saved_unapproved_with_its_proof_and_hands_off_after_approval(tmp_path, monkeypatch):
    import handoff
    monkeypatch.setattr(pdfilms, "FILMS", tmp_path / "films")
    monkeypatch.setattr(handoff, "HANDOFF", tmp_path / "handoff")

    def download(url, dest):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=320x240:d=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(dest)], check=True)

    files = [{"name": "a_512kb.mp4", "format": "h.264", "size": "10"}, {"name": "a.mp4", "source": "original", "size": "99"}, {"name": "a.ogv", "size": "500"}]
    meta = {"title": "The General", "year": "1926", "licenseurl": PDM, "description": "<p>A Civil War &amp; train comedy.</p>"}
    folder = pdfilms.make("TheGeneral", get=fake(meta, files), today=TODAY, now=NOW, download=download)
    rec = json.loads((folder / "meta.json").read_text())
    assert folder.name == "the-general-1926" and rec["approved"] is False and rec["channel"] == "movie" and rec["format"] == "film"
    assert rec["assets"][0]["file"].endswith("/TheGeneral/a.mp4")                          # the original, not a smaller derivative
    assert rec["pd_proof"]["year"] == 1926 and "public-domain mark" in rec["pd_proof"]["rule"]
    assert "Civil War & train comedy" in rec["description"] and "public domain in the United States" in rec["description"]
    pkg = pdfilms.approve_and_export("the-general-1926", NOW)
    post = json.loads((pkg / "post.json").read_text())
    assert pkg.parent.name == "movie" and post["format"] == "film" and (pkg / "video.mp4").exists()


def test_a_strange_identifier_is_refused_before_any_request():
    with pytest.raises(ValueError):
        pdfilms.make("../../etc", get=lambda url: pytest.fail("no request"))
