"""The Downloads page's own part: what the download agent (mediaagent.py) saved in library/, and a search for films that are free to use (pdfilms.py).
Read only. A file is served only if the manifest of its own folder lists it and it is a picture or a video, so the page cannot be used to read anything else."""
from __future__ import annotations

import json
import re
from pathlib import Path

import mediaagent

KINDS = {".mp4": "video/mp4", ".webm": "video/webm", ".ogv": "video/ogg", ".mov": "video/quicktime",
         ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}  # no SVG: it can carry a script
FOLDER = re.compile(r"[a-z0-9][a-z0-9-]*")
NEWEST = 30


def _manifest(folder: Path) -> dict | None:
    try:
        m = json.loads((folder / "manifest.json").read_text())
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) and isinstance(m.get("items"), list) else None


def _web(url: object) -> str:
    """An address from a library's answer, kept only if it is a web page: the page turns it into a link."""
    return str(url) if re.match(r"https?://", str(url or "")) else ""


def view(root: Path | None = None) -> dict:
    """The newest downloads, each with its files, licences and the credit lines to paste in a post."""
    import myclips

    root = root or mediaagent.LIBRARY
    rows = []
    for folder in sorted((d for d in root.iterdir() if d.is_dir() and not d.is_symlink()), key=lambda d: d.name, reverse=True) if root.is_dir() else []:
        m = _manifest(folder)
        if not m or not FOLDER.fullmatch(folder.name):
            continue
        items = [{"file": str(i.get("file", "")), "title": str(i.get("title", ""))[:140], "page": _web(i.get("page")), "licence": str(i.get("licence", "")).replace("_", " "),
                  "credit": str(i.get("credit", "")), "kind": KINDS.get(Path(str(i.get("file", ""))).suffix.lower(), "").split("/")[0],
                  "here": file_path(folder.name, str(i.get("file", "")), root) is not None} for i in m["items"]]
        rows.append({"id": folder.name, "task": str(m.get("task", ""))[:200], "made_at": str(m.get("made_at", "")), "items": items, "mine": m.get("mine") is True, "skipped": len(m.get("skipped") or []),
                     "credits": "\n".join(dict.fromkeys(i["credit"] for i in items if i["credit"]))})
        if len(rows) >= NEWEST:
            break
    return {"folder": "library", "rows": rows, "reasons": [{"id": k, "label": v[0], "note": v[1]} for k, v in myclips.BASES.items()]}


def file_path(folder: str, name: str, root: Path | None = None) -> Path | None:
    """The file if its folder's manifest lists it, else None."""
    root = root or mediaagent.LIBRARY
    if not FOLDER.fullmatch(folder or "") or not name or "/" in name or "\\" in name or Path(name).suffix.lower() not in KINDS:
        return None
    d = root / folder
    p = d / name
    m = None if d.is_symlink() else _manifest(d)
    return p if m and any(i.get("file") == name for i in m["items"]) and p.is_file() and not p.is_symlink() else None


def films(query: str, search=None) -> dict:
    """Films on the Internet Archive that match, the free ones first, each with the reason."""
    import pdfilms

    words = " ".join(re.findall(r"[\w'-]+", str(query or "")))[:100]  # plain words only: no search operators
    if not words:
        return {"query": "", "cutoff": pdfilms.pd_cutoff_year(), "films": []}  # nothing asked yet: nothing to search for
    rows = (search or pdfilms.search)(words, 15)
    return {"query": words, "cutoff": pdfilms.pd_cutoff_year(), "films": [{**r, "title": str(r.get("title") or r["identifier"])[:140]} for r in rows if re.fullmatch(r"[A-Za-z0-9._-]+", str(r.get("identifier") or ""))]}
