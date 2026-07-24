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
            "weather": {
                "mode": "unavailable",
                "summary": "unavailable",
                "packing_notes": [],
            },
            "accommodations": [
                {
                    "name": f"Hotel {index}",
                    "reason": f"Convenient option {index}",
                    "location_note": f"Area {index}",
                }
                for index in range(6)
            ],
            "attractions": [
                {
                    "name": "West Lake",
                    "reason": "Easy to visit",
                    "location_note": "West Lake scenic area",
                }
            ],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": ["downgraded data labeled"],
        }
    )


def test_generate_plan_creates_agent_and_runs_runtime_adapter(monkeypatch):
    created = {}
    fake_agent = object()
    report = sample_report()

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.load_service_config",
        lambda: "config",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.create_travel_butler_agent",
        lambda config: created.update(agent_config=config) or fake_agent,
    )

    def fake_run(agent, request, progress):
        created["agent"] = agent
        created["request"] = request
        progress("validation", "validated")
        return report

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        fake_run,
    )

    stages = []
    assert (
        generate_plan(sample_request(), lambda stage, message: stages.append(stage))
        == report
    )
    assert created["agent_config"] == "config"
    assert created["agent"] is fake_agent
    assert created["request"] == sample_request()
    assert stages == ["validation"]


def test_generate_plan_does_not_replace_agent_transport_after_generation(monkeypatch):
    report = sample_report()
    report.transport = []
    stages = []

    class FakeAgent:
        def invoke(self, payload, config=None):
            return {
                "structured_response": report,
                "messages": [
                    {"type": "tool_call", "name": "get_weather_context"},
                    {"type": "tool_call", "name": "search_train_candidates"},
                    {"type": "tool_call", "name": "search_hotel_candidates"},
                    {"type": "tool_call", "name": "search_baidu_places"},
                    {"type": "tool_call", "name": "retrieve_travel_guide_context"},
                ],
            }

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.load_service_config",
        lambda: object(),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.create_travel_butler_agent",
        lambda config: FakeAgent(),
    )

    returned = generate_plan(
        sample_request(), lambda stage, message: stages.append(stage)
    )

    assert returned.transport == []
    assert stages == ["agent_startup", "agent_generation", "validation"]


def test_generate_plan_does_not_override_agent_weather_after_generation(monkeypatch):
    report = sample_report()
    report.weather = PlanReport.model_validate(
        {
            **report.model_dump(),
            "weather": {
                "mode": "seasonal_guidance",
                "summary": "agent weather guidance",
                "packing_notes": ["umbrella"],
            },
        }
    ).weather

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.load_service_config",
        lambda: "config",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.create_travel_butler_agent",
        lambda config: object(),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress: report,
    )

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert generated.weather == report.weather


def test_generate_plan_surfaces_clear_agent_runtime_error(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.load_service_config",
        lambda: "config",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.create_travel_butler_agent",
        lambda config: object(),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress: (_ for _ in ()).throw(
            RuntimeError("Agent did not return a valid PlanReport")
        ),
    )

    with pytest.raises(RuntimeError, match="Agent did not return a valid PlanReport"):
        generate_plan(sample_request(), lambda stage, message: None)
