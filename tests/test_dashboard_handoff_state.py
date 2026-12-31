import json

import config
import dashboard


def test_a_handed_off_video_counts_as_handed_off(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUT", tmp_path)
    for slug, extra in (("a", {"approved": True}), ("b", {"approved": True, "exported_at": "2026-12-31T10:00:00Z"}), ("c", {})):
        (tmp_path / slug).mkdir()
        (tmp_path / slug / "meta.json").write_text(json.dumps({"title": slug, **extra}))
    states = {v["slug"]: v["state"] for v in dashboard.videos()}
    assert states == {"a": "approved", "b": "uploaded", "c": "needs review"}  # "uploaded" is the state's old name; the page shows it as Handed off
