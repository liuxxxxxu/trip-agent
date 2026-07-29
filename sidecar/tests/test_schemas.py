import pytest
from pydantic import ValidationError

from travel_planner_agent.schemas import AccommodationOption, PlanRequest, PlanReport, Recommendation, TransportOption


def test_accommodation_option_defaults_optional_hotel_fields():
    option = AccommodationOption(name="湖滨酒店", reason="位置适合步行游览")

    assert option.location_note == ""
    assert option.realtime_verified is False
    assert option.hotel_id == ""
    assert option.price_summary == ""
    assert option.room_summary == ""
    assert option.cancellation_note == ""


def test_plan_report_accepts_accommodation_options():
    report = PlanReport.model_validate(
        {
            "overview": {
                "destination": "杭州",
                "date_range": "2026-08-10 至 2026-08-12",
                "trip_days": 3,
                "budget_range": "1500-3000 元",
                "preference_fit": "适合轻松旅行",
            },
            "transport": [],
            "weather": {
                "mode": "seasonal_guidance",
                "summary": "季节性建议",
                "packing_notes": [],
            },
            "accommodations": [
                {
                    "name": "湖滨酒店",
                    "reason": "靠近西湖",
                    "location_note": "湖滨商圈",
                    "realtime_verified": True,
                    "hotel_id": "12345",
                    "price_summary": "约 680 元/晚，含税费",
                    "room_summary": "高级大床房，可售",
                    "cancellation_note": "入住前一日可免费取消",
                }
            ],
            "attractions": [],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": [],
        }
    )

    assert report.accommodations[0].hotel_id == "12345"
    assert report.accommodations[0].price_summary == "约 680 元/晚，含税费"


def valid_plan_request_payload(**overrides):
    return {
        "departure_city": "Shanghai",
        "destination_city": "Hangzhou",
        "departure_date": "2026-08-10",
        "return_date": "2026-08-12",
        "outbound_departure_time_start": "08:00",
        "outbound_departure_time_end": "12:00",
        "return_departure_time_start": "14:00",
        "return_departure_time_end": "19:00",
        "budget_min": 1500,
        "budget_max": 3000,
        "preference_tags": ["food"],
        "freeform_requirements": "",
        **overrides,
    }


def test_plan_request_accepts_valid_time_windows():
    request = PlanRequest(**valid_plan_request_payload())

    assert request.outbound_departure_time_start == "08:00"
    assert request.outbound_departure_time_end == "12:00"
    assert request.return_departure_time_start == "14:00"
    assert request.return_departure_time_end == "19:00"


@pytest.mark.parametrize("invalid_time", ["8:00", "24:00"])
def test_plan_request_rejects_malformed_departure_times(invalid_time):
    with pytest.raises(ValidationError):
        PlanRequest(**valid_plan_request_payload(outbound_departure_time_start=invalid_time))


def test_plan_request_rejects_reversed_outbound_time_window():
    with pytest.raises(ValidationError) as exc:
        PlanRequest(
            **valid_plan_request_payload(
                outbound_departure_time_start="12:00",
                outbound_departure_time_end="08:00",
            )
        )

    assert "outbound departure time start must be earlier than end" in str(exc.value)


def test_transport_option_defaults_to_within_requested_time_window():
    option = TransportOption(
        direction="outbound",
        train_no="G123",
        departure_station="Shanghai Hongqiao",
        arrival_station="Hangzhou East",
        departure_time="08:30",
        arrival_time="09:15",
        duration="45m",
        seat_summary="Second class available",
        price_summary="CNY 73",
        reason="Fastest option",
        realtime_verified=True,
    )

    assert option.outside_requested_time_window is False


def test_plan_request_requires_return_date_after_departure_date():
    with pytest.raises(ValidationError) as exc:
        PlanRequest(
            departure_city="上海",
            destination_city="杭州",
            departure_date="2026-08-12",
            return_date="2026-08-10",
            outbound_departure_time_start="08:00",
            outbound_departure_time_end="12:00",
            return_departure_time_start="14:00",
            return_departure_time_end="19:00",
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
        "outbound_departure_time_start": "08:00",
        "outbound_departure_time_end": "12:00",
        "return_departure_time_start": "14:00",
        "return_departure_time_end": "19:00",
        "budget_min": 1500,
        "budget_max": 3000,
        "preference_tags": ["美食"],
        "freeform_requirements": "",
        **overrides,
    }

    with pytest.raises(ValidationError) as exc:
        PlanRequest(**payload)

    assert expected_message in str(exc.value)


def test_recommendation_defaults_image_metadata_fields():
    recommendation = Recommendation(name="West Lake", reason="Verified by Baidu POI")

    assert recommendation.image_url == ""
    assert recommendation.image_source == ""
    assert recommendation.image_credit == ""
    assert recommendation.image_license == ""
    assert recommendation.image_page_url == ""


def test_plan_report_accepts_attraction_image_metadata():
    report = PlanReport.model_validate(
        {
            "overview": {
                "destination": "Hangzhou",
                "date_range": "2026-08-10 to 2026-08-12",
                "trip_days": 3,
                "budget_range": "1500-3000 CNY",
                "preference_fit": "culture and scenery",
            },
            "transport": [],
            "weather": {
                "mode": "seasonal_guidance",
                "summary": "Seasonal guidance",
                "packing_notes": [],
            },
            "accommodations": [],
            "attractions": [
                {
                    "name": "West Lake",
                    "reason": "Verified by Baidu POI",
                    "location_note": "Xihu District",
                    "realtime_verified": True,
                    "image_url": "https://upload.wikimedia.org/wikipedia/commons/thumb/example.jpg",
                    "image_source": "Wikimedia Commons",
                    "image_credit": "Example Author",
                    "image_license": "CC BY-SA 4.0",
                    "image_page_url": "https://commons.wikimedia.org/wiki/File:Example.jpg",
                }
            ],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": [],
        }
    )

    attraction = report.attractions[0]
    assert attraction.image_url.startswith("https://upload.wikimedia.org/")
    assert attraction.image_source == "Wikimedia Commons"
    assert attraction.image_credit == "Example Author"
    assert attraction.image_license == "CC BY-SA 4.0"
    assert attraction.image_page_url.endswith("File:Example.jpg")


def test_accommodation_option_defaults_evidence_refs():
    option = AccommodationOption(name="Hotel A", reason="Close to the station")

    assert option.evidence_refs == []


def test_accommodation_option_accepts_evidence_refs():
    option = AccommodationOption.model_validate(
        {
            "name": "Hotel A",
            "reason": "Near the station and has refundable rooms.",
            "realtime_verified": True,
            "location_note": "Hangzhou East Railway Station west square",
            "price_summary": "CNY 420 per night",
            "evidence_refs": ["hotel.location", "hotel.price"],
        }
    )

    assert option.evidence_refs == ["hotel.location", "hotel.price"]
