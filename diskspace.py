"""What takes room on this computer, and an owner-run clean-up (`python run.py space`, then `python run.py space --clean`).

Only three places are ever emptied, and only files older than the age given (14 days by default):
- output_old/   videos the fixer set aside (rejected or replaced); the live videos in output/ are never touched
- cache/        downloaded pictures, footage and voice clips the studio can fetch or make again
- handoff/      packages already handed to the scheduler (their video is a copy of the one in output/)
Nothing runs this by itself: the owner chooses when, and a dry run (the default) only lists what would go."""
import os
import shutil
import time
from pathlib import Path

import config

DEFAULT_DAYS = 14
PLACES = {  # folder: why it is safe to empty
    "output_old": "videos set aside by the fixer (rejected or replaced)",
    "cache": "downloads and clips the studio can fetch or make again",
    "handoff": "packages already handed to your scheduler (copies of videos in output/)",
}
LISTED_ONLY = ("output", "library", "films", "data", "logs", "backups")  # shown for their size, never emptied here


def _entries(folder: Path):
    """Top-level items of a folder with their size in bytes and the newest change time inside them."""
    if not folder.is_dir():
        return
    for item in sorted(folder.iterdir()):
        if item.is_symlink():
            continue
        size, newest = 0, 0.0
        if item.is_dir():
            for root, _dirs, files in os.walk(item):
                for f in files:
                    p = Path(root) / f
                    if not p.is_symlink():
                        st = p.stat()
                        size += st.st_size
                        newest = max(newest, st.st_mtime)
            newest = newest or item.stat().st_mtime  # an empty folder counts by its own date
        else:
            size, newest = item.stat().st_size, item.stat().st_mtime
        yield item, size, newest


def _items(root: Path, name: str):
    """The things a clean-up may remove: each item of output_old/ and cache/, and each package (handoff/<channel>/<package>/) of handoff/."""
    if name != "handoff":
        yield from _entries(root / name)
        return
    for channel in sorted((root / name).iterdir()) if (root / name).is_dir() else []:
        if channel.is_dir() and not channel.is_symlink():
            yield from _entries(channel)


def _allowed(root: Path, p: Path) -> bool:
    """Only an item _items() can list: a direct item of output_old/ or cache/, or a package two levels inside handoff/."""
    try:
        parts = p.relative_to(root).parts
    except ValueError:
        return False
    return (len(parts) == 2 and parts[0] in ("output_old", "cache")) or (len(parts) == 3 and parts[0] == "handoff")


def _size(folder: Path) -> int:
    return sum(s for _i, s, _t in _entries(folder))


def report(root: Path | None = None, days: int = DEFAULT_DAYS, now: float | None = None) -> dict:
    """Size of every studio folder, and what a clean-up of the given age would remove."""
    root = root or config.ROOT
    cutoff = (now or time.time()) - days * 86400
    places, removable = [], []
    for name, why in PLACES.items():
        rows = list(_items(root, name))
        old = [(i, s) for i, s, t in rows if t < cutoff]
        removable += old
        places.append({"folder": name, "bytes": sum(s for _i, s, _t in rows), "old_bytes": sum(s for _i, s in old), "old_items": len(old), "why": why})
    for name in LISTED_ONLY:
        places.append({"folder": name, "bytes": _size(root / name), "old_bytes": 0, "old_items": 0, "why": "kept"})
    free = shutil.disk_usage(root).free
    return {"days": days, "places": places, "removable": [str(i.relative_to(root)) for i, _s in removable],
            "removable_bytes": sum(s for _i, s in removable), "free_bytes": free}


def clean(root: Path | None = None, days: int = DEFAULT_DAYS, now: float | None = None) -> dict:
    """Delete what report() lists as removable. Returns what went and the room it freed."""
    root = root or config.ROOT
    r = report(root, days, now)
    gone = []
    for rel in r["removable"]:
        p = root / rel
        if not _allowed(root, p) or p.is_symlink():  # only what report() can list, never anything else
            continue
        shutil.rmtree(p) if p.is_dir() else p.unlink()
        gone.append(rel)
    if gone and (root / "handoff").is_dir():
        import handoff

        handoff.write_index(root / "handoff")  # the scheduler's list must not name packages that are gone
    return {"removed": gone, "freed_bytes": r["removable_bytes"], "free_bytes": shutil.disk_usage(root).free}


def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"
