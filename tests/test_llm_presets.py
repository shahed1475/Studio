import json

import llm


def test_shipped_presets_fill_valid_settings():
    presets = llm.extra_presets()
    assert {p["id"] for p in presets} >= {"zai", "huggingface", "freellmapi"}
    for p in presets:
        ok, _why = llm.extra_url_ok(p["url"], p["local"]) if p["local"] else (p["url"].startswith("https://"), "")
        assert ok, p
        assert not llm.judge_names_problem(llm._extra_models_of(p["script"]), llm._extra_models_of(p["review"])), p


def test_a_bad_preset_is_dropped(tmp_path, monkeypatch):
    f = tmp_path / "llm_presets.json"
    f.write_text(json.dumps({"presets": [{"id": "x", "url": "http://evil.example/v1", "script": "a"},
                                         {"id": "y", "url": "https://ok.example/v1", "script": "good-model, bad model!", "review": ""}]}))
    monkeypatch.setattr(llm, "PRESETS_FILE", f)
    out = llm.extra_presets()
    assert [p["id"] for p in out] == ["y"] and out[0]["script"] == "good-model"


def test_a_missing_file_gives_no_presets(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "PRESETS_FILE", tmp_path / "none.json")
    assert llm.extra_presets() == []
