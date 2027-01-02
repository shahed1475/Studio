---
name: studio-cinematic-edit
description: "Use when a Studio video should look and sound like a film: colour grade, film grain and vignette, camera moves and crossfades, a music bed that dips under the voice, sound cues and loudness. Names the free, code-based parts that do each step and the settings that switch them."
---

# Cinematic edit

Every step below is free, runs on a normal computer (ffmpeg, numpy, Pillow) and changes nothing that the reviewer checks: line timing, captions and the loudness target stay exact.

## Picture
- **Colour grade:** `grade.cinematic` (less saturation, a soft S-curve, teal shadows and warm highlights, a light vignette) takes the "AI look" off drawn pictures. `filmgrade.apply` is the named look a spec picks with its `grade` key.
- **Grain and vignette:** `render.GRAIN`, used when the edit profile's `motion` is 2.
- **Movement:** slow push-ins and pull-backs alternate on every picture, and `motion` 2 crossfades between scenes. Keep one idea per shot: a new picture with each spoken line in a Short, about one per line in a film.

## Sound
- **Music bed:** `musicbed.py` builds a bed as long as the video from public-domain and CC0 tracks, never the same track twice in a row.
- **Film mix:** `render.music_mix`. With `music_mix` set to `duck` (the default from 31 Dec 2026), the bed plays at 16 percent and a sidechain compressor keyed by the voice pulls it down by more than 6 dB while someone speaks, then lets it back up in the pauses. `flat` keeps the old fixed level, 7 percent. The setting is in `edit_profile.json`, and `editprofile.validate` accepts only these two words.
- **Sound cues:** `sfx.py` makes its own riser, reveal hit, chapter whoosh and payoff swell with ffmpeg, so there is no licence question. Set `sfx: false` on a video to turn them off.
- **Loudness:** `audiofinish.py` compresses the voice 3:1 and normalises it in two passes to the edit profile's `target_lufs` (-14 by default), with a true peak of -1.5 dB.

## Pacing rules for the writer and the editor
- The first line is the hook and gets the riser; the reveal in line 2 gets the hit.
- Cut on the spoken line, not mid-sentence. A Short holds a picture 2 to 4 seconds; a film about 6 to 10.
- Silence is a tool: a 120 ms breath between sentences (`sentence_pause_ms`) lets the ducked music come up between lines.

## Limits
- Realistic live-action footage of people needs a paid video model or a strong graphics card. With free tools, action is told with drawn frames, camera moves, the grade and sound design.
- Never flip, recolour or crop someone else's film to avoid a match. That is evasion, and Studio does not do it.
