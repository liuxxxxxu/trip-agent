import json

from travel_planner_agent.schemas import PlanReport
from travel_planner_agent.stdio_server import handle_line


def test_sidecar_protocol_emits_tool_validation_before_result():
    request_line = json.dumps(
        {
            "id": "smoke_tool_validation",
            "type": "generate_plan",
            "payload": {
                "departure_city": "Shanghai",
                "destination_city": "Hangzhou",
                "departure_date": "2026-08-10",
                "return_date": "2026-08-12",
                "outbound_departure_time_start": "08:00",
                "outbound_departure_time_end": "12:00",
                "return_departure_time_start": "14:00",
                "return_departure_time_end": "19:00",
                "budget_min": 1500,
                "budget_max": 3000,
            },
        }
    )

    def fake_generate(request, progress):
        progress("tool_validation", "get_weather_context available for agent mounting.")
        return PlanReport.model_validate(
            {
                "overview": {
                    "destination": "Hangzhou",
                    "date_range": "2026-08-10 to 2026-08-12",
                    "trip_days": 3,
                    "budget_range": "1500-3000 CNY",
                    "preference_fit": "relaxed",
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
                "practical_reminders": [],
            }
        )

    events = [json.loads(line) for line in handle_line(request_line, fake_generate)]

    assert events[-1]["type"] == "result"
    assert events[-1]["id"] == "smoke_tool_validation"
    assert any(
        event["type"] == "progress"
        and event["stage"] == "tool_validation"
        for event in events[:-1]
    )
