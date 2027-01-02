# Posting the videos to TikTok, Instagram and Facebook for free (25 December 2026)

Nothing was installed, signed up for, connected or posted. Sources and dates are in
`research_notes/Free social video posting/` (three notes) and `research_notes/Social platform rules check/`.

## Verdict
| Platform | Free way | What is missing |
|---|---|---|
| YouTube | Already built (`upload.py`) | Both locks are on |
| TikTok | Buffer free plan | A test post; a self-built app cannot pass TikTok's audit |
| Instagram | Buffer free plan (professional account) | A test post |
| Facebook Page | Not settled | Buffer cannot set the AI label; post by hand for now |

## Compared
| Option | Good | Problem |
|---|---|---|
| **Buffer free** (recommended) | API, file upload from this PC, 3 channels, AI label on TikTok and Instagram, no new server | 10 queued posts per channel; no Facebook label; terms clause 4.2(n) on "automated queries" |
| Zernio free | AI label listed for all three | 2 accounts only |
| bundle.social free | All three, labels | 20 posts a month (about 43 videos are planned) |
| vidIQ connector | Already connected to YouTube | Works only inside a Claude session, each post needs your yes; Instagram link inactive |
| Metricool, Zapier connectors | | Need sign-in; no free API for the studio |
| Direct Meta API | Free, own Page and account | Needs a developer app; whether posts are public is unconfirmed |
| Postiz (GitHub) | All platforms | 8 containers, 55 published advisories |
| Mixpost Lite (GitHub) | Small | Of these, Facebook only |
| BrightBean (GitHub) | Best one to host yourself | AGPL, needs your own Meta and TikTok apps and a public address; TikTok's audit rule stays |

No GitHub project was installed or copied: a free hosted route exists, and no self-hosted one removes TikTok's rule.

## Design (built later the same day, posting switched off)
1. One module in the studio, called by the worker. YouTube stays on `upload.py`.
2. Shorts only: approved, not on hold, pictures read as good. Off by default, and it obeys its own pause switch.
3. Queue posts days ahead in Buffer (a long worker job can delay other jobs for two hours).
4. Caption carries the credits; AI label on. No label or no credits means no post.
5. Mark "started" before sending, look for the post before any retry, read it back.
6. The key is saved from Settings, write-only, like the other keys. The dashboard needs a restart.
7. Tests against a fake Buffer first. The first real post needs a separate yes naming the video and account.

## Your steps
1. Create a free Buffer account.
2. Connect your TikTok and a professional Instagram account that is yours.
3. Create an API key with the post and `assets:write` permissions. Paste it only into Settings, never into a chat.

## Studio state found the same night (UTC 24 December, 23:12)
- Containers healthy, 4.2 GB memory available, YouTube login works.
- The Maximilian repair was killed at 22:54 by the worker's two-hour limit (voice took 20 minutes; it was fetching real
  footage). The old film is unchanged, now not approved and not reviewed. Nothing can post it while the locks are on.
- Little to post yet: approved, unheld Shorts with a video file are Kappa, Nri and Tenali.
- Current Shorts say "subscribe" and carry the pop-up and corner mark; a clean copy would suit TikTok and Instagram better.

## Built (25 December)
Social page, several Buffer accounts, TikTok and Instagram Shorts, YouTube shown in the calendar, one test post per channel,
"Next up" with a tick per channel. Design: `docs/superpowers/specs/2026-12-25-social-manager-design.md`.
Tested against a fake Buffer only: real posting is unproven.

BrightBean source looked at briefly (ideas only, no code copied): it keeps one post and a separate status per channel
(draft, scheduled, publishing, published, failed, on hold). The studio does the same with one record per video and channel.

## Still in the way of daily videos (checked 25 December)
- YouTube login works. Scheduling is paused and a policy hold is active since 23 December. Last upload 18 November.
- The Maximilian film has no review: the latest try (00:00 UTC) found no model. The extra model provider rejects its key (401).
- Of the finished Shorts with a video file, only one passes the social gates; several never had their pictures checked.
- Not known: whether a film repair that was killed resumes from where it stopped.
