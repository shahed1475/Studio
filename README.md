# Studio: a video studio for several channels and platforms

Studio researches, writes, voices, illustrates, renders and reviews videos, then hands each finished video to your own publishing platform. It never posts anything itself. A free scheduler on your own PC can do that part: [docs/POSTING.md](docs/POSTING.md).

- **Script:** OpenRouter models (free ones first), grounded in Wikipedia, with a claim ledger and a separate fact-check model.
- **Voice:** edge-tts with word-timed captions. A second free voice (Kokoro) runs on the PC itself and takes over when the online one stops: Settings > Voice, or `python run.py voice setup` once.
- **Pictures and footage:** public domain, CC0, CC BY, CC BY-SA, NASA and Pixabay only (`licences.py`), each with its credit. AI pictures only where nothing real fits.
- **Render:** ffmpeg on the CPU, so no GPU is needed.
- **Hand-off:** `handoff/<channel>/<time>_<slug>/` holds the video, thumbnail, captions and `post.json`. That file has the title, the description with credits, and per platform whether the video fits plus a caption cut to size.

## Channels
One file per channel in `config/channels/`: what it makes, the licences it may use, its look, and the platforms it posts to (YouTube, Facebook, Instagram, TikTok and more), each with its account name and hashtags. `python run.py profiles` lists them.

| Channel | How a video is made |
|---|---|
| `documentary` | Autopilot, or `run.py doc TOPIC` / `run.py make TOPIC` |
| `viral_shorts` | `run.py make TOPIC --channel viral_shorts` (real licensed footage) |
| `movie` | `run.py film search WORDS`, `film make ID`, `film explain ID [--long]` (a Short or a four-minute video about the film, with our own commentary), `film export NAME` (public-domain films only, with proof) |
| `movie_explainer` | films that are free to use: Make > Downloads > Find a film, or `run.py film explain ID` (`docs/FILMS.md`) |

Platform limits live in `config/platforms.json`; edit them when a platform changes its rules.

## Download agent
In the dashboard: **Make > Downloads**. By hand: `python run.py fetch "8 clips of northern lights"` (or "12 photos of Roman coins", or "the film The General") reads the task by fixed rules, searches the free libraries through their own search systems, downloads only files whose licence passes `licences.py`, and saves them in `library/<date>-<subject>/` with `manifest.json` (address, licence, credit, hash) and `credits.txt`. It refuses other creators' and streaming services' videos and any address it is given to copy from.

## Free up space
`python run.py space` shows what each studio folder takes. `python run.py space --clean` removes, older than 14 days (`--days N` to change): videos the fixer set aside in `output_old/`, the `cache/` the studio can rebuild, and hand-off packages your scheduler already has. `output/` and your downloads are never touched.

## Dashboard
```
./start.sh     # opens http://studio.localhost:8913
```
Home shows the next step, Videos plays and approves, Create makes videos and edits the queue, YouTube connects your channel.

## Autopilot (hands-off mode)
Everything runs from the dashboard's **Autopilot** page. It is off until you switch it on.

1. Install the timers once: `./scripts/install-timers.sh` (remove with `--uninstall`). Autopilot then runs every 30 minutes and the YouTube news check runs on Mondays.
2. Each pass: refill topics, make a documentary, add thumbnails and a search-based title, run the **reviewer agent**, give passing videos the next free publish slot, and after the final check hand them off to `handoff/` (video, thumbnail, captions, `post.json`) for your own publishing platform. The studio never uploads or posts anything itself.
3. The reviewer blocks a video on bad files (length, size, silent audio, black screens, missing thumbnail), repeated script lines, duplicate titles, or a risky script. Videos with unhedged specific claims (named people, years) and every news video go to **Needs you** instead.
4. **Shorts** (YouTube's vertical reels) run in their own lane: one a day by default, published at US-Eastern times from the research (Tue/Thu 12:30, Fri 16:00, Sat/Sun 13:00).
5. You can **Hold** any video before it is handed off.

CLI: `run.py review NAME`, `run.py autopilot tick|status`, `run.py newswatch`, `run.py policywatch`, `run.py health`, `run.py safety [--fix]`, `run.py newsvideo`. Tests: `.venv/bin/python -m pytest -q`.

## Run it 24 hours a day on a server (Docker)
The project ships a `Dockerfile` and `docker-compose.yml`: a **dashboard** container and an always-on **worker** container (it replaces the systemd timers: autopilot every 30 minutes, the growth agent at 06:30 UTC, news and trends on Mondays 09:00 UTC, and a daily cache clean-up). Both restart by themselves after a crash or a reboot.

1. Server needs Docker with Compose and an SSH login. Nothing is opened to the internet: both containers listen on `127.0.0.1` only.
2. First time, from this computer: `STUDIO_VPS=user@your.host deploy/deploy.sh first` (clones the repo on the server, copies `.env`, `client_secret.json` and `token.json` over SSH, builds and starts).
3. Later updates: `STUDIO_VPS=user@your.host deploy/deploy.sh`.
4. Open the dashboard from your computer: `STUDIO_VPS=user@your.host deploy/tunnel.sh`, then http://127.0.0.1:8913.
5. Autopilot stays **off** until you switch it on in the dashboard.

Secrets (`.env`, `client_secret.json`, `token.json`, `settings.json`) are listed in `.gitignore` and `.dockerignore`: they never go to GitHub and never into the image. If you use the YouTube login for analytics, set your Google OAuth consent screen to "In production" or it expires after 7 days (docs/GOOGLE_PRODUCTION.md).

## Subtitles
- New documentaries get subtitles burned in (white text, black outline, two lines at most). Shorts already have big word-by-word captions. Turn the documentary subtitles off with `YT_DOC_SUBS=0`.
- Every video also gets `captions.srt` and `words.json` in its folder.
- Add subtitles to a finished video without re-voicing it: `run.py subtitles NAME --burn` (or the **Subtitles** panel on the video page). It refuses uploaded videos, and if the regenerated voice timings do not match the video's length it stops and changes nothing.

## AI models (OpenRouter, optional)
Settings, **AI models**: paste an OpenRouter key (it is saved in settings.json, never shown again), pick a model per job, set a daily dollar cap, press **Test it**, then turn it on.
- **Writer** (scripts, news summary), **Fact-checker** (must be a different model from the writer), **Helper** (titles, tags, thumbnail text, ideas).
- Empty model, no key, the cap reached or any OpenRouter error: the free models are used instead, and the reason is shown on the panel.
- The panel shows today's spend and a cost estimate for this channel from OpenRouter's live prices.

## Daily use
```
.venv/bin/python run.py ideas 10          # fill the topic queue
.venv/bin/python run.py batch 3           # make 3 videos -> output/<name>/video.mp4
.venv/bin/python run.py list
.venv/bin/python run.py approve <name>    # after you watched it
.venv/bin/python run.py export <name>     # hand it to your publishing platform: handoff/<channel>/<time>_<name>/
```

## One-time setup
1. Keys go in the dashboard's Settings (saved, never shown again): an OpenRouter key; optionally Pixabay and NASA, which need no key.
2. Optional, only for reading your YouTube analytics and comments: a Google Cloud OAuth client (Desktop app, "YouTube Data API v3") saved as `client_secret.json`. Studio never uploads with it.

## Monetization notes
YPP needs 1,000 subscribers plus 4,000 watch hours or 10M Shorts views (thresholds are reported to rise Feb 2027). Channels that are automated, repetitive and interchangeable risk being demonetized, so edit niche.json to a real angle, review each video, and add your own insight.
