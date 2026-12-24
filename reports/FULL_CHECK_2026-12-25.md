# Full check, 25 December 2026

The check itself changed nothing. The fixes made afterwards are in the update below.
Checked in `~/studio` (the live copy), on the live containers, the real YouTube channel and about 25 free model test calls ($0).

## Update, later on 25 December: fixes made (owner said yes)
- Held: Mary Celeste, Roanoke, Raijin, Ikom. Both locks are still on. Nothing was published.
- Code (not committed): an unread or bad picture check no longer approves or schedules; Gemini is the second picture reader;
  an unjudged library picture is not used; the doctor reports a refused provider key; public channel videos count as
  duplicates (`data/channel_videos.json`, from `run.py channel-sync --apply`); a renamed policy sentence starts no hold;
  the studio's own corner mark is not read as a watermark.
- The new check read the two other approved videos. Tenali passed. On Maximilian the picture reader reported problems
  (a dark picture, a picture that does not fit, a cut-off map label, broken captions; these are leads, not confirmed).
  My change made Autopilot withdraw its approval and start a re-voice and re-render, which was still running at 03:20.
- That run started before the corner-mark fix, so a rejection that only names the logo is not a film defect.
- Saved in `output_old/miramare-before-repair-25dec/`: the old video, captions and, from the 24 December backup, the
  original record (`meta.original.json`). The fixer makes no such copy by itself.
- Checked live: Gemini read real frames (2.5-flash answers 404 and 3.8-flash answered 503; 3.5-flash-lite worked); the
  doctor reports the refused key; the real 23 December page change is now "medium", not "serious".
- Tests: 3181 passed, 2 failed, 11 skipped. The reschedule test also failed before the changes. The review panel test
  (browser) passed when run again.
- Added after that: the script gate and the reviewer block narrated research notes, and the repair step copies a film before re-rendering it. Tests: 3187 passed, 11 skipped, 0 failed.
- The sections below describe the state before these fixes.

## Answer in one paragraph
Nothing new has gone public since **18 November**. YouTube shows 28 videos (26 public, 2 private), 0 scheduled, 12 subscribers, 2,361 views.
Scheduling has been paused since 17 November, and a second lock was added on 23 December.
Turning both off today would publish broken videos first, and new videos would then probably stop at review.
The studio has no code to post to any other social network.

