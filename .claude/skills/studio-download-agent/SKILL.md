---
name: studio-download-agent
description: "Use when a video needs footage, pictures or a public-domain film: describe the need in plain words and the download agent fetches only licensed files with their credits into library/."
---

# Download agent

- Run: `python run.py fetch "8 clips of northern lights"`, `"12 photos of Roman coins"`, `"the film The General"`.
- It reads the task by fixed rules (`mediaagent.plan`), searches Wikimedia Commons, NASA, Pixabay, Openverse and the museums through their own search systems, and public-domain films through `pdfilms.py`.
- Every file passes `licences.py` before it is downloaded. The folder in `library/` holds `manifest.json` (address, licence, credit, hash, date, skipped items) and `credits.txt`.
- Never: an address to copy from, another creator's video (YouTube, TikTok, Instagram, Facebook, X, Vimeo), a streaming service, or anything that hides footage from copyright matching. Movie clips for explanations come from the owner.
