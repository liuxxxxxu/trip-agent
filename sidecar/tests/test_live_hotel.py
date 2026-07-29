from datetime import date
import asyncio

import pytest

from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.live_hotel import (
    _accommodations_from_hotel_payload,
    _fetch_live_hotel_options,
    fetch_live_hotel_options_async,
    _hotel_search_places,
    format_hotel_evidence_context,
)
from travel_planner_agent.schemas import AccommodationOption, PlanRequest


class FakeHotelSearchTool:
    name = "hotel_searchHotels"

    def __init__(self):
        self.calls = []

    def invoke(self, args, **_kwargs):
        self.calls.append(args)
        hotel_index = len(self.calls)
        return {
            "success": True,
            "hotelInformationList": [
                {
                    "hotelId": f"hotel-{hotel_index}",
                    "name": f"\u676d\u5dde\u9152\u5e97{hotel_index}",
                    "address": str(args["place"]),
                    "price": {"message": f"{300 + hotel_index} CNY"},
                }
            ],
        }


def sample_request(**overrides):
    data = {
        "departure_city": "\u4e0a\u6d77",
        "destination_city": "\u676d\u5dde",
        "departure_date": date(2026, 8, 10),
        "return_date": date(2026, 8, 12),
        "outbound_departure_time_start": "08:00",
        "outbound_departure_time_end": "12:00",
        "return_departure_time_start": "14:00",
        "return_departure_time_end": "18:00",
        "budget_min": 1500,
        "budget_max": 3000,
        "preference_tags": ["\u8f7b\u677e"],
        "freeform_requirements": "",
    }
    data.update(overrides)
    return PlanRequest(**data)


def test_format_hotel_evidence_context_lists_provider_facts():
    option = AccommodationOption(
        name="\u957f\u6c99\u9ec4\u571f\u5cad\u9152\u5e97",
        reason="fallback reason",
        location_note="\u9ec4\u571f\u5cad\u8def296\u53f7",
        realtime_verified=True,
        hotel_id="hotel-1",
        price_summary="3\u665a\u603b\u4ef7\uff1a733CNY\uff08\u7ea6244.33CNY/\u665a\uff09",
        room_summary="\u5927\u5e8a\u623f\u53ef\u8ba2",
        cancellation_note="\u5165\u4f4f\u524d1\u5929\u53ef\u53d6\u6d88",
    )

    context = format_hotel_evidence_context([option])

    assert "Verified live hotel candidates" in context
    assert "\u957f\u6c99\u9ec4\u571f\u5cad\u9152\u5e97" in context
    assert "\u9ec4\u571f\u5cad\u8def296\u53f7" in context
    assert "3\u665a\u603b\u4ef7\uff1a733CNY\uff08\u7ea6244.33CNY/\u665a\uff09" in context
    assert "\u5927\u5e8a\u623f\u53ef\u8ba2" in context
    assert "\u5165\u4f4f\u524d1\u5929\u53ef\u53d6\u6d88" in context
    assert "fallback reason" not in context


def test_format_hotel_evidence_context_returns_empty_for_no_verified_hotels():
    option = AccommodationOption(
        name="\u957f\u6c99\u4f4f\u5bbf\u5efa\u8bae",
        reason="\u975e\u5b9e\u65f6\u4f4f\u5bbf\u5efa\u8bae",
        location_note="\u957f\u6c99\u6838\u5fc3\u5546\u5708",
        realtime_verified=False,
    )

    assert format_hotel_evidence_context([option]) == ""


def test_accommodations_from_rollinggo_hotel_information_list_payload():
    options = _accommodations_from_hotel_payload(
        [
            {
                "type": "text",
                "text": '{"success":true,"hotelInformationList":[{'
                '"hotelId":2865632,'
                '"name":"\\u676d\\u5dde\\u57ce\\u4e1c\\u6587\\u6f9c\\u5927\\u9152\\u5e97",'
                '"address":"\\u7ecd\\u5174\\u8def95\\u53f7",'
                '"price":{"message":"\\u67e5\\u4ef7\\u6210\\u529f\\u30022\\u665a\\u603b\\u4ef7\\uff1a830CNY"}'
                "}]}",
            }
        ]
    )

    assert len(options) == 1
    assert options[0].name == "\u676d\u5dde\u57ce\u4e1c\u6587\u6f9c\u5927\u9152\u5e97"
    assert options[0].hotel_id == "2865632"
    assert options[0].location_note == "\u7ecd\u5174\u8def95\u53f7"
    assert options[0].price_summary == "\u67e5\u4ef7\u6210\u529f\u30022\u665a\u603b\u4ef7\uff1a830CNY"
    assert options[0].realtime_verified is True


