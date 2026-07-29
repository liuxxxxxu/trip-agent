from datetime import date, timedelta
import logging
import json

from travel_planner_agent.tools import travel_butler_tools
from travel_planner_agent.tools.accommodation import (
    downgrade_to_accommodation_guidance,
    is_generic_accommodation_name,
    rank_accommodation_candidates,
    rank_accommodations,
)
from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.schemas import AccommodationOption, Recommendation, WeatherSection
from travel_planner_agent.tools.maps import (
    BAIDU_PLACES_URL,
    fetch_baidu_attractions,
    fetch_baidu_hotel_area_context,
    search_baidu_places,
)
from travel_planner_agent.tools.weather import build_weather_section
from travel_planner_agent.tools.weather import fetch_hefeng_forecast, get_weather_context
from travel_planner_agent.tools.trains import get_transport_context


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_fetch_hefeng_forecast_uses_requests_and_parses_daily_forecast(monkeypatch):
    captured = {}

    def fake_get(url, params=None, timeout=None):
        captured["url"] = url
        captured["params"] = params
        captured["timeout"] = timeout
        return _FakeResponse(
            {
                "daily": [
                    {
                        "fxDate": "2026-08-10",
                        "textDay": "Sunny",
                        "tempMax": "30",
                        "tempMin": "24",
                    },
                    {
                        "fxDate": "2026-08-11",
                        "textDay": "Cloudy",
                        "tempMax": "29",
                        "tempMin": "23",
                    },
                ]
            }
        )

    monkeypatch.setattr("travel_planner_agent.tools.weather.requests.get", fake_get)

    forecast = fetch_hefeng_forecast(
        "Hangzhou",
        ServiceConfig(hefeng_key="secret", hefeng_host="https://weather.example"),
    )

    assert captured["url"] == "https://weather.example/v7/weather/3d"
    assert captured["params"] == {"location": "Hangzhou", "key": "secret"}
    assert captured["timeout"] == 20
    assert forecast == [
        {
            "date": "2026-08-10",
            "text": "Sunny",
            "temp_max": "30",
            "temp_min": "24",
        },
        {
            "date": "2026-08-11",
            "text": "Cloudy",
            "temp_max": "29",
            "temp_min": "23",
        },
    ]


def test_fetch_hefeng_forecast_adds_https_scheme_when_host_is_bare_domain(monkeypatch):
    captured = {}

    def fake_get(url, params=None, timeout=None):
        captured["url"] = url
        return _FakeResponse({"daily": []})

    monkeypatch.setattr("travel_planner_agent.tools.weather.requests.get", fake_get)

    fetch_hefeng_forecast(
        "Nanjing",
        ServiceConfig(hefeng_key="secret", hefeng_host="n663yycj3p.re.qweatherapi.com"),
    )

    assert captured["url"] == "https://n663yycj3p.re.qweatherapi.com/v7/weather/3d"


