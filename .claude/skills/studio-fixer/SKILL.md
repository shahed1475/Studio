---
name: studio-fixer
description: "Use when a video failed review or got stuck: what the fixer may repair by itself (titles, tags, thumbnail, metadata, a reworded line), when a video is set aside, and how stuck drafts climb the escalation ladder to the owner."
---

# Fixer, recheck and unstick

## Fixer
Repairs what can be repaired and asks the reviewer again: a title too close to another video (`fixer.pick_title`), tags about something else (`fixer.clean_tags`), a missing or wrong thumbnail, metadata a platform would reject, narration copied too closely from a source. It never approves, exports or publishes.
A script with no source, unsupported claims in a Short, or pictures that do not match: the video is moved to `output_old/` (never deleted) and its topic goes back to Autopilot.

## Unstick (`unstick.py`)
One stuck draft per run goes up the escalation ladder, only with the safe fixes in `unstick.fixes_for`, never over its spending limit. After two tries it waits in Needs you.

## Recheck (`recheck.py`)
Looks again, one video an hour, at videos that already went out: a review that changed its mind or a policy that changed. A content problem is never patched silently; it is reported to the owner.
