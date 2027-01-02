---
name: studio-screenwriter
description: "Use when writing or revising a UGC-style ad, an animated cartoon episode or a realistic short film for the studio: a JSON screenplay with a fixed cast sheet and, on every line, a speaker, an emotion, a delivery and a gesture, checked by the formats linter before any voice, picture or lip sync is paid for."
---

# Studio screenwriter (UGC ads, cartoons, short films)

The documentary and Short narration has its own skill (`youtube-scriptwriter`, `scriptgen.py`). This one covers the three acted formats in `config/formats.json`, built by `formats.py`. The cards and the linter are the source of truth: when this page and the code disagree, the code wins.

## Why every line carries four fields
Voice, face and body are made from the screenplay, not guessed later. `emotion` and `delivery` drive the voice engine's own controls (`voiceengines.py`: `controls()` maps them to edge-tts rate and pitch, Chatterbox exaggeration, Qwen3-TTS instructions, Fish Drama tags). `gesture` and the shot's `action` drive the talking-video model (body, hands, gaze), and the cast sheet's `look` and `voice` keep a character identical in every shot. A line without them comes out flat and still.

## Workflow
1. **Brief first.** Product or premise, audience, length in seconds, and for a UGC ad the exact `claims` the brand can prove and its `brand` name. Write nothing the brief does not give: no numbers, ratings, reviews or quotations of your own.
2. **Prompt:** `.venv/bin/python formats.py prompt <format> brief.json` prints the writer prompt (card rules, emotions, deliveries, cameras, the JSON shape). `formats.write()` sends it to the studio writer (`llm.py`, the 'script' role and its daily caps) and rewrites once with the linter's errors.
3. **Check:** `.venv/bin/python formats.py lint screenplay.json brief.json`. Exit 0 means no error; read every warning anyway. A draft that still fails goes to the owner, never on to voice and pictures.
4. **Shape by format:**
   - *UGC ad (9:16, 15 to 45 s):* hook in the first 3 seconds (12 words or fewer, no greeting, not the brand name), one specific problem, the product solving it on screen, proof from the brief's claims only, one casual call to action. One creator, talking to camera, as a friend's recommendation.
   - *Cartoon episode (16:9, 1 to 7 min):* cold open on a gag, the star's want clashing with the villain's, two escalations, a low point, a turn the star decides from their own trait, payoff and a button gag. Show, don't tell; short lines in each character's own voice.
   - *Short film (16:9, 2 to 15 min):* three acts (a quarter, a half, a quarter), inciting incident by the first tenth, a climax that forces want against need, subtext instead of named feelings, narration under 15 percent, body language and blocking in every shot.
   - *Action short (16:9, 45 to 90 s):* open inside the action with a threat, a goal and a clock; few spoken words; cut on movement and name each shot's sound; escalate three times; the reversal turns the hero's plan against them; the climax is won by something planted earlier; end on a button under 8 s. Stylised, never graphic, original characters only. Example: `examples/action-short.screenplay.json`.
5. **Hand-off:** a finished video's package for the owner's scheduler comes from `postkit.py`; realistic people (short film, UGC ad) are marked for every platform's AI label.

## Never
- Write an AI presenter as a real customer ("I bought this", "verified buyer", "not sponsored", months of use): the FTC treats an invented experience as a fake testimonial. The linter fails it.
- Write a real, living person, or a likeness of one.
- Switch a character's look or voice between shots, or drop the AI label to make a video look human-made.
- Report a screenplay as checked without running the linter and quoting its last line.