def test_fetch_hefeng_forecast_falls_back_to_baidu_coordinates(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append((url, params))
        if "geocoding/v3" in url:
            return _FakeResponse(
                {
                    "status": 0,
                    "result": {"location": {"lng": 118.8024, "lat": 32.0646}},
                }
            )
        if params["location"] == "Nanjing":
            return _FakeResponse({"error": {"invalidParams": ["location"]}})
        return _FakeResponse(
            {
                "daily": [
                    {
                        "fxDate": "2026-07-21",
                        "textDay": "Cloudy",
                        "tempMax": "31",
                        "tempMin": "25",
                    }
                ]
            }
        )

    monkeypatch.setattr("travel_planner_agent.tools.weather.requests.get", fake_get)

    forecast = fetch_hefeng_forecast(
        "Nanjing",
        ServiceConfig(
            hefeng_key="weather-secret",
            hefeng_host="weather.example",
            baidu_ak="baidu-secret",
        ),
    )

    assert calls[0][1]["location"] == "Nanjing"
    assert calls[1][0] == "https://api.map.baidu.com/geocoding/v3/"
    assert calls[1][1]["address"] == "Nanjing"
    assert calls[2][1]["location"] == "118.8024,32.0646"
    assert forecast == [
        {
            "date": "2026-07-21",
            "text": "Cloudy",
            "temp_max": "31",
            "temp_min": "25",
        }
    ]


def test_fetch_hefeng_forecast_selects_forecast_days_from_trip_dates(monkeypatch):
    captured_urls = []

    def fake_get(url, params=None, timeout=None):
        captured_urls.append(url)
        return _FakeResponse(
            {
                "daily": [
                    {"fxDate": "2026-07-21", "textDay": "Cloudy"},
                    {"fxDate": "2026-07-22", "textDay": "Rain"},
                    {"fxDate": "2026-07-23", "textDay": "Sunny"},
                    {"fxDate": "2026-07-24", "textDay": "Cloudy"},
                    {"fxDate": "2026-07-25", "textDay": "Rain"},
                    {"fxDate": "2026-07-26", "textDay": "Sunny"},
                ]
            }
        )

    monkeypatch.setattr("travel_planner_agent.tools.weather.requests.get", fake_get)

    fetch_hefeng_forecast(
        "Nanjing",
        ServiceConfig(hefeng_key="secret", hefeng_host="weather.example"),
        departure_date=date(2026, 7, 24),
        return_date=date(2026, 7, 26),
        today=date(2026, 7, 21),
    )

    assert captured_urls[0] == "https://weather.example/v7/weather/7d"


def test_fetch_hefeng_forecast_uses_15_day_endpoint_for_longer_forecast_window(monkeypatch):
    captured_urls = []

    def fake_get(url, params=None, timeout=None):
        captured_urls.append(url)
        return _FakeResponse({"daily": []})

    monkeypatch.setattr("travel_planner_agent.tools.weather.requests.get", fake_get)

    fetch_hefeng_forecast(
        "Nanjing",
        ServiceConfig(hefeng_key="secret", hefeng_host="weather.example"),
        departure_date=date(2026, 7, 30),
        return_date=date(2026, 8, 2),
        today=date(2026, 7, 21),
    )

    assert captured_urls[0] == "https://weather.example/v7/weather/15d"


def test_fetch_hefeng_forecast_skips_provider_when_trip_exceeds_15_day_window(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.tools.weather.requests.get",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not call requests.get")),
    )

    forecast = fetch_hefeng_forecast(
        "Nanjing",
        ServiceConfig(hefeng_key="secret", hefeng_host="weather.example"),
        departure_date=date(2026, 8, 10),
        return_date=date(2026, 8, 12),
        today=date(2026, 7, 21),
    )

    assert forecast == []


def test_fetch_hefeng_forecast_returns_empty_list_when_config_missing(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.tools.weather.requests.get",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not call requests.get")),
    )

    assert fetch_hefeng_forecast("Hangzhou", ServiceConfig()) == []


def test_fetch_baidu_attractions_uses_requests_and_returns_recommendations(monkeypatch):
    captured = {}

    def fake_get(url, params=None, timeout=None):
        captured["url"] = url
        captured["params"] = params
        captured["timeout"] = timeout
        return _FakeResponse(
            {
                "status": 0,
                "results": [
                    {
                        "name": "West Lake",
                        "address": "Xihu District",
                        "uid": "poi-1",
                        "tag": "natural scenery; lake",
                        "overall_rating": 4.8,
                    },
                    {
                        "name": "Lingyin Temple",
                        "address": "Lingyin Road",
                        "uid": "poi-2",
                        "detail_info": {"overall_rating": 4.6},
                    },
                ],
            }
        )

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)

    recommendations = fetch_baidu_attractions(
        "Hangzhou",
        ["museums", "views"],
        ServiceConfig(baidu_ak="secret"),
    )

    assert captured["url"] == "https://api.map.baidu.com/place/v2/search"
    assert captured["params"]["ak"] == "secret"
    assert captured["params"]["query"] == "Hangzhou 博物馆"
    assert captured["params"]["tag"] == "旅游景点"
    assert captured["timeout"] == 20
    assert all(isinstance(item, Recommendation) for item in recommendations)
    assert recommendations[0].realtime_verified is True
    assert recommendations[0].name == "West Lake"
    assert "museums" in recommendations[0].reason
    assert "百度地图实时POI" in recommendations[0].reason
    assert "历史文化" in recommendations[0].reason
    assert "游览价值" in recommendations[0].reason
    assert "偏好匹配" in recommendations[0].reason
    assert "评分 4.8" in recommendations[0].reason
    assert "历史文化：百度地图本次仅确认POI名称、位置、评分；" in recommendations[0].reason
    assert "natural scenery; lake" not in recommendations[0].reason
    assert "半日内的核心参观点" not in recommendations[0].reason


def _baidu_result(index):
    return {
        "name": f"Attraction {index}",
        "address": f"Address {index}",
        "uid": f"poi-{index}",
        "overall_rating": 4.0 + index / 10,
    }


def test_fetch_baidu_attractions_returns_first_six_valid_pois(monkeypatch):
    captured_pages = []

    def fake_get(url, params=None, timeout=None):
        captured_pages.append(params["page_num"])
        return _FakeResponse({"status": 0, "results": [_baidu_result(index) for index in range(8)]})

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_wikimedia_image", lambda name, city: None)

    recommendations = fetch_baidu_attractions("Hangzhou", ["views"], ServiceConfig(baidu_ak="secret"))

    assert captured_pages == [0]
    assert [item.name for item in recommendations] == [f"Attraction {index}" for index in range(6)]
    assert all(item.realtime_verified for item in recommendations)


