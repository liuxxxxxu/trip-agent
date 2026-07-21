from datetime import date

import pytest

from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.live_transport import (
    _fetch_live_transport_options_async,
    _mcp_text_payload,
    _select_trains,
)
from travel_planner_agent.schemas import PlanRequest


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
