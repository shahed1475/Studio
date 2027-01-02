# Social manager: many accounts, TikTok and Instagram through Buffer, YouTube in the same calendar

Approved by the owner on 25 December 2026 ("write the design and build YouTube, TikTok and Instagram").

## Intent
One place in the studio to see and control where each finished video goes: several accounts, several platforms,
at no cost, without letting a legend video reach the wrong business page.

## Goals
- Add any number of Buffer accounts; each has a brand name and its own API key.
- List an account's channels; **nothing is selected** until the owner ticks it.
- Queue approved Shorts to ticked TikTok and Instagram channels, days ahead, with the AI label and the credits.
- One calendar that also shows YouTube (read from the studio's records; YouTube still uploads through `upload.py`).

## Not now
Facebook (Buffer cannot set the AI label), long documentaries, extra YouTube logins (user studios already give one
login per channel), a "clean" copy without the subscribe pop-up and corner mark, deleting or editing posts.

## Anti-goals
No post without the gates. No second upload of one video to one channel. No YouTube upload from this module.
No code from Buffer or from AGPL projects.

## Approaches
1. **Own manager, Buffer as the sender** (chosen): no new server, free, Buffer's TikTok approval applies.
2. Self-hosted BrightBean: more platforms, but needs own Meta and TikTok apps and a public address; TikTok's audit rule stays.
3. Own direct TikTok and Meta apps: TikTok would keep every post private until audited, and audit refuses personal tools.
"REA" (reverse engineering): these tools are for compiled programs. Open-source projects are read as source;
Buffer's own app is not reverse engineered (its terms forbid it).

## Parts
| File | Job |
|---|---|
| `bufferapi.py` | The only code that talks to Buffer: organizations, channels, upload, create post, list posts |
| `socialaccounts.py` | Accounts and channel ticks in `data/social/accounts.json`; keys in `settings.json` (`social_keys`, write-only) |
| `socialqueue.py` | Gates, captions, planning, sending, calendar. One record per video and channel in `data/social/queue.json` |
| dashboard | "Social" page: accounts, channel ticks, on/off, calendar. `/api/social/...` |
| worker | `social` job every 30 minutes; does nothing while the switch is off |

## Rules
- **Switch** `enabled`, off by default. It is separate from YouTube's `pause_scheduling`.
- **Gates**, checked when planning and again just before sending: a Short, approved, not on hold, review not failed,
  pictures read as good, no open fact warning (unless the owner approved), licence checks pass, `video.mp4` present,
  100 MB or less.
- **Caption** (2,200 characters at most): title, short description, credit lines, "Made with AI voice and pictures."
  If the credits do not fit, the video is not posted.
- **AI label** `isAiGenerated: true` on both platforms.
- **Schedule**: `mode: customScheduled`, `schedulingType: automatic`, one post per channel per day at the channel's
  time (default 15:00 UTC), 3 days ahead, never more than 10 waiting per channel.
- **States**: `sending` is written first. Then `scheduled`, `sent`, `failed` (Buffer said no: tried at most twice) or
  `unknown` (no answer after sending). An `unknown` or interrupted record is looked up in Buffer by channel and
  caption; if it is not found the owner is told and it is **never resent by itself**.
- A video that is held after it was queued: the owner is told to remove that post in Buffer.
- Added later on 25 Dec (owner: "goahead"): up to four posting times a channel; the owner's own posts (upload, caption, time, AI tick, cancel while not yet in Buffer; never sent late, at least 3 hours ahead because the worker runs one job at a time, handed to Buffer in the last three days, the one-test-post rule applies, uploaded copies removed a day after nothing needs them); month and week calendar. Moving or deleting a post already in Buffer is not built.
- One test post per channel: nothing more is queued until Buffer reports one as sent.
- The key, a limit or the connection failing never counts against a video; the owner is told once.
- "Next up" lets the owner untick a video for a channel before it is sent.
- The switch stops new sends only. Posts already in Buffer go out; they are still settled and watched.
- Not in user studios.

## Limits
Tested only against a fake Buffer built from the published reference (25 Dec 2026). Real TikTok and Instagram
posting is unproven until one real test post, which needs the owner's separate yes.
Buffer's free plan: 3 channels per account, 10 waiting posts per channel, 1,000 API requests per channel per 30 days.