def test_fetch_baidu_attractions_filters_lodging_pois(monkeypatch):
    def fake_get(url, params=None, timeout=None):
        return _FakeResponse(
            {
                "status": 0,
                "results": [
                    {
                        "name": "上海陆家嘴浦东南路亚朵酒店",
                        "address": "浦东南路1351号",
                        "uid": "hotel-poi",
                        "tag": "酒店;住宿服务",
                    },
                    {
                        "name": "东方明珠广播电视塔",
                        "address": "世纪大道1号",
                        "uid": "attraction-poi",
                        "tag": "旅游景点;观光塔",
                    },
                ],
            }
        )

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_wikimedia_image", lambda name, city: None)

    recommendations = fetch_baidu_attractions("上海", ["观景"], ServiceConfig(baidu_ak="secret"))

    assert [item.name for item in recommendations] == ["东方明珠广播电视塔"]


def test_fetch_baidu_attractions_requests_next_page_when_first_page_has_too_few(monkeypatch):
    captured_pages = []

    def fake_get(url, params=None, timeout=None):
        page_num = params["page_num"]
        captured_pages.append(page_num)
        if page_num == 0:
            return _FakeResponse({"status": 0, "results": [_baidu_result(index) for index in range(3)]})
        return _FakeResponse({"status": 0, "results": [_baidu_result(index) for index in range(3, 8)]})

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_wikimedia_image", lambda name, city: None)

    recommendations = fetch_baidu_attractions("Hangzhou", ["views"], ServiceConfig(baidu_ak="secret"))

    assert captured_pages == [0, 1]
    assert [item.name for item in recommendations] == [f"Attraction {index}" for index in range(6)]


def test_fetch_baidu_attractions_deduplicates_names_across_pages(monkeypatch):
    def fake_get(url, params=None, timeout=None):
        if params["page_num"] == 0:
            return _FakeResponse(
                {
                    "status": 0,
                    "results": [
                        _baidu_result(0),
                        _baidu_result(1),
                        {**_baidu_result(1), "uid": "duplicate-poi-1"},
                    ],
                }
            )
        return _FakeResponse({"status": 0, "results": [_baidu_result(index) for index in range(2, 8)]})

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_wikimedia_image", lambda name, city: None)

    recommendations = fetch_baidu_attractions("Hangzhou", ["views"], ServiceConfig(baidu_ak="secret"))

    assert [item.name for item in recommendations] == [f"Attraction {index}" for index in range(6)]


def test_fetch_baidu_attractions_returns_verified_pois_when_all_pages_still_under_target(monkeypatch):
    captured_pages = []

    def fake_get(url, params=None, timeout=None):
        captured_pages.append(params["page_num"])
        if params["page_num"] == 0:
            return _FakeResponse({"status": 0, "results": [_baidu_result(0)]})
        if params["page_num"] == 1:
            return _FakeResponse({"status": 0, "results": [_baidu_result(1)]})
        return _FakeResponse({"status": 0, "results": [_baidu_result(2)]})

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_wikimedia_image", lambda name, city: None)

    recommendations = fetch_baidu_attractions("Hangzhou", ["views"], ServiceConfig(baidu_ak="secret"))

    assert captured_pages == [0, 1, 2]
    assert [item.name for item in recommendations] == ["Attraction 0", "Attraction 1", "Attraction 2"]
    assert all(item.realtime_verified for item in recommendations)


def test_fetch_baidu_attractions_enriches_wikimedia_image_fields(monkeypatch):
    from travel_planner_agent.tools.wikimedia_images import AttractionImage

    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.requests.get",
        lambda *args, **kwargs: _FakeResponse({"status": 0, "results": [_baidu_result(index) for index in range(6)]}),
    )
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.fetch_wikimedia_image",
        lambda name, city, extra_search_terms=None: AttractionImage(
            image_url=f"https://upload.wikimedia.org/{name}.jpg",
            image_credit="Example Author",
            image_license="CC BY-SA 4.0",
            image_page_url=f"https://commons.wikimedia.org/wiki/File:{name}.jpg",
        )
        if name == "Attraction 0"
        else None,
    )

    recommendations = fetch_baidu_attractions("Hangzhou", ["views"], ServiceConfig(baidu_ak="secret"))

    assert recommendations[0].image_url == "https://upload.wikimedia.org/Attraction 0.jpg"
    assert recommendations[0].image_source == "Wikimedia Commons"
    assert recommendations[0].image_credit == "Example Author"
    assert recommendations[0].image_license == "CC BY-SA 4.0"
    assert recommendations[0].image_page_url == "https://commons.wikimedia.org/wiki/File:Attraction 0.jpg"
    assert recommendations[1].image_url == ""


