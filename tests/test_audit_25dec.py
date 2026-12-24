"""Full check of 25 Dec 2026: unchecked or wrong pictures were approved, a rejected provider key went unnoticed, public videos on hold could be told
again, and a reworded policy sentence stopped all uploads. No network: every model and service here is faked."""
import agentlog
import fixer
import pytest
import reviewer
import scriptgen
import scriptreview
import datetime as dt
import json

import autopilot
import config
import doctor
import duplicates
import footage
import llm
import policyclass
import videoinspect

NOW = dt.datetime(2026, 12, 25, 12, 0, tzinfo=dt.timezone.utc)
UNREAD = [{"name": "visual_review", "ok": False, "severity": "warn", "detail": "could not run: HTTPError: 429"}]
FINE = [{"name": "pictures_fit_story", "ok": True, "severity": "warn", "detail": "ok"}, {"name": "captions_readable", "ok": True, "severity": "warn", "detail": "fine"}]


def record(tmp_path, monkeypatch, **meta):
    monkeypatch.setattr(config, "OUT", tmp_path)
    (tmp_path / "v").mkdir(exist_ok=True)
    (tmp_path / "v" / "meta.json").write_text(json.dumps({"review": {"verdict": "pass", "checks": []}, **meta}))
    return lambda: json.loads((tmp_path / "v" / "meta.json").read_text())


# ---- 1. a picture check that did not run never approves ----
def test_a_video_is_not_approved_while_its_pictures_have_not_been_read(tmp_path, monkeypatch):
    read = record(tmp_path, monkeypatch)
    monkeypatch.setattr(videoinspect, "visual_review", lambda folder: UNREAD)
    autopilot._approve("v")
    assert not read().get("approved") and read()["review"]["verdict"] == "pass"  # it waits; it is not failed
    calls = []
    monkeypatch.setattr(videoinspect, "visual_review", lambda folder: calls.append(1) or FINE)
    autopilot._approve("v")
    assert not calls and not read().get("approved")  # just tried: not asked again for a while
    stale = read()
    stale["visual_check"]["at"] = "2026-01-01T00:00:00Z"
    (tmp_path / "v" / "meta.json").write_text(json.dumps(stale))
    monkeypatch.setattr(autopilot, "listened", lambda slug: None)
    autopilot._approve("v")
    assert calls and read()["approved"] is True


def state(*videos):
    return {"videos": list(videos), "busy": False, "uploads_today": 0, "connected": True, "queue_len": 9, "news_pending": 0, "spend_ok": True}


def vid(slug, **kw):
    return {"slug": slug, "format": "short", "source": None, "approved": True, "approved_by": "reviewer-agent", "hold": False, "video_id": None, "publish_at": None,
            "verdict": "pass", "fails": 0, "prelaunch_ok": False, **kw}


def test_an_approved_video_whose_pictures_were_never_read_is_read_before_it_gets_a_slot():
    cfg = {**autopilot.DEFAULTS, "enabled": True, "make_videos": False}
    got = [(a["do"], a["slug"]) for a in autopilot.plan_actions(state(vid("u", pictures_unchecked=True), vid("c")), cfg, NOW)]
    assert ("approve", "u") in got and ("schedule", "u") not in got and ("schedule", "c") in got
    paused = [(a["do"], a["slug"]) for a in autopilot.plan_actions(state(vid("u", pictures_unchecked=True)), {**cfg, "pause_scheduling": True}, NOW)]
    assert paused == [("approve", "u")]  # checked while scheduling is off, so it is ready when the owner turns it on


def test_the_state_marks_an_agent_approval_without_a_picture_reading(tmp_path, monkeypatch):
    for name, meta in {"never": {}, "failed": {"visual_check": {"ran": False, "ok": False}}, "read": {"visual_check": {"ran": True, "ok": True}},
                       "bad": {"visual_check": {"ran": True, "ok": False}}, "owner": {"approved_by": "you"}}.items():
        d = tmp_path / name
        d.mkdir()
        (d / "meta.json").write_text(json.dumps({"review": {"verdict": "pass", "checks": []}, "approved": True, "approved_by": "reviewer-agent", **meta}))
    monkeypatch.setattr(config, "OUT", tmp_path)
    got = {v["slug"]: v["pictures_unchecked"] for v in autopilot.build_state(NOW, dict(autopilot.DEFAULTS))["videos"]}
    assert got == {"never": True, "failed": True, "read": False, "bad": True, "owner": False}


