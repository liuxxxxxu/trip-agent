import asyncio
import threading
import time
from datetime import date

import pytest

from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.live_transport import (
    _call_mcp_tool,
    _fetch_live_transport_options_async,
    _mcp_text_payload,
    _select_trains,
    fetch_live_transport_options,
    format_transport_evidence_context,
)
from travel_planner_agent.schemas import PlanRequest, TransportOption


class HangingTool:
    name = "12306_query-tickets"

    async def ainvoke(self, payload):
        await asyncio.sleep(10)
        return [{"text": "{}"}]


@pytest.mark.asyncio
async def test_call_mcp_tool_times_out(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.live_transport.MCP_TOOL_TIMEOUT_SECONDS", 0.01
    )

    with pytest.raises(TimeoutError):
        await _call_mcp_tool(HangingTool(), {"from_station": "上海"})


def test_fetch_live_transport_options_downgrades_when_mcp_loading_times_out(monkeypatch):
    cancellation_observed = threading.Event()

    async def hanging_load_tools(url):
        try:
            await asyncio.sleep(10)
            return []
        except asyncio.CancelledError:
            cancellation_observed.set()
            raise

    monkeypatch.setattr(
        "travel_planner_agent.live_transport._load_12306_mcp_tools",
        hanging_load_tools,
    )
    monkeypatch.setattr(
        "travel_planner_agent.live_transport.MCP_LOAD_TIMEOUT_SECONDS", 0.01
    )
    progress_messages = []

    started_at = time.perf_counter()
    options = fetch_live_transport_options(
        sample_request(),
        ServiceConfig(mcp_12306_url="http://mcp.example"),
        progress=lambda stage, message: progress_messages.append((stage, message)),
    )

    assert time.perf_counter() - started_at < 0.5
    assert options == []
    assert any(
        stage == "transport" and "unavailable" in message
        for stage, message in progress_messages
    )
    assert cancellation_observed.is_set()


def sample_request() -> PlanRequest:
    return PlanRequest(
        departure_city="上海",
        destination_city="天津",
        departure_date=date(2026, 7, 25),
        return_date=date(2026, 7, 27),
        outbound_departure_time_start="11:10",
        outbound_departure_time_end="12:10",
        return_departure_time_start="11:10",
        return_departure_time_end="12:10",
        budget_min=1500,
        budget_max=3500,
    )


def test_mcp_text_payload_parses_first_text_block_json():
    assert _mcp_text_payload([{"type": "text", "text": "{\"success\": true}"}]) == {
        "success": True
    }


def test_format_transport_evidence_context_includes_train_numbers_and_times():
    options = [
        TransportOption(
            direction="outbound",
            train_no="G1252",
            departure_station="上海虹桥",
            arrival_station="淮南南",
            departure_time="11:10",
            arrival_time="16:57",
            duration="05:47",
            seat_summary="二等座: 有",
            price_summary="二等座: 245元",
            reason="实时返回",
            realtime_verified=True,
        ),
        TransportOption(
            direction="return",
            train_no="D5561",
            departure_station="淮南南",
            arrival_station="上海虹桥",
            departure_time="14:20",
            arrival_time="19:10",
            duration="04:50",
            seat_summary="二等座: 有",
            price_summary="二等座: 230元",
            reason="实时返回",
            realtime_verified=True,
        ),
    ]

    context = format_transport_evidence_context(options)

    assert "outbound G1252 上海虹桥->淮南南 11:10-16:57" in context
    assert "return D5561 淮南南->上海虹桥 14:20-19:10" in context


def test_select_trains_prefers_available_in_window_high_speed_options():
    trains = [
        {
            "train_no": "K1",
            "start_time": "11:20",
            "arrive_time": "18:00",
            "duration": "06:40",
            "seats": {"hard_seat": "有"},
        },
        {
            "train_no": "G1252",
            "start_time": "11:10",
            "arrive_time": "16:57",
            "duration": "05:47",
            "seats": {"second_class": "有"},
        },
        {
            "train_no": "G1228",
            "start_time": "11:24",
            "arrive_time": "17:14",
            "duration": "05:50",
            "seats": {"second_class": "无"},
        },
        {
            "train_no": "G738",
            "start_time": "12:20",
            "arrive_time": "17:50",
            "duration": "05:30",
            "seats": {"second_class": "有"},
        },
    ]

    selected = _select_trains(trains, window_start="11:10", window_end="12:10")

    assert [train["train_no"] for train, _ in selected] == ["G1252", "K1", "G738"]
    assert [outside for _, outside in selected] == [False, False, True]


def test_select_trains_looks_at_ten_candidates_to_find_three_available_options():
    trains = [
        {
            "train_no": f"G10{index}",
            "start_time": f"11:{10 + index:02d}",
            "arrive_time": f"12:{10 + index:02d}",
            "duration": "01:00",
            "seats": {"second_class": "无"},
        }
        for index in range(10)
    ]
    for index in (0, 4, 9):
        trains[index]["seats"] = {"second_class": "有"}

    selected = _select_trains(trains, window_start="11:10", window_end="12:30")

    assert [train["train_no"] for train, _ in selected] == ["G100", "G104", "G109"]


