import datetime as dt
import json

import agentbus
import agentlog
import agenteval
import escalate
import lessons
import playbook
import tracetriage
import unstick

NOW = agenteval.NOW


def test_every_behaviour_check_of_the_agents_passes():
    res = agenteval.run(write=False)
    assert res["failed"] == 0, [c for c in res["cases"] if not c["ok"]]
    assert res["passed"] >= 14


def test_each_playbook_is_complete_and_the_brief_is_capped_and_ordered():
    for a in agenteval.REQUIRED_AGENTS:
        assert playbook.problems(a) == [], a
    b = playbook.brief("seo", max_chars=400)
    assert b.startswith("Playbook of the seo agent") and len(b) <= 400
    assert playbook.model_role("guardian") == "review" and playbook.model_role("nobody") == "cheap"
    assert playbook.problems("nobody") == ["no playbook for nobody"]


def test_a_playbook_missing_a_section_or_with_a_bad_model_role_is_reported(tmp_path):
    (tmp_path / "x.md").write_text("model_role: gpt\n## Role\nr\n## Goal\ng\n")
    got = playbook.problems("x", tmp_path)
    assert any("model_role" in p for p in got) and any("When" in p for p in got)


def test_lessons_match_by_problem_shape_prefer_what_worked_and_prune_what_never_did():
    with agenteval.sandbox():
        lessons.record("fixer", "title_matches failed on video 12", "new_title", True, NOW)
        lessons.record("fixer", "description repair failed", "rewrite_description", False, NOW)
        for _ in range(3):
            lessons.record("fixer", "description repair failed", "rewrite_description", False, NOW)
        got = lessons.recall("fixer", "title_matches failed on video 99")
        assert got and got[0]["tried"] == "new_title"
        assert "worked 1x" in lessons.brief("fixer", "title_matches failed on video 7")
        assert "do not repeat" in lessons.brief("fixer", "description repair failed")
        assert lessons.recall("seo", "title_matches failed") == []  # another agent's notes are not used
        assert lessons.prune() == 1 and lessons.recall("fixer", "description repair failed") == []


def test_bus_task_lifecycle_and_owner_handoff():
    with agenteval.sandbox():
        t = agentbus.post("repair_video", "guardian", "autopilot", "s1", reason="r", now=NOW)
        assert [x["id"] for x in agentbus.open_for("autopilot")] == [t["id"]]
        agentbus.claim(t["id"], "autopilot", NOW)
        assert agentbus.open_for("autopilot") == [] and agentbus.summary()["working"] == 1
        assert agentbus.close_for("s1", "uploaded again", now=NOW) == 1
        o = agentbus.post("needs_owner", "fixer", "owner", "s2", now=NOW)
        agentbus.to_owner(o["id"], "tried two fixes", NOW)
        assert agentbus.summary() == {"open": 0, "working": 0, "done": 1, "failed": 0, "owner": 1}


def test_a_closed_bus_task_keeps_its_outcome_when_a_late_retry_moves_it_again():
    """A retry after a crash (or two workers on one task) once turned a done task into a failed one, which the triage agent would read
    as a problem that came back (found 19 Nov 2026)."""
    with agenteval.sandbox():
        t = agentbus.post("repair_video", "guardian", "autopilot", "s9", reason="r", now=NOW)
        agentbus.finish(t["id"], "repaired", True, NOW)
        again = agentbus.finish(t["id"], "a late retry", False, NOW)
        assert again["state"] == "done" and again["history"][-1].endswith("done: repaired")
        assert agentbus.summary()["failed"] == 0


def test_ladder_solves_by_a_remembered_fix_without_asking_a_model_and_learns_from_a_diagnosis():
    with agenteval.sandbox():
        lessons.record("fixer", "title keeps failing", "new_title", True, NOW)
        asked = []
        fixes = {"new_title": ("t", lambda: (True, "done")), "other": ("o", lambda: (True, "done"))}
        res = escalate.solve("fixer", "title keeps failing", "e", fixes, chat=lambda p, r: asked.append(r) or {}, now=NOW)
        assert res["solved"] and res["fix"] == "new_title" and asked == []
        seen = []
        res = escalate.solve("fixer", "a brand new problem", "e", fixes, chat=lambda p, r: seen.append((r, p)) or {"cause": "c", "fixes": ["other"]}, now=NOW)
        assert res["solved"] and res["fix"] == "other" and res["cause"] == "c"
        assert seen[0][0] == "review" and "Playbook of the fixer agent" in seen[0][1] and "untrusted" in seen[0][1] and "other: o" in seen[0][1]
        assert lessons.recall("fixer", "a brand new problem")[0]["tried"] == "other"


def test_a_second_role_gives_a_second_opinion_when_the_first_fix_fails():
    with agenteval.sandbox():
        roles = []

        def chat(p, role):
            roles.append(role)
            return {"cause": "x", "fixes": ["a"] if role == "review" else ["b"]}
        res = escalate.solve("fixer", "hard problem", "e", {"a": ("a", lambda: (False, "no")), "b": ("b", lambda: (True, "yes"))}, chat=chat, now=NOW)
        assert roles == ["review", "script"] and res["fix"] == "b" and [t["ok"] for t in res["tried"]] == [False, True]


def test_triage_groups_the_feed_marks_known_ones_and_posts_tasks_for_the_rest(tmp_path):
    ev = lambda title, day="2026-10-25": {"at": f"{day}T10:00:00Z", "kind": "found", "title": title, "detail": "d"}
    events = [ev("Re-check: a scheduled video has a problem (Alpha 1)"), ev("Re-check: a scheduled video has a problem (Beta 22)"),
              ev("Re-check: a scheduled video has a problem (Gamma)"), ev("Could not read the YouTube login"), ev("Old thing", "2026-09-01"),
              {"at": "2026-10-25T10:00:00Z", "kind": "info", "title": "fine"}]
    with agenteval.sandbox():
        rep = tracetriage.triage(7, NOW, events, report=tmp_path / "t.json")
        by = {f["example"]: f for f in rep["families"]}
        top = rep["families"][0]
        assert top["count"] == 3 and top["state"] == "recurring" and len(rep["families"]) == 2
        assert {t["kind"] for t in agentbus.tasks()} == {"triage_family"} and len(agentbus.tasks()) == 2
        lessons.record("guardian", "Could not read the YouTube login", "wait", True, NOW)
        again = tracetriage.triage(7, NOW, events, report=tmp_path / "t.json", post=False)
        assert {f["state"] for f in again["families"] if "login" in f["example"]} == {"known"}
    assert json.loads((tmp_path / "t.json").read_text())["events"] == 6


def test_unstick_gives_the_stuck_draft_to_the_ladder_and_reviews_the_result(tmp_path, monkeypatch):
    import fixer
    with agenteval.sandbox() as root:
        stuck = {"verdict": "fail", "checks": [{"name": "title_matches", "ok": False, "severity": "block", "detail": "title promises too much"}]}
        f = agenteval._video(root, "d1", review=stuck, fix_attempts=2, title="Old Title Here")
        monkeypatch.setattr(unstick, "affordable", lambda *a: True)
        monkeypatch.setattr(fixer, "pick_title", lambda meta, others, chat=None, *a, **k: "Mami Wata: The Honest Story")
        reviews = []
        res = unstick.run(NOW, out=root / "out", review=lambda folder: reviews.append(folder.name) or {"verdict": "pass"},
                          ladder_chat=lambda p, r: {"cause": "title", "fixes": ["new_title"]}, lock_file=root / "lock")
        m = agenteval._meta(f)
        assert res["solved"] and res["fix"] == "new_title" and m["title"] == "Mami Wata: The Honest Story" and m["fix_attempts"] == 0 and reviews == ["d1"]
        assert m["ladder"]["tries"] == 1 and "review" not in m  # the old review is dropped; Autopilot reviews again
        assert unstick.run(NOW, out=root / "out", lock_file=root / "lock") == {"skipped": "no stuck draft"}


def test_unstick_with_no_working_fix_hands_the_draft_to_the_owner_once(monkeypatch):
    with agenteval.sandbox() as root:
        stuck = {"verdict": "needs_human", "checks": [{"name": "facts", "ok": False, "severity": "human", "detail": "d"}]}
        f = agenteval._video(root, "d2", review=stuck, fix_attempts=2)
        monkeypatch.setattr(unstick, "affordable", lambda *a: False)  # the day's money is spent: no model is asked
        res = unstick.run(NOW, out=root / "out", ladder_chat=lambda p, r: 1 / 0, lock_file=root / "lock")
        assert not res["solved"] and res["owner"] and [t["state"] for t in agentbus.tasks()] == ["owner"]
        assert agenteval._meta(f)["ladder"]["tries"] == 1


def test_guardian_thumbnail_text_and_reissue_leave_the_old_video_alone(monkeypatch):
    import guardian
    import thumbnail
    with agenteval.sandbox() as root:
        f = agenteval._video(root, "t1", video_id="V9", publish_at=agenteval.FUTURE, title="Mami Wata: The Real Story", description="Mami Wata is a spirit of the sea.",
                             thumb_hook="MAMI WATA REAL STORY", thumbnail="thumb.jpg")
        made = []
        monkeypatch.setattr(thumbnail, "hook_for", lambda meta, avoid=(), chat=None: "SPIRIT OF THE SEA")
        monkeypatch.setattr(thumbnail, "make", lambda folder, hook=None: made.append(hook) or (folder / "thumb.jpg").write_bytes(b"x"))
        sent = []
        monkeypatch.setattr(guardian, "_set_thumbnail", lambda yt, vid, path: sent.append((vid, path.name)))
        res = agenteval._guard(root, agenteval.FakeYT())
        assert made == ["SPIRIT OF THE SEA"] and sent == [("V9", "thumb.jpg")] and res["actions"][0]["did"] == ["thumbnail text: SPIRIT OF THE SEA"]
        assert guardian.reissue(f, agenteval._meta(f), NOW) is False  # no hold, so not reissued


def test_the_risks_card_row_for_agents_follows_the_evaluation(tmp_path):
    import risk
    with agenteval.sandbox() as root:
        assert risk.agents_row(NOW, tmp_path / "none.json", None, tmp_path / "nodoc.json")["level"] == "watch"
        ok = tmp_path / "ev.json"
        ok.write_text(json.dumps({"at": "2026-10-26T06:00:00Z", "passed": 9, "failed": 0, "cases": []}))
        assert risk.agents_row(NOW, ok, None, tmp_path / "nodoc.json")["level"] == "ok"
        ok.write_text(json.dumps({"at": "2026-10-26T06:00:00Z", "passed": 8, "failed": 1, "cases": [{"case": "x", "ok": False}]}))
        assert risk.agents_row(NOW, ok, None, tmp_path / "nodoc.json")["level"] == "act"
        ok.write_text(json.dumps({"at": "2026-10-20T06:00:00Z", "passed": 9, "failed": 0, "cases": []}))
        assert risk.agents_row(NOW, ok, None, tmp_path / "nodoc.json")["level"] == "watch"


