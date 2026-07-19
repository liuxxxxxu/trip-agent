from datetime import date

from travel_planner_agent.tools import travel_butler_tools
from travel_planner_agent.tools.accommodation import (
    rank_accommodation_candidates,
    rank_accommodations,
)
from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.schemas import Recommendation, WeatherSection
from travel_planner_agent.tools.maps import (
    fetch_baidu_attractions,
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
    assert captured["params"]["query"] == "Hangzhou museums views"
    assert captured["params"]["tag"] == "museums、views"
    assert captured["timeout"] == 20
    assert all(isinstance(item, Recommendation) for item in recommendations)
    assert recommendations[0].realtime_verified is True
    assert recommendations[0].name == "West Lake"
    assert "museums" in recommendations[0].reason


def test_fetch_baidu_attractions_returns_area_fallback_when_config_missing():
    recommendations = fetch_baidu_attractions("Hangzhou", ["museums"], ServiceConfig())

    assert recommendations
    assert recommendations[0].realtime_verified is False
    assert "Hangzhou" in recommendations[0].name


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


def test_weather_tool_wrapper_delegates_and_returns_section(monkeypatch):
    called = {}

    def fake_fetch(destination_city, config):
        called["destination_city"] = destination_city
        called["config"] = config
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
    assert recommendations == [Recommendation(name="West Lake", reason="normalized")]


def test_weather_marks_missing_forecast_data_as_unavailable():
    weather = build_weather_section(
        destination_city="杭州",
        departure_date=date(2027, 8, 10),
        return_date=date(2027, 8, 12),
        forecast_days=[],
    )

    assert weather.mode == "unavailable"
    assert "unavailable" in weather.summary


def test_weather_marks_dates_beyond_available_forecast_as_seasonal_guidance():
    weather = build_weather_section(
        destination_city="杭州",
        departure_date=date(2027, 8, 10),
        return_date=date(2027, 8, 12),
        forecast_days=[{"date": "2026-08-10", "text": "晴"}],
        today=date(2026, 8, 1),
    )

    assert weather.mode == "seasonal_guidance"
    assert "beyond the real-time forecast window" in weather.summary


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


def test_accommodation_ranking_prefers_budget_and_location_fit():
    ranked = rank_accommodations(
        candidates=[
            {"name": "远郊商务酒店", "area": "远郊", "price_level": 2, "rating": 4.8},
            {"name": "湖滨便捷酒店", "area": "湖滨", "price_level": 2, "rating": 4.5},
            {"name": "豪华度假酒店", "area": "湖滨", "price_level": 5, "rating": 4.9},
        ],
        budget_min=1500,
        budget_max=3000,
        preference_tags=["轻松"],
    )

    assert ranked[0].name == "湖滨便捷酒店"
    assert ranked[0].realtime_verified is False
    assert "not real-time verified" in ranked[0].reason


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
        return [Recommendation(name="Transit Hotel", reason="ranked")]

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
    assert result == [Recommendation(name="Transit Hotel", reason="ranked")]


def test_travel_butler_tools_contains_required_agent_tools():
    tool_names = {tool.name for tool in travel_butler_tools()}

    assert {
        "get_weather_context",
        "get_transport_context",
        "search_baidu_places",
        "retrieve_travel_guide_context",
        "rank_accommodation_candidates",
    }.issubset(tool_names)