def test_fetch_baidu_attractions_uses_baidu_photo_when_available(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.requests.get",
        lambda *args, **kwargs: _FakeResponse(
            {
                "status": 0,
                "results": [
                    {
                        **_baidu_result(index),
                        "photos": [{"url": f"https://map.baidu.com/photo-{index}.jpg"}],
                        "detail_info": {
                            "detail_url": f"https://map.baidu.com/detail-{index}"
                        },
                    }
                    for index in range(6)
                ],
            }
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.fetch_wikimedia_image",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("Wikimedia should not be called when Baidu photos exist")
        ),
    )

    recommendations = fetch_baidu_attractions(
        "Shanghai", ["views"], ServiceConfig(baidu_ak="secret")
    )

    assert recommendations[0].image_url == "https://map.baidu.com/photo-0.jpg"
    assert recommendations[0].image_source == "Baidu Maps"
    assert recommendations[0].image_page_url == "https://map.baidu.com/detail-0"


def test_fetch_baidu_attractions_retries_without_photo_show_when_permission_denied(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append(dict(params or {}))
        if params and params.get("photo_show") == "true":
            return _FakeResponse({"status": 9, "message": "Permission Denied"})
        return _FakeResponse(
            {"status": 0, "results": [_baidu_result(index) for index in range(6)]}
        )

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_wikimedia_image", lambda *args, **kwargs: None)

    recommendations = fetch_baidu_attractions(
        "Shanghai", ["views"], ServiceConfig(baidu_ak="secret")
    )

    assert len(recommendations) == 6
    assert calls[0]["photo_show"] == "true"
    assert "photo_show" not in calls[1]


def test_fetch_baidu_attractions_passes_baidu_aliases_to_wikimedia(monkeypatch):
    captured = []

    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.requests.get",
        lambda *args, **kwargs: _FakeResponse(
            {
                "status": 0,
                "results": [
                    {
                        **_baidu_result(index),
                        "detail_info": {
                            "new_alias": "Happy Valley Shanghai;Shanghai Happy Valley"
                        },
                    }
                    for index in range(6)
                ],
            }
        ),
    )

    def fake_image(name, city, extra_search_terms=None):
        captured.append((name, city, extra_search_terms))
        return None

    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_wikimedia_image", fake_image)

    fetch_baidu_attractions("Shanghai", ["views"], ServiceConfig(baidu_ak="secret"))

    assert captured[0][2] == ["Happy Valley Shanghai", "Shanghai Happy Valley"]


def test_fetch_baidu_attractions_keeps_pois_when_wikimedia_lookup_raises(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.requests.get",
        lambda *args, **kwargs: _FakeResponse(
            {"status": 0, "results": [_baidu_result(index) for index in range(6)]}
        ),
    )

    def raise_lookup(name, city):
        raise RuntimeError("Wikimedia unavailable")

    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.fetch_wikimedia_image",
        raise_lookup,
    )

    recommendations = fetch_baidu_attractions(
        "Hangzhou", ["views"], ServiceConfig(baidu_ak="secret")
    )

    assert [item.name for item in recommendations] == [
        f"Attraction {index}" for index in range(6)
    ]
    assert all(
        item.image_url == ""
        and item.image_source == ""
        and item.image_credit == ""
        and item.image_license == ""
        and item.image_page_url == ""
        for item in recommendations
    )


def test_fetch_baidu_attractions_uses_cautious_sections_when_poi_metadata_is_missing(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.requests.get",
        lambda *args, **kwargs: _FakeResponse(
            {
                "status": 0,
                "results": [{"name": "West Lake", "address": "Xihu District"}],
            }
        ),
    )

    recommendations = fetch_baidu_attractions(
        "Hangzhou",
        ["museums"],
        ServiceConfig(baidu_ak="secret"),
    )

    reason = recommendations[0].reason
    assert "历史文化：百度地图本次仅确认POI名称、位置；" in reason
    assert "游览价值：请结合开放时间、交通和个人行程安排游览时长" in reason


def test_fetch_baidu_attractions_filters_nameless_provider_results(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.requests.get",
        lambda *args, **kwargs: _FakeResponse(
            {
                "status": 0,
                "results": [
                    {"address": "Unknown Road", "uid": "poi-without-name"},
                    {"name": "West Lake", "address": "Xihu District", "uid": "poi-1"},
                ],
            }
        ),
    )

    recommendations = fetch_baidu_attractions(
        "Hangzhou", ["views"], ServiceConfig(baidu_ak="secret")
    )

    assert [item.name for item in recommendations] == ["West Lake"]
    assert all(item.realtime_verified for item in recommendations)


