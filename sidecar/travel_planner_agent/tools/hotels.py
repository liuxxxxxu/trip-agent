from __future__ import annotations

from datetime import date

from langchain_core.tools import tool

from travel_planner_agent.schemas import HotelCandidateBundle


def fetch_hotel_candidate_bundle(
    destination_city: str,
    check_in_date: date,
    stay_nights: int,
    budget_min: int,
    budget_max: int,
    preference_tags: list[str],
    freeform_requirements: str,
) -> HotelCandidateBundle:
    return HotelCandidateBundle(
        candidates=[],
        evidence_status="unavailable",
        message="RollingGo hotel candidate search is unavailable.",
    )


@tool
def search_hotel_candidates(
    destination_city: str,
    check_in_date: date,
    stay_nights: int,
    budget_min: int,
    budget_max: int,
    preference_tags: list[str],
    freeform_requirements: str,
) -> HotelCandidateBundle:
    """Return bounded RollingGo hotel candidates: target 6 options with evidence levels."""
    try:
        return fetch_hotel_candidate_bundle(
            destination_city=destination_city,
            check_in_date=check_in_date,
            stay_nights=max(1, stay_nights),
            budget_min=budget_min,
            budget_max=budget_max,
            preference_tags=preference_tags,
            freeform_requirements=freeform_requirements,
        )
    except Exception as exc:
        return HotelCandidateBundle(
            candidates=[],
            evidence_status="unavailable",
            message=f"RollingGo hotel candidate search unavailable: {exc}",
        )
