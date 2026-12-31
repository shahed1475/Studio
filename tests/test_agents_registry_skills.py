import agents


def test_every_agent_has_a_skill_that_exists():
    assert all(agents.skill_of(n) for n in agents.AGENTS)
    assert not [p for p in agents.problems() if "skill" in p]


def test_an_unknown_agent_has_no_skill():
    assert agents.skill_of("nobody") is None