def test_select_trains_fills_with_no_ticket_candidate_when_available_options_are_short():
    trains = [
        {
            "train_no": f"G20{index}",
            "start_time": f"11:{10 + index:02d}",
            "arrive_time": f"12:{10 + index:02d}",
            "duration": "01:00",
            "seats": {"second_class": "有" if index in (0, 3) else "无"},
        }
        for index in range(10)
    ]

    selected = _select_trains(trains, window_start="11:10", window_end="12:30")

    assert [train["train_no"] for train, _ in selected] == ["G200", "G203", "G201"]


@pytest.mark.asyncio
async def test_fetch_live_transport_options_builds_realtime_transport(monkeypatch):
    class FakeTool:
        def __init__(self, name):
            self.name = name

        async def ainvoke(self, args):
            if self.name == "12306_query-tickets":
                return [
                    {
                        "type": "text",
                        "text": (
                            "{\"success\": true, \"trains\": ["
                            "{\"train_no\":\"G1252\",\"from_station\":\"上海虹桥\","
                            "\"to_station\":\"天津西\",\"start_time\":\"11:10\","
                            "\"arrive_time\":\"16:57\",\"duration\":\"05:47\","
                            "\"seats\":{\"second_class\":\"有\",\"first_class\":\"4\"}}"
                            "]}"
                        ),
                    }
                ]
            if args["from_station"] != "上海虹桥" or args["to_station"] != "天津西":
                return [
                    {
                        "type": "text",
                        "text": "{\"success\": true, \"data\": []}",
                    }
                ]
            return [
                {
                    "type": "text",
                    "text": (
                        "{\"success\": true, \"data\": ["
                        "{\"train_code\":\"G1252\","
                        "\"prices\":{\"二等座\":\"745.0\",\"一等座\":\"1192.0\"}}"
                        "]}"
                    ),
                }
            ]

    async def fake_load_tools(url):
        return [FakeTool("12306_query-tickets"), FakeTool("12306_query-ticket-price")]

    monkeypatch.setattr(
        "travel_planner_agent.live_transport._load_12306_mcp_tools", fake_load_tools
    )

    options = await _fetch_live_transport_options_async(
        sample_request(), ServiceConfig(mcp_12306_url="http://mcp.example")
    )

    assert len(options) == 2
    assert {option.direction for option in options} == {"outbound", "return"}
    assert all(option.realtime_verified for option in options)
    assert options[0].train_no == "G1252"
    assert "二等座: 745.0元" in options[0].price_summary


@pytest.mark.asyncio
async def test_fetch_live_transport_options_marks_unverified_when_fare_is_missing(monkeypatch):
    class FakeTool:
        def __init__(self, name):
            self.name = name

        async def ainvoke(self, args):
            if self.name == "12306_query-tickets":
                return [
                    {
                        "type": "text",
                        "text": (
                            "{\"success\": true, \"trains\": ["
                            "{\"train_no\":\"G1252\",\"start_time\":\"11:10\","
                            "\"arrive_time\":\"16:57\",\"duration\":\"05:47\","
                            "\"seats\":{\"second_class\":\"available\"}}"
                            "]}"
                        ),
                    }
                ]
            return [
                {
                    "type": "text",
                    "text": "{\"success\": true, \"data\": []}",
                }
            ]

    async def fake_load_tools(url):
        return [FakeTool("12306_query-tickets"), FakeTool("12306_query-ticket-price")]

    monkeypatch.setattr(
        "travel_planner_agent.live_transport._load_12306_mcp_tools", fake_load_tools
    )

    options = await _fetch_live_transport_options_async(
        sample_request(), ServiceConfig(mcp_12306_url="http://mcp.example")
    )

    assert len(options) == 2
    assert all(not option.realtime_verified for option in options)


@pytest.mark.asyncio
async def test_fetch_live_transport_options_marks_unverified_when_fare_has_no_price_value(monkeypatch):
    class FakeTool:
        def __init__(self, name):
            self.name = name

        async def ainvoke(self, args):
            if self.name == "12306_query-tickets":
                return [
                    {
                        "type": "text",
                        "text": (
                            "{\"success\": true, \"trains\": ["
                            "{\"train_no\":\"G1252\",\"start_time\":\"11:10\","
                            "\"arrive_time\":\"16:57\",\"duration\":\"05:47\","
                            "\"seats\":{\"second_class\":\"available\"}}"
                            "]}"
                        ),
                    }
                ]
            return [
                {
                    "type": "text",
                    "text": (
                        "{\"success\": true, \"data\": ["
                        "{\"train_code\":\"G1252\","
                        "\"prices\":{\"second_class\":\"available\"}}"
                        "]}"
                    ),
                }
            ]

    async def fake_load_tools(url):
        return [FakeTool("12306_query-tickets"), FakeTool("12306_query-ticket-price")]

    monkeypatch.setattr(
        "travel_planner_agent.live_transport._load_12306_mcp_tools", fake_load_tools
    )

    options = await _fetch_live_transport_options_async(
        sample_request(), ServiceConfig(mcp_12306_url="http://mcp.example")
    )

    assert len(options) == 2
    assert all(not option.realtime_verified for option in options)
