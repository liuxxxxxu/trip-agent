from datetime import date

import pytest

from travel_planner_agent.agent_runtime import (
    build_agent_user_message,
    extract_plan_report,
    run_agent_with_repair,
    tool_attempts_from_output,
    validate_required_evidence,
)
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
        preference_tags=["food", "relaxed"],
        freeform_requirements="near subway",
    )


def sample_report() -> PlanReport:
    return PlanReport.model_validate(
        {
            "overview": {
                "destination": "Hangzhou",
                "date_range": "2026-08-10 to 2026-08-12",
                "trip_days": 3,
                "budget_range": "1500-3000 CNY",
                "preference_fit": "food and relaxed pace",
            },
            "transport": [],
            "weather": {
                "mode": "unavailable",
                "summary": "unavailable",
                "packing_notes": [],
            },
            "accommodations": [],
            "attractions": [],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": ["weather unavailable", "RAG unavailable"],
        }
    )


def test_build_agent_user_message_contains_structured_request_fields():
    message = build_agent_user_message(sample_request())

    assert "departure_city: Shanghai" in message
    assert "destination_city: Hangzhou" in message
    assert "departure_date: 2026-08-10" in message
    assert "return_date: 2026-08-12" in message
    assert "budget_min: 1500" in message
    assert "preference_tags: food, relaxed" in message
    assert "near subway" in message
    assert "outbound_departure_time_start: 08:00" in message
    assert "outbound_departure_time_end: 12:00" in message
    assert "return_departure_time_start: 14:00" in message
    assert "return_departure_time_end: 19:00" in message


def test_extract_plan_report_accepts_langchain_structured_response():
    report = sample_report()

    assert extract_plan_report({"structured_response": report}) is report
    assert extract_plan_report({"structured_response": report.model_dump()}) == report


def test_validate_required_evidence_accepts_required_tool_calls():
    output = {
        "messages": [
            {"type": "tool_call", "name": "get_weather_context"},
            {"type": "tool_call", "name": "get_transport_context"},
            {"type": "tool_call", "name": "search_baidu_places"},
            {"type": "tool_call", "name": "retrieve_travel_guide_context"},
        ]
    }

    validate_required_evidence(output)


def test_validate_required_evidence_accepts_direct_12306_ticket_call_for_transport():
    output = {
        "messages": [
            {"type": "tool_call", "name": "get_weather_context"},
            {"type": "tool_call", "name": "12306_query-tickets"},
            {"type": "tool_call", "name": "search_baidu_places"},
            {"type": "tool_call", "name": "retrieve_travel_guide_context"},
        ]
    }

    validate_required_evidence(output)


def test_validate_required_evidence_rejects_missing_tool_calls():
    output = {"messages": [{"type": "tool_call", "name": "get_weather_context"}]}

    with pytest.raises(RuntimeError, match="required evidence tools were not attempted"):
        validate_required_evidence(output)


class FakeMessage:
    def __init__(self, name):
        self.name = name


def test_validate_required_evidence_accepts_message_objects():
    validate_required_evidence(
        {
            "messages": [
                FakeMessage("get_weather_context"),
                FakeMessage("get_transport_context"),
                FakeMessage("search_baidu_places"),
                FakeMessage("retrieve_travel_guide_context"),
            ]
        }
    )


def test_validate_required_evidence_accepts_openai_style_tool_calls():
    validate_required_evidence(
        {
            "messages": [
                {
                    "additional_kwargs": {
                        "tool_calls": [
                            {"function": {"name": "get_weather_context"}},
                            {"function": {"name": "get_transport_context"}},
                            {"function": {"name": "search_baidu_places"}},
                            {"function": {"name": "retrieve_travel_guide_context"}},
                        ]
                    }
                }
            ]
        }
    )


def test_tool_attempts_from_output_collects_all_message_tool_names():
    assert tool_attempts_from_output(
        {
            "messages": [
                {"name": "get_weather_context"},
                {"tool_calls": [{"name": "get_transport_context"}]},
                {
                    "additional_kwargs": {
                        "tool_calls": [
                            {"function": {"name": "search_baidu_places"}},
                            {"function": {"name": "retrieve_travel_guide_context"}},
                        ]
                    }
                },
            ]
        }
    ) == {
        "get_weather_context",
        "get_transport_context",
        "search_baidu_places",
        "retrieve_travel_guide_context",
    }


def test_validate_required_evidence_extracts_every_langchain_tool_call_shape():
    class FakeAIMessage:
        tool_calls = [{"name": "retrieve_travel_guide_context"}]

    output = {
        "messages": [
            {
                "tool_calls": [
                    {"name": "get_weather_context"},
                    {"name": "get_transport_context"},
                ]
            },
            {
                "additional_kwargs": {
                    "tool_calls": [
                        {"function": {"name": "search_baidu_places"}},
                    ]
                }
            },
            FakeAIMessage(),
        ]
    }

    validate_required_evidence(output)


def test_run_agent_with_repair_returns_valid_report_after_first_invalid_output():
    calls = []
    report = sample_report()

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append((payload, config))
            if len(calls) == 1:
                return {"structured_response": {"overview": {"destination": "Hangzhou"}}}
            return {
                "structured_response": report,
                "messages": [
                    {"type": "tool_call", "name": "get_weather_context"},
                    {"type": "tool_call", "name": "get_transport_context"},
                    {"type": "tool_call", "name": "search_baidu_places"},
                    {"type": "tool_call", "name": "retrieve_travel_guide_context"},
                ],
            }

    stages = []

    assert run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: stages.append(stage)
    ) == report
    assert len(calls) == 2
    configs = [config for _, config in calls]
    assert all(config is not None for config in configs)
    assert {config["configurable"]["thread_id"] for config in configs} == {
        configs[0]["configurable"]["thread_id"]
    }
    assert stages == ["agent_startup", "agent_generation", "validation", "repair", "validation"]


def test_run_agent_with_repair_raises_clear_error_after_repair_failure():
    class FakeAgent:
        def invoke(self, payload, config=None):
            return {"structured_response": {"overview": {"destination": "Hangzhou"}}}

    with pytest.raises(RuntimeError, match="Agent did not return a valid PlanReport"):
        run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)