## A. Why nothing is posted
1. **`pause_scheduling: true`** in `autopilot.json` (the owner's switch, set 17 November).
   While it is on, the approved videos also fill the coming slots, so Autopilot makes nothing new.
   Dry run on the live records: 0 actions, 0 videos needed. Unpaused: 6 videos would be scheduled.
2. **Policy hold since 23 December** (`data/policy_hold.json`). YouTube's "Monetization policies" page renamed
   "Analytics data" to "Insights data" and added general text about review times. The word "terminated" in that sentence started the hold.
   It looks like a false alarm. Read https://support.google.com/youtube/answer/1311392 and release it yourself:
   `docker --context default exec studio-worker python run.py policy release`.

## B. The six "approved" videos were never picture-checked
All six checks failed with "429 Too Many Requests". Auto-approve passed them anyway
(`autopilot.visually_ok` returns True when the check cannot run; `prelaunch.py` does not require it).

| Video | What I saw | Advice |
|---|---|---|
| Mary Celeste film, 19.7 min | Racehorse photos on the captain's children, a bar-party photo, a Queen Victoria statue. 54 pictures for 104 scenes. Rendered before the finder fix. | Hold, re-render |
| Roanoke film, 6.6 min | Six narrated lines (lines 11, 12, 15 to 18) are research notes: "The source mentions...", "The supplied text does not mention..." | Hold, rewrite |
| Raijin Short | Opening line puts the Kaminarimon gate at Sanjusangendo temple. The gate is at Senso-ji, Tokyo; Sanjusangendo is in Kyoto. Wikipedia's "Raijin" article has the same error, so the fact check passed it. | Hold, fix the line |
| Ikom Short | Last frame has garbled AI lettering | Hold, redraw |
| Maximilian film, 20.4 min | No clear defect in 30 sampled frames. One line says "The uncited account says...". | Watch before release |
| Tenali Rama Short | No clear defect in 8 sampled frames | Watch before release |

**A second open gate, in the picture finder.** When the model that judges picture titles cannot answer, `footage.cached_judge`
returns every title, and `realmedia.Finder` then replaces its name filter with that full list. A re-render during a rate limit
could bring back wrong pictures. "Re-render" alone does not fix Mary Celeste.

Maximilian and Tenali are already approved, so they go out unwatched the moment scheduling is unpaused.

## C. Why production may stall next
3. **Your own model provider (FreeLLMAPI) rejects the studio's key (401)** since at least 3 December. All its writers and judges fail.
   The doctor treats any answer, including 401, as "answering", so it never says the key is wrong.
   Fix: paste a fresh key in Settings, "Extra model provider".
4. **Second reviewer is weak.** The one picked today (`nemotron-3-ultra:free`) returns 404; Gemma and Particle returned 429.
   Gemini (your Google key) works as first judge. Another free family (`recursive/flint`) answered a simple ping, but its
   judging quality is untested. A video with only one judge stops as "unreviewed".
   FreeLLMAPI's Qwen and GLM judges share the Cloudflare allowance that draws your pictures.
5. **Unattended production is unproven on free models.** Every successful "make" since 20 November is logged "(supervised)".
6. **Film length 20 to 26 minutes is heavy for free tools.** Estimate: 90 to 104 scenes at 104 to 156 Neurons is 9,400 to 16,000
   per film, over the 9,000 daily limit. 4 films plus 7 Shorts is roughly 48,000 to 75,000 against 63,000 a week: close to the
   limit, possibly over. Real library pictures would lower it.
7. **Smaller risks.** Autopilot often waited for memory (48 times on 18 December; Docker Desktop's VM holds 3.3 GB).
   The PC restarted several times on 24 December. YouTube publishes an uploaded scheduled video even while the PC is off, so
   `upload_lead_hours` could go from 12 to 24 (the most that works is about 27). The trade-off: a veto after upload has to be
   undone on YouTube too.
8. **False alarms will repeat.** `policyclass.classify` holds uploads for any added sentence with a strong word, even a
   reworded copy of a removed one. This alarm also left rule proposal `p-20261223-04` waiting: reject it
   (`run.py rules reject p-20261223-04`), releasing the hold does not remove it.

## D. Risk of making the same story twice
- Public on YouTube but "held" in the records: Cambyses Short `IJMODrVC7Uk`, Voynich film `wsk5sWyIUCU`,
  Kitsune `RJr24OC9mBs` (record says "style demo, not for publishing": please check it in YouTube Studio),
  La Llorona Short `gOW3X7oeZGE` (record says "needs changes").
- On the channel with no record at all: "The First Strike in History", "Why You Wouldn't Last a Day in Ancient Egypt",
  "Seokgatap and Dabotap", "The Silla Tomb".
- The duplicate check ignores both groups (`duplicates.takes_its_story`), so the studio could make those stories again.

## E. Other social media
The studio posts only to YouTube. Two routes:
- **vidIQ (already connected):** can schedule Instagram Reels, TikTok and Facebook Page posts from a Claude session, not from the 24/7 worker.
  Connected now: your YouTube channel and one Instagram account (name given in the chat). Is that account yours and meant for this?
  TikTok and Facebook are not connected. Not tried.
- **Build it into the studio:** new code plus your own developer apps. Third-party guides say Instagram and Facebook Pages need no app review
  for your own accounts, and TikTok keeps posts private until it audits the app. Not confirmed with the platforms' own pages.

## F. Small items
- The daily report names a held video dated 20 October as "next to go public".
- The voice retry fix (`tts.py`, `requirements.txt`, `tests/test_voice_retry.py`) is in use but not committed.

## Tasks, in order
Both locks stay on until task 4.
1. Code, with tests:
   - a picture check that did not run must wait, not approve; let Gemini do the check;
   - a picture judge that cannot answer keeps the name filter or draws the scene;
   - the doctor reports a rejected key;
   - the duplicate check counts public videos even when held; add records for the 4 missing videos;
   - a reworded policy sentence does not start a hold.
2. Hold Mary Celeste, Roanoke, Raijin and Ikom; watch Maximilian and Tenali (or hold them until checked).
   Tested in memory: holding the four starts nothing for 48 hours. Holding all six starts repairs of old drafts, which is
   why task 1 comes first. Shorts are only clipped from films already scheduled or published, so held ones are not reused.
3. Owner: paste a fresh FreeLLMAPI key.
4. Owner: read the policy page, release the hold, reject `p-20261223-04`, then set `pause_scheduling` to false.
   Watch the first video made without supervision.
5. Owner: choose film length and films per week.
6. Owner: choose the social route.

## Rights and policy risks
- The Mary Celeste film uses a party photo of identifiable people and *The Valley of Fear* cover art taken from Flickr, where
  the uploader may not own the rights. Remove both in the re-render.
- 8 percent of its narration repeats the source article's wording (the studio warns from 6 percent).
- Publishing the four defective videos risks viewer trust and YouTube's low-quality and misleading-content rules.

## Checked and working
Containers healthy; YouTube login valid (production mode); Cloudflare token active; voice service answers; Gemini answers;
jobs run on time; backup from 24 December present; 157 GB disk free.

## Not verified
No test suite was run (no code changed). No picture was drawn and no video rendered. Picture review of videos was a sample of frames only.
Social platform rules come from third-party pages. vidIQ posting was not tried.

## Sources
- Wikipedia, Raijin: https://en.wikipedia.org/wiki/Raijin
- TikTok audit limits (third party): https://www.outstand.so/blog/tiktok-content-posting-api
- Instagram publishing (third party): https://www.blotato.com/blog/instagram-posting-api
- Facebook Reels publishing: https://developers.facebook.com/docs/video-api/guides/reels-publishing