def test_fetch_baidu_attractions_ignores_generic_history_category_metadata(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.requests.get",
        lambda *args, **kwargs: _FakeResponse(
            {
                "status": 0,
                "results": [
                    {
                        "name": "City Museum",
                        "address": "Central District",
                        "tag": "museum",
                        "category": "museum",
                        "type": "museum",
                    }
                ],
            }
        ),
    )

    recommendations = fetch_baidu_attractions(
        "Hangzhou",
        ["museums"],
        ServiceConfig(baidu_ak="secret"),
    )

    reason = recommendations[0].reason
    assert "历史文化：百度地图本次仅确认POI名称、位置；" in reason
    assert "历史文化相关信息为museum" not in reason


def test_fetch_baidu_attractions_returns_area_fallback_when_config_missing():
    recommendations = fetch_baidu_attractions("Hangzhou", ["museums"], ServiceConfig())

    assert recommendations
    assert recommendations[0].realtime_verified is False
    assert "Hangzhou" in recommendations[0].name
    assert "核心景区" in recommendations[0].name
    assert "未取得实时POI验证" in recommendations[0].reason
    assert "出行前请用地图核对开放时间和位置" in recommendations[0].reason
    assert "核心城区" in recommendations[0].location_note
    for visible_field in (
        recommendations[0].name,
        recommendations[0].reason,
        recommendations[0].location_note,
    ):
        assert not any(marker in visible_field for marker in ("\ufffd", "锟", "Ã", "Â", "â", "ï¿½"))


def test_fetch_baidu_attractions_area_fallback_uses_first_visit_copy_without_preferences():
    recommendations = fetch_baidu_attractions("Hangzhou", [], ServiceConfig())

    assert recommendations
    assert recommendations[0].realtime_verified is False
    visible_fields = (
        recommendations[0].name,
        recommendations[0].reason,
        recommendations[0].location_note,
    )
    assert "首次到访" in recommendations[0].reason
    for visible_field in visible_fields:
        assert not any(marker in visible_field for marker in ("\ufffd", "锟", "Ã", "Â", "â", "ï¿½"))


def test_fetch_baidu_hotel_area_context_summarizes_nearby_pois(monkeypatch):
    captured = {}

    def fake_get(url, params=None, timeout=None):
        captured["url"] = url
        captured["params"] = params
        captured["timeout"] = timeout
        return _FakeResponse(
            {
                "status": 0,
                "results": [
                    {
                        "name": "\u9ec4\u571f\u5cad\u5730\u94c1\u7ad9",
                        "address": "\u957f\u6c99\u5e02\u5929\u5fc3\u533a",
                    },
                    {
                        "name": "\u4faf\u5bb6\u5858\u5546\u5708",
                        "address": "\u957f\u6c99\u5e02\u96e8\u82b1\u533a",
                    },
                ],
            }
        )

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    option = AccommodationOption(
        name="\u957f\u6c99\u9ec4\u571f\u5cad\u9152\u5e97",
        reason="",
        location_note="\u9ec4\u571f\u5cad\u8def296\u53f7",
        realtime_verified=True,
        hotel_id="hotel-1",
    )

    context = fetch_baidu_hotel_area_context(
        "\u957f\u6c99",
        [option],
        ServiceConfig(baidu_ak="test-ak"),
    )

    assert captured["url"] == BAIDU_PLACES_URL
    assert captured["params"]["region"] == "\u957f\u6c99"
    assert "\u9ec4\u571f\u5cad\u8def296\u53f7 \u5468\u8fb9 \u5730\u94c1 \u666f\u70b9 \u5546\u5708" in captured["params"]["query"]
    assert "Baidu nearby POI context for hotel candidates" in context
    assert "\u957f\u6c99\u9ec4\u571f\u5cad\u9152\u5e97" in context
    assert "\u9ec4\u571f\u5cad\u5730\u94c1\u7ad9" in context
    assert "\u4faf\u5bb6\u5858\u5546\u5708" in context


def test_fetch_baidu_hotel_area_context_returns_empty_without_key():
    option = AccommodationOption(
        name="\u957f\u6c99\u9ec4\u571f\u5cad\u9152\u5e97",
        reason="",
        location_note="\u9ec4\u571f\u5cad\u8def296\u53f7",
        realtime_verified=True,
    )

    context = fetch_baidu_hotel_area_context("\u957f\u6c99", [option], ServiceConfig())

    assert context == ""


