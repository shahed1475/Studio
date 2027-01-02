"""The free tool chosen for each job, for the dashboard's Free tools page (config/tools.json). Read only: links and plain words, nothing is installed or run."""
import json

import config

FILE = config.ROOT / "config" / "tools.json"
WHERE = {"studio": "Built in", "browser": "In your browser", "pc": "On your PC", "gpu": "Needs a stronger graphics card"}


def view() -> dict:
    d = json.loads(FILE.read_text())
    return {"checked": d["checked"], "jobs": [{**{k: j.get(k, "") for k in ("id", "job", "instead", "pick", "url", "licence", "how", "note", "others")}, "where": WHERE[j["where"]]} for j in d["jobs"]]}