def test_accommodations_from_hotel_payload_keeps_six_provider_hotels():
    hotels = ",".join(
        "{"
        f'"hotelId":"hotel-{index}",'
        f'"name":"\\u676d\\u5dde\\u9152\\u5e97{index}",'
        f'"address":"\\u4f4d\\u7f6{index}",'
        f'"price":{{"message":"{300 + index} CNY"}}'
        "}"
        for index in range(1, 7)
    )

    options = _accommodations_from_hotel_payload(
        [{"type": "text", "text": f'{{"success":true,"hotelInformationList":[{hotels}]}}'}]
    )

    assert len(options) == 6
    assert options[-1].name == "\u676d\u5dde\u9152\u5e976"


def test_accommodations_from_hotel_payload_keeps_thirty_provider_candidates():
    options = _accommodations_from_hotel_payload(
        {
            "success": True,
            "hotelInformationList": [
                {
                    "hotelId": f"hotel-{index}",
                    "name": f"\u676d\u5dde\u9152\u5e97{index}",
                    "address": f"\u4f4d\u7f6e{index}",
                    "price": {"message": f"{300 + index} CNY"},
                }
                for index in range(30)
            ],
        }
    )

    assert len(options) == 30
    assert options[-1].hotel_id == "hotel-29"


def test_accommodations_from_hotel_payload_includes_search_area_in_reason():
    options = _accommodations_from_hotel_payload(
        {
            "success": True,
            "hotelInformationList": [
                {
                    "hotelId": "west-lake-1",
                    "name": "\u676d\u5dde\u897f\u6e56\u9152\u5e97",
                    "address": "\u897f\u6e56\u8def1\u53f7",
                    "price": {"message": "520 CNY"},
                }
            ],
        },
        search_place="\u676d\u5dde\u897f\u6e56",
    )

    assert options[0].reason.startswith("\u9760\u8fd1")
    assert "杭州西湖" in options[0].reason
    assert "520 CNY" in options[0].reason
    assert "\u6027\u4ef7\u6bd4" in options[0].reason
    assert "\u5339\u914d\u4f4f\u5bbf\u7247\u533a" not in options[0].reason
    assert "\u9884\u7b97\u53c2\u8003" not in options[0].reason
    assert not options[0].reason.startswith("\u9152\u5e97 MCP")


def test_accommodations_from_hotel_payload_reason_reads_like_advantage_summary():
    options = _accommodations_from_hotel_payload(
        {
            "success": True,
            "hotelInformationList": [
                {
                    "hotelId": "center-1",
                    "name": "\u676d\u5dde\u4e2d\u5fc3\u9152\u5e97",
                    "address": "\u676d\u5dde\u5e02\u4e2d\u5fc3\u5730\u94c1\u7ad9\u65c1",
                    "price": {"message": "360 CNY"},
                }
            ],
        },
        search_place="\u676d\u5dde\u5e02\u4e2d\u5fc3",
    )

    reason = options[0].reason

    assert reason.startswith("\u9760\u8fd1\u676d\u5dde\u5e02\u4e2d\u5fc3")
    assert "\u51fa\u884c" in reason
    assert "\u9884\u7b97" in reason
    assert "\u6027\u4ef7\u6bd4" in reason
    assert "\u9884\u8ba2\u524d\u5efa\u8bae\u518d\u6838\u5bf9" in reason
    assert "\u5339\u914d\u4f4f\u5bbf\u7247\u533a" not in reason
    assert "\u9884\u7b97\u53c2\u8003" not in reason
    assert "\u5b9e\u65f6\u641c\u7d22\u8fd4\u56de" not in reason
    assert "\u9152\u5e97 MCP" not in reason


