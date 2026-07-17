from datetime import date

from travel_planner_agent.agent_orchestrator import generate_plan
from travel_planner_agent.schemas import PlanRequest


def test_generate_plan_returns_structured_report_with_downgrades():
    stages = []
    request = PlanRequest(
        departure_city="上海",
        destination_city="杭州",
        departure_date=date(2027, 8, 10),
        return_date=date(2027, 8, 12),
        budget_min=1500,
        budget_max=3000,
        preference_tags=["美食", "轻松"],
        freeform_requirements="住宿交通方便 " + ("请确认酒店和交通安排符合需求。 " * 40),
    )

    report = generate_plan(request, lambda stage, message: stages.append(stage))

    assert report.overview.destination == "杭州"
    assert report.weather.mode == "unavailable"
    assert all("酒店" not in recommendation.name for recommendation in report.accommodations)
    assert all(recommendation.realtime_verified is False for recommendation in report.accommodations)
    assert report.daily_itinerary
    assert "weather" in stages
    assert "report" in stages
    reminder = next(
        reminder
        for reminder in report.practical_reminders
        if reminder.startswith("Traveler requirement")
    )
    expected_requirement = request.freeform_requirements.strip()[:240]
    assert reminder == f"Traveler requirement (not real-time verified): {expected_requirement}"
    assert len(expected_requirement) == 240
