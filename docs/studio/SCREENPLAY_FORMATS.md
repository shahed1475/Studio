# Screenplay formats (UGC ad, cartoon episode, short film)

Added 30 Dec 2026. Code: `formats.py`, cards in `config/formats.json`, skill `.claude/skills/studio-screenwriter/`, example `examples/ugc-ad.screenplay.json`. The channel's documentary and Short pipeline (`scriptgen.py`) is unchanged and Autopilot does not use these formats yet.

## What a screenplay is
One JSON record: a cast sheet (id, name, role, fixed `look`, fixed `voice`) and scenes (`beat`, `place`, `time`, `mood`), each made of shots (`camera`, `action`, optional `seconds`), each shot of spoken lines (`speaker`, `text`, `emotion`, `delivery`, `gesture`). The voice engine acts from `emotion` and `delivery` (`voiceengines.controls`), the talking-video model from `gesture` and `action`, and every picture from the cast sheet, so a character looks and sounds the same in every shot.

## Where the card rules come from (read 30 Dec 2026)
- UGC ad, four beats hook, problem, solution, call to action, and the hook types (curiosity, problem call-out, discovery, skeptic-to-convert): gotolstoy.com/blog/how-to-structure-ugc-ads. The page gives no per-second timing; the 3-second hook and 15 to 45 second range are the studio's own choice, not a measured rule.
- AI presenters and fake testimonials (FTC: no blanket ban on AI avatars, but an AI actor presenting an invented customer's experience can be a fake testimonial), TikTok's AIGC ad label, Meta's AI info label: enrichlabs.ai/blog/ai-ugc (updated 23 Dec 2026; a competitor's page, so the summary was not taken as law, only as a pointer to each platform's own rule).
- YouTube's disclosure of realistic altered or synthetic content and automatic labels: support.google.com/youtube/answer/14328491.
- Cartoon structure (acts ending with the star in trouble, the star's decision drives every turning point, escalation, button gags, character goals that clash with the villain's): awn.com, "The Television Animation Outline"; show-don't-tell action lines, snappy dialogue in each character's voice, character sheets: blog.cg-wire.com/animation-scripts.
- Short film: three-act proportions, inciting incident, want against need, subtext and on-the-nose dialogue are standard screenwriting practice; the card's numbers (a quarter, a half, a quarter; narration under 15 percent) are guidance the linter warns on, not errors.
- Action short (added 2 Jan 2027): the cold open, escalation, reversal, planted payoff and button are standard action-sequence craft; the linter warns when speech passes about a quarter of the running time, a shot names no sound, or the button runs past 8 s.

## Limits
The linter checks structure, fields, lengths, testimonial wording and numbers the brief did not give. It cannot judge whether a joke is funny, a scene moving or a claim true outside the brief: a person still watches the first videos of each format.