def test_hotel_search_places_include_city_wide_chinese_anchors():
    places = _hotel_search_places(sample_request())

    assert places[0] == ("\u676d\u5dde", "\u57ce\u5e02")
    assert ("\u676d\u5dde\u5e02\u4e2d\u5fc3", "\u5546\u4e1a\u533a") in places
    assert ("\u676d\u5dde\u6838\u5fc3\u666f\u533a", "\u666f\u533a") in places
    assert ("\u676d\u5dde\u9ad8\u94c1\u7ad9", "\u706b\u8f66\u7ad9") in places
    assert ("\u676d\u5dde\u5546\u5708", "\u5546\u4e1a\u533a") in places
    assert ("\u676d\u5dde\u5730\u94c1\u6cbf\u7ebf", "\u5546\u4e1a\u533a") in places


def test_fetch_live_hotel_options_searches_multiple_anchors_when_first_has_results(
    monkeypatch,
):
    fake_search = FakeHotelSearchTool()
    monkeypatch.setattr(
        "travel_planner_agent.live_hotel.load_hotel_mcp_tools",
        lambda *args, **kwargs: [fake_search],
    )

    options = _fetch_live_hotel_options(
        sample_request(),
        ServiceConfig(mcp_hotel_url="http://hotel.test/mcp"),
        deadline=None,
    )

    searched_places = [call["place"] for call in fake_search.calls]
    assert len(searched_places) >= 5
    assert searched_places[1:5] == [
        "\u676d\u5dde\u5e02\u4e2d\u5fc3",
        "\u676d\u5dde\u6838\u5fc3\u666f\u533a",
        "\u676d\u5dde\u9ad8\u94c1\u7ad9",
        "\u676d\u5dde\u5546\u5708",
    ]
    assert len(options) == 6
    assert {option.name for option in options}.issubset(
        {
            "\u676d\u5dde\u9152\u5e971",
            "\u676d\u5dde\u9152\u5e972",
            "\u676d\u5dde\u9152\u5e973",
            "\u676d\u5dde\u9152\u5e974",
            "\u676d\u5dde\u9152\u5e975",
            "\u676d\u5dde\u9152\u5e976",
        }
    )


@pytest.mark.asyncio
async def test_fetch_live_hotel_options_async_searches_anchors_without_parallel_overload(
    monkeypatch,
):
    class ConcurrentSensitiveHotelSearchTool:
        name = "hotel_searchHotels"

        def __init__(self):
            self.calls = []
            self.in_flight = 0

        async def ainvoke(self, args, **_kwargs):
            self.calls.append(args)
            self.in_flight += 1
            try:
                if self.in_flight > 1:
                    raise TimeoutError("provider overloaded by parallel calls")
                await asyncio.sleep(0)
                hotel_index = len(self.calls)
                return {
                    "success": True,
                    "hotelInformationList": [
                        {
                            "hotelId": f"hotel-{hotel_index}",
                            "name": f"\u676d\u5dde\u9152\u5e97{hotel_index}",
                            "address": str(args["place"]),
                            "price": {"message": f"{300 + hotel_index} CNY"},
                        }
                    ],
                }
            finally:
                self.in_flight -= 1

    fake_search = ConcurrentSensitiveHotelSearchTool()

    async def fake_load(*_args, **_kwargs):
        return [fake_search]

    monkeypatch.setattr(
        "travel_planner_agent.live_hotel.load_hotel_mcp_tools_async",
        fake_load,
    )

    options = await fetch_live_hotel_options_async(
        sample_request(),
        ServiceConfig(mcp_hotel_url="http://hotel.test/mcp"),
    )

    assert len(fake_search.calls) == 6
    assert len(options) == 6


def test_hotel_search_places_puts_user_requested_area_first():
    request = sample_request(
        freeform_requirements="\u60f3\u4f4f\u897f\u6e56\u9644\u8fd1\uff0c\u65b9\u4fbf\u6563\u6b65"
    )

    places = _hotel_search_places(request)

    assert places[0] == ("\u676d\u5dde\u897f\u6e56", "\u666f\u533a")
    assert ("\u676d\u5dde", "\u57ce\u5e02") in places


