from datetime import datetime, timezone

import scheduler

UTC = timezone.utc
SLOTS = [{"day": "thu", "time": "15:00"}, {"day": "fri", "time": "18:00"}]  # fixed here: the studio's own times are in config/audience.json and may change


def at(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def test_next_slot_is_the_earliest():
    now = at("2026-10-19T12:00:00Z")  # Monday
    assert scheduler.to_rfc3339(scheduler.next_slot(now, SLOTS, [])) == "2026-10-22T19:00:00Z"


def test_the_studios_own_slots_come_from_the_audience_file():
    import audience

    assert scheduler.SLOTS_DEFAULT == audience.load()["slots"]


def test_respects_min_lead():
    now = at("2026-10-22T18:00:00Z")  # 1 h before Thursday's slot, lead 24 h
    assert scheduler.to_rfc3339(scheduler.next_slot(now, SLOTS, [])) == "2026-10-23T22:00:00Z"


def test_skips_taken_slot():
    now = at("2026-10-19T12:00:00Z")
    taken = [at("2026-10-22T19:00:00Z")]
    assert scheduler.to_rfc3339(scheduler.next_slot(now, SLOTS, taken)) == "2026-10-23T22:00:00Z"


def test_dst_change():
    sun = [{"day": "sun", "time": "10:00"}]
    assert scheduler.to_rfc3339(scheduler.next_slot(at("2026-10-24T00:00:00Z"), sun, [], 0)) == "2026-10-25T14:00:00Z"
    assert scheduler.to_rfc3339(scheduler.next_slot(at("2026-10-30T00:00:00Z"), sun, [], 0)) == "2026-11-01T15:00:00Z"


def test_to_rfc3339_and_local():
    d = at("2026-10-23T22:00:00Z")
    assert scheduler.to_rfc3339(d) == "2026-10-23T22:00:00Z"
    assert scheduler.fmt_local(d, "Asia/Dhaka") == "Sat 24 Oct, 04:00"
