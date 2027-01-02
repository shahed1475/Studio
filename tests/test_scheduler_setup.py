"""The one-command scheduler (deploy/scheduler.sh): nothing is started here."""
import os
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
DEPLOY = Path(__file__).resolve().parent.parent / "deploy"


def run(tmp_path, *args, **env):
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    for name in ("docker", "curl"):
        (fake / name).write_text("#!/bin/sh\nexit 0\n")
        (fake / name).chmod(0o755)
    return subprocess.run(["bash", str(DEPLOY / "scheduler.sh"), *args], capture_output=True, text=True, timeout=30,
                          env={**os.environ, "HOME": str(tmp_path), "PATH": f"{fake}:{os.environ['PATH']}", **env})


def test_it_makes_its_own_passwords_once_and_keeps_them(tmp_path):
    assert run(tmp_path).returncode == 0
    env = tmp_path / "postiz" / ".env"
    first = env.read_text()
    values = dict(l.split("=", 1) for l in first.splitlines())
    assert len(values["JWT_SECRET"]) == 64 and len(values["DB_PASSWORD"]) == 48 and env.stat().st_mode & 0o077 == 0
    (tmp_path / "postiz" / "accounts.env").write_text("YOUTUBE_CLIENT_ID=mine\n")
    assert run(tmp_path, "start").returncode == 0
    assert env.read_text() == first and "mine" in (tmp_path / "postiz" / "accounts.env").read_text()
    assert run(tmp_path, "close").returncode == 0 and "DISABLE_REGISTRATION=true" in env.read_text()


def test_it_never_touches_a_folder_it_did_not_make(tmp_path):
    (tmp_path / "postiz").mkdir()
    (tmp_path / "postiz" / "mine.txt").write_text("x")
    r = run(tmp_path)
    assert r.returncode == 2 and "Nothing was changed" in r.stdout and [p.name for p in (tmp_path / "postiz").iterdir()] == ["mine.txt"]


def test_it_listens_on_this_pc_only():
    d = yaml.safe_load((DEPLOY / "scheduler-compose.yml").read_text())
    ports = [str(p) for s in d["services"].values() for p in s.get("ports", [])]
    assert ports and all(p.startswith("127.0.0.1:") for p in ports)
    assert all(":latest" not in s["image"] for s in d["services"].values())