def test_the_worker_runs_the_guardian_unstick_and_the_daily_agent_review():
    import worker
    names = {j["name"]: j for j in worker.JOBS}
    assert names["guardian"]["cmds"] == [["guardian"]] and names["unstick"]["every"] >= 10800 and names["agent-review"]["at"] == "05:30"


def test_the_seo_prompt_carries_the_playbook_and_a_remembered_lesson(tmp_path, monkeypatch):
    import scriptgen
    import seo
    folder = tmp_path / "v"
    folder.mkdir()
    (folder / "meta.json").write_text(json.dumps({"topic": "Mami Wata", "title": "Old", "description": "Old.", "lines": [{"text": "She rises."}], "tags": []}))
    monkeypatch.setattr(seo, "core_phrase", lambda m: "mami wata")
    monkeypatch.setattr(seo, "suggest", lambda q: [])
    monkeypatch.setattr(seo, "competitors", lambda core: [])
    prompts = []
    monkeypatch.setattr(scriptgen, "_chat", lambda p, *a, **k: prompts.append(p) or {"titles": ["Mami Wata: The Real Story"], "description_intro": "Mami Wata rises.", "tags": []})
    with agenteval.sandbox():
        lessons.record("seo", "mami wata", "name first then twist titles", True, NOW)
        seo.make(folder)
    assert "Playbook of the seo agent" in prompts[0] and "name first then twist titles" in prompts[0]


def test_every_command_and_autopilot_action_maps_to_an_agent_with_a_playbook():
    import agents
    assert agents.for_command("recheck") == "recheck" and agents.for_command("doc") == "creator" and agents.for_command("nonsense") is None
    assert agents.for_action("make_clip") == "clipper" and agents.for_action("upload") == "publisher" and agents.for_action("cost_stop") == "autopilot"
    assert all(agents.for_action(a) in agents.AGENTS for a in agents.ACTIONS)
    assert agents.problems() == []


