"""Where a finished video fits, per platform, and captions cut to each platform's size (29 Dec 2026)."""
import subprocess

import pytest

import platforms

SPEC = platforms.specs()


def _clip(path, w, h, seconds):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:d={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_the_limits_file_covers_the_main_platforms():
    assert {"youtube", "facebook", "instagram", "tiktok"} <= set(SPEC)


@pytest.mark.parametrize("plat, facts, ok", [
    ("instagram", {"width": 1080, "height": 1920, "seconds": 45}, True),
    ("instagram", {"width": 1920, "height": 1080, "seconds": 45}, False),      # Reels are vertical
    ("facebook", {"width": 1080, "height": 1920, "seconds": 120}, False),      # a Reel longer than its limit
    ("youtube", {"width": 1920, "height": 1080, "seconds": 1500}, True),       # a 25 minute documentary
    ("tiktok", {"width": 1920, "height": 1080, "seconds": 1500}, False),
])
def test_fit_follows_shape_and_length(plat, facts, ok):
    assert platforms.fit(SPEC[plat], facts)[0] is ok


def test_an_unmeasured_video_has_no_verdict():
    assert platforms.fit(SPEC["youtube"], None)[0] is None


def test_a_long_description_is_cut_but_keeps_its_credits_and_ai_note():
    desc = "word " * 1000 + "\n\nFootage and image credits:\nA by B (CC BY 4.0)\n\nNarration is AI-generated."
    cap = platforms.caption(SPEC["instagram"], "Title", desc, ["#a", "#b", "#c", "#d", "#e", "#f", "#g"])
    assert len(cap) <= SPEC["instagram"]["caption_max"]
    assert "Footage and image credits:" in cap and "AI-generated" in cap and cap.endswith("#e")  # five hashtags at most


def test_plan_measures_the_real_file(tmp_path):
    video = _clip(tmp_path / "v.mp4", 360, 640, 2)
    post = {"title": "T", "description": "D", "platforms": [{"platform": "tiktok", "account": "", "hashtags": ["#x"]}, {"platform": "myspace", "account": "", "hashtags": []}]}
    rows = {r["platform"]: r for r in platforms.plan(post, video)}
    assert rows["tiktok"]["fits"] is True and rows["tiktok"]["caption"].startswith("T\n\nD")
    assert rows["myspace"]["fits"] is None