def test_fetch_baidu_attractions_returns_area_fallback_when_provider_status_fails(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.requests.get",
        lambda *args, **kwargs: _FakeResponse(
            {
                "status": 1,
                "message": "invalid request",
                "results": [{"name": "Unverified result", "address": "Unknown"}],
            }
        ),
    )

    recommendations = fetch_baidu_attractions(
        "Hangzhou",
        ["museums"],
        ServiceConfig(baidu_ak="secret"),
    )

    assert recommendations
    assert recommendations[0].realtime_verified is False
    assert "Hangzhou" in recommendations[0].name
    assert "核心景区" in recommendations[0].name
    assert "未取得实时POI验证" in recommendations[0].reason
    assert "出行前请用地图核对开放时间和位置" in recommendations[0].reason
    assert "核心城区" in recommendations[0].location_note
    for visible_field in (
        recommendations[0].name,
        recommendations[0].reason,
        recommendations[0].location_note,
    ):
        assert not any(marker in visible_field for marker in ("\ufffd", "锟", "Ã", "Â", "â", "ï¿½"))


def test_weather_tool_wrapper_delegates_and_returns_section(monkeypatch):
    called = {}

    def fake_fetch(destination_city, config, *, departure_date=None, return_date=None):
        called["destination_city"] = destination_city
        called["config"] = config
        called["departure_date"] = departure_date
        called["return_date"] = return_date
        return [{"date": "2026-08-10", "text": "Sunny"}]

    monkeypatch.setattr("travel_planner_agent.tools.weather.fetch_hefeng_forecast", fake_fetch)
    monkeypatch.setattr(
        "travel_planner_agent.tools.weather.load_service_config",
        lambda: ServiceConfig(hefeng_key="secret", hefeng_host="https://weather.example"),
    )

    section = get_weather_context.invoke(
        {
            "destination_city": "Hangzhou",
            "departure_date": "2026-08-10",
            "return_date": "2026-08-12",
        }
    )

    assert called["destination_city"] == "Hangzhou"
    assert isinstance(called["config"], ServiceConfig)
    assert called["departure_date"] == date(2026, 8, 10)
    assert called["return_date"] == date(2026, 8, 12)
    assert isinstance(section, WeatherSection)
    assert section.mode == "seasonal_guidance"


def test_maps_tool_wrapper_delegates_and_returns_recommendations(monkeypatch):
    called = {}

    def fake_fetch(destination_city, preference_tags, config):
        called["destination_city"] = destination_city
        called["preference_tags"] = preference_tags
        called["config"] = config
        return [Recommendation(name="West Lake", reason="normalized")]

    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_baidu_attractions", fake_fetch)
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.load_service_config",
        lambda: ServiceConfig(baidu_ak="secret"),
    )

    recommendations = search_baidu_places.invoke(
        {"destination_city": "Hangzhou", "preference_tags": ["views"]}
    )

    assert called["destination_city"] == "Hangzhou"
    assert called["preference_tags"] == ["views"]
    assert isinstance(called["config"], ServiceConfig)
    assert json.loads(recommendations) == [
        {
            "name": "West Lake",
            "reason": "normalized",
            "location_note": "",
            "realtime_verified": False,
            "image_url": "",
            "image_source": "",
            "image_credit": "",
            "image_license": "",
            "image_page_url": "",
        }
    ]


def test_search_baidu_places_logs_actual_invocations(monkeypatch, caplog):
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.fetch_baidu_attractions",
        lambda destination_city, preference_tags, config: [
            Recommendation(name="West Lake", reason="normalized")
        ],
    )
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.load_service_config",
        lambda: ServiceConfig(baidu_ak="secret"),
    )

    caplog.set_level(logging.INFO, logger="travel_planner_agent.tools.maps")

    result = search_baidu_places.invoke(
        {"destination_city": "Hangzhou", "preference_tags": ["views"]}
    )

    assert json.loads(result)[0]["name"] == "West Lake"
    assert any(
        "search_baidu_places invoked destination_city=Hangzhou preference_tags=['views']"
        in record.message
        for record in caplog.records
    )
    assert any(
        "search_baidu_places completed destination_city=Hangzhou preference_tags=['views']"
        in record.message
        for record in caplog.records
    )



