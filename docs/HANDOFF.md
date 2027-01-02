# Hand-off: how a scheduler takes Studio's videos

Studio never posts. A video that is approved and has passed its final check becomes a package your scheduler reads and posts at its time.
For a free scheduler on your own PC that the studio fills for you, see [POSTING.md](POSTING.md).

## Where
```
handoff/
  index.json                         every package, soonest publish time first
  <channel>/<publish time>_<slug>/
    video.mp4                        the finished video
    thumbnail.jpg                    16:9 thumbnail (when there is one)
    cover.jpg                        9:16 cover of a Short (when there is one)
    captions.srt                     captions (when there are some)
    post.json                        everything to post, below
```
A package folder is written aside and renamed, so a reader never sees half of one. `index.json` is replaced in one step after each package.

## post.json (version 1)
| Field | Meaning |
|---|---|
| `slug`, `channel`, `channel_name` | the video and the channel profile (`config/channels/<channel>.json`) it belongs to |
| `title`, `description`, `tags` | as written by Studio; the description already holds the footage credits and the AI-narration note |
| `format`, `kind` | `doc`, `short`, `film` or `episode`; the story kind |
| `publish_at` | the slot Studio planned (UTC, RFC 3339). Your scheduler may keep it or choose its own time |
| `made_with_ai` | always `true`: tick each platform's AI/synthetic-content box |
| `credits` | the credit lines behind the description |
| `platforms[]` | one entry per platform the channel posts to: `platform`, `account`, `hashtags`, `fits` (true, false or null when the video could not be measured), `why`, `title` and `caption` already cut to that platform's size |

## index.json
`{"version": 1, "packages": [{"package", "channel", "slug", "title", "format", "publish_at", "files", "platforms": [{"platform", "fits"}]}]}`

## Being told when a package is ready (optional)
Set `STUDIO_HANDOFF_WEBHOOK` in `.env` to your scheduler's address (https, or http on the same computer). Studio then POSTs
`{"event": "package.ready", "version": 1, "package": "<path>", "post": {...post.json...}}`. With `STUDIO_HANDOFF_SECRET` set, the request carries
`X-Studio-Signature: sha256=<HMAC-SHA256 of the body with the secret>`; check it before you trust the body. A failed call never stops the hand-off: the package is in the folder either way.

## By hand
`python run.py export <video folder>` writes one package; `--force` writes it again.
