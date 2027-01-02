"""The film mix: music dips while the voice speaks and comes back in the pauses (render.music_mix, real ffmpeg)."""
import json
import shutil
import subprocess

import pytest

import render

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def _loud(path, start, dur):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", str(start), "-t", str(dur), "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    return float(next(l for l in r.stderr.splitlines() if "mean_volume" in l).split(":")[1].split()[0])


def _mix(tmp_path, mode):
    voice, music, out = tmp_path / "voice.wav", tmp_path / "music.wav", tmp_path / f"{mode}.wav"
    # a "voice" that speaks for 0-2 s and is silent 2-6 s, and a steady music bed
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                    "-filter_complex", "[1]atrim=duration=4[s];[0][s]concat=n=2:v=0:a=1", str(voice)], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=1000:duration=6", str(music)], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(voice), "-stream_loop", "-1", "-i", str(music), "-filter_complex", render.music_mix("0:a", "1:a", "", mode, secs=6.0),
                    "-map", "[a]", str(out)], check=True)
    return out


def test_ducked_music_is_quieter_under_the_voice_than_in_the_pause(tmp_path):
    out = _mix(tmp_path, "duck")
    # the music alone in the pause is louder than the flat bed in the same pause
    music_only = tmp_path / "m.wav"
    flat = _mix(tmp_path, "flat")
    assert _loud(out, 4.0, 1.5) > _loud(flat, 4.0, 1.5) + 5  # the bed comes up when nobody speaks
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-af", "bandpass=f=1000:width_type=q:w=30,bandpass=f=1000:width_type=q:w=30", str(music_only)], check=True)
    under_voice, in_pause = _loud(music_only, 0.5, 1.2), _loud(music_only, 4.0, 1.5)
    assert in_pause - under_voice > 6  # and dips by more than 6 dB under the voice


def test_flat_is_the_old_mix_and_both_end_in_a():
    assert render.music_mix("0:a", "1:a", "", "flat") == "[1:a]volume=0.07[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]"
    assert render.music_mix("1:a", "2:a", "loudnorm=I=-14", "duck").endswith(",loudnorm=I=-14[a]")


def test_the_looped_bed_lasts_to_the_end_of_the_voice_and_no_longer(tmp_path):
    out = _mix(tmp_path, "duck")
    secs = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)], text=True))
    assert abs(secs - 6.0) < 0.05
    assert abs(_loud(out, 5.4, 0.5) - _loud(out, 4.0, 0.5)) < 1.5  # the bed is still there in the last half second
