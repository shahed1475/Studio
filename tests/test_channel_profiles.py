"""One studio, several channels (29 Dec 2026): every shipped profile loads, and a broken optional key is refused with a clear message."""
import json

import pytest

import channelconfig

FIRST_FOUR = {"documentary", "movie_explainer", "viral_shorts", "movie"}


def test_every_shipped_profile_loads_and_the_first_four_channels_exist():
    rows = channelconfig.load_all()
    assert not [r for r in rows if "error" in r], rows
    assert FIRST_FOUR <= {r["id"] for r in rows}


def test_the_movie_channel_takes_only_public_domain_or_the_owners_own_films():
    assert set(channelconfig.load("movie")["licences"]) <= {"public_domain", "owner"}


def test_no_profile_allows_a_licence_the_studio_refuses():
    for r in channelconfig.load_all():
        assert set(r.get("licences", [])) <= channelconfig.LICENCES


@pytest.mark.parametrize("bad, words", [({"kind": "anime"}, "unknown kind"), ({"formats": ["vlog"]}, "formats"), ({"licences": ["fair_use"]}, "licences"),
                                        ({"platforms": {"myspace": {}}}, "platforms"), ({"platforms": {"tiktok": {"hashtags": ["no hash"]}}}, "hashtags"),
                                        ({"brand": {"colors": ["red"]}}, "hex")])
def test_a_wrong_optional_key_is_refused(bad, words):
    data = {**json.loads((channelconfig.DIR / "documentary.json").read_text()), **bad}
    with pytest.raises(channelconfig.ChannelConfigError, match=words):
        channelconfig.validate(data, "x")


def test_platforms_lists_only_enabled_ones_and_a_missing_profile_gives_none(monkeypatch):
    movie = channelconfig.load("movie")
    assert [p["platform"] for p in channelconfig.platforms(movie)] == ["facebook", "youtube"]
    assert channelconfig.platforms(None) == []
    assert channelconfig.for_meta({"channel": "no-such-channel"}) is None


def test_a_record_without_a_channel_belongs_to_the_default(monkeypatch):
    monkeypatch.delenv("STUDIO_CHANNEL", raising=False)
    assert channelconfig.default_id() == "documentary"
    monkeypatch.setenv("STUDIO_CHANNEL", "viral_shorts")
    assert channelconfig.for_meta({})["id"] == "viral_shorts"


def test_a_make_for_a_channel_takes_the_profiles_look_and_its_approval_rule():
    import run
    assert run.channel_options("viral_shorts", "short") == {"channel": "viral_shorts", "real_footage": 10}
    assert run.channel_options("movie_explainer", "short")["hold"] is True  # every movie explanation waits for the owner
    assert run._make_options(["Northern", "lights", "--channel", "viral_shorts"]) == ("Northern lights", {"channel": "viral_shorts", "real_footage": 10})


def test_a_make_for_a_channel_that_does_not_make_that_format_or_does_not_exist_is_refused():
    import run
    with pytest.raises(SystemExit, match="does not make documentaries"):
        run.channel_options("viral_shorts", "doc")
    with pytest.raises(SystemExit, match="no channel profile"):
        run.channel_options("nope", "short")
    with pytest.raises(SystemExit, match="needs a channel id"):
        run._make_options(["x", "--channel"])


def test_each_channels_own_reference_channels_join_the_study_once(tmp_path, monkeypatch):
    import channelwatch
    monkeypatch.setattr(channelwatch, "REF_FILE", tmp_path / "refs.json")
    (tmp_path / "refs.json").write_text('["@shared", "@dup"]')
    real = channelconfig.load_all
    monkeypatch.setattr(channelconfig, "load_all", lambda: [{**p, "reference_channels": ["@dup", "https://www.youtube.com/@movieguy"]} if p.get("id") == "movie_explainer" else p for p in real()])
    assert channelwatch.load_refs() == ["@shared", "@dup", "https://www.youtube.com/@movieguy"]
    channelwatch.remove_ref("@shared")
    assert json.loads((tmp_path / "refs.json").read_text()) == ["@dup"]  # a profile's channels are never copied into the shared file


def test_a_reference_channel_that_is_not_a_youtube_channel_is_refused():
    data = {**json.loads((channelconfig.DIR / "documentary.json").read_text()), "reference_channels": ["https://tiktok.com/@x"]}
    with pytest.raises(channelconfig.ChannelConfigError, match="not a YouTube channel"):
        channelconfig.validate(data, "x")
