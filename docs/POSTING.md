# Posting with your own free scheduler (Postiz)

The studio makes a video. Postiz holds your YouTube, TikTok, Facebook and Instagram logins and posts at the time. Both run on your PC, both are free.
It is off until you switch it on under **Schedule > Posting**.

Checked 2 Jan 2027 against docs.postiz.com. Postiz is open source (AGPL-3.0). It needs Docker and about 2 GB of free memory; 8 GB in the PC is better.

## 1. Start Postiz once
In the studio's folder on your PC:
```bash
deploy/scheduler.sh
```
It makes `~/postiz` with its own random passwords, downloads Postiz (a few gigabytes, once) and says **Ready** when it runs. It listens on this PC only. Open http://localhost:4007 and make your account, then close sign-up so nobody else can:
```bash
deploy/scheduler.sh close
```
`deploy/scheduler.sh stop` stops it and keeps everything. `deploy/scheduler.sh status` shows if it runs.

## 2. Connect your accounts
Each platform asks for your own free developer app first; the steps are at docs.postiz.com/providers. Put its two keys in `~/postiz/accounts.env`, run `deploy/scheduler.sh` again, then choose **Add channel** in Postiz.
- **LinkedIn:** one LinkedIn developer app.
- **YouTube:** a Google Cloud project with the YouTube Data API on.
- **Facebook and Instagram:** one Meta app. Facebook posts to a Page. Instagram needs a professional account.
- **TikTok:** a TikTok developer app. TikTok keeps posts private until it has reviewed the app. It also needs an https address, so connect it last.
- **X:** its API costs money, so leave it out.

## 3. Give the studio the key
1. Postiz: **Settings > Developers > Public API**, copy the key.
2. Studio: **Schedule > Posting**, paste the key, **Save**, then **Show my accounts** and choose an account for each channel.
3. **Switch on**.

The key is kept in `settings.json` on your PC. It is never shown again, and it is only ever sent to the address you saved it with.

## What happens then
- A video you approved, or that Autopilot was allowed to approve, is handed off as before, then copied into Postiz with each platform's own title, caption and hashtags.
- It waits there as a **draft**. Tick "Book each video for its planned time without asking me" to have it scheduled instead. A video whose time has passed is always a draft.
- Each platform gets a video once. If Postiz never answered, the studio says **Check your scheduler** and does not send it again by itself.
- A video on hold is never sent.
- Postiz has no box for YouTube's "Altered content". Tick it in YouTube Studio when a video shows realistic AI scenes. TikTok's AI label is set for you.

By hand: `python run.py post` lists the videos and where each one is; `python run.py post NAME` sends one now.

What each platform is sent is in `config/posting.json`; the code is `posting.py`.

## Another scheduler
**Buffer** is the second choice, and the studio has its own page for it: **Schedule > Buffer**. It posts approved Shorts to TikTok and Instagram through one or more free Buffer accounts (3 channels, 10 waiting posts in each). It is off until you switch it on, and only the channels you tick get anything. Nothing to install, but it is not open source. Do not tick the same channel in Postiz and in Buffer: it would get each video twice.

Any other tool can read the packages itself: see [HANDOFF.md](HANDOFF.md).