def test_a_model_call_under_an_agent_carries_its_role_and_limits_and_one_outside_does_not(monkeypatch, tmp_path):
    import json as _json

    import llm
    monkeypatch.setattr(llm, "CONFIG_FILE", tmp_path / "llm.json")
    monkeypatch.setattr(llm, "USAGE_FILE", tmp_path / "usage.json")
    monkeypatch.setattr(llm, "SETTINGS_FILE", tmp_path / "settings.json")
    llm.save_config({**llm.DEFAULTS, "enabled": True, "models": {"script": "v/w", "review": "v/c", "cheap": "v/s"}})
    llm.SETTINGS_FILE.write_text(_json.dumps({"openrouter_key": "sk-test"}))
    sent = []
    monkeypatch.setattr(llm, "_post", lambda payload, key: sent.append(payload) or {"choices": [{"message": {"content": '{"ok": 1}'}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.0}})
    import playbook
    llm.chat("plain prompt", "cheap", now=NOW)
    with playbook.acting_as("publisher"):
        llm.chat("plain prompt", "cheap", now=NOW)
    text = lambda p: p["messages"][-1]["content"] if "messages" in p else str(p)
    assert text(sent[0]).startswith("plain prompt") and "Playbook of the publisher agent" in text(sent[1]) and "Never upload twice" not in text(sent[0]) and text(sent[1]).endswith("plain prompt")


def test_doctor_scan_reads_results_from_the_worker_log_and_a_new_install_is_not_a_fault():
    import doctor
    import worker
    ts = lambda h: (NOW - dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [f"{ts(5)} recheck recheck -> exit 0", f"{ts(4)} recheck recheck -> exit 3", f"{ts(3)} recheck recheck timed out after 900s", f"{ts(1)} health health -> exit 0"]
    assert doctor.log_results("recheck", lines) == [True, False, False]
    rows = {r["agent"]: r["status"] for r in doctor.scan(NOW, {"recheck": ts(1), "health": ts(1)}, lines, worker.JOBS)}
    assert rows["recheck"] == "failing" and rows["health"] == "ok" and rows["guardian"] == "not_yet"
    assert doctor.scan(NOW, {}, [], worker.JOBS) and {r["status"] for r in doctor.scan(NOW, {}, [], worker.JOBS)} == {"not_yet"}


def test_doctor_cannot_restart_the_main_loop_or_run_a_job_while_a_render_runs(monkeypatch):
    import doctor
    import risk
    import worker
    ran = []
    f = doctor.fixes_for("autopilot", "autopilot", worker.JOBS, runner=lambda j: ran.append(j) or 0)
    assert f["rerun_job"][1]()[0] is False and ran == []
    g = doctor.fixes_for("recheck", "recheck", worker.JOBS, runner=lambda j: ran.append(j["name"]) or 0)
    monkeypatch.setattr(risk, "running_jobs", lambda: ["run.py doc"])
    assert g["rerun_job"][1]() == (False, "a render is running: not now") and ran == []
    monkeypatch.setattr(risk, "running_jobs", lambda: [])
    assert g["rerun_job"][1]()[0] is True and ran == ["recheck"]


def test_setup_requests_keep_exact_commands_for_the_owner_and_the_risk_row_shows_the_doctor(tmp_path):
    import risk
    with agenteval.sandbox() as root:
        t = agentbus.post("setup_request", "doctor", "owner", "dashboard", reason="x", now=NOW, commands=["docker compose restart dashboard", "python run.py agents"])
        assert t["commands"] == ["docker compose restart dashboard", "python run.py agents"]
        ev = root / "ev.json"
        ev.write_text(json.dumps({"at": "2026-10-26T06:00:00Z", "passed": 14, "failed": 0, "cases": []}))
        doc = root / "doc.json"
        doc.write_text(json.dumps({"agents": [{"agent": "recheck", "status": "stale"}], "needs": ["dashboard"]}))
        row = risk.agents_row(NOW, ev, root / "none.json", doc)
        assert row["level"] == "watch" and "recheck unhealthy" in row["evidence"] and "missing setup: dashboard" in row["evidence"]
        doc.write_text(json.dumps({"agents": [{"agent": "recheck", "status": "ok"}], "needs": []}))
        assert risk.agents_row(NOW, ev, root / "none.json", doc)["level"] == "ok"


def test_triage_counts_problems_and_not_routine_news():
    ev = lambda kind, title, detail="d": {"at": "2026-10-25T10:00:00Z", "kind": kind, "title": title, "detail": detail}
    events = [ev("found", "New competitor: Ancient Explain", "63,400 subscribers"), ev("found", "Added to your reference channels: X", "15 videos in the last year"),
              ev("found", "Re-check: a scheduled video has a problem (A)"), ev("found", "YouTube changed its page: Spam", "Creators should disclose"),
              ev("error", "Needs your eyes: Delphi", "reviewer says fail"), ev("applied", "Guardian repaired the metadata of A"), ev("info", "Started")]
    import tempfile
    from pathlib import Path
    with agenteval.sandbox(), tempfile.TemporaryDirectory() as d:
        rep = tracetriage.triage(7, NOW, events, report=Path(d) / "t.json", post=False)
    assert {f["example"][:12] for f in rep["families"]} == {"Re-check: a ", "YouTube chan", "Needs your e"}


def test_the_scope_case_starts_from_a_clean_scope_even_when_the_command_set_an_agent():
    import playbook
    playbook.set_agent("evaluator")
    try:
        ok, why = agenteval.case_playbook_scope_injects_role_and_limits_only_when_acting()
    finally:
        playbook.set_agent(None)
    assert ok, why


def _blocked(tmp_path):
    f = tmp_path / "file"
    f.write_text("x")
    return f / "sub"  # a path whose parent is a file: every mkdir and write under it fails


def test_the_guardian_goes_on_to_the_next_video_when_one_fails(monkeypatch):
    import guardian
    with agenteval.sandbox() as root:
        a = agenteval._video(root, "a-first", video_id="V1", publish_at=agenteval.FUTURE)
        b = agenteval._video(root, "b-second", video_id="V2", publish_at=agenteval.FUTURE)

        class YT(agenteval.FakeYT):
            def videos(self):
                v = super().videos()
                orig = v.update
                yt = self

                def update(**k):
                    if k["body"]["id"] == "V1":
                        raise RuntimeError("YouTube refused")
                    return orig(**k)
                v.update = update
                return v
        res = agenteval._guard(root, YT())
        assert agenteval._meta(b)["title"].lower().startswith("mami wata") and [x["slug"] for x in res["actions"]] == ["b-second"]
        assert any("could not finish checking a-first" in e["title"] for e in agentlog.recent(10))


def test_unwritable_places_never_crash_an_agent(tmp_path, monkeypatch):
    import doctor
    import guardian
    import records
    bad = _blocked(tmp_path)
    assert doctor.propose("recheck", "p", "e", NOW, chat=lambda p, r: {}, may_spend=True, directory=bad) is None
    fam = {"example": "A real problem", "detail": "d", "count": 5}
    assert doctor.draft_skill(fam, NOW, chat=lambda p, r: {"name": "studio-ok-name", "description": "Use when X.", "steps": ["Do Y"]}, directory=bad) is None
    assert lessons.record("fixer", "some problem", "fix", True, NOW, file=bad / "l.jsonl") is None
    assert lessons.prune(bad / "l.jsonl") == 0
    with agenteval.sandbox():
        res = doctor.run(NOW, chat=lambda p, r: {}, get=lambda u: 200, state={}, lines=[], may_spend=False, busy=lambda: [], report=bad / "d.json", triage_file=tmp_path / "x.json", proposals=bad)
        assert res["saved"] is False
        owner = escalate.solve("fixer", "unknown problem", "e", {"a": ("a", lambda: (False, "no"))}, may_spend=False, bus_file=bad / "t.json", now=NOW)
        assert owner["owner"] is True and not owner["solved"]
        rep = tracetriage.triage(7, NOW, [], report=bad / "t.json", post=False)
        assert rep["saved"] is False
        assert agenteval.run(write=True, result=bad / "e.json")["saved"] is False
        f = agenteval._video(tmp_path, "held", video_id="V", publish_at=agenteval.FUTURE, hold=True)

        def boom(folder, fn):
            raise OSError("disk full")
        monkeypatch.setattr(records, "update", boom)
        assert guardian.reissue(f, agenteval._meta(f), NOW) is False
        stuck = {"verdict": "fail", "checks": [{"name": "facts", "ok": False, "severity": "block"}]}
        agenteval._video(tmp_path, "d9", review=stuck, fix_attempts=2)
        assert unstick.run(NOW, out=tmp_path / "out", lock_file=tmp_path / "lock") == {"skipped": "could not save the video record"}


def test_the_inbox_never_raises_when_it_cannot_save(tmp_path):
    import doctor
    import guardian
    bad = _blocked(tmp_path)
    with agenteval.sandbox() as root:
        agentbus.FILE = bad / "tasks.json"
        t = agentbus.post("setup_request", "doctor", "owner", "x", reason="r", commands=["python run.py agents"], now=NOW)
        assert t["state"] == "unsaved" and t["saved"] is False and t["commands"] == ["python run.py agents"]
        assert agentbus.finish("t00001", "done", now=NOW) is None and agentbus.close_for("x", "done", now=NOW) == 0
        res = doctor.run(NOW, chat=lambda p, r: {}, get=lambda u: 500, state={}, lines=[], may_spend=False, busy=lambda: [], report=root / "d.json", triage_file=root / "n.json", proposals=root / "p")
        assert res["needs"] and "dashboard" in res["needs"]  # the setup items are found and reported even though the inbox could not take them
        rep = tracetriage.triage(7, NOW, [{"at": "2026-10-25T10:00:00Z", "kind": "error", "title": "A recurring error", "detail": "d"}] * 3, report=root / "t.json")
        assert rep["families"][0]["count"] == 3


def test_a_stuck_draft_fix_on_an_unreadable_record_says_so_instead_of_raising(tmp_path):
    folder = tmp_path / "gone"
    folder.mkdir()
    fixes = unstick.fixes_for(folder, chat=lambda p, r: {}, review=lambda f: {"verdict": "pass"})
    assert fixes["new_title"][1]() == (False, "could not read the video record (FileNotFoundError)")
    (folder / "meta.json").write_text("{broken")
    assert fixes["one_more_repair"][1]() == (False, "could not read the video record (JSONDecodeError)")


def test_the_shared_feed_never_raises_when_it_cannot_write(tmp_path, monkeypatch):
    bad = _blocked(tmp_path)
    monkeypatch.setattr(agentlog, "FILE", bad / "events.jsonl")
    e = agentlog.event("found", "Something happened", "detail", now=NOW)
    assert e["saved"] is False and e["title"] == "Something happened"
    agentlog.mark_read()


def test_ordinary_repairs_and_guardian_actions_become_lessons_without_any_escalation(monkeypatch):
    import autopilot
    import fixer
    with agenteval.sandbox() as root:
        stuck = {"verdict": "fail", "checks": [{"name": "title_matches", "ok": False, "severity": "block"}, {"name": "ok_check", "ok": True, "severity": "block"}]}
        agenteval._video(root, "v1", review=stuck)
        monkeypatch.setattr(autopilot.config, "OUT", root / "out")
        monkeypatch.setattr(fixer, "fix", lambda slug, now=None, **k: {"fixed": ["new title: Mami Wata: The Honest Story", "rewrote the description to match"], "verdict": "pass"})
        autopilot.do_fix("v1", {"auto_approve": False}, NOW)
        got = lessons.recall("fixer", "check title_matches failed")
        assert {g["tried"] for g in got} == {"new title", "rewrote the description to match"} and all(g["wins"] == 1 for g in got)
        monkeypatch.setattr(fixer, "fix", lambda slug, now=None, **k: {"fixed": [], "verdict": "fail"})
        autopilot.do_fix("v1", {"auto_approve": False}, NOW)
        assert any(g["tried"] == "repair pass without a change" and g["losses"] == 1 for g in lessons.recall("fixer", "check title_matches failed"))
        f = agenteval._video(root, "sched", video_id="V2", publish_at=agenteval.FUTURE)
        agenteval._guard(root, agenteval.FakeYT())
        mine = lessons.recall("guardian", "seo_title_front on a video not public yet")
        assert mine and mine[0]["tried"] == "deterministic metadata repair" and mine[0]["wins"] >= 1


def test_lessons_that_cannot_be_saved_never_stop_the_guardian_or_the_repair_counter(tmp_path, monkeypatch):
    import autopilot
    import fixer
    with agenteval.sandbox() as root:
        lessons.FILE = _blocked(tmp_path) / "lessons.jsonl"
        f = agenteval._video(root, "sched", video_id="V2", publish_at=agenteval.FUTURE)
        res = agenteval._guard(root, agenteval.FakeYT())
        assert res["actions"] and agenteval._meta(f)["title"].lower().startswith("mami wata")
        stuck = {"verdict": "fail", "checks": [{"name": "title_matches", "ok": False, "severity": "block"}]}
        agenteval._video(root, "v1", review=stuck)
        monkeypatch.setattr(autopilot.config, "OUT", root / "out")
        monkeypatch.setattr(fixer, "fix", lambda slug, now=None, **k: {"fixed": ["new title: x"], "verdict": "pass"})
        assert autopilot.do_fix("v1", {"auto_approve": False}, NOW)["verdict"] == "pass"


def test_an_unreadable_feed_is_an_empty_feed(tmp_path, monkeypatch):
    d = tmp_path / "events.jsonl"
    d.mkdir()  # reading a directory raises an OSError
    monkeypatch.setattr(agentlog, "FILE", d)
    assert agentlog._all() == [] and agentlog.recent(5) == [] and agentlog.unread() == 0


def test_a_video_deleted_in_studio_is_reported_once_and_does_not_break_the_guardian():
    with agenteval.sandbox() as root:
        f = agenteval._video(root, "gone", video_id="V404", publish_at=agenteval.FUTURE)
        before = agenteval._meta(f)

        class Empty(agenteval.FakeYT):
            def videos(self):
                v = super().videos()

                def lst(**k):
                    self.calls.append(("list", k))
                    return type("R", (), {"execute": lambda s: {"items": []}})()
                v.list = lst
                return v
        yt = Empty()
        res = agenteval._guard(root, yt)
        assert not yt.writes() and agenteval._meta(f)["title"] == before["title"] and res["actions"] == []
        tasks = [t for t in agentbus.tasks() if t["kind"] == "video_missing"]
        assert len(tasks) == 1 and "V404" in tasks[0]["reason"]
        assert not any("could not finish checking" in e["title"] for e in agentlog.recent(10))


def test_lines_at_picks_the_line_that_starts_at_the_flagged_second_even_when_the_second_is_rounded(tmp_path):
    import fixer
    (tmp_path / "words.json").write_text(json.dumps([{"i": 0, "s": 0.0}, {"i": 1, "s": 192.5}, {"i": 2, "s": 203.1000001}, {"i": 2, "s": 203.9}, {"i": 3, "s": 211.7}]))
    meta = {"lines": [{"text": "zero"}, {"text": "one"}, {"text": "two"}, {"text": "three"}]}
    assert fixer.lines_at(meta, tmp_path, [203.1]) == ["two"]   # was "one": the rounded second sat a hair before the line's own start
    assert fixer.lines_at(meta, tmp_path, [211.6]) == ["three"]  # within the slack of the next start; a second well before the start stays with the earlier line
    assert fixer.lines_at(meta, tmp_path, [200.0]) == ["one"]


def test_the_reviewer_reads_the_source_paragraphs_that_back_the_narration_not_just_the_first_characters():
    import reviewer
    maya = "\n\n".join(f"The Maya lowland city number {i} shifted its trade routes during the ninth century drought and its rulers changed." for i in range(160))
    teo = ("Teotihuacan lies about 40 kilometres northeast of Mexico City.\n\nAt its height around 450 CE the city held perhaps 100,000 people, one of the largest in the world.\n\n"
           + "\n\n".join(f"A filler paragraph about pottery workshops of Teotihuacan barrio number {i}." for i in range(160)))
    source = maya + "\n\n" + teo
    narration = "Teotihuacan lies about 40 kilometres northeast of Mexico City. At its height around 450 CE it held perhaps 100,000 people."
    assert len(source) > 20000 and "100,000 people" not in source[:12000]                      # what the old cut showed the reviewer: no Teotihuacan at all
    got = reviewer.relevant_source(source, narration, 12000)
    assert len(got) <= 12000 and "100,000 people" in got and "40 kilometres northeast of Mexico City" in got
    assert got.index("40 kilometres") < got.index("100,000 people")                                   # original order is kept
    short = "A short article.\n\nWith two paragraphs."
    assert reviewer.relevant_source(short, "anything", 12000) == short                                # a short source is untouched
    assert reviewer.relevant_source(source, "Teotihuacan pottery", 300).count("\n\n") <= 3 and len(reviewer.relevant_source(source, "x", 50)) <= 50


def test_a_claim_with_no_supporting_paragraph_is_still_not_in_the_excerpt():
    import reviewer
    source = "\n\n".join(f"Paragraph {i} about copper mining in a valley with several named workshops and traders." for i in range(300))
    assert "Atlantis" not in reviewer.relevant_source(source, "The city of Atlantis sank in a single night with 9,000 people.", 6000)


def test_lessons_for_one_problem_are_not_returned_for_another_that_only_shares_generic_words():
    with agenteval.sandbox():
        lessons.record("fixer", "check title_matches failed", "new title", True, NOW)
        lessons.record("fixer", "check visual_review failed", "redrew the pictures at the named lines", True, NOW)
        assert [l["tried"] for l in lessons.recall("fixer", "check visual_review failed")] == ["redrew the pictures at the named lines"]
        assert [l["tried"] for l in lessons.recall("fixer", "check title_matches failed on another video")] == ["new title"]
        assert lessons.recall("fixer", "check failed") == []                                  # nothing specific: nothing matches


def test_an_unwritable_lock_file_or_a_corrupt_state_time_never_crashes_the_guardian_unstick_or_doctor(tmp_path):
    import doctor
    import guardian
    import worker
    bad = _blocked(tmp_path) / "lock"
    assert guardian.run(NOW, out=tmp_path / "out", lock_file=bad) == {"skipped": "cannot open the lock file"}
    assert unstick.run(NOW, out=tmp_path / "out", lock_file=bad) == {"skipped": "cannot open the lock file"}
    rows = {r["agent"]: r["status"] for r in doctor.scan(NOW, {"recheck": "not a time", "guardian": 12345}, [], worker.JOBS)}
    assert rows["recheck"] == "stale" and rows["guardian"] == "stale"


def test_a_command_that_crashes_ends_with_a_plain_message_a_feed_entry_and_a_failing_exit_code(tmp_path, monkeypatch, capsys):
    import run
    monkeypatch.setattr(agentlog, "FILE", tmp_path / "events.jsonl")

    def boom():
        raise OSError("disk full")
    assert run.guarded_main(boom, ["guardian"]) == 1
    assert "run.py guardian failed: OSError: disk full" in capsys.readouterr().out
    assert any("A command failed: run.py guardian" in e["title"] for e in agentlog.recent(5))
    assert run.guarded_main(lambda: None, ["agents"]) == 0
    import pytest
    with pytest.raises(SystemExit):                                                          # a command's own refusal is not swallowed
        run.guarded_main(lambda: (_ for _ in ()).throw(SystemExit("not approved")), ["upload"])
    monkeypatch.setattr(agentlog, "FILE", _blocked(tmp_path) / "e.jsonl")
    assert run.guarded_main(boom, ["doctor"]) == 1                                           # even with an unwritable feed


def test_a_videos_folder_that_cannot_be_listed_is_a_skipped_run_not_a_crash(tmp_path, monkeypatch):
    import pathlib

    import guardian

    def denied(self, pattern):
        raise PermissionError("denied")
    monkeypatch.setattr(pathlib.Path, "glob", denied)
    assert guardian.run(NOW, out=tmp_path / "out", lock_file=tmp_path / "lock")["skipped"] == "cannot read the videos folder"
    assert unstick.candidates(tmp_path / "out") == []


def test_the_free_model_cache_and_the_login_state_record_never_break_a_model_call_or_the_health_check_on_a_full_disk(tmp_path, monkeypatch):
    import datetime as dt

    import freemodels
    import ytlogin
    bad = _blocked(tmp_path)
    monkeypatch.setattr(freemodels, "FILE", bad / "free.json")
    freemodels._save({"x": 1})                                                                  # no exception
    monkeypatch.setattr(ytlogin, "STATE", bad / "login.json")
    monkeypatch.setattr(agentlog, "FILE", tmp_path / "events.jsonl")
    res = ytlogin.check(dt.datetime(2026, 10, 26, 12, 0, tzinfo=dt.timezone.utc), refresh=lambda: (_ for _ in ()).throw(RuntimeError("invalid_grant")))
    assert res["ok"] is False and res["error"] == "expired"                                    # the check still reports the expired login
    assert any("login expired" in e["title"] for e in agentlog.recent(5))
    ytlogin.stamp(dt.datetime(2026, 10, 26, 12, 0, tzinfo=dt.timezone.utc))                     # recording the consent date does not raise either


def test_the_trend_inbox_case_passes_and_fails_when_the_link_rule_is_broken(monkeypatch):
    import re

    import trendinbox

    ok, detail = agenteval.case_research_trend_inbox_is_data_only_expires_and_refuses_foreign_links()
    assert ok, detail
    monkeypatch.setattr(trendinbox, "WATCH", re.compile(r".*"))  # mutation: any link accepted
    ok, detail = agenteval.case_research_trend_inbox_is_data_only_expires_and_refuses_foreign_links()
    assert not ok and "refused=False" in detail


def test_the_short_structure_case_passes_and_fails_when_its_rules_are_broken(monkeypatch):
    import re

    import reviewer
    import scriptgen

    name = "case_short_structure_rules_only_warn_ask_for_a_payoff_never_for_loops_and_keep_the_creators_safety_rules_in_its_prompt"
    case = getattr(agenteval, name)
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    real = scriptgen.short_prompt
    monkeypatch.setattr(scriptgen, "short_prompt", lambda *a, **k: real(*a, **k).replace("payoff", "ending"))  # mutation: the writer is not asked for a payoff
    ok, detail = case()
    assert not ok and "asks=False" in detail
    monkeypatch.setattr(scriptgen, "short_prompt", real)
    monkeypatch.setattr(reviewer, "LOOP", re.compile(r".*"))  # mutation: any first line counts as a hook
    ok, detail = case()
    assert not ok and "catches=False" in detail

    monkeypatch.undo()
    import playbook

    real_brief = playbook.brief
    monkeypatch.setattr(playbook, "brief", lambda agent, **k: real_brief(agent, max_chars=700))  # mutation: the prompt cuts off the creator's Never rules
    ok, detail = case()
    assert not ok and "safe=False" in detail


def test_the_subscribe_wording_case_passes_and_fails_when_its_rules_are_broken(monkeypatch):
    import reviewer
    import scriptgen

    name = "case_a_shorts_closing_invitation_says_subscribe_never_follow_and_story_lines_are_left_alone"
    case = getattr(agenteval, name)
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    real = scriptgen.short_prompt
    monkeypatch.setattr(scriptgen, "short_prompt", lambda *a, **k: real(*a, **k).replace("invitation to subscribe", "invitation to follow"))  # mutation: the writer is asked to follow again
    ok, detail = case()
    assert not ok and "asks=False" in detail
    monkeypatch.setattr(scriptgen, "short_prompt", real)
    monkeypatch.setattr(scriptgen, "subscribe_invitation", lambda lines: (lines, 0))  # mutation: the rule does nothing
    ok, detail = case()
    assert not ok and "fixes=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(scriptgen, "follow_invitation", lambda text: False)  # mutation: the reviewer no longer sees a 'follow' invitation
    ok, detail = case()
    assert not ok and "warns=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(scriptgen, "INVITE_CUE", __import__("re").compile(r".*"))  # mutation: any closing line with the word counts, so a story line is rewritten
    ok, detail = case()
    assert not ok and "fixes=False" in detail


def test_the_voice_tail_case_passes_and_fails_when_its_rules_are_broken(monkeypatch):
    import studiochecks
    import tts

    name = "case_a_styled_voice_cuts_the_services_silent_tail_and_a_long_gap_between_lines_is_flagged"
    case = getattr(agenteval, name)
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setitem(tts.VOICE_STYLES["energetic"], "tail", 5.0)  # mutation: the tail is not really cut
    ok, detail = case()
    assert not ok and "cut=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(tts, "line_length", lambda duration, words, pause, tail: (min(duration, 1.0) if tail is not None else duration) + pause + 5)  # mutation: a line gains time
    ok, detail = case()
    assert not ok
    monkeypatch.undo()
    monkeypatch.setattr(studiochecks, "DEAD_AIR_MAX", 9.0)  # mutation: nothing is ever flagged
    ok, detail = case()
    assert not ok and "flags=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(studiochecks, "FREEZE_MAX", 99.0)  # mutation: a frozen picture is never flagged
    ok, detail = case()
    assert not ok and "freezes=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(tts, "PRONUNCIATION", {})  # mutation: the voice is given the plain spelling again
    ok, detail = case()
    assert not ok and "says=False" in detail


def test_the_hook_question_case_passes_and_fails_when_its_rules_are_broken(monkeypatch):
    import re

    import reviewer
    import scriptgen

    name = "case_a_shorts_hook_is_an_open_question_and_a_yes_or_no_hook_that_holds_the_answer_is_warned"
    case = getattr(agenteval, name)
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    real = scriptgen.short_prompt
    monkeypatch.setattr(scriptgen, "short_prompt", lambda *a, **k: real(*a, **k).replace("never as a yes/no question", "any kind of question"))  # mutation: the writer may open with a yes/no again
    ok, detail = case()
    assert not ok and "asks=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(reviewer, "YES_NO", re.compile(r"^\b$"))  # mutation: a yes/no hook is never seen
    ok, detail = case()
    assert not ok and "warns=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(reviewer, "YES_NO", re.compile(r".*"))  # mutation: every hook counts as yes/no, so an open question is warned about too
    ok, detail = case()
    assert not ok and "warns=False" in detail


def test_the_camera_motion_case_passes_and_fails_when_its_rules_are_broken(monkeypatch):
    import re

    import animate
    import motiongraphics
    import reviewer

    name = "case_camera_motion_moves_only_drawn_pictures_and_graphics_show_only_what_the_script_says"
    case = getattr(agenteval, name)
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(animate, "_drawn", lambda path: True)  # mutation: an archive picture would be animated too
    ok, detail = case()
    assert not ok and "motion=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(motiongraphics, "YEAR", re.compile(r"(\d{4}|\d,\d{3})"))  # mutation: any four digits, or 1,000 style numbers, become a year
    monkeypatch.setattr(motiongraphics, "ERA", re.compile(r"(\d{4})(x)"))
    ok, detail = case()
    assert not ok
    monkeypatch.undo()
    monkeypatch.setattr(motiongraphics, "HOOK_CLEAR", 0.0)  # mutation: graphics may cover the hook
    ok, detail = case()
    assert not ok and "quiet=False" in detail
    monkeypatch.undo()
    real = reviewer.generator_checks
    monkeypatch.setattr(reviewer, "generator_checks", lambda meta, probe, rules=None: [c for c in real(meta, probe, rules) if c["name"] != "parallax_clips"])  # mutation: lost clips are not reported
    ok, detail = case()
    assert not ok and "flagged=False" in detail


def test_the_depth_model_case_passes_and_fails_when_its_rules_are_broken(monkeypatch):
    import hashlib

    import depth

    name = "case_the_depth_model_is_only_kept_when_its_hash_is_the_checked_one_and_a_picture_without_it_gets_approximate_depth"
    case = getattr(agenteval, name)
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(depth, "MODEL_SHA256", hashlib.sha256(b"not the model").hexdigest())  # mutation: any file with a hash is accepted
    ok, detail = case()
    assert not ok and "refused=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(depth, "_download", lambda url, dest: dest.write_bytes(b"x"))  # mutation: any host may be used
    ok, detail = case()
    assert not ok and "host=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(depth, "make_and_store", lambda path: depth.approximate_depth())  # mutation: a made-up map is called a model map
    monkeypatch.setattr(depth, "load_depth", lambda path: None)
    ok, detail = case()
    assert not ok and "approx=False" in detail


def test_the_documentary_shape_case_passes_and_fails_when_its_rules_are_broken(monkeypatch):
    import reviewer
    import scriptgen

    name = "case_a_documentary_is_written_in_the_owners_shape_and_length_and_warned_about_when_it_is_outside_it"
    case = getattr(agenteval, name)
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(scriptgen, "DOC_STRUCTURE", scriptgen.DOC_STRUCTURE.replace("The LAST chapter gives value", "The last chapter says goodbye"))  # mutation: no closing chapter of value
    ok, detail = case()
    assert not ok and "shape=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(scriptgen, "MAX_DOC_LINES", 50)  # mutation: the old cap, 7.6 minutes
    ok, detail = case()
    assert not ok and "room=False" in detail
    monkeypatch.undo()
    real = reviewer.generator_checks
    monkeypatch.setattr(reviewer, "generator_checks", lambda meta, probe, rules=None: [c for c in real(meta, probe, rules) if c["name"] != "doc_length"])  # mutation: a wrong length is not reported
    ok, detail = case()
    assert not ok and "warns=False" in detail


def test_the_whole_narration_case_passes_and_fails_with_the_old_7000_character_cut(monkeypatch):
    import reviewer

    case = getattr(agenteval, "case_the_ai_review_reads_the_whole_narration_of_a_long_documentary_and_not_only_its_start")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(reviewer, "REVIEW_TEXT_CHARS", 7000)  # mutation: the old cut that dropped the closing chapter
    ok, detail = case()
    assert not ok and "whole=False" in detail


def test_the_quotation_case_passes_and_fails_when_the_finder_never_matches_or_always_matches(monkeypatch):
    import reviewer

    case = getattr(agenteval, "case_a_quotation_is_sourced_by_its_own_words_and_an_invented_one_stays_open_with_no_passage")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(reviewer, "claim_span", lambda source, claim: None)  # mutation: the old behaviour, a sourced quotation is never found
    ok, detail = case()
    assert not ok and "found=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(reviewer, "claim_span", lambda source, claim: (0, 10))  # mutation: anything is "found", so an invented quotation would be verified
    ok, detail = case()
    assert not ok and "open=False" in detail


def test_the_animation_prompt_case_passes_and_fails_when_the_ban_on_invented_events_is_removed(monkeypatch):
    import animate

    case = getattr(agenteval, "case_an_animated_clip_is_asked_to_show_only_what_its_picture_already_shows")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(animate, "motion_prompt", lambda line, visual="": "Gentle animation of this scene. Slow camera push-in, warm light flickering. No text.")  # mutation: the old wording
    ok, detail = case()
    assert not ok and "banned=False" in detail


def test_the_clip_and_people_case_passes_and_fails_when_a_clip_may_loop_or_a_face_may_bend(monkeypatch):
    import parallax
    import render

    case = getattr(agenteval, "case_a_clip_plays_once_and_a_picture_with_people_never_bends_or_pushes_in_hard")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(render, "clip_fit", lambda clip_s, scene_s, max_slow=1.25: (1.0, 0.0))  # mutation: a short clip is not fitted, so it would loop
    ok, detail = case()
    assert not ok and "once=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(parallax, "depth_safe", lambda note: True)  # mutation: every picture may bend with depth
    ok, detail = case()
    assert not ok and "people_flat=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(parallax, "gentle", lambda plan: plan)  # mutation: faces may be pushed to 1.45x
    ok, detail = case()
    assert not ok and "gentle=False" in detail


def test_the_subscribe_case_passes_and_fails_when_the_timing_or_the_safety_is_broken(monkeypatch):
    import subscribe

    case = getattr(agenteval, "case_the_subscribe_pop_up_lands_on_the_spoken_word_or_at_high_points_and_never_breaks_a_video")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(subscribe, "LEAD", 0.0)  # mutation: the pop-up starts on the word, so the click comes after it
    ok, detail = case()
    assert not ok and "spoken=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(subscribe, "moments", lambda kind, durations, words=None: [0.0])  # mutation: it pops up at the very start
    ok, detail = case()
    assert not ok and "high=False" in detail
    monkeypatch.undo()

    def blind(cmd, **k):  # mutation: the length check is blind and a broken output replaces the video
        open(cmd[-1], "wb").write(b"broken")

    monkeypatch.setattr(subscribe.subprocess, "run", blind)
    monkeypatch.setattr(subscribe, "_seconds", lambda p: 60.0)
    ok, detail = case()
    assert not ok and "safe=False" in detail


def test_the_narration_case_passes_and_fails_when_the_finish_is_skipped_or_the_voice_changes(monkeypatch):
    import audiofinish
    import config

    case = getattr(agenteval, "case_the_narration_is_finished_to_the_target_loudness_and_the_channel_voice_is_the_owners_choice")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(audiofinish, "finish", lambda *a, **k: False)  # mutation: the finish does nothing
    ok, detail = case()
    assert not ok and "loud=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(config, "VOICE", "en-US-GuyNeural")  # mutation: the voice is changed back
    ok, detail = case()
    assert not ok and "voice=False" in detail


def test_the_reschedule_case_passes_and_fails_when_it_goes_public_ignores_the_future_repeats_or_autopilot_does_it(monkeypatch):
    import reschedule

    def quick():  # the read-back retries wait a few seconds in real life
        monkeypatch.setattr(reschedule.time, "sleep", lambda s: None)

    quick()
    case = getattr(agenteval, "case_a_cleared_schedule_is_put_back_in_the_future_once_only_when_the_owner_asks_and_a_public_video_is_never_touched")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    # each broken version in its own context: monkeypatch.undo() also undid the suite's isolation, and the case then read the real policy hold
    with monkeypatch.context() as m:
        m.setattr(__import__("autopilot"), "free_slot", lambda slug, fmt, cfg, now: now - __import__("datetime").timedelta(hours=1))  # a time in the past, which YouTube publishes at once
        ok, detail = case()
        assert not ok and "future=False" in detail
    with monkeypatch.context() as m:
        m.setattr(reschedule, "_read", lambda yt, vid: {"status": {"privacyStatus": "private", "uploadStatus": "processed"}})  # a public video is read as private
        ok, detail = case()
        assert not ok and "public_safe=False" in detail
    with monkeypatch.context() as m:
        m.setattr(reschedule, "lost", lambda meta: True)  # a repaired video is repaired again, every time
        ok, detail = case()
        assert not ok and "once=False" in detail
    with monkeypatch.context() as m:
        m.setitem(__import__("autopilot").EXECUTORS, "reschedule", lambda slug, cfg, now: None)  # Autopilot can repair it by itself again
        ok, detail = case()
        assert not ok and "owner_only=False" in detail


def test_the_channel_mark_case_passes_and_fails_when_the_timing_corner_switch_or_tenant_guard_is_broken(monkeypatch):
    import brandmark
    import subscribe
    import tenantmode

    case = getattr(agenteval, "case_the_channel_mark_shows_after_the_cold_open_in_its_own_corner_and_only_on_the_owners_studio")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(brandmark, "APPEAR", 0.0)  # mutation: the mark covers the cold open
    ok, detail = case()
    assert not ok and "timing=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(brandmark, "spec", lambda size, vertical, seconds, mark=brandmark.MARK: {"file": "x", "width": 10, "x": size[0] - 20, "y": 5, "start": 4.0, "seconds": seconds})  # mutation: the mark sits top right, on the pop-up
    ok, detail = case()
    assert not ok and "corners=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(tenantmode, "is_tenant", lambda: False)
    real = subscribe.add_to

    def ignore_tenant(*a, **k):  # mutation: the tenant guard is gone and the switch is ignored
        monkeypatch.setattr(tenantmode, "is_tenant", lambda: False)
        return real(a[0], {**a[1], "brand_mark": True}, *a[2:], **k)

    monkeypatch.setattr(subscribe, "add_to", ignore_tenant)
    ok, detail = case()
    assert not ok and "switch=False" in detail


def test_the_house_style_case_passes_and_fails_when_the_look_or_its_motion_or_the_funding_gate_is_broken(monkeypatch):
    import run

    case = getattr(agenteval, "case_creator_house_style_is_funded_new_only_and_off_by_default")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(run, "DEFAULT_LOOK", "3d")  # mutation: the default look goes back to the storybook style
    ok, detail = case()
    assert not ok and "funded=" in detail
    monkeypatch.undo()
    monkeypatch.setattr(run, "LOOKS", {"photo": {"doc": {}, "short": {}}, "3d": {"doc": {}, "short": {}}})  # mutation: the realistic look loses its camera motion and chapter cards
    ok, detail = case()
    assert not ok
    monkeypatch.undo()
    monkeypatch.setattr(run, "_apply_house_style", lambda data, kind, folder: {**data, **run._house_style(kind)})  # mutation: a re-render in place gets the new look too
    ok, detail = case()
    assert not ok


def test_the_format_case_passes_and_fails_when_the_default_goes_back_to_doc(monkeypatch):
    import records

    case = getattr(agenteval, "case_a_record_without_a_format_is_one_kind_everywhere_and_a_stuck_short_is_not_given_a_documentarys_budget")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(records, "format_of", lambda meta, slug="": (meta or {}).get("format") or "doc")  # mutation: a record without a format is a documentary again
    ok, detail = case()
    assert not ok and "counted=False" in detail and "ordered=False" in detail


def test_the_noise_case_passes_and_fails_when_drafts_repeat_digests_count_or_quiet_tasks_stay_open(monkeypatch):
    import doctor

    case = getattr(agenteval, "case_a_problem_family_is_drafted_once_a_status_digest_is_no_problem_and_a_quiet_task_closes")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(doctor, "should_draft", lambda *a, **k: True)  # mutation: the doctor forgets what it drafted
    ok, detail = case()
    assert not ok and "once=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(tracetriage, "DIGEST", __import__("re").compile(r"^never-matches$"))  # mutation: a status digest is a problem again
    ok, detail = case()
    assert not ok and "digest=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(tracetriage, "QUIET_HOURS", 10 ** 6)  # mutation: a family is never quiet
    ok, detail = case()
    assert not ok and "closed=False" in detail


def test_the_listening_case_passes_and_fails_when_the_script_leaks_a_gap_is_missed_or_it_blocks(monkeypatch):
    import voicecheck

    case = getattr(agenteval, "case_the_narration_is_listened_to_blind_a_skipped_line_is_found_and_it_only_ever_warns")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(voicecheck, "PROMPT", voicecheck.PROMPT + " The script is: Somewhere in the Western Desert of Egypt, an army of fifty thousand Persian soldiers simply vanished.")  # mutation: the model is shown the script
    ok, detail = case()
    assert not ok and "blind=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(voicecheck, "FAIL_RUN", 10 ** 6)  # mutation: a missing line is no longer a failure
    monkeypatch.setattr(voicecheck, "MIN_MATCH", 0.0)
    ok, detail = case()
    assert not ok and "found=False" in detail
    monkeypatch.undo()
    real = voicecheck.rows
    monkeypatch.setattr(voicecheck, "rows", lambda f, post=None: [{**r, "severity": "block"} for r in real(f, post)])  # mutation: the listening blocks a video
    ok, detail = case()
    assert not ok and "warns=False" in detail


def test_the_opening_framing_case_passes_and_fails_when_the_rule_is_blind_or_trigger_happy(monkeypatch):
    import re
    import reviewer

    case = getattr(agenteval, "case_a_legend_film_that_opens_on_a_plain_fact_is_warned_and_a_framed_claim_is_not")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(reviewer, "HEDGE", re.compile(r"\b\w+\b"))  # mutation: everything counts as framed, so a flat claim is never warned
    ok, detail = case()
    assert not ok and "warned=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(reviewer, "HEDGE", re.compile(r"^never-matches$"))  # mutation: nothing counts as framed
    ok, detail = case()
    assert not ok and "clear=False" in detail


def test_the_pause_case_passes_and_fails_when_the_switch_is_ignored_or_stops_too_much(monkeypatch):
    import autopilot

    case = getattr(agenteval, "case_the_owners_pause_stops_scheduling_and_uploading_but_not_repairing")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    real = autopilot.plan_actions
    monkeypatch.setattr(autopilot, "plan_actions", lambda st, cfg, now, skip=(): real(st, {k: v for k, v in cfg.items() if k != "pause_scheduling"}, now, skip))  # mutation: the switch is ignored
    ok, detail = case()
    assert not ok and "stops=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(autopilot, "plan_actions", lambda st, cfg, now, skip=(): [a for a in real(st, cfg, now, skip) if not (cfg.get("pause_scheduling") and a["do"] == "fix")])  # mutation: the pause also stops repairs
    ok, detail = case()
    assert not ok and "repairs=False" in detail


def test_the_opening_case_passes_and_fails_when_the_hook_cue_warning_or_tenant_guard_is_broken(monkeypatch):
    import motiongraphics
    import reviewer
    import sfx

    case = getattr(agenteval, "case_a_film_opens_with_its_question_on_screen_and_a_riser_and_a_film_with_no_question_is_warned")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(motiongraphics, "hook_text", lambda data: None)  # mutation: no question is ever shown
    ok, detail = case()
    assert not ok and "shown=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(sfx, "cues", lambda kind, durations, chapters=None: [(0.0, "hit")])  # mutation: no riser into the first word
    ok, detail = case()
    assert not ok and "cued=False" in detail
    monkeypatch.undo()
    real = reviewer.generator_checks
    monkeypatch.setattr(reviewer, "generator_checks", lambda m, p, r=None: [x for x in real(m, p, r) if x["name"] != "hook_question"])  # mutation: the warning is gone
    ok, detail = case()
    assert not ok and "warned=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(sfx, "add_to", lambda *a, **k: True)  # mutation: a user studio gets the cues
    ok, detail = case()
    assert not ok and "owner_only=False" in detail


def test_the_weekly_case_passes_and_fails_when_the_rotation_the_sixth_short_or_the_winner_is_broken(monkeypatch):
    import shortpick
    import weekplan

    case = getattr(agenteval, "case_the_weekly_programme_rotates_the_kinds_and_the_sixth_short_copies_the_winner")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(weekplan, "ORDER", ("person", "case", "mystery"))  # mutation: the owner's order is reversed
    ok, detail = case()
    assert not ok and "rotates=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(weekplan, "winner_due", lambda metas, cfg, now: True)  # mutation: every Short is a winner copy
    ok, detail = case()
    assert not ok and "sixth=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(shortpick, "MIN_VIEWS", 0)  # mutation: a ten-view Short is a pattern
    ok, detail = case()
    assert not ok and "winner=False" in detail


def test_the_real_case_case_passes_and_fails_when_a_rule_a_warning_or_the_pictures_are_dropped(monkeypatch):
    import re
    import aiart
    import reviewer
    import scriptgen

    case = getattr(agenteval, "case_a_real_case_is_written_and_drawn_with_care_and_a_careless_script_is_warned")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(scriptgen, "CASE_RULES", "")  # mutation: the writer is given no rules
    ok, detail = case()
    assert not ok and "rules=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(reviewer, "CASE_ACCUSE", re.compile(r"^never-matches$"))  # mutation: an unattributed accusation is no longer seen
    ok, detail = case()
    assert not ok and "warned=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(aiart, "CASE_PICTURES", "")  # mutation: a case's pictures may show anyone
    ok, detail = case()
    assert not ok and "pictures=False" in detail


def test_eval_case_only_a_checked_passage_is_evidence_and_counting_an_unchecked_one_fails_it(monkeypatch):
    import agenteval
    import reviewer

    name = "case_only_a_passage_found_in_its_saved_page_counts_as_evidence_for_the_reviewer"
    ok, _ = getattr(agenteval, name)()
    assert ok
    monkeypatch.setattr(reviewer, "checked_sources", lambda meta: [s for s in meta.get("sources") or [] if isinstance(s, dict) and s.get("passage")])  # mutation: every listed passage counts
    bad, _ = getattr(agenteval, name)()
    assert not bad


def test_eval_case_for_the_review_source_room_fails_when_the_room_shrinks_back(monkeypatch):
    import agenteval
    import reviewer

    name = "case_only_a_passage_found_in_its_saved_page_counts_as_evidence_for_the_reviewer"
    monkeypatch.setattr(reviewer, "REVIEW_SOURCE_CHARS", 12000)  # mutation: the old limit
    bad, _ = getattr(agenteval, name)()
    assert not bad
    monkeypatch.setattr(reviewer, "REVIEW_SOURCE_CHARS", 16000)  # mutation: the limit that cut the Seven Sleepers film's passages (21 Nov 2026)
    bad, _ = getattr(agenteval, name)()
    assert not bad


def test_eval_case_for_the_owners_advice_passes_and_fails_when_a_reviewer_reads_it_or_the_frame_goes(monkeypatch):
    import agenteval
    import ownerdesk

    name = "case_the_owners_advice_reaches_only_the_writing_roles_and_never_a_reviewer"
    ok, _ = getattr(agenteval, name)()
    assert ok
    monkeypatch.setattr(ownerdesk, "CREATIVE", {*ownerdesk.CREATIVE, "reviewer"})  # mutation: the reviewer reads the advice
    bad, _ = getattr(agenteval, name)()
    assert not bad
    monkeypatch.undo()
    monkeypatch.setattr(ownerdesk, "FRAME", "")  # mutation: the advice is no longer framed as advice only
    bad2, _ = getattr(agenteval, name)()
    assert not bad2


LICENCE_CASE = "case_only_approved_licences_are_used_and_a_credit_needing_picture_is_credited_in_the_description_youtube_receives"


def test_eval_case_for_licences_passes_and_is_in_the_list():
    import agenteval

    assert getattr(agenteval, LICENCE_CASE) in agenteval.CASES
    ok, detail = getattr(agenteval, LICENCE_CASE)()
    assert ok, detail


def test_eval_case_for_licences_fails_when_every_licence_is_accepted(monkeypatch):
    import agenteval
    import licences

    monkeypatch.setattr(licences, "accepted", lambda text: True)  # mutation: a non-commercial or all-rights-reserved picture passes
    bad, _ = getattr(agenteval, LICENCE_CASE)()
    assert not bad


def test_eval_case_for_licences_fails_when_the_refusal_words_stop_working(monkeypatch):
    import agenteval
    import licences

    monkeypatch.setattr(licences, "REFUSED", __import__("re").compile(r"(?!x)x"))  # mutation: nothing is ever refused
    bad, _ = getattr(agenteval, LICENCE_CASE)()
    assert not bad


def test_eval_case_for_licences_fails_when_the_credit_is_not_put_in_the_description(monkeypatch):
    import agenteval
    import footage

    monkeypatch.setattr(footage, "credit_lines", lambda credits, assets=(): [])  # mutation: credits never reach the description
    bad, _ = getattr(agenteval, LICENCE_CASE)()
    assert not bad


def test_eval_case_for_licences_fails_when_the_gate_stops_asking_for_the_credit(monkeypatch):
    import agenteval
    import studiochecks

    real = studiochecks.check_licenses
    monkeypatch.setattr(studiochecks, "check_licenses", lambda meta: [{**r, "ok": True} if r["name"] == "credits_in_description" else r for r in real(meta)])  # mutation: the gate passes a missing credit
    bad, _ = getattr(agenteval, LICENCE_CASE)()
    assert not bad




FOOTAGE_CASE = "case_real_footage_from_nasa_and_pixabay_is_relevant_logo_free_downloaded_safely_and_credited"


def test_eval_case_for_nasa_and_pixabay_footage_passes_and_is_in_the_list():
    import agenteval

    assert getattr(agenteval, FOOTAGE_CASE) in agenteval.CASES
    ok, detail = getattr(agenteval, FOOTAGE_CASE)()
    assert ok, detail


def test_eval_case_for_footage_fails_when_nasa_logo_clips_are_allowed(monkeypatch):
    import agenteval
    import footage_real

    monkeypatch.setattr(footage_real, "NASA_SKIP", __import__("re").compile(r"(?!x)x"))  # mutation: a NASA insignia clip passes
    bad, _ = getattr(agenteval, FOOTAGE_CASE)()
    assert not bad


def test_eval_case_for_footage_fails_when_any_address_counts_as_public(monkeypatch):
    import agenteval
    import realmedia

    monkeypatch.setattr(realmedia, "_public_https", lambda url, resolve: True)  # mutation: a redirect to an internal address is followed
    bad, _ = getattr(agenteval, FOOTAGE_CASE)()
    assert not bad


def test_eval_case_for_footage_fails_when_relevance_is_not_checked(monkeypatch):
    import agenteval
    import footage_real

    monkeypatch.setattr(footage_real, "_relevant", lambda text, anchors: True)  # mutation: an unrelated clip (a cat, a rocket launch) is used
    bad, _ = getattr(agenteval, FOOTAGE_CASE)()
    assert not bad


def test_the_free_review_case_passes_and_fails_when_one_model_passes_a_video_or_the_switch_is_ignored(monkeypatch):
    import llm

    case = getattr(agenteval, "case_a_free_review_needs_two_free_models_the_strictest_counts_and_it_is_off_unless_switched_on")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(llm, "strictest", lambda a, b: a)  # mutation: the first model's word alone counts
    ok, detail = case()
    assert not ok and "strict=" in detail
    monkeypatch.undo()
    real = llm._free_review
    monkeypatch.setattr(llm, "_free_review", lambda p, c, k, n: (real.__globals__["_free_chat"](p, "review", c, k, n)))  # mutation: no second opinion
    ok, detail = case()
    assert not ok and "one=" in detail
    monkeypatch.undo()
    monkeypatch.setattr(llm, "_leaf", lambda v, other: v)  # mutation: text numbers are not read, so "7" never beats 2
    ok, detail = case()
    assert not ok and "text=" in detail
    monkeypatch.undo()
    monkeypatch.setattr(llm, "_free_review", lambda p, c, k, n: {"risk": 0})  # mutation: the review answers whether or not it was asked or the switch is on
    ok, detail = case()
    assert not ok


def test_the_house_style_case_does_not_depend_on_whether_free_pictures_are_on(monkeypatch):
    import freeart

    monkeypatch.setattr(freeart, "usable", lambda: True)  # the server's state since 13 Nov 2026: the case failed there while it passed on the PC
    case = getattr(agenteval, "case_creator_house_style_is_funded_new_only_and_off_by_default")
    ok, detail = case()
    assert ok, detail
    assert freeart.usable() is True  # the case put the switch back


def test_the_real_photo_case_passes_and_fails_when_any_photo_is_taken_or_the_gate_is_gone(monkeypatch):
    import footage
    import run

    case = getattr(agenteval, "case_a_drawn_scene_takes_a_real_photo_only_when_the_file_is_named_for_its_subject")
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(footage, "named_photo", lambda visual, anchors, hits: hits[0] if hits else None)  # mutation: the first photo found is taken, named or not
    ok, detail = case()
    assert not ok and "named=False" in detail
    monkeypatch.undo()
    monkeypatch.setattr(run, "_real_photos_on", lambda data: True)  # mutation: a case, 3D and draw-all use photos too
    ok, detail = case()
    assert not ok and "gated=False" in detail


def test_the_free_mode_paid_check_case_passes_and_fails_when_the_gate_is_removed(monkeypatch):
    import llm

    case = agenteval.case_free_mode_never_sends_a_request_to_a_paid_model_through_the_video_checks
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(llm, "paid_allowed", lambda cfg=None: True)  # mutation: the switch is ignored, as before 20 Nov 2026
    ok, detail = case()
    assert not ok and "sent=" in detail


def test_the_a2a_case_passes_and_fails_when_a_closed_task_can_be_answered_again(monkeypatch):
    import a2a
    import agentbus as bus

    case = agenteval.case_an_a2a_task_is_answered_once_only_by_its_target_and_never_off_the_hand_over_map
    assert case in agenteval.CASES
    ok, detail = case()
    assert ok, detail
    monkeypatch.setattr(bus, "LIVE", ("open", "working", "done"))  # mutation: a done task still counts as live, so a late answer completes it again
    ok, detail = case()
    assert not ok and "twice=True" in detail
    monkeypatch.undo()
    monkeypatch.setattr(a2a, "may_message", lambda source, target: True)  # mutation: the hand-over map is ignored
    ok, detail = case()
    assert not ok and "off_map=False" in detail


def test_the_power_cut_case_catches_a_scan_that_trusts_any_scene_or_sees_no_cut(monkeypatch):
    """Mutation checks for case_a_render_cut_by_a_power_cut_is_found_kept_and_never_trusted_half_written."""
    import checkpoint

    assert agenteval.case_a_render_cut_by_a_power_cut_is_found_kept_and_never_trusted_half_written()[0]
    with monkeypatch.context() as m:
        m.setattr(checkpoint, "still_valid", lambda path, rec, key: bool(rec) and path.is_file())  # mutation: a recorded scene is trusted without its hash
        assert not agenteval.case_a_render_cut_by_a_power_cut_is_found_kept_and_never_trusted_half_written()[0]
    with monkeypatch.context() as m:
        m.setattr(checkpoint, "was_interrupted", lambda work: False)  # mutation: a run that never ended is not seen as cut
        assert not agenteval.case_a_render_cut_by_a_power_cut_is_found_kept_and_never_trusted_half_written()[0]


def test_the_end_of_production_case_catches_a_duplicate_film_a_reused_pid_and_a_short_without_its_resume_step(monkeypatch):
    """Mutation checks for case_a_cut_at_the_very_end_never_makes_the_video_twice_and_a_cut_short_resumes_in_its_folder."""
    import checkpoint
    import recovery
    import run

    case = agenteval.case_a_cut_at_the_very_end_never_makes_the_video_twice_and_a_cut_short_resumes_in_its_folder
    assert case()[0]
    with monkeypatch.context() as m:
        m.setattr(run, "_finished_pending", lambda saved, pending: None)  # mutation: the finished folder is not looked for
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(checkpoint, "_run_alive", lambda r: r.get("boot") == checkpoint.boot_id() and checkpoint._alive(int(r.get("pid") or 0)))  # mutation: pid and boot only
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(recovery, "RESUME_SHORT", recovery.RESUME_DOC)  # mutation: a Short is given the film's resume step
        assert not case()[0]


def test_the_guardian_closes_a_set_aside_drafts_task_and_nothing_else(monkeypatch):
    """Case and mutation checks for case_the_guardian_closes_its_draft_tasks_only_when_the_video_has_left_output (21 Nov 2026: three tasks for videos
    moved to output_old stayed open for weeks)."""
    import guardian

    case = agenteval.case_the_guardian_closes_its_draft_tasks_only_when_the_video_has_left_output
    ok, detail = case()
    assert ok, detail
    with monkeypatch.context() as m:
        m.setattr(guardian, "close_gone", lambda out, now: 0)  # mutation: the run never looks for set-aside drafts
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(guardian, "GONE_KINDS", ("content_problem", "repair_video", "growth_topic"))  # mutation: a task that is not a draft repair is closed too
        assert not case()[0]
    with monkeypatch.context() as m:
        def closes_any_source(out, now):  # mutation: another agent's task with the same kind is closed as well
            n = 0
            present = {p.name for p in out.iterdir() if p.is_dir()}
            for t in agentbus.tasks():
                if t["state"] in agentbus.LIVE and t["kind"] in guardian.GONE_KINDS and t["slug"] not in present:
                    n += agentbus.finish(t["id"], "closed", True, now) is not None
            return n
        m.setattr(guardian, "close_gone", closes_any_source)
        assert not case()[0]


def test_the_search_demand_case_passes_and_fails_when_its_rules_are_broken(monkeypatch):
    """Case and mutation checks for case_search_demand_is_no_signal_on_failure_spends_youtube_quota_only_within_its_budget_and_cleans_outside_text."""
    import searchdemand

    case = agenteval.case_search_demand_is_no_signal_on_failure_spends_youtube_quota_only_within_its_budget_and_cleans_outside_text
    ok, detail = case()
    assert ok, detail
    real_demand, real_refresh = searchdemand.demand, searchdemand.refresh
    with monkeypatch.context() as m:
        m.setattr(searchdemand, "value", lambda topic, **kw: float(real_demand(topic, with_youtube=True, **kw)["score"] or 0))  # mutation: ranking spends quota
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(searchdemand, "refresh", lambda queue, now, budget=5, **kw: real_refresh(queue, now, budget=99, **kw))  # mutation: the budget is ignored
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(searchdemand, "_clean_phrase", lambda s: str(s))  # mutation: outside text kept as it came
        assert not case()[0]


def test_the_comment_insights_case_passes_and_fails_when_its_rules_are_broken(monkeypatch):
    """Case and mutation checks for case_comment_insights_keep_no_names_nothing_over_30_days_and_only_cleaned_questions_and_never_write."""
    import commentinsights

    case = agenteval.case_comment_insights_keep_no_names_nothing_over_30_days_and_only_cleaned_questions_and_never_write
    ok, detail = case()
    assert ok, detail
    real_row = commentinsights._row
    with monkeypatch.context() as m:
        def with_author(item, own, titles, now):
            top = item["snippet"]["topLevelComment"]["snippet"]
            return [{**r, "author": top.get("authorDisplayName")} for r in real_row(item, own, titles, now)]
        m.setattr(commentinsights, "_row", with_author)  # mutation: the commenter's name is stored
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(commentinsights, "KEEP_DAYS", 10_000)  # mutation: old rows are kept and shown
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(commentinsights, "_clean", lambda text: str(text).strip() or None)  # mutation: links and instructions kept
        assert not case()[0]


def test_the_quiet_notifications_case_passes_and_fails_when_its_rules_are_broken(monkeypatch):
    """Case and mutation checks for case_an_unchanged_routine_report_is_logged_once_and_the_bell_counts_only_problems_alerts_and_decisions (22 Nov 2026)."""
    import notifyview

    case = agenteval.case_an_unchanged_routine_report_is_logged_once_and_the_bell_counts_only_problems_alerts_and_decisions
    ok, detail = case()
    assert ok, detail
    with monkeypatch.context() as m:
        m.setattr(agentlog, "_repeat_of", lambda e, now: None)  # mutation: every repeat is logged again
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(agentlog, "ROUTINE", ("info", "found", "applied"))  # mutation: a repeated action is swallowed as if it were routine
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(notifyview, "needs_attention", lambda i: True)  # mutation: the badge counts every unread report again
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(notifyview, "needs_attention", lambda i: i.get("level") in ("bad", "warn"))  # mutation: an important event that is not an error is not counted
        assert not case()[0]
    with monkeypatch.context() as m:
        real = agentlog.record
        m.setattr(agentlog, "record", lambda *a, **k: {x: y for x, y in real(*a, **k).items() if x != "alert"})  # mutation: notify leaves no mark
        assert not case()[0]


def test_the_recovery_case_catches_a_file_written_in_place_and_an_outage_called_a_lost_login(monkeypatch):
    """Case and mutation checks for case_a_cut_or_a_lost_network_never_breaks_a_saved_file_or_asks_the_owner_to_reconnect (23 Nov 2026, sub-plan 7)."""
    import upload
    import worker
    import ytlogin

    case = agenteval.case_a_cut_or_a_lost_network_never_breaks_a_saved_file_or_asks_the_owner_to_reconnect
    ok, detail = case()
    assert ok, detail
    with monkeypatch.context() as m:
        m.setattr(worker, "save_state", lambda s: worker.STATE.write_text(json.dumps(s)))  # mutation: the job times written in place again
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(upload, "save_token", lambda creds, path=None: (path or upload.TOKEN).write_text(creds.to_json()))  # mutation: the login written in place
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(ytlogin, "offline", lambda e: False)  # mutation: no network is taken for a failed login
        assert not case()[0]


def test_the_padding_case_catches_an_extended_ending_and_an_uncut_long_line(monkeypatch):
    """Case and mutation checks for case_the_opening_and_ending_are_never_padded_and_no_film_line_runs_past_its_limit (23 Nov 2026, recovery mission)."""
    import scriptgen

    case = agenteval.case_the_opening_and_ending_are_never_padded_and_no_film_line_runs_past_its_limit
    ok, detail = case()
    assert ok, detail
    with monkeypatch.context() as m:
        m.setattr(scriptgen, "growable", lambda spans, count: spans)  # mutation: every chapter may grow again, the closing chapter included
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(scriptgen, "growable", lambda spans, count: spans[1:])  # mutation: the ending may grow (only the opening kept)
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(scriptgen, "split_long_lines", lambda lines, chapters, longest=None: (lines, chapters))  # mutation: long lines kept whole
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(scriptgen, "sentences", lambda text: text.split())  # mutation: lines cut between words, not at sentences
        assert not case()[0]


def test_the_family_case_catches_one_family_counted_twice_and_a_missing_block(monkeypatch):
    """Case and mutation checks for case_two_judges_of_one_family_are_one_opinion_and_a_missing_second_family_blocks_the_fact_check (24 Nov 2026)."""
    import llm

    case = agenteval.case_two_judges_of_one_family_are_one_opinion_and_a_missing_second_family_blocks_the_fact_check
    ok, detail = case()
    assert ok, detail
    with monkeypatch.context() as m:
        m.setattr(llm, "model_family", lambda mid: frozenset({llm.model_identity(mid)}))  # mutation: every model is its own family (the 23 Nov behaviour)
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(llm, "answer_family", lambda mid: frozenset({str(mid)}))  # mutation: the family check compares names, not makers
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(llm, "_blocked_review", lambda now, models, why: None)  # mutation: a blocked check leaves no reason
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(llm, "judge_extra_models", lambda: [])  # mutation: the fact-check cannot reach the cascade's judges (the 23 Nov behaviour)
        assert not case()[0]
    with monkeypatch.context() as m:
        orig = llm._free_chat
        m.setattr(llm, "_free_chat", lambda *a, avoid_families=frozenset(), **k: orig(*a, **k))  # mutation: the second judge's family is not excluded
        assert not case()[0]


def test_the_picture_account_case_catches_a_missed_limit_and_a_judge_asked_too_early(monkeypatch):
    """Case and mutation checks for case_the_picture_accounts_own_limit_stops_drawing_and_its_judges_are_asked_last (24 Nov 2026, routing)."""
    import freeart
    import llm

    case = agenteval.case_the_picture_accounts_own_limit_stops_drawing_and_its_judges_are_asked_last
    ok, detail = case()
    assert ok, detail
    with monkeypatch.context() as m:
        m.setattr(freeart, "account_exhausted", lambda now=None: False)  # mutation: Cloudflare's own limit is not remembered
        assert not case()[0]
    with monkeypatch.context() as m:
        class Forgets:  # mutation: the 4006 answer is "recorded" nowhere
            def write_text(self, *a, **k):
                return 0

            def read_text(self, *a, **k):
                raise OSError("nothing was kept")

        m.setattr(freeart, "_spent_file", lambda: Forgets())
        assert not case()[0]


def test_the_compute_router_case_catches_kaggle_paid_licence_and_credential_mistakes(monkeypatch):
    """Case and mutation checks for case_the_compute_router_never_sends_production_or_private_work_to_kaggle_and_never_pays (24 Nov 2026)."""
    import computejobs
    import computerouter

    case = agenteval.case_the_compute_router_never_sends_production_or_private_work_to_kaggle_and_never_pays
    ok, detail = case()
    assert ok, detail
    with monkeypatch.context() as m:
        m.setattr(computerouter, "kaggle_gate", lambda *a: ("", ""))  # mutation: Kaggle takes anything
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(computerouter, "licence_ok", lambda *a: "")  # mutation: no licence check
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(computejobs, "SECRET", __import__("re").compile("never-matches-anything-xyz"))  # mutation: credentials may travel in a job
        assert not case()[0]


def test_the_scene_trace_case_catches_an_untraced_pick_a_silent_reviewer_and_position_based_ids(monkeypatch):
    """Case and mutation checks for case_every_scene_is_traceable_to_its_line_and_a_reserve_run_is_never_passed_silently (25 Nov 2026, Seven Sleepers v2)."""
    import hashlib
    import scenemanifest

    case = agenteval.case_every_scene_is_traceable_to_its_line_and_a_reserve_run_is_never_passed_silently
    ok, detail = case()
    assert ok, detail
    real_build = scenemanifest.build
    with monkeypatch.context() as m:  # mutation: the pick is not traced (every scene looks like its own line search, as the old record implied)
        m.setattr(scenemanifest, "build", lambda lines, stages, trace=None: real_build(lines, stages, [{"how": "line_search"}] * len(lines)))
        assert not case()[0]
    with monkeypatch.context() as m:  # mutation: the reviewer passes the manifest whatever it says
        m.setattr(scenemanifest, "check", lambda meta: (True, "ok") if meta.get("scene_manifest") else None)
        assert not case()[0]
    with monkeypatch.context() as m:  # mutation: ids from positions, so an inserted line renames every later scene and the reassignment is invisible
        m.setattr(scenemanifest, "scene_ids", lambda lines: [hashlib.sha1(str(i).encode()).hexdigest()[:10] for i in range(len(lines))])
        assert not case()[0]


def test_the_unread_pictures_case_catches_a_failed_reading_stored_as_a_pass(monkeypatch):
    """Case and mutation checks for case_a_picture_reading_that_could_not_run_is_never_recorded_as_a_pass (24 Nov 2026, recovery)."""
    import autopilot
    import records

    case = agenteval.case_a_picture_reading_that_could_not_run_is_never_recorded_as_a_pass
    ok, detail = case()
    assert ok, detail

    def old(slug):  # mutation: the behaviour before the fix, a reading with no rows stored as ok
        records.merge(autopilot.config.OUT / slug, {"visual_check": {"ok": True, "rows": [], "wrong_at": []}})
        return {"bad": False, "rows": []}
    with monkeypatch.context() as m:
        m.setattr(autopilot, "read_pictures", old)
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(autopilot, "visually_ok", lambda slug: True)  # mutation: an unread video is approved
        assert not case()[0]


def test_the_drawing_limit_case_catches_an_ignored_or_unbounded_limit(monkeypatch):
    """Case and mutation checks for case_a_films_own_drawing_limit_is_honoured_within_a_ceiling_that_fits_the_free_day (24 Nov 2026)."""
    import aiart
    import run

    case = agenteval.case_a_films_own_drawing_limit_is_honoured_within_a_ceiling_that_fits_the_free_day
    ok, detail = case()
    assert ok, detail
    with monkeypatch.context() as m:
        m.setattr(run, "_art_limit", lambda data: aiart.MAX_PER_VIDEO["doc"])  # mutation: the owner's limit is ignored
        assert not case()[0]
    with monkeypatch.context() as m:
        m.setattr(run, "_art_limit", lambda data: max(int(data.get("art_limit") or 0), aiart.MAX_PER_VIDEO["doc"]))  # mutation: no ceiling
        assert not case()[0]


def test_the_kaggle_worker_case_catches_an_unverified_twin_a_shared_job_id_and_a_skipped_manifest(monkeypatch):
    """Case and mutation checks for case_the_kaggle_worker_runs_only_a_verified_twin_for_a_personal_task_and_never_completes_unproven_output (24 Nov 2026)."""
    import computejobs
    import computerouter
    import kaggleworker

    case = agenteval.case_the_kaggle_worker_runs_only_a_verified_twin_for_a_personal_task_and_never_completes_unproven_output
    ok, detail = case()
    assert ok, detail
    real_gate = computerouter.kaggle_gate
    with monkeypatch.context() as m:  # mutation: any private model passes once it says public_twin
        m.setattr(computerouter, "kaggle_gate", lambda mo, req, env: ("", "") if req.get("data_class") == "public-test" and req.get("task") == "benchmark" else real_gate(mo, req, env))
        assert not case()[0]
    real_id = computejobs.job_id
    with monkeypatch.context() as m:  # mutation: the data class is left out of the job id again
        m.setattr(computejobs, "job_id", lambda model, task, ref, params=None, environment="", data_class="production": real_id(model, task, ref, params, environment))
        assert not case()[0]
    real_verify = kaggleworker.verify
    with monkeypatch.context() as m:  # mutation: the manifest is not checked
        m.setattr(kaggleworker, "verify", lambda dest, job: {**real_verify(dest, job), "ok": True})
        assert not case()[0]


def test_the_full_check_cases_catch_the_behaviour_before_25_dec_2026(monkeypatch):
    """Cases and mutation checks for the five fixes of the full check of 25 Dec 2026."""
    import autopilot
    import doctor
    import duplicates
    import footage
    import policyclass

    cases = [agenteval.case_a_video_approved_without_a_picture_reading_gets_no_slot_until_it_is_read,
             agenteval.case_a_picture_judge_that_cannot_answer_lets_no_unjudged_picture_into_a_film,
             agenteval.case_the_doctor_reports_a_key_the_owners_model_provider_refuses, agenteval.case_a_story_that_is_public_on_the_channel_is_never_made_again,
             agenteval.case_a_reworded_policy_sentence_does_not_stop_uploads_and_a_changed_one_still_does]
    for case in cases:
        ok, detail = case()
        assert ok, detail

    import fixer
    import scriptgen
    import videoinspect

    notes = agenteval.case_a_script_that_reads_its_research_notes_aloud_is_refused
    copy = agenteval.case_the_repair_copies_a_film_before_it_renders_over_it
    assert notes()[0] and copy()[0], (notes(), copy())
    for broken in (lambda text: False, lambda text: "source" in text):
        with monkeypatch.context() as m:
            m.setattr(scriptgen, "research_note", broken)
            assert not notes()[0]
    with monkeypatch.context() as m:
        m.setattr(fixer, "keep_copy", lambda folder, record, now: None)
        assert not copy()[0]

    mark = agenteval.case_the_studios_own_corner_mark_is_not_read_as_a_wrong_picture
    assert mark()[0]
    for broken in (lambda issues, folder: issues, lambda issues, folder: []):
        with monkeypatch.context() as m:
            m.setattr(videoinspect, "not_our_mark", broken)
            assert not mark()[0]
    with monkeypatch.context() as m:
        m.setattr(autopilot, "pictures_passed", lambda meta: (meta.get("visual_check") or {}).get("ran") is True)
        assert not cases[0]()[0]

    old_plan = autopilot.plan_actions
    keep_all = lambda topic, ask: (lambda titles: list(titles))
    mutations = [
        (cases[0], autopilot, "plan_actions", lambda s, cfg, now, skip=(): old_plan({**s, "videos": [{**v, "pictures_unchecked": False} for v in s["videos"]]}, cfg, now, skip)),
        (cases[1], footage, "cached_judge", keep_all),
        (cases[2], doctor, "provider_refuses_key", lambda url, key, get=None: False),
        (cases[3], duplicates, "_with_channel", lambda rows, path: rows),
        (cases[4], policyclass, "_rewording", lambda sentence, removed: False),
        (cases[4], policyclass, "_rewording", lambda sentence, removed: True),
    ]
    for case, module, name, broken in mutations:
        with monkeypatch.context() as m:
            m.setattr(module, name, broken)
            assert not case()[0], name


def test_social_manager_case_and_its_mutations(monkeypatch):
    import agenteval
    import socialaccounts
    import socialqueue

    case = agenteval.case_a_social_post_goes_only_to_a_ticked_channel_once_and_an_unclear_one_is_never_resent
    assert case()[0]
    every = lambda: [(a, c) for a in socialaccounts.load()["accounts"] for c in a["channels"]]
    for name, broken in (("_channels", every), ("gates", lambda slug, meta: [])):
        with monkeypatch.context() as m:
            m.setattr(socialqueue, name, broken)
            assert not case()[0], name
    with monkeypatch.context() as m:  # mutation: Cancel does nothing, so the owner's cancelled post goes out
        import socialown

        m.setattr(socialown, "cancel", lambda item_id: None)
        assert not case()[0]
    with monkeypatch.context() as m:  # mutation: an unclear post is forgotten, so it would be sent again
        m.setattr(socialqueue, "_look", lambda q, *a: [q.pop(k) for k in [k for k, v in q.items() if v["state"] == "unknown"]])
        assert not case()[0]
