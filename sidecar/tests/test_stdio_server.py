import io
import json
import builtins
import threading

from travel_planner_agent import agent_runtime
from travel_planner_agent.agent_runtime import run_agent_with_repair
from travel_planner_agent.schemas import PlanReport
from travel_planner_agent.stdio_server import (
    configure_standard_streams,
    handle_line,
    main,
    prepare_travel_guide_index,
    process_line,
)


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
                "outbound_departure_time_start": "08:00",
                "outbound_departure_time_end": "12:00",
                "return_departure_time_start": "14:00",
                "return_departure_time_end": "19:00",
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
                "outbound_departure_time_start": "08:00",
                "outbound_departure_time_end": "12:00",
                "return_departure_time_start": "14:00",
                "return_departure_time_end": "19:00",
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


def test_configure_standard_streams_reconfigures_stdin_for_utf8(monkeypatch):
    class FakeStream:
        def __init__(self):
            self.encoding = None

        def reconfigure(self, *, encoding):
            self.encoding = encoding

    fake_stdin = FakeStream()
    fake_stdout = FakeStream()
    fake_stderr = FakeStream()
    monkeypatch.setattr("sys.stdin", fake_stdin)
    monkeypatch.setattr("sys.stdout", fake_stdout)
    monkeypatch.setattr("sys.stderr", fake_stderr)

    configure_standard_streams()

    assert fake_stdin.encoding == "utf-8"
    assert fake_stdout.encoding == "utf-8"
    assert fake_stderr.encoding == "utf-8"


def test_handle_line_returns_error_when_invalid_unicode_is_rejected():
    invalid_preference = "broken" + chr(0xDCAA)
    line = json.dumps(
        {
            "id": "req_invalid_unicode",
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
                "preference_tags": [invalid_preference],
            },
        }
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
                "outbound_departure_time_start": "08:00",
                "outbound_departure_time_end": "12:00",
                "return_departure_time_start": "14:00",
                "return_departure_time_end": "19:00",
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


def test_handle_line_returns_terminal_error_when_generation_deadline_is_exceeded():
    def generate(request, progress):
        raise RuntimeError("Sidecar generation deadline exceeded before weather fetch")

    line = json.dumps(
        {
            "id": "req_generation_deadline",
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

    event = json.loads(handle_line(line, generate)[0])

    assert event["type"] == "error"
    assert event["id"] == "req_generation_deadline"
    assert event["code"] == "GENERATION_FAILED"
    assert event["details"]["error"] == "Sidecar generation deadline exceeded before weather fetch"


def test_handle_line_returns_authentication_failed_for_401_errors():
    def generate(request, progress):
        raise RuntimeError("Error code: 401; Unauthorized")

    line = json.dumps(
        {
            "id": "req_auth_error",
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
        },
        ensure_ascii=False,
    )

    event = json.loads(handle_line(line, generate)[0])

    assert event["type"] == "error"
    assert event["code"] == "AUTHENTICATION_FAILED"
    assert "authentication" in event["message"].lower()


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
            "outbound_departure_time_start": "08:00",
            "outbound_departure_time_end": "12:00",
            "return_departure_time_start": "14:00",
            "return_departure_time_end": "19:00",
            "budget_min": 1500,
            "budget_max": 3000,
        },
    }

    process_line(json.dumps(request, ensure_ascii=False), generate, emitted.append)

    assert [json.loads(line)["type"] for line in emitted] == ["progress", "result"]


def test_process_line_emits_error_for_agent_runtime_invocation_timeout(monkeypatch):
    class HangingAgent:
        def invoke(self, payload, config=None):
            threading.Event().wait()

    monkeypatch.setattr(agent_runtime, "AGENT_INVOCATION_TIMEOUT_SECONDS", 0.01)
    emitted = []
    request = {
        "id": "req_runtime_timeout",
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

    process_line(
        json.dumps(request),
        lambda plan_request, progress: run_agent_with_repair(
            HangingAgent(), plan_request, progress
        ),
        emitted.append,
    )

    event = next(
        json.loads(line) for line in emitted if json.loads(line)["type"] == "error"
    )
    assert event["type"] == "error"
    assert event["id"] == "req_runtime_timeout"
    assert event["code"] == "GENERATION_FAILED"
    assert "timed out during first_generation" in event["details"]["error"]


def test_main_prepares_travel_guide_index_before_processing_input(monkeypatch):
    calls = []

    monkeypatch.setattr(
        "travel_planner_agent.stdio_server.configure_standard_streams",
        lambda: calls.append("streams"),
    )
    monkeypatch.setattr(
        "travel_planner_agent.stdio_server.prepare_travel_guide_index",
        lambda: calls.append("index"),
    )
    monkeypatch.setattr(
        "travel_planner_agent.stdio_server.process_line",
        lambda line, generate, emit: calls.append(("process", line)),
    )
    monkeypatch.setattr("sys.stdin", io.StringIO('{"id":"req_001","type":"generate_plan","payload":{"departure_city":"上海","destination_city":"杭州","departure_date":"2026-08-10","return_date":"2026-08-12","outbound_departure_time_start":"08:00","outbound_departure_time_end":"12:00","return_departure_time_start":"14:00","return_departure_time_end":"19:00","budget_min":1500,"budget_max":3000}}\\n'))

    assert main() == 0
    assert calls[:2] == ["streams", "index"]
    assert calls[2][0] == "process"


def test_prepare_travel_guide_index_skips_heavy_import_when_guide_is_missing(tmp_path, monkeypatch):
    real_import = builtins.__import__

    def fail_on_index_import(name, *args, **kwargs):
        if name == "travel_planner_agent.rag.index_travel_guide":
            raise AssertionError("index module should not be imported without a guide file")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fail_on_index_import)

    prepare_travel_guide_index(tmp_path)