def test_weather_filters_seven_day_payload_to_trip_dates():
    weather = build_weather_section(
        destination_city="\u5a23\ue1bc\u5d21",
        departure_date=date(2026, 7, 24),
        return_date=date(2026, 7, 27),
        forecast_days=[
            {"date": "2026-07-24", "text": "\u704f\u5fdb\u6d26", "temp_max": "30", "temp_min": "24"},
            {"date": "2026-07-25", "text": "\u6fb6\u6c2b\u7c2f", "temp_max": "31", "temp_min": "25"},
            {"date": "2026-07-26", "text": "\u93c5?", "temp_max": "33", "temp_min": "26"},
            {"date": "2026-07-27", "text": "\u95c3?", "temp_max": "32", "temp_min": "25"},
            {"date": "2026-07-28", "text": "\u95c3\u7538\u6d26", "temp_max": "30", "temp_min": "24"},
            {"date": "2026-07-29", "text": "\u93c5?", "temp_max": "34", "temp_min": "26"},
            {"date": "2026-07-30", "text": "\u93c5?", "temp_max": "35", "temp_min": "27"},
        ],
        today=date(2026, 7, 24),
    )

    assert weather.mode == "real_forecast"
    assert "2026-07-24: \u704f\u5fdb\u6d26 24-30°C" in weather.summary
    assert "2026-07-27: \u95c3? 25-32°C" in weather.summary
    assert "2026-07-28" not in weather.summary
    assert len([part for part in weather.summary.split("\uff1b") if "2026-07-" in part]) == 4


def test_weather_reports_missing_trip_dates_without_showing_out_of_trip_dates():
    weather = build_weather_section(
        destination_city="\u5a23\ue1bc\u5d21",
        departure_date=date(2026, 7, 24),
        return_date=date(2026, 7, 27),
        forecast_days=[
            {"date": "2026-07-24", "text": "\u704f\u5fdb\u6d26", "temp_max": "30", "temp_min": "24"},
            {"date": "2026-07-25", "text": "\u6fb6\u6c2b\u7c2f", "temp_max": "31", "temp_min": "25"},
            {"date": "2026-07-28", "text": "\u95c3\u7538\u6d26", "temp_max": "30", "temp_min": "24"},
        ],
        today=date(2026, 7, 24),
    )

    assert weather.mode == "seasonal_guidance"
    assert "\u5df2\u53d6\u5f97\u65c5\u884c\u65e5\u671f\u5185\u90e8\u5206\u5929\u6c14" in weather.summary
    assert "\u7f3a\u5c11 2026-07-26\u30012026-07-27" in weather.summary
    assert "2026-07-28" not in weather.summary

def test_weather_marks_missing_forecast_data_as_unavailable():
    weather = build_weather_section(
        destination_city="\u676d\u5dde",
        departure_date=date(2027, 8, 10),
        return_date=date(2027, 8, 12),
        forecast_days=[],
        today=date(2027, 8, 1),
    )

    assert weather.mode == "unavailable"
    assert "\u5b9e\u65f6\u5929\u6c14\u6570\u636e\u5f53\u524d\u4e0d\u53ef\u7528" in weather.summary


def test_weather_marks_dates_beyond_available_forecast_as_seasonal_guidance():
    weather = build_weather_section(
        destination_city="\u676d\u5dde",
        departure_date=date(2027, 8, 10),
        return_date=date(2027, 8, 12),
        forecast_days=[{"date": "2026-08-10", "text": "\u6674"}],
        today=date(2026, 8, 1),
    )

    assert weather.mode == "seasonal_guidance"
    assert "\u5f53\u524d\u53ea\u80fd\u63d0\u4f9b\u5b63\u8282\u6027\u5929\u6c14\u5efa\u8bae" in weather.summary


def test_weather_tool_marks_empty_forecast_beyond_window_as_seasonal_guidance(monkeypatch):
    today = date.today()
    departure_date = today + timedelta(days=20)
    return_date = departure_date + timedelta(days=2)
    monkeypatch.setattr(
        "travel_planner_agent.tools.weather.fetch_hefeng_forecast",
        lambda *args, **kwargs: [],
    )

    weather = get_weather_context.invoke(
        {
            "destination_city": "Hangzhou",
            "departure_date": departure_date,
            "return_date": return_date,
        }
    )

    assert weather.mode == "seasonal_guidance"
    assert "超出实时预报窗口" in weather.summary


def test_weather_downgrades_trip_outside_returned_three_day_forecast():
    weather = build_weather_section(
        destination_city="Hangzhou",
        departure_date=date(2026, 8, 5),
        return_date=date(2026, 8, 7),
        forecast_days=[
            {"date": "2026-08-01", "text": "Sunny"},
            {"date": "2026-08-02", "text": "Cloudy"},
            {"date": "2026-08-03", "text": "Rain"},
        ],
        today=date(2026, 8, 1),
    )

    assert weather.mode == "seasonal_guidance"
    assert "缺少 2026-08-05、2026-08-06、2026-08-07" in weather.summary
    assert "超出实时预报窗口" not in weather.summary