def test_fetch_live_hotel_options_dedupes_and_prefers_richer_records(monkeypatch):
    class DuplicateHotelSearchTool:
        name = "hotel_searchHotels"

        def __init__(self):
            self.calls = []

        def invoke(self, args, **_kwargs):
            self.calls.append(args)
            if len(self.calls) == 1:
                return {
                    "success": True,
                    "hotelInformationList": [
                        {
                            "hotelId": "same-1",
                            "name": "\u676d\u5dde\u4e2d\u5fc3\u9152\u5e97",
                            "address": "",
                        }
                    ],
                }
            return {
                "success": True,
                "hotelInformationList": [
                    {
                        "hotelId": "same-1",
                        "name": "\u676d\u5dde\u4e2d\u5fc3\u9152\u5e97",
                        "address": "\u5ef6\u5b89\u8def1\u53f7",
                        "price": {"message": "420 CNY"},
                    },
                    {
                        "hotelId": "unique-2",
                        "name": "\u676d\u5dde\u666f\u533a\u9152\u5e97",
                        "address": "\u666f\u533a\u8def2\u53f7",
                        "price": {"message": "520 CNY"},
                    },
                ],
            }

    fake_search = DuplicateHotelSearchTool()
    monkeypatch.setattr(
        "travel_planner_agent.live_hotel.load_hotel_mcp_tools",
        lambda *args, **kwargs: [fake_search],
    )

    options = _fetch_live_hotel_options(
        sample_request(),
        ServiceConfig(mcp_hotel_url="http://hotel.test/mcp"),
        deadline=None,
    )

    assert [option.hotel_id for option in options] == ["same-1", "unique-2"]
    assert options[0].location_note == "\u5ef6\u5b89\u8def1\u53f7"
    assert options[0].price_summary == "420 CNY"


def test_fetch_live_hotel_options_continues_after_anchor_failure(monkeypatch):
    class FlakyHotelSearchTool:
        name = "hotel_searchHotels"

        def __init__(self):
            self.calls = []

        def invoke(self, args, **_kwargs):
            self.calls.append(args)
            if len(self.calls) == 1:
                raise RuntimeError("provider unavailable for anchor")
            return {
                "success": True,
                "hotelInformationList": [
                    {
                        "hotelId": "after-failure",
                        "name": "\u676d\u5dde\u53ef\u7528\u9152\u5e97",
                        "address": "\u6e56\u6ee8\u8def",
                        "price": {"message": "380 CNY"},
                    }
                ],
            }

    fake_search = FlakyHotelSearchTool()
    monkeypatch.setattr(
        "travel_planner_agent.live_hotel.load_hotel_mcp_tools",
        lambda *args, **kwargs: [fake_search],
    )

    options = _fetch_live_hotel_options(
        sample_request(),
        ServiceConfig(mcp_hotel_url="http://hotel.test/mcp"),
        deadline=None,
    )

    assert len(fake_search.calls) >= 2
    assert options[0].hotel_id == "after-failure"


def test_fetch_live_hotel_options_returns_up_to_thirty_deduped_candidates(monkeypatch):
    class ManyHotelSearchTool:
        name = "hotel_searchHotels"

        def __init__(self):
            self.calls = []

        def invoke(self, args, config=None):
            self.calls.append(args)
            call_index = len(self.calls)
            return {
                "success": True,
                "hotelInformationList": [
                    {
                        "hotelId": f"hotel-{call_index}-{index}",
                        "name": f"鏉窞鍊欓€夐厭搴梴{call_index}-{index}",
                        "address": f"鍊欓€夊湴鍧€{call_index}-{index}",
                        "price": {"message": f"{300 + index} CNY"},
                    }
                    for index in range(8)
                ],
            }

    fake_search = ManyHotelSearchTool()
    monkeypatch.setattr(
        "travel_planner_agent.live_hotel.load_hotel_mcp_tools",
        lambda *args, **kwargs: [fake_search],
    )

    options = _fetch_live_hotel_options(
        sample_request(),
        ServiceConfig(mcp_hotel_url="http://hotel.test/mcp"),
        deadline=None,
    )

    assert len(options) == 30
    assert len({option.hotel_id for option in options}) == 30
