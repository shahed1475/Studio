---
name: studio-health-report
description: "Use when checking that Studio itself is healthy or explaining the daily report: the hourly health check, the plain-English daily report, the nightly backup and what to do when one of them warns."
---

# Health, daily report and backup

- `python run.py health` (hourly in the worker): money left, the sign-in check and the safety check of published videos, each in one line.
- `dailyreport.run`: one plain-English report a day from files only (what was made, handed off, what it cost, what is wrong). No model or network call, so it cannot fail because a service is down.
- `backup.run` (nightly): every video's record, the settings files and an allowlist of `data/`; never secrets, never the videos or picture cache, which can be rebuilt. Seven copies are kept in `backups/`.
- `python run.py space`: what each folder takes, and an owner-run clean-up of set-aside videos, cache and old hand-off packages (`diskspace.py`).

When something warns, say what is wrong, what it blocks and the one step that fixes it.
