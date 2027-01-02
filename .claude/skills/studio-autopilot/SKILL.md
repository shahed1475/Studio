---
name: studio-autopilot
description: "Use when changing or explaining what Studio does next by itself: which video it makes, repairs, reviews or hands off, its daily pace and money limits, and when it stops and waits for the owner."
---

# Autopilot

## How a tick works
- `autopilot.build_state` reads every video's record (`records.py`), the day's spend and the channel profiles.
- `autopilot.plan_actions` picks the next steps in order: repair what failed, review what is new, make the next video, then `export` (hand off) what is approved. Each action names its agent (`agents.ACTIONS`).
- The worker runs `python run.py autopilot tick` on its timer; one tick at a time holds the Autopilot lock.

## Limits that always hold
- Money: `autopilot.can_afford` and the daily cap in `llm.json`. A job that would pass the cap waits until tomorrow.
- Pace: `autopilot.pace_filter` and `governor.py` keep the number of new videos a day inside the profile.
- Owner's calls: a held video, a cleared schedule and a channel with `human_approval` are never moved by Autopilot. It never approves a movie-explainer or a news video by itself.

## When it stops
A step that failed twice goes to the fixer and then the escalation ladder (`unstick.py`); after that it waits in Needs you on the dashboard with the reason.