# ---- 1b. Gemini reads the frames when the OpenRouter vision model cannot ----
def test_gemini_reads_the_frames_when_the_first_vision_model_fails(tmp_path, monkeypatch):
    frame = tmp_path / "f.jpg"
    frame.write_bytes(b"x")
    monkeypatch.setattr(videoinspect, "pick_vision_model", lambda cfg, mods: ("some/free-vision:free", "test"))
    monkeypatch.setattr(videoinspect, "model_modalities", lambda **kw: {})
    monkeypatch.setattr(llm, "gemini_key", lambda: "test-key")
    monkeypatch.setattr(llm, "gemini_models", lambda: ["gemini:gemini-9-flash"])
    spent = []
    monkeypatch.setattr(llm, "record", lambda now, role, model, tin, tout, usd, cached=0: spent.append((model, usd)))
    asked = []

    def post(payload, key):
        asked.append(payload["model"])
        if not payload["model"].startswith("gemini:"):
            raise RuntimeError("429 Too Many Requests")
        return {"choices": [{"message": {"content": '{"picture_issues": [], "caption_issues": [], "repeated_visuals": false}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5}}

    model, analysis, errors = videoinspect.read_frames([{"t": 1.0, "file": str(frame), "reason": "even"}], {}, None, {}, "", NOW, post)
    assert model == "gemini:gemini-9-flash" and analysis["picture_issues"] == [] and asked == ["some/free-vision:free", "gemini:gemini-9-flash"]
    assert errors and spent == [("gemini:gemini-9-flash", 0.0)]  # the free tier costs nothing and is not charged as an unknown paid model


# ---- 2. a picture judge that cannot answer lets nothing new through ----
def test_a_judge_that_cannot_answer_keeps_only_what_was_approved_before(tmp_path, monkeypatch):
    monkeypatch.setattr(footage, "JUDGE_CACHE", tmp_path / "judge.json")
    footage.cached_judge("ship", lambda titles: ["brigantine"])(["brigantine", "racehorse"])

    def down(titles):
        raise RuntimeError("429")

    judge = footage.cached_judge("ship", down)
    judge(["brigantine", "racehorse", "statue"])
    assert judge.failed and judge.approved == ["brigantine"]
    ok = footage.cached_judge("ship", lambda titles: titles)
    ok(["new"])
    assert not ok.failed


def test_the_finder_draws_instead_of_taking_unjudged_pictures(tmp_path, monkeypatch):
    from test_realmedia import finder, item

    monkeypatch.setattr(config, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(footage, "JUDGE_CACHE", tmp_path / "judge.json")

    def down(titles):
        raise RuntimeError("429")

    table = {"commons": [item("commons", "Antikythera Thoroughbred", "Public domain", 1)]}
    f, _ = finder(tmp_path, table, judge=footage.cached_judge("The Antikythera Mechanism", down))
    assert f("gear wheel") == [] and f.problems  # named after the subject, never judged: not taken


# ---- 3. the doctor reports a key the owner's provider refuses ----
class Reply:
    def __init__(self, code):
        self.status_code = code


def test_the_doctor_tells_a_refused_key_from_a_provider_that_answers(monkeypatch):
    seen = []
    get = lambda url, **kw: seen.append(kw.get("headers")) or Reply(401)
    assert doctor.provider_refuses_key("http://127.0.0.1:9/v1", "secret", get=get) and seen == [{"Authorization": "Bearer secret"}]
    assert not doctor.provider_refuses_key("http://127.0.0.1:9/v1", "secret", get=lambda url, **kw: Reply(200))
    monkeypatch.setattr(llm, "extra_cfg", lambda: {"url": "http://127.0.0.1:9/v1", "key": "secret"})
    got = {n["need"]: n for n in doctor.needs(200, NOW, reach=lambda url: True, refuses=lambda url, key: True)}
    assert "own model provider key refused" in got and "secret" not in json.dumps(got)
    assert "own model provider key refused" not in {n["need"] for n in doctor.needs(200, NOW, reach=lambda url: True, refuses=lambda url, key: False)}


# ---- 4. a story that is public is not told again ----
def channel(tmp_path, *videos):
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data" / "channel_videos.json").write_text(json.dumps({"videos": list(videos)}))
    (tmp_path / "output").mkdir(exist_ok=True)
    return tmp_path / "output"


def test_a_public_video_counts_even_when_its_record_is_on_hold_or_missing(tmp_path):
    out = channel(tmp_path, {"id": "AAA", "title": "The Voynich Manuscript", "public": True, "format": "doc", "publishedAt": "2026-10-01T00:00:00Z"},
                  {"id": "BBB", "title": "The Silla Tomb", "public": True, "format": "doc", "publishedAt": "2026-10-02T00:00:00Z"},
                  {"id": "CCC", "title": "Hong Gildong", "public": False, "format": "doc", "publishedAt": ""})
    d = out / "doc-voynich"
    d.mkdir()
    (d / "meta.json").write_text(json.dumps({"topic": "Voynich Manuscript", "format": "doc", "video_id": "AAA", "hold": True}))
    assert duplicates.topic_conflict("Voynich Manuscript", "doc", out)
    assert duplicates.topic_conflict("Silla Tomb", "doc", out)
    assert not duplicates.topic_conflict("Hong Gildong", "doc", out)  # private on the channel and unknown locally: it blocks nothing
    assert [r["slug"] for r in duplicates.catalogue(out)].count("doc-voynich") == 1 and len(duplicates.catalogue(out)) == 2


def test_the_channel_snapshot_records_what_is_public_and_its_format(tmp_path):
    import channelsync

    vids = [{"id": "AAA", "title": "A", "privacyStatus": "public", "publishedAt": "p", "duration_seconds": 45},
            {"id": "BBB", "title": "B", "privacyStatus": "private", "publishedAt": "", "duration_seconds": 1200}]
    channelsync.save_snapshot(tmp_path / "channel_videos.json", vids)
    got = json.loads((tmp_path / "channel_videos.json").read_text())["videos"]
    assert [(v["id"], v["public"], v["format"]) for v in got] == [("AAA", True, "short"), ("BBB", False, "doc")]
    assert channelsync.seconds("PT1H2M3S") == 3723 and channelsync.seconds("PT45S") == 45 and channelsync.seconds("") == 0


# ---- 5. a reworded policy sentence does not stop uploads ----
OLD = "If your monetization agreement with YouTube is terminated, you still can request your YouTube Analytics data for a period of time."


def change(added, removed):
    return {"page": "Monetization policies", "url": "u", "at": "2026-12-23", "added": added, "removed": removed}


def test_a_near_copy_of_a_removed_sentence_is_not_a_new_strong_rule():
    k = policyclass.classify(change([OLD.replace("Analytics", "Insights")], [OLD]))
    assert k["severity"] != "high"


def test_a_change_of_meaning_is_still_high():
    for new in (OLD.replace("you still can", "you still cannot"), OLD.replace("for a period of time", "for 30 days"),
                "Channels that repeatedly upload reused content will be terminated."):
        assert policyclass.classify(change([new], [OLD]))["severity"] == "high", new
    old = "Videos must disclose altered content in the description of the video before upload."
    assert policyclass.classify(change([old.replace("Videos", "All videos")], [old]))["severity"] == "high"


# ---- the studio's own corner mark is not a defect (found by the first live reading, 25 Dec 2026) ----
def test_our_own_corner_mark_is_not_counted_as_a_watermark(tmp_path, monkeypatch):
    logo = [{"t": 0, "kind": "wrong", "issue": "Persistent 'G' logo watermark in the bottom-left corner across sampled frames."},
            {"t": 5, "kind": "wrong", "issue": "A channel logo watermark appears in the upper-left corner."},
            {"t": 9, "kind": "wrong", "issue": "A stock photo watermark runs across the middle of the picture."}]
    monkeypatch.setattr(videoinspect, "inspect_source", lambda *a, **k: {"analysis": {"picture_issues": logo}, "errors": [], "coverage": {}})
    monkeypatch.setattr(videoinspect, "sample_frames", lambda s: 10)
    monkeypatch.setattr(videoinspect, "_video_seconds", lambda p: 60)
    d = tmp_path / "v"
    d.mkdir()
    times = lambda: next(r for r in videoinspect.visual_review(d) if r["name"] == "pictures_fit_story")["times"]
    (d / "meta.json").write_text(json.dumps({"brand_mark_shown": {"corner": "bottom left"}}))
    assert times() == [5, 9]  # only the mark where we put it
    (d / "meta.json").write_text(json.dumps({"brand_mark_shown": {"corner": "top left"}}))
    assert times() == [0, 9]
    (d / "meta.json").write_text("{}")
    assert times() == [0, 5, 9]  # no mark of ours: every watermark counts


# ---- research notes read aloud (the Roanoke film, 25 Dec 2026) ----
NOTES = ["The source mentions Virginia Dare's birth but does not describe any commemorative coin honoring her.",
         "The source notes Verazzano's isthmus within Raleigh's claim but gives no details of his 1524 voyage.",
         "The source says Raleigh was awarded southern lands after Gilbert's death but does not specify a 1584 charter.",
         "The supplied text does not mention a 1584 expedition sighting Cape Fear or Port Ferdinando.",
         "The source describes Secotan interactions but does not name Granganimeo or mention two natives returning with the English.",
         "The source names Manteo and Towaye but not Wanchese or Harriot, and does not mention Elizabeth proclaiming Virginia."]
STORY = ["He relied on an earlier Greek source, and that source is now lost.", "Our sources offer three explanations, yet no single answer.",
         "So the sources disagree: a sandstorm in Herodotus, or an ambush.", "It uses only what its sources say, and where the sources are unsure, it says so.",
         "I won't invent details about it, because my sources say very little.", "But that phrase could mean a speaker of Syriac, so even his source is uncertain.",
         "Ingram's 1894 book remains a primary source for the legend.", "A theme, one source says, that originates in the story of Epimenides.",
         "A 1955 article says a researcher discovered the earliest version.", "Wearing the number 7 became an extra source of motivation for him."]


def test_a_narrated_research_note_is_recognised_and_ordinary_narration_is_not():
    assert [t for t in NOTES if not scriptgen.research_note(t)] == []
    assert [t for t in STORY if scriptgen.research_note(t)] == []


def test_the_script_gate_and_the_reviewer_block_narrated_research_notes():
    meta = {"format": "doc", "lines": [{"text": STORY[0]}, {"text": NOTES[3]}]}
    row = next(r for r in scriptreview.rows(meta) if r["name"] == "no_research_notes")
    assert not row["ok"] and row["severity"] == "block" and row["lines"] == [1]
    from test_reviewer import GOOD_PROBE as probe
    row = next(r for r in reviewer.rule_checks(meta, probe, [], 1000) if r["name"] == "no_research_notes")
    assert not row["ok"] and row["severity"] == "block"
    meta["lines"] = [{"text": t} for t in STORY]
    assert next(r for r in scriptreview.rows(meta) if r["name"] == "no_research_notes")["ok"]


# ---- the repair copies a film before it renders over it (project rule; 25 Dec 2026 the copy was made by hand) ----
def _broken(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUT", tmp_path / "output")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(agentlog, "FILE", tmp_path / "events.jsonl")
    monkeypatch.setattr(agentlog.subprocess, "run", lambda *a, **k: None)
    d = tmp_path / "output" / "v"
    (d / "work").mkdir(parents=True)
    (d / "work" / "line00.mp3").write_bytes(b"voice")
    (d / "video.mp4").write_bytes(b"old film")
    meta = {"topic": "T", "format": "doc", "title": "A Title: With Capitals", "description": "d" * 100, "tags": [], "grounded": True,
            "lines": [{"text": "Chapter 1: the story begins at the old harbour of the town."}], "chapters": [],
            "review": {"verdict": "fail", "checks": [{"name": "script_labels", "ok": False, "severity": "block", "detail": "x"}]}}
    (d / "meta.json").write_text(json.dumps(meta))
    monkeypatch.setattr(reviewer, "review", lambda folder, *a, **k: {"verdict": "pass", "checks": []})
    return d, meta


def test_the_fixer_keeps_a_copy_of_the_film_and_its_record_before_rendering_over_it(tmp_path, monkeypatch):
    d, meta = _broken(tmp_path, monkeypatch)
    fixer.fix("v", rerender=lambda slug: (d / "video.mp4").write_bytes(b"new film"))
    [copy] = (tmp_path / "output_old" / "before-rerender").iterdir()
    assert (copy / "video.mp4").read_bytes() == b"old film"
    assert json.loads((copy / "meta.json").read_text()) == meta  # as it was, not as the repair changed it
    assert not (copy / "work").exists()


def test_a_film_that_cannot_be_copied_is_not_rendered_over(tmp_path, monkeypatch):
    d, meta = _broken(tmp_path, monkeypatch)
    (tmp_path / "output_old").write_text("a file where the folder should be")
    with pytest.raises(OSError):
        fixer.fix("v", rerender=lambda slug: (d / "video.mp4").write_bytes(b"new film"))
    assert (d / "video.mp4").read_bytes() == b"old film" and json.loads((d / "meta.json").read_text()) == meta


def test_the_fact_repair_cannot_write_a_research_note_into_the_narration():
    """Roanoke: the script was clean before the repair; the repair's rewrite said what "the source" did not mention."""
    meta = {"lines": [{"text": "Raleigh was given a patent to settle the land in the west in that spring."},
                      {"text": "Two ships sighted the coast in July and the captains went ashore to claim it."}]}
    edits = {"edits": [{"index": 0, "text": "The source says Raleigh was awarded southern lands but does not specify a charter for them."},
                       {"index": 1, "text": "Two ships reached the coast, and their captains went ashore to claim the land."}]}
    assert fixer.rewrite_lines(meta, "Raleigh was given a patent.", ["problem"], chat=lambda *a: edits) == 1
    assert meta["lines"][0]["text"].startswith("Raleigh was given") and "captains went ashore to claim the land" in meta["lines"][1]["text"]
