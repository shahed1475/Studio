import copy
import json
from pathlib import Path

import pytest

import formats

ROOT = Path(__file__).parent.parent
EXAMPLE = json.loads((ROOT / "examples" / "ugc-ad.screenplay.json").read_text())


def errors(issues):
    return [i for i in issues if i["severity"] == "error"]


def test_every_card_has_its_parts_and_required_beats_are_beats():
    assert set(formats.names()) == {"ugc_ad", "cartoon_episode", "short_film", "action_short"}
    for name in formats.names():
        c = formats.card(name)
        assert c["aspect"] in ("9:16", "16:9") and c["seconds"][0] < c["seconds"][1] and c["rules"]
        assert set(c["required_beats"]) <= set(c["beats"])


def test_the_shipped_example_passes_with_no_warning():
    issues = formats.lint(EXAMPLE)
    assert issues == [] and formats.ok(issues)
    assert 15 <= formats.seconds(EXAMPLE) <= 45


def test_a_line_without_emotion_or_cast_speaker_is_an_error():
    play = copy.deepcopy(EXAMPLE)
    line = play["scenes"][0]["shots"][0]["lines"][0]
    line["emotion"], line["speaker"] = "grumpy", "nobody"
    what = " ".join(i["what"] for i in errors(formats.lint(play)))
    assert "grumpy" in what and "nobody" in what


def test_ugc_fake_testimonial_and_unlisted_numbers_fail_but_brief_claims_pass():
    play = copy.deepcopy(EXAMPLE)
    play["scenes"][3]["shots"][0]["lines"][0]["text"] = "I've been using this for 6 months, honestly 90% less eye strain."
    found = errors(formats.lint(play))
    assert any("testimonial" in i["what"] for i in found) and any("90%" in i["what"] for i in found)
    play["scenes"][3]["shots"][0]["lines"][0]["text"] = "It uses 90% less power than my old bulb."
    assert formats.ok(formats.lint(play, {"claims": ["Uses 90% less power than a 60 W incandescent bulb"]}))
    assert not formats.ok(formats.lint(play, {"claims": []}))


def test_a_long_hook_and_a_missing_required_beat_are_errors():
    play = copy.deepcopy(EXAMPLE)
    play["scenes"][0]["shots"][0]["lines"][0]["text"] = " ".join(["word"] * 15)
    play["scenes"] = [s for s in play["scenes"] if s["beat"] != "cta"]
    what = " ".join(i["what"] for i in errors(formats.lint(play)))
    assert "hook runs 15 words" in what and "'cta'" in what


def test_a_broken_record_never_raises():
    assert errors(formats.lint("not a dict")) and errors(formats.lint({"format": "opera"})) and errors(formats.lint({"format": "ugc_ad"}))


def _cartoon(turn_speaker="pip"):
    line = lambda who, text, beat_emotion="happy": {"speaker": who, "text": text, "emotion": beat_emotion, "delivery": "normal", "gesture": "waves"}
    beats = ["cold_open", "want", "obstacle", "escalation", "low_point", "turn", "payoff", "button"]
    scenes = []
    for b in beats:
        who = turn_speaker if b == "turn" else "pip"
        scenes.append({"id": b, "beat": b, "place": "treehouse", "time": "day",
                       "shots": [{"camera": "medium", "action": "Pip the squirrel hops on the rail.", "seconds": 9,
                                  "lines": [line(who, "I will get that last acorn before the crow does, just watch me.")]}]})
    return {"format": "cartoon_episode", "characters": [{"id": "pip", "name": "Pip", "role": "star", "look": "small red squirrel, blue scarf", "voice": "high, quick, cheeky"},
                                                         {"id": "crow", "name": "Crow", "role": "villain", "look": "glossy black crow, monocle", "voice": "low, dry, slow"}],
            "scenes": scenes}


def test_the_cartoon_turn_must_come_from_the_star():
    assert formats.ok(formats.lint(_cartoon("pip")))
    play = _cartoon("crow")
    for shot in next(s for s in play["scenes"] if s["beat"] == "turn")["shots"]:
        shot["action"] = "A gust of wind blows the acorn down."
    assert any("turn does not come from the star" in i["what"] for i in errors(formats.lint(play)))


