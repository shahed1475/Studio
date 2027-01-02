"""The owner's own clips (2 Jan 2027): files the owner adds on Make > Downloads, kept in library/my-<name>/ beside the downloaded ones, each with the reason it may be used.

Every file needs one of the four reasons in BASES. "I downloaded it" is not one of them: a clip of somebody's film is used only with that person's permission.
What the owner ticks is the owner's word: it is written down with the date, the studio cannot check it. A clip's own sound is never used in a video."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
from pathlib import Path

import mediaagent

BASES = {  # reason -> (what the owner ticks, what must be written down with it)
    "mine": ("I filmed it or made it myself", ""),
    "ai": ("I made it with an AI tool that allows use in paid videos", "the AI tool's name"),
    "permission": ("The owner gave me permission", "who gave it, and how"),
    "free": ("It is free to use (public domain or a free licence)", "the https address of the page that says so"),
}
LICENCES = {"mine": "your own", "ai": "your own, made with AI", "permission": "used with permission", "free": "free to use"}
VIDEOS, PICTURES = {".mp4", ".mov", ".webm", ".mkv"}, {".jpg", ".jpeg", ".png", ".webp"}
MAX_BYTES, SPARE = 4 * 1024**3, 1024**3
NAME = re.compile(r"my-[a-z0-9][a-z0-9-]*")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:48].strip("-")


def check(basis: str, note: str) -> str:
    """The note, tidied; ValueError when the reason is missing or its proof is."""
    note = " ".join(str(note or "").split())[:300]
    if basis not in BASES:
        raise ValueError("say why you may use this clip")
    if BASES[basis][1] and len(note) < 3:
        raise ValueError(f"write down {BASES[basis][1]}")
    if basis == "free" and not re.match(r"https://[^\s/]+\.[^\s/]+", note):
        raise ValueError(f"write down {BASES[basis][1]}")
    return note


def add(stream, size: int, group: str, filename: str, basis: str, note: str = "", shows: str = "", root: Path | None = None, now: dt.datetime | None = None) -> dict:
    """Save one file from the browser. `group` is the set it belongs to, `shows` says what is seen in it: the script writer picks clips by these words."""
    import platforms

    note = check(basis, note)
    now = now or dt.datetime.now(dt.timezone.utc)
    name, ext = slug(group), Path(str(filename)).suffix.lower()
    if not name:
        raise ValueError("give this set of clips a name")
    if ext not in VIDEOS | PICTURES:
        raise ValueError("choose a video (mp4, mov, webm, mkv) or a picture (jpg, png, webp)")
    if not 0 < size <= MAX_BYTES:
        raise ValueError("choose a file of up to 4 GB")
    root = root or mediaagent.LIBRARY
    folder = root / f"my-{name}"
    if folder.is_symlink():
        raise ValueError("that name cannot be used")
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < size + SPARE:
        raise ValueError("there is not enough free disk space for this file")
    part, digest, left = folder / f".part{ext}", hashlib.sha256(), size
    try:
        with part.open("wb") as f:
            while left:
                chunk = stream.read(min(1 << 20, left))
                if not chunk:
                    raise ValueError("the upload stopped before the end")
                f.write(chunk)
                digest.update(chunk)
                left -= len(chunk)
        if not _reads(part, platforms.probe):
            raise ValueError("the studio cannot read this file")
        man = _manifest(folder) or {"task": " ".join(str(group).split())[:80], "made_at": "", "mine": True, "items": []}
        same = next((i for i in man["items"] if i.get("sha256") == digest.hexdigest()), None)
        shows = " ".join(str(shows or "").split())[:140] or Path(str(filename)).stem.replace("_", " ").replace("-", " ").strip()[:140]
        file = same["file"] if same else _free_name(folder, slug(shows) or "clip", ext)
        item = {"file": file, "title": shows, "page": note if basis == "free" else "", "licence": LICENCES[basis], "basis": basis, "note": note,
                "credit": f"{shows}: {note}" if basis in ("permission", "free") else "", "sha256": digest.hexdigest(), "added": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
        part.replace(folder / file)
        man["items"] = [i for i in man["items"] if i is not same] + [item]
        man["made_at"] = item["added"]
        tmp = folder / ".manifest.part"
        tmp.write_text(json.dumps(man, indent=2, ensure_ascii=False))
        tmp.replace(folder / "manifest.json")
        return {"set": folder.name, "file": file, "count": len(man["items"])}
    finally:
        part.unlink(missing_ok=True)
        if not any(folder.iterdir()):
            folder.rmdir()


def _reads(path: Path, probe) -> bool:
    if path.suffix in PICTURES:
        from PIL import Image

        try:
            with Image.open(path) as im:
                im.verify()
            return True
        except Exception:
            return False
    return bool((probe(path) or {}).get("seconds"))


def _free_name(folder: Path, stem: str, ext: str) -> str:
    n, name = 1, f"{stem}{ext}"
    while (folder / name).exists():
        n += 1
        name = f"{stem}-{n}{ext}"
    return name


def _manifest(folder: Path) -> dict | None:
    import libraryview

    return libraryview._manifest(folder)


def clips(sets: list[str], root: Path | None = None) -> list[dict]:
    """Every usable file of these library folders, the owner's sets and downloaded ones alike: {path, title, basis, credit, kind}."""
    import libraryview

    root, out = root or mediaagent.LIBRARY, []
    for name in dict.fromkeys(sets):
        man = _manifest(root / name) if libraryview.FOLDER.fullmatch(name) and not (root / name).is_symlink() else None
        if not man:
            raise ValueError(f"there is no set of clips called {name}")
        for i in man["items"]:
            p = libraryview.file_path(name, str(i.get("file", "")), root)
            basis = i.get("basis") if man.get("mine") else "library"  # a downloaded file's licence was checked by mediaagent.py when it was saved
            if p and p.suffix.lower() in VIDEOS | PICTURES and (basis == "library" or basis in BASES):
                out.append({"path": p, "title": str(i.get("title") or p.stem), "basis": basis, "credit": str(i.get("credit") or ""), "kind": "video" if p.suffix.lower() in VIDEOS else "picture"})
    return out
