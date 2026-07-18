import json

from travel_planner_agent.schemas import PlanReport
from travel_planner_agent.stdio_server import handle_line, process_line


def sample_report() -> PlanReport:
    return PlanReport.model_validate(
        {
            "overview": {
                "destination": "杭州",
                "date_range": "2026-08-10 至 2026-08-12",
                "trip_days": 3,
                "budget_range": "1500-3000 元",
                "preference_fit": "适合轻松旅行",
            },
            "transport": [],
            "weather": {
                "mode": "seasonal_guidance",
                "summary": "使用季节性建议",
                "packing_notes": ["雨具"],
            },
            "accommodations": [],
            "attractions": [],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": [],
        }
    )


def test_handle_line_emits_progress_and_result():
    def generate(request, progress):
        progress("weather", "正在查询天气")
        assert request.destination_city == "杭州"
        return sample_report()

    line = json.dumps(
        {
            "id": "req_001",
            "type": "generate_plan",
            "payload": {
                "departure_city": "上海",
                "destination_city": "杭州",
                "departure_date": "2026-08-10",
                "return_date": "2026-08-12",
                "budget_min": 1500,
                "budget_max": 3000,
                "preference_tags": ["轻松"],
                "freeform_requirements": "",
            },
        },
        ensure_ascii=False,
    )

    output_lines = handle_line(line, generate)
    events = [json.loads(item) for item in output_lines]

    assert events[0]["type"] == "progress"
    assert events[0]["stage"] == "weather"
    assert events[1]["type"] == "result"
    assert events[1]["payload"]["overview"]["destination"] == "杭州"


def test_handle_line_returns_error_for_invalid_json():
    output_lines = handle_line("{bad json", lambda request, progress: sample_report())
    event = json.loads(output_lines[0])

    assert event["type"] == "error"
    assert event["code"] == "INVALID_JSON"


def test_handle_line_returns_error_for_invalid_semantic_request():
    line = json.dumps(
        {
            "id": "req_invalid_dates",
            "type": "generate_plan",
            "payload": {
                "departure_city": "上海",
                "destination_city": "杭州",
                "departure_date": "2026-08-12",
                "return_date": "2026-08-10",
                "budget_min": 1500,
                "budget_max": 3000,
            },
        },
        ensure_ascii=False,
    )

    output_lines = handle_line(line, lambda request, progress: sample_report())
    event = json.loads(output_lines[0])

    assert event["type"] == "error"
    assert event["code"] == "INVALID_REQUEST"


def test_handle_line_returns_generation_failed_when_agent_runtime_fails():
    def generate(request, progress):
        raise RuntimeError("Agent did not return a valid PlanReport after one repair attempt.")

    line = json.dumps(
        {
            "id": "req_agent_error",
            "type": "generate_plan",
            "payload": {
                "departure_city": "Shanghai",
                "destination_city": "Hangzhou",
                "departure_date": "2026-08-10",
                "return_date": "2026-08-12",
                "budget_min": 1500,
                "budget_max": 3000,
            },
        },
        ensure_ascii=False,
    )

    event = json.loads(handle_line(line, generate)[0])

    assert event["type"] == "error"
    assert event["code"] == "GENERATION_FAILED"
    assert event["message"] == "Travel plan generation failed."
    assert "Agent did not return a valid PlanReport" in event["details"]["error"]


def test_process_line_emits_progress_before_generation_returns():
    emitted = []

    def generate(request, progress):
        progress("weather", "正在查询天气")
        assert json.loads(emitted[0])["type"] == "progress"
        return sample_report()

    request = {
        "id": "req_streaming",
        "type": "generate_plan",
        "payload": {
            "departure_city": "上海",
            "destination_city": "杭州",
            "departure_date": "2026-08-10",
            "return_date": "2026-08-12",
            "budget_min": 1500,
            "budget_max": 3000,
        },
    }

    process_line(json.dumps(request, ensure_ascii=False), generate, emitted.append)

    assert [json.loads(line)["type"] for line in emitted] == ["progress", "result"]