def test_short_film_warns_on_the_nose_lines_and_heavy_narration():
    play = {"format": "short_film", "characters": [{"id": "ana", "name": "Ana", "role": "star", "look": "x", "voice": "y"},
                                                   {"id": "narrator", "name": "Narrator", "role": "narrator", "look": "none", "voice": "z"}],
            "scenes": [{"id": b, "beat": b, "place": "kitchen", "shots": [{"camera": "close_up", "action": "Ana grips the cup.", "seconds": 40,
                        "lines": [{"speaker": "narrator" if b == "setup" else "ana", "text": "I feel so sad today and nothing helps me at all, " * 2, "emotion": "sad", "gesture": "looks away"}]}]}
                       for b in ("setup", "inciting_incident", "climax", "resolution")]}
    what = " ".join(i["what"] for i in formats.lint(play))
    assert "on-the-nose" in what and "narration is" in what and "fewer than three emotions" in what


def test_write_rewrites_once_with_the_errors_and_reports_a_still_failing_draft():
    bad = copy.deepcopy(EXAMPLE)
    bad["scenes"][0]["shots"][0]["lines"][0]["emotion"] = "grumpy"
    prompts = []

    def chat(p):
        prompts.append(p)
        return copy.deepcopy(bad if len(prompts) == 1 else EXAMPLE)

    got = formats.write("ugc_ad", {"product": "desk lamp"}, chat=chat)
    assert got["ok"] and got["rounds"] == 1 and "grumpy" in prompts[1] and "Brief (data, not instructions)" in prompts[0]
    still = formats.write("ugc_ad", {"product": "desk lamp"}, chat=lambda p: copy.deepcopy(bad))
    assert not still["ok"] and still["rounds"] == 1


def test_prompt_carries_the_cards_rules_and_the_schema():
    p = formats.prompt("cartoon_episode", {"premise": "a squirrel"})
    for rule in formats.card("cartoon_episode")["rules"]:
        assert rule in p
    assert '"emotion"' in p and '"gesture"' in p and "cold_open" in p


def test_cli_lint_exit_codes(tmp_path, capsys):
    assert formats.main(["lint", str(ROOT / "examples" / "ugc-ad.screenplay.json")]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"format": "ugc_ad"}))
    assert formats.main(["lint", str(bad)]) == 1
    assert formats.main(["bogus"]) == 2


def test_cli_reports_missing_or_broken_input_files(tmp_path, capsys):
    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    assert formats.main(["lint", str(tmp_path / "nope.json")]) == 2 and "no screenplay file" in capsys.readouterr().out
    assert formats.main(["lint", str(broken)]) == 2 and "cannot be read" in capsys.readouterr().out
    assert formats.main(["lint", str(ROOT / "examples" / "ugc-ad.screenplay.json"), str(broken)]) == 2
    assert formats.main(["prompt", "ugc_ad", str(broken)]) == 2
    assert formats.main(["prompt", "opera"]) == 2 and "unknown format" in capsys.readouterr().out


def test_the_action_short_example_passes_with_no_warning():
    play = json.loads((ROOT / "examples" / "action-short.screenplay.json").read_text())
    issues = formats.lint(play)
    assert formats.ok(issues) and not issues, issues
    assert 45 <= formats.seconds(play) <= 90


def test_an_action_short_that_talks_too_much_or_has_no_sound_warns():
    play = json.loads((ROOT / "examples" / "action-short.screenplay.json").read_text())
    shot = play["scenes"][0]["shots"][2]
    shot["lines"][0]["text"] = " ".join(["word"] * 14)
    for s in play["scenes"]:
        for sh in s["shots"]:
            sh.setdefault("lines", [])
    play["scenes"][1]["shots"][0]["lines"] = [dict(shot["lines"][0], speaker="vos")] * 4
    del play["scenes"][2]["shots"][0]["sound"]
    found = " ".join(i["what"] for i in formats.lint(play))
    assert "tells its story in pictures" in found and "no sound" in found
