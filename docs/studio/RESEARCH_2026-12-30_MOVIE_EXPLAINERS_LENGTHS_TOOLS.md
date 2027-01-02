# Movie explanations, video lengths and free editing tools (30 Dec 2026)

Sources: the viral playbook written in this project on 29 Dec 2026 (https://claude.ai/artifact/TrpQxoTmjWQfqK4ZSpMUJw, machine part in
`/mnt/project-files/studio-playbook/viral-playbook.yaml`), the repositories' own pages (star counts read from awesome-repositories.com on 30 Dec 2026),
and Studio's own rules. Nothing here was measured on this channel yet; switch to the channel's own retention numbers after about 30 uploads.

## How movie explanation channels work, and what Studio does instead
- What they make: a recap (what happens), "ending explained", "what you missed", or a theory. They pick films that people are searching for right now
  (new releases, streaming hits, anniversaries, a trailer drop), which is what the trend agent's Google Trends and reference-channel digests show.
- Script shape that keeps people watching: spoiler warning in one line, a cold open on the film's central question, the story in three beats with a
  "but / therefore" link between them, the biggest reveal at about 70 to 80 percent of the running time, a new question every 60 to 90 seconds,
  and an ending that points to the next video.
- Studio's script is its own writing: a summary and commentary built from the film's Wikipedia plot section (CC BY-SA, retold in our own words) and
  the owner's notes. It never copies a screenplay, subtitles or dialogue.
- Pictures: AI-drawn scenes, public-domain films (`pdfilms.py`) and clips the owner supplies. Studio does not find, scrape or download new films or
  series. That is piracy, and re-posting other people's footage gets channels claimed, struck and demonetised.
- Claimed footage: per the playbook, a YouTube Short over 60 seconds that carries a Content ID claim is blocked worldwide. Keep any Short with
  owner-supplied film clips at 59 seconds or less.

## Lengths to aim for (starting points from the playbook)
| Where | Length |
|---|---|
| YouTube long video | 10 to 25 minutes, chapters on (the documentary channel's own rule is 20 to 26 minutes) |
| YouTube Shorts | 20 to 60 s (up to 180 s allowed; 59 s at most with claimed footage) |
| TikTok | 20 to 60 s; a story can run 61 to 180 s |
| Instagram Reels | 15 to 90 s (up to 180 s can be discovered) |
| Facebook | under 10 s does not earn |
Hook in the first 3 seconds of a vertical video and keep the title's promise within 30 seconds of a long one; something on screen should change
every 3 to 5 s (vertical) or 5 to 10 s (long).

## Free tools in place of CapCut and Figma
| Job | Tool | Stars | Why |
|---|---|---|---|
| Automatic edits (Studio uses it now) | FFmpeg | n/a | Cuts, captions, mixing and encoding on the CPU; no GPU needed |
| Edits in Python | MoviePy (Zulko/moviepy) | 14,699 | Layer clips, text and audio from code, on top of FFmpeg |
| Motion graphics in code | Remotion (remotion-dev/remotion) | 71,507 | React scenes rendered to video; Studio already has a test of it (`spike/remotion`, `studio3d/`). Read its licence page: it is free only up to a company size |
| Editing by hand | Shotcut (mltframework/shotcut) | 13,460 | Free desktop editor for a quick manual fix |
| Editing by hand | Kdenlive (KDE/kdenlive) | 5,207 | Free desktop editor with keyframes, titles and subtitles |
| Figma in place | Penpot (penpot/penpot) | 62,167 | Free, open-source design tool for thumbnails, banners and brand kits; self-hostable |
Studio already draws thumbnails in code (`thumbnail.py`, Pillow), so Penpot is for the owner's own designs and templates.
