from datetime import date

from travel_planner_agent.tools.accommodation import rank_accommodations
from travel_planner_agent.tools.weather import build_weather_section


def test_weather_marks_future_dates_as_seasonal_guidance():
    weather = build_weather_section(
        destination_city="杭州",
        departure_date=date(2027, 8, 10),
        return_date=date(2027, 8, 12),
        forecast_days=[],
    )

    assert weather.mode == "seasonal_guidance"
    assert "季节性" in weather.summary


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
