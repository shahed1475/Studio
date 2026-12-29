---
name: studio-handoff
description: "Use when a finished video is about to leave the studio: confirms it is ready and hands it to the owner's own publishing platform as a package in handoff/. The studio never uploads or posts to YouTube, Facebook, Instagram or TikTok itself."
---

# Hand-off

Since 29 Dec 2026 the studio stops at a finished, approved video. The owner's own platform does the posting.

## Before
`.venv/bin/python .claude/skills/studio-handoff/scripts/check_publish.py <slug>` fails unless the video is approved, not on hold, reviewed and passed, and has a publish time.

## Hand-off
- Autopilot runs `export` for an approved video once its final check (`prelaunch`) passed. By hand: `python run.py export <slug>` (`--force` writes the package again).
- `handoff.py` writes `handoff/<channel>/<publish time>_<slug>/` with the video, the thumbnail, the vertical cover of a Short, the captions and a post file (title, description with the licence credits, tags, format, publish time, `made_with_ai: true`). The folder is written aside and renamed, so a reader never sees half a package.
- The record gets `exported_at` and `exported_to`; a second export is refused unless forced.
- `handoff/index.json` lists every package; with `STUDIO_HANDOFF_WEBHOOK` set, the scheduler is told by a signed POST. The format is in docs/HANDOFF.md.

## Never
- Never post, upload or change anything on a platform from the studio. Publishing is the owner's platform's job.
- Never drop the credit lines from the description: CC BY, CC BY-SA, NASA and Pixabay items need them where viewers read them.