def test_accommodation_ranking_prefers_budget_and_location_fit():
    ranked = rank_accommodations(
        candidates=[
            {"name": "\u8fdc\u90ca\u5546\u52a1\u9152\u5e97", "area": "\u8fdc\u90ca", "price_level": 2, "rating": 4.8},
            {"name": "\u6e56\u6ee8\u4fbf\u6377\u9152\u5e97", "area": "\u6e56\u6ee8", "price_level": 2, "rating": 4.5},
            {"name": "\u8c6a\u534e\u5ea6\u5047\u9152\u5e97", "area": "\u6e56\u6ee8", "price_level": 5, "rating": 4.9},
        ],
        budget_min=1500,
        budget_max=3000,
        preference_tags=["\u8f7b\u677e"],
    )

    assert ranked[0].name == "\u6e56\u6ee8\u4fbf\u6377\u9152\u5e97"
    assert isinstance(ranked[0], AccommodationOption)
    assert ranked[0].realtime_verified is False
    assert "非实时住宿建议" in ranked[0].reason
    assert ranked[0].price_summary == ""
    assert ranked[0].room_summary == ""
    assert ranked[0].cancellation_note == ""


def test_generic_accommodation_names_are_detected():
    assert is_generic_accommodation_name("淮南火车站附近连锁酒店")
    assert is_generic_accommodation_name("湖山商圈住宿策略")
    assert is_generic_accommodation_name("淮南 accommodation guidance")
    assert is_generic_accommodation_name("station area chain hotel")
    assert not is_generic_accommodation_name("如家连锁酒店淮南火车站店")
    assert is_generic_accommodation_name("")
    assert is_generic_accommodation_name("未命名住宿")
    assert not is_generic_accommodation_name("全季酒店淮南火车站店")
    assert not is_generic_accommodation_name("淮南万达嘉华酒店")


def test_downgrade_to_accommodation_guidance_keeps_area_but_not_fake_hotel():
    option = AccommodationOption(
        name="淮南火车站附近连锁酒店",
        location_note="淮南火车站、湖山附近",
        reason="交通方便",
        realtime_verified=True,
        hotel_id="fake",
        price_summary="300元",
        room_summary="大床房",
        cancellation_note="免费取消",
    )

    downgrade_to_accommodation_guidance(option, "淮南")

    assert option.name == ""
    assert option.location_note == "淮南火车站、湖山附近"
    assert option.reason == (
        "未取得具体酒店证据；建议优先在该区域筛选真实酒店名称、评分和交通距离后再预订。"
    )
    assert option.realtime_verified is False
    assert option.hotel_id == ""
    assert option.price_summary == ""
    assert option.room_summary == ""
    assert option.cancellation_note == ""


def test_transport_tool_wrapper_delegates_to_fallback_builder(monkeypatch):
    called = {}

    def fake_build(departure_city, destination_city):
        called["departure_city"] = departure_city
        called["destination_city"] = destination_city
        return []

    monkeypatch.setattr("travel_planner_agent.tools.trains.build_unavailable_transport", fake_build)

    result = get_transport_context.invoke(
        {"departure_city": "Shanghai", "destination_city": "Hangzhou"}
    )

    assert called == {"departure_city": "Shanghai", "destination_city": "Hangzhou"}
    assert result == []


def test_accommodation_tool_wrapper_delegates_to_ranker(monkeypatch):
    called = {}

    def fake_rank(candidates, budget_min, budget_max, preference_tags):
        called["candidates"] = candidates
        called["budget_min"] = budget_min
        called["budget_max"] = budget_max
        called["preference_tags"] = preference_tags
        return [AccommodationOption(name="Transit Hotel", reason="ranked")]

    monkeypatch.setattr("travel_planner_agent.tools.accommodation.rank_accommodations", fake_rank)

    result = rank_accommodation_candidates.invoke(
        {
            "candidates": [{"name": "Transit Hotel", "area": "station", "price_level": 2}],
            "budget_min": 1000,
            "budget_max": 3000,
            "preference_tags": ["transit"],
        }
    )

    assert called["budget_min"] == 1000
    assert called["preference_tags"] == ["transit"]
    assert result == [AccommodationOption(name="Transit Hotel", reason="ranked")]


def test_travel_butler_tools_contains_required_agent_tools():
    tool_names = {tool.name for tool in travel_butler_tools()}

    assert {
        "get_weather_context",
        "get_transport_context",
        "search_baidu_places",
        "retrieve_travel_guide_context",
        "rank_accommodation_candidates",
    }.issubset(tool_names)
def test_transport_fallback_does_not_invent_train_numbers():
    options = get_transport_context.invoke(
        {"departure_city": "上海", "destination_city": "淮南"}
    )

    assert len(options) == 2
    assert all(option.realtime_verified is False for option in options)
    assert all(option.train_no == "未取得实时车次" for option in options)
    assert all("G" not in option.train_no and "D" not in option.train_no for option in options)
