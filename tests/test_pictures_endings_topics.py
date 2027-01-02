"""Pictures that know their year, endings of their own, and topics that are never lost (2 Jan 2027, the Mothman Short and the missing Roanoke film)."""
import datetime as dt
import json

import pytest

import agentlog
import aiart
import autopilot
import blenderscenes
import clipper
import config
import run
import scene_era
import scriptgen
import topicqueue

NOW = dt.datetime(2027, 1, 2, 20, tzinfo=dt.timezone.utc)
MOTHMAN = [{"text": "What did two couples see near Point Pleasant in 1966?"}, {"text": "Roger and Linda drove past the TNT area."},
           {"text": "John Keel tied it to the Silver Bridge collapse in his 1975 book."}]


@pytest.mark.parametrize("text, want", [
    ("They met in 1966.", [1966]), ("On November 15, 1966 they drove.", [1966]), ("In the 1960s it was quiet.", [1960]), ("An army left in 524 BC.", [-524]),
    ("Rome fell in AD 476.", [476]), ("An army of 1500 men marched.", []), ("He paid for 1,200 ships.", []), ("Fifty thousand soldiers.", []), ("It was buried in 1551 and found in 1790.", [1551, 1790]),
])
def test_years_are_read_from_the_words_and_amounts_are_not_years(text, want):
    assert scene_era.years(text) == want


def test_a_line_without_a_year_is_drawn_in_the_storys_year():
    assert scene_era.year_for(MOTHMAN[1]["text"], MOTHMAN) == 1966
    assert scene_era.year_for("He left his tent.", [{"text": "No year here."}]) is None and scene_era.sentence(None) == ""
    assert "524 BC" in scene_era.sentence(-524)


def test_the_picture_prompt_names_the_year_and_asks_for_what_the_line_says():
    p = aiart.prompt_for(MOTHMAN[0]["text"], "Point Pleasant", "The Mothman", True, "photo", lines=MOTHMAN)
    assert "The year is 1966" in p and "same number and kind of people" in p and "no electric light" not in p and "no text" in p.lower()
    assert not any(s in p for s in aiart.SHOTS_WITHOUT_PEOPLE)
    old = aiart.prompt_for("An army left in 524 BC.", "desert", "Cambyses", True, "photo", lines=[])
    assert "no electric light" in old and "524 BC" in old
    assert len(p) < 1900  # freeart sends no more than this


def test_a_people_line_never_gets_an_empty_shot():
    for i in range(40):
        line = f"The sheriff spoke to witness number {i}."
        assert not any(s in aiart.prompt_for(line, "office", "T", True, "photo", lines=[]) for s in aiart.SHOTS_WITHOUT_PEOPLE)


def test_a_spent_day_uses_the_picture_the_old_prompt_drew(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE", tmp_path)
    monkeypatch.setattr(aiart, "_draw", lambda *a, **k: None)
    assert aiart.generate("A line.", "a room", "T", lines=[]) is None
    old = aiart._dest(aiart.prompt_for("A line.", "a room", "T", False))
    old.parent.mkdir(parents=True)
    old.write_bytes(b"x")
    assert aiart.generate("A line.", "a room", "T", lines=[])[0] == old


def test_the_globe_never_covers_a_line_that_tells_an_event(monkeypatch):
    monkeypatch.setattr(blenderscenes, "place_candidates", lambda d: [("Silver Bridge", (38.8, -82.1))])
    globes = lambda lines: [p["line"] for p in blenderscenes.plan({"lines": lines}, "short") if p["kind"] == "globe"]
    assert globes(MOTHMAN) == []
    assert globes([*MOTHMAN, {"text": "The Silver Bridge crossed the Ohio River."}]) == [3]


@pytest.mark.parametrize("last", ["Subscribe for the next story.", "Subscribe for more stories.", "Subscribe!", "Subscribe if the red eyes follow you home tonight."])
def test_a_bare_or_used_ending_is_replaced(last):
    lines, changed = clipper.own_ending([{"text": "A."}, {"text": last, "visual": "v"}], "The Mothman", ["Subscribe if the red eyes follow you home tonight."])
    assert changed and lines[-1]["text"] != last and "subscribe" in lines[-1]["text"].lower() and lines[-1]["visual"] == "v"


def test_an_ending_of_its_own_stays():
    lines = [{"text": "Two couples never forgot those eyes. Subscribe, and sit with us again."}]
    assert clipper.own_ending(lines, "The Mothman", ["The stone still keeps its secret. Subscribe for another."]) == (lines, False)


def test_the_writer_is_told_which_endings_are_used(monkeypatch):
    monkeypatch.setattr(clipper, "recent_endings", lambda exclude="", fmt="short": [f"Used {fmt} ending."])
    assert "Used doc ending." in scriptgen._endings_note("doc")
    monkeypatch.setattr(clipper, "recent_endings", lambda exclude="", fmt="short": [])
    assert scriptgen._endings_note("short") == ""


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "TOPICS_FILE", tmp_path / "topics.json")
    monkeypatch.setattr(agentlog, "FILE", tmp_path / "data" / "feed.jsonl")
    monkeypatch.setattr(run, "_draft_topic", lambda fmt: None)
    config.TOPICS_FILE.write_text(json.dumps(["Roanoke", "Mothman"]))
    return tmp_path


def feed():
    return [json.loads(l) for l in agentlog.FILE.read_text().splitlines()] if agentlog.FILE.exists() else []


def test_a_topic_whose_script_never_finished_comes_back_and_is_dropped_after_two_tries(studio, monkeypatch):
    monkeypatch.setattr(run, "_pick_topic", lambda fmt: topicqueue.pop_first())
    assert run._best_topic("doc") == "Roanoke" and topicqueue.items() == ["Mothman"] and topicqueue.working_on("doc") == "Roanoke"
    assert run._best_topic("doc") == "Mothman" and topicqueue.items() == ["Roanoke"]  # the run was cut: Roanoke is back, at the end
    assert run._best_topic("doc") == "Roanoke" and run._best_topic("doc") == "Mothman" and topicqueue.items() == []
    assert [e["title"] for e in feed()] == ["Put back a topic: Roanoke", "Put back a topic: Mothman", "Gave up on a topic: Roanoke"]


def test_a_topic_waiting_for_a_judge_is_not_counted_as_failed(studio, monkeypatch):
    topicqueue.set_working("doc", "Roanoke")
    monkeypatch.setattr(run, "_draft_topic", lambda fmt: "Roanoke")
    monkeypatch.setattr(run, "_pick_topic", lambda fmt: "Roanoke")
    assert run._best_topic("doc") == "Roanoke" and feed() == [] and not (studio / "data" / "topic_fails.json").exists()


def test_a_failed_make_is_said_once_in_the_feed(studio):
    topicqueue.set_working("doc", "Roanoke")
    for _ in range(3):
        autopilot._tell_make_failed("make", SystemExit("could not generate a documentary script that passed its checks"), NOW)
    assert len(feed()) == 1 and feed()[0]["kind"] == "error" and "Roanoke" in feed()[0]["title"] and "passed its checks" in feed()[0]["detail"]
    autopilot._tell_make_failed("make", SystemExit("the written draft is saved and waits for a free judge"), NOW)
    assert feed()[1]["kind"] == "info"
