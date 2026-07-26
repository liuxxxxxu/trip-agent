from datetime import date

from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.live_hotel import (
    _accommodations_from_hotel_payload,
    _fetch_live_hotel_options,
    _hotel_search_places,
)
from travel_planner_agent.schemas import PlanRequest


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


def test_hotel_search_places_include_city_wide_chinese_anchors():
    places = _hotel_search_places(sample_request())

    assert places[0] == ("\u676d\u5dde", "\u57ce\u5e02")
    assert ("\u676d\u5dde\u5e02\u4e2d\u5fc3", "\u5546\u4e1a\u533a") in places
    assert ("\u676d\u5dde\u6838\u5fc3\u666f\u533a", "\u666f\u533a") in places
    assert ("\u676d\u5dde\u9ad8\u94c1\u7ad9", "\u706b\u8f66\u7ad9") in places
    assert ("\u676d\u5dde\u5546\u5708", "\u5546\u4e1a\u533a") in places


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
    assert len(options) == 3
    assert {option.name for option in options}.issubset(
        {
            "\u676d\u5dde\u9152\u5e971",
            "\u676d\u5dde\u9152\u5e972",
            "\u676d\u5dde\u9152\u5e973",
            "\u676d\u5dde\u9152\u5e974",
            "\u676d\u5dde\u9152\u5e975",
        }
    )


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
