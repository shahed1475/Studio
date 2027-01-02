# Continue this work from another session

For a new Claude session with no memory of this project. Read this file, then `CLAUDE.md` (the standing rules), then work down **What is next**.
Written 2 January 2027. GitHub is newer than this file: check the open pull requests and `git log` first. This repository is public, so no key, password or personal detail belongs in it.

## What the owner wants
In the owner's own order. These stay true until the owner changes them.

1. One studio that makes best-quality videos by itself, for several channels: documentary, movie explanation, viral shorts, original movies and series. Later gaming, cartoon and UGC.
2. Posts to YouTube, TikTok, Facebook, Instagram and LinkedIn, for several accounts, through a free scheduler the owner hosts. The studio itself does not push to YouTube.
3. **$0.** Free tools only, no paid plugins, every daily budget at $0. Prefer open-source projects with many stars. Look first at https://www.opensourcealternatives.to/ for each job (editor, design, voice, 3D, movie, UGC, scheduler, trends, downloader, earning money).
4. Works without a strong graphics card. The PC has 4 GB.
5. Viewers are in the US, the UK and Europe.
6. Nothing hard-coded, few model requests, a minimal dashboard.
7. A voice that sounds like a real person.
8. Test it by using it: press every button, and make real samples, first a UGC video and a 1 to 2 minute movie.
9. Asked on 2 January: how movie explanation channels cover the newest films, and a downloader.

The owner said on 2 January 2027: do everything yourself without asking, design changes included. In the session that wrote this file that covered pull requests, and merging its own when checks were green. Ask the owner to confirm it for your session. It never covered: posting or publishing a video, deleting the owner's files, spending money, making accounts, or typing keys. The owner does those.

**Not done, on purpose:** downloading pirated or rented films, or other people's YouTube and TikTok videos. See "New films" below for the safe way.

## What is done and merged
- Minimal dashboard with five places, $0 lock, free-tools page (`config/tools.json`), Postiz posting (`posting.py`).
- Autopilot for each channel (`channelauto.py`), off until switched on.
- Backup voice on the PC (`localvoice.py`, Kokoro).
- The PC's December commits, with the Buffer page (pull request 23).
- 3D films and UGC from one idea, film explainer, one-command Postiz, US/UK/Europe settings (pull request 24).
- Downloads page: clips by subject, films that are free to explain, saved files with credits (pull request 26). Not yet tried against the live libraries.

## In progress
| What | Where | State |
|---|---|---|
| A fitting voice for each character, 12 songs to choose from, script craft for each kind of video, and a knowledge base that learns (`knowledge.py`, `knowledge/`) | branch `claude/voices-songs-scripts` | Code and tests done. Merge when its checks are green. |
| Sample movie "The Last Light" and the UGC sample | `examples/the-last-light.screenplay.json`, `examples/ugc-ad.screenplay.json` | The videos are not in git. Make them again with `python run.py stage FILE.json` (`pip install bpy` if Blender is missing; about 50 minutes for the movie on 4 cores). |
| Pull requests 17 and 19 | other sessions' branches | Not this work. Leave them unless the owner asks. |

## What is next
1. Merge `claude/voices-songs-scripts` when green. `claude/own-clips` is merged.
2. Both samples were sent to the owner. The owner wants everything at $0 with no GPU, and wants to start posting soon: put that first, and use few tokens.
3. Try Make > Downloads on the PC with a real subject and a real film.
4. New films: the owner adds their own or permitted clips on Make > Downloads and presses Explain; or topics such as "The ending of FILM NAME, explained" through the topic queue, in the safe format below. Look at the first one for any picture of the film itself.
5. Once the PC is updated, one real run there with the free keys: a Short, a documentary, a film explainer. Never tested anywhere yet: the real Postiz image, and the film explainer against the live Internet Archive.
6. List the old videos in `output/` and `output_old/` on the PC. The owner wants them gone. Show the list and get a yes before deleting.
7. A more realistic look for the 3D films (CC0 textures, skies and models), and more places and animals. No free AI video model gives film quality on a 4 GB card (read 2 January 2027): Wan 2.2 5B (Apache-2.0) wants about 24 GB, HyperFrames title templates.
8. A more human voice. VoxCPM (Apache-2.0) and Chatterbox (MIT) need more graphics memory than the PC has.

## New films: what the research found
Read on 2 January 2027.
- Recap channels run clips or stills of the film under their own narration. Guides tell them to use short clips, spaced out, so the matching system misses them. That hides a use; it does not make it allowed.
- It is getting riskier. In July 2026 a US court held that anime recaps which "describe and narrate" the story were not fair use, and refused to stop YouTube from naming the channels (an appeal was filed: https://torrentfreak.com/court-rejects-fair-use-claim-orders-youtube-to-unmask-anime-recap-channels/). In Japan two people were ordered to pay about $3.5 million for ten-minute film edits (https://torrentfreak.com/youtubers-must-pay-3-5m-for-uploading-10-minute-movie-edits-221118/).
- A claim can block the video or take its income, even for a few seconds. Three strikes can close a channel. Credit lines and "no infringement intended" change nothing (https://support.google.com/youtube/answer/2797449).
- YouTube's pay rules also refuse clips with little commentary and mass-made videos (https://support.google.com/youtube/answer/1311392).
- **Safe format:** our own words that explain and judge, not a scene-by-scene retelling; pictures we make ourselves (3D scenes, maps, timelines, character cards); no film sound, no film clips. A short clip or trailer picture only when the owner decides the sentence over it is real criticism of that picture, and only from a source that allows it.

## The owner's PC
Fedora, `~/studio`, Docker. Merging to main does not change the PC. To update it:
```bash
cd ~/studio
git stash push -u -m "before update" -- reports
STUDIO_VPS=local deploy/deploy.sh dry-run-first
```
The stash keeps four report files that were never committed. Then open http://studio.localhost:8913. `deploy/scheduler.sh` starts the free scheduler; the steps to connect accounts are in `docs/POSTING.md`. Keys are typed into Settings by the owner, never into a chat.

## How to work here
- Branch from main, one pull request for each piece, full tests before a merge: `python -m pytest -q -n 4` (about 100 seconds; needs pytest-xdist).
- Three tests can fail only because the machine is busy: the panel that paints once, ducked music, the niche preset. Run them alone before believing them.
- Never commit anything `CLAUDE.md` lists as private (`.env`, `settings.json`, `data/`, `output/` and the rest).
- When you stop, update this file.
