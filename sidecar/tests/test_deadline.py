from travel_planner_agent.deadline import DEFAULT_GENERATION_TIMEOUT_SECONDS


def test_default_generation_deadline_matches_desktop_sidecar_timeout_floor():
    assert DEFAULT_GENERATION_TIMEOUT_SECONDS >= 420.0
