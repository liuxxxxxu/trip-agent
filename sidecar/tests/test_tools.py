from datetime import date

from travel_planner_agent.tools import travel_butler_tools
from travel_planner_agent.tools.accommodation import (
    rank_accommodation_candidates,
    rank_accommodations,
)
from travel_planner_agent.schemas import Recommendation
from travel_planner_agent.tools.trains import get_transport_context
from travel_planner_agent.tools.weather import build_weather_section


def test_weather_marks_missing_forecast_data_as_unavailable():
    weather = build_weather_section(
        destination_city="杭州",
        departure_date=date(2027, 8, 10),
        return_date=date(2027, 8, 12),
        forecast_days=[],
    )

    assert weather.mode == "unavailable"
    assert "不可用" in weather.summary


def test_weather_marks_dates_beyond_available_forecast_as_seasonal_guidance():
    weather = build_weather_section(
        destination_city="杭州",
        departure_date=date(2027, 8, 10),
        return_date=date(2027, 8, 12),
        forecast_days=[{"date": "2026-08-10", "text": "晴"}],
        today=date(2026, 8, 1),
    )

    assert weather.mode == "seasonal_guidance"
    assert "超出" in weather.summary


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
