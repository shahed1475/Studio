# How Autopilot behaves

This is the contract. The code, the tests and the dashboard follow it; change it here first.

## The timing rule: prepare just in time, never days ahead
- A video is posted at a **slot** (a publish time in the audience's New York time zone). Documentaries and Shorts have their own slots.
- It must be **finished and approved 24 hours before its slot** (the review window: your time to stop it). It is uploaded to YouTube as private with its public time set, about 2 hours before the slot.
- Autopilot starts preparing a slot's video **12 hours before that 24-hour window opens** (36 hours before the slot, both numbers are settings). Before then it does not make, and does not repair, anything for that slot.
- A slot that is already less than 24 hours away can no longer take a new video; it is shown as "too soon".

## Who fills a slot that is due, in this order
1. A video that already **passed every check** takes the earliest empty slot (scheduling it costs nothing).
2. Otherwise the **best unfinished draft** is repaired (closest to passing first, a documentary before a Short).
3. Otherwise a **new video** is made from the best topic (research and growth signals, source article must exist).
Drafts whose slot is not due yet stay parked and cost nothing.

## One video at a time
Autopilot finishes the video it works on (repair, review, approve, schedule) before it starts the next. Nothing new is made while a due draft can still be repaired. A video gets two repair tries; after that it waits for you (Needs you) and Autopilot moves on.

## The final check, a day before the slot
When a scheduled video's 24-hour review window opens (27 hours before its slot), Autopilot checks the real file and the written rules again: duration, size, audio, black frames, captions against the script, sources, licenses, claims. No upload happens without a passed final check. If a video the reviewer approved fails, it goes back to being a draft (no approval, no slot) and the fixer repairs it while there is still time. A video you approved yourself is never pulled back: you are told and decide.

## Polish before approval (the invented-facts warning)
A video the reviewer passes can still carry a moderate invented-facts warning (risk 4 to 6 of 10), with the specific details the reviewer named (a debate the source never mentions, a description that misdates the evidence). Before such a video is approved or scheduled, Autopilot does one polish:
- Only the narration lines and the description the reviewer named are rewritten, from the source article only (no new numbers). The old script is saved as `script_before_polish.json` in the video's folder.
- The video is made again only if narration changed; then the reviewer decides again (it may still warn: one try only, then it goes on as it was).
- Never a video you approved, held or that is already on YouTube; never inside the last 30 hours before its slot; not when the day's money cap is spent (the video is not held up by that); at most one polish per 30-minute tick, soonest slot first.
- The outcome (what changed, or why nothing did) is kept in `meta.json` under `polish_done` and shown in the activity feed.

## Quality and safety
- Every video is reviewed by Claude (never a free model); if Claude cannot answer, the video is "not reviewed yet" and asked again, never failed and never passed.
- A video is approved only after the reviewer passes it and a vision check of its pictures passes. Your own approval always wins, and a video you hold is never touched.
- Uploads are private with a scheduled time. At most 2 uploads a day. Autopilot never makes a video public by itself outside that schedule.
- Money: a daily cap (reviews may use 50 cents past it), paid models switch off when credit is low.

## What you see
The Autopilot page: **Next videos** (each slot, what fills it, and when Autopilot starts on it), **Working on now**, **Needs you** (only what Autopilot cannot repair), **Scheduled**. The folder `ready/` lists approved videos named by post time.

## House style: 3D animated videos (27 Oct 2026)
`autopilot.json` `house_style` (default off; the owner's studio has it on with `min_credit` 8). When it is on and the OpenRouter credit is known and at least `min_credit`, a NEW video gets the 3D animated-film look:
its story scenes are drawn in 3D (the first four scenes always, never a museum photo as the hook), documented real pictures stay real and credited, and a few drawn scenes become moving clips
(`doc.clips` documentary, `short.clips` Short, each inside its dollar `budget`). A documentary costs about $3 this way, a plain one about $1.2: below `min_credit`, or when the balance cannot be read,
Autopilot makes the plain kind. A redo or a repair never changes a video's look, and a remake keeps its own settings. Clips are credited as AI-generated video. Code: `run._house_style`,
`run._apply_house_style`, `animate.py`; the behaviour check is `agenteval.case_creator_house_style_is_funded_new_only_and_off_by_default` (mutation-checked).


## Pace governor (27 Oct 2026)
Autopilot reads the same YouTube template-content risk as the Risks card and sets weekly caps per format: base 3 documentaries and 7 Shorts (10 a week). Repeated openings, one shared structure or one shared theme lower the caps by one; repetition at the act level freezes new videos; nothing raises them above the base (change `governor.base` in `autopilot.json` to choose your own). A slot over the cap shows "Paused" under Next videos and nothing is made for it. Switch off: `"governor": {"enabled": false}`. What YouTube says and the limits of our numbers: docs/superpowers/plans/2026-10-27-pace-governor.md.

## Other channels (2 Jan 2027)
Autopilot runs the main channel (`documentary`, or `STUDIO_CHANNEL`). Every other profile in `config/channels/` can have its own share of it: **Schedule > Autopilot > Channels**.
- Off until you switch a channel on. Choose how many Shorts and long videos a week; the profile's `limits.videos_per_week` is the most.
- Its topics are its own list (`data/channels/<id>/topics.json`). It starts with the profile's `niche.starter_topics`, you can add and remove topics, and Autopilot finds more when the list runs low.
- The writer, the topic check, the title and the tags follow the profile's `niche` (`channel_angle`, `style`, `search_seeds`) and `audience`.
- Its videos take their own publish times and their own weekly limit. They never fill or block the main channel's slots, and every story is still made only once across all channels.
- One new video a pass. The main channel goes first, then the channel that has waited longest.
- A profile with `daily_budget_usd` 0 makes nothing new unless the studio is switched to $0. A profile with `human_approval` makes videos on hold, already reviewed, for you to approve. Three waiting videos pause a channel.

To add a channel, copy a profile, change `id`, `name`, `audience` and `niche`, and it appears on the page. Code: `channelauto.py`, `autopilot.plan_all`.
