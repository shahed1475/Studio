import os
import time

import diskspace


def _file(p, size=10, age_days=0):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * size)
    t = time.time() - age_days * 86400
    os.utime(p, (t, t))
    return p


def test_only_old_items_of_the_three_folders_are_listed(tmp_path):
    root = tmp_path / "studio"
    _file(root / "output_old" / "old-video" / "video.mp4", 100, 30)
    _file(root / "output_old" / "new-video" / "video.mp4", 100, 1)
    _file(root / "cache" / "pic.jpg", 50, 20)
    _file(root / "handoff" / "documentary" / "2026-11-01_a" / "video.mp4", 70, 40)
    _file(root / "handoff" / "documentary" / "2026-12-30_b" / "video.mp4", 70, 1)
    _file(root / "output" / "live" / "video.mp4", 500, 90)
    r = diskspace.report(root, days=14)
    assert sorted(r["removable"]) == ["cache/pic.jpg", "handoff/documentary/2026-11-01_a", "output_old/old-video"]
    assert r["removable_bytes"] == 220
    assert {p["folder"]: p["bytes"] for p in r["places"]}["output"] == 500


def test_clean_removes_them_and_never_touches_output(tmp_path):
    root = tmp_path / "studio"
    live = _file(root / "output" / "live" / "video.mp4", 500, 90)
    _file(root / "output_old" / "old-video" / "video.mp4", 100, 30)
    _file(root / "handoff" / "documentary" / "2026-11-01_a" / "video.mp4", 70, 40)
    out = diskspace.clean(root, days=14)
    assert sorted(out["removed"]) == ["handoff/documentary/2026-11-01_a", "output_old/old-video"]
    assert live.exists() and not (root / "output_old" / "old-video").exists()
    assert (root / "handoff" / "index.json").exists()


def test_a_link_is_never_followed(tmp_path):
    root = tmp_path / "studio"
    keep = _file(tmp_path / "elsewhere" / "precious.mp4", 10, 99)
    (root / "cache").mkdir(parents=True)
    (root / "cache" / "link").symlink_to(keep.parent)
    diskspace.clean(root, days=1)
    assert keep.exists()


def test_human_sizes():
    assert diskspace.human(500) == "500 B"
    assert diskspace.human(3 * 1024 ** 3) == "3.0 GB"
