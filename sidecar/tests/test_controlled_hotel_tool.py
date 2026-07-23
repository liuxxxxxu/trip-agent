from datetime import date

from travel_planner_agent.schemas import HotelCandidateBundle
from travel_planner_agent.tools.hotels import search_hotel_candidates


def test_search_hotel_candidates_returns_six_candidates(monkeypatch):
    from travel_planner_agent.tools import hotels

    def fake_fetch(*args, **kwargs):
        return HotelCandidateBundle.model_validate(
            {
                "candidates": [
                    {
                        "name": f"Taian Hotel {index}",
                        "reason": "RollingGo search evidence",
                        "location_note": "Near Mount Tai",
                        "realtime_verified": index < 3,
                        "hotel_id": f"h-{index}",
                        "price_summary": "CNY 400" if index < 3 else "",
                        "room_summary": "Standard room" if index < 3 else "",
                        "cancellation_note": "Free cancellation" if index < 3 else "",
                        "evidence_level": "search_and_detail"
                        if index < 3
                        else "search_only",
                    }
                    for index in range(7)
                ],
                "evidence_status": "available",
                "message": "ok",
            }
        )

    monkeypatch.setattr(hotels, "fetch_hotel_candidate_bundle", fake_fetch)

    bundle = search_hotel_candidates.invoke(
        {
            "destination_city": "Taian",
            "check_in_date": date(2026, 7, 24),
            "stay_nights": 2,
            "budget_min": 2000,
            "budget_max": 5000,
            "preference_tags": ["Mount Tai", "history"],
            "freeform_requirements": "Convenient access to transit.",
        }
    )

    assert len(bundle.candidates) == 6
    assert bundle.candidates[0].evidence_level == "search_and_detail"


def test_search_hotel_candidates_degrades_without_inventing_details(monkeypatch):
    from travel_planner_agent.tools import hotels

    def fail_fetch(*args, **kwargs):
        raise RuntimeError("rollinggo unavailable")

    monkeypatch.setattr(hotels, "fetch_hotel_candidate_bundle", fail_fetch)

    bundle = search_hotel_candidates.invoke(
        {
            "destination_city": "Taian",
            "check_in_date": date(2026, 7, 24),
            "stay_nights": 2,
            "budget_min": 2000,
            "budget_max": 5000,
            "preference_tags": ["Mount Tai", "history"],
            "freeform_requirements": "Convenient access to transit.",
        }
    )

    assert bundle.evidence_status == "unavailable"
    assert bundle.candidates == []
    assert "rollinggo unavailable" in bundle.message
