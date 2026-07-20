from datetime import date

import pytest

from travel_planner_agent.agent_orchestrator import generate_plan
from travel_planner_agent.schemas import PlanReport, PlanRequest


def sample_request() -> PlanRequest:
    return PlanRequest(
        departure_city="Shanghai",
        destination_city="Hangzhou",
        departure_date=date(2026, 8, 10),
        return_date=date(2026, 8, 12),
        outbound_departure_time_start="08:00",
        outbound_departure_time_end="12:00",
        return_departure_time_start="14:00",
        return_departure_time_end="19:00",
        budget_min=1500,
        budget_max=3000,
        preference_tags=["food"],
    )


def sample_report() -> PlanReport:
    return PlanReport.model_validate(
        {
            "overview": {
                "destination": "Hangzhou",
                "date_range": "2026-08-10 to 2026-08-12",
                "trip_days": 3,
                "budget_range": "1500-3000 CNY",
                "preference_fit": "food",
            },
            "transport": [],
            "weather": {"mode": "unavailable", "summary": "unavailable", "packing_notes": []},
            "accommodations": [],
            "attractions": [],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": ["downgraded data labeled"],
        }
    )


def test_generate_plan_creates_agent_and_runs_runtime_adapter(monkeypatch):
    created = {}
    fake_agent = object()
    report = sample_report()

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.create_travel_butler_agent",
        lambda config: created.update(agent_config=config) or fake_agent,
    )

    def fake_run(agent, request, progress):
        created["agent"] = agent
        created["request"] = request
        progress("validation", "validated")
        return report

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.run_agent_with_repair", fake_run)

    stages = []
    assert generate_plan(sample_request(), lambda stage, message: stages.append(stage)) == report
    assert created["agent_config"] == "config"
    assert created["agent"] is fake_agent
    assert created["request"] == sample_request()
    assert stages == ["validation"]


def test_generate_plan_surfaces_clear_agent_runtime_error(monkeypatch):
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress: (_ for _ in ()).throw(RuntimeError("Agent did not return a valid PlanReport")),
    )

    with pytest.raises(RuntimeError, match="Agent did not return a valid PlanReport"):
        generate_plan(sample_request(), lambda stage, message: None)
