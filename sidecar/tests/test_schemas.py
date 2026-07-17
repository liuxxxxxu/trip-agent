import pytest
from pydantic import ValidationError

from travel_planner_agent.schemas import PlanRequest, PlanReport


def test_plan_request_requires_return_date_after_departure_date():
    with pytest.raises(ValidationError) as exc:
        PlanRequest(
            departure_city="上海",
            destination_city="杭州",
            departure_date="2026-08-12",
            return_date="2026-08-10",
            budget_min=1500,
            budget_max=3000,
            preference_tags=["美食"],
            freeform_requirements="",
        )

    assert "return_date must be on or after departure_date" in str(exc.value)


def test_plan_report_accepts_required_sections():
    report = PlanReport.model_validate(
        {
            "overview": {
                "destination": "杭州",
                "date_range": "2026-08-10 至 2026-08-12",
                "trip_days": 3,
                "budget_range": "1500-3000 元",
                "preference_fit": "偏好匹配",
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

    assert report.overview.destination == "杭州"


@pytest.mark.parametrize(
    ("overrides", "expected_message"),
    [
        ({"return_date": "2026-09-09"}, "trip duration must not exceed 30 days"),
        ({"preference_tags": [f"tag-{index}" for index in range(11)]}, "List should have at most 10 items"),
        ({"preference_tags": ["x" * 31]}, "String should have at most 30 characters"),
        ({"freeform_requirements": "x" * 1001}, "String should have at most 1000 characters"),
    ],
)
def test_plan_request_enforces_mvp_size_limits(overrides, expected_message):
    payload = {
        "departure_city": "上海",
        "destination_city": "杭州",
        "departure_date": "2026-08-10",
        "return_date": "2026-08-12",
        "budget_min": 1500,
        "budget_max": 3000,
        "preference_tags": ["美食"],
        "freeform_requirements": "",
        **overrides,
    }

    with pytest.raises(ValidationError) as exc:
        PlanRequest(**payload)

    assert expected_message in str(exc.value)
