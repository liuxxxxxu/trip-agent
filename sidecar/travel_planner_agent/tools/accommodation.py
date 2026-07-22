from __future__ import annotations

from langchain_core.tools import tool

from travel_planner_agent.schemas import AccommodationOption


def rank_accommodations(
    candidates: list[dict[str, object]],
    budget_min: int,
    budget_max: int,
    preference_tags: list[str],
) -> list[AccommodationOption]:
    preferred_areas = {"湖滨", "市中心", "景区周边", "地铁沿线"}

    def score(candidate: dict[str, object]) -> float:
        area = str(candidate.get("area", ""))
        price_level = int(candidate.get("price_level", 3))
        rating = float(candidate.get("rating", 0))
        budget_score = 2.0 if price_level <= 3 and budget_max >= 1000 else 0.5
        area_score = 2.0 if area in preferred_areas else 0.0
        pace_score = 0.5 if "轻松" in preference_tags and area in preferred_areas else 0.0
        return rating + budget_score + area_score + pace_score

    ranked = sorted(candidates, key=score, reverse=True)
    return [
        AccommodationOption(
            name=str(item.get("name", "未命名住宿")),
            reason=(
                f"Area-level fallback recommendation for {item.get('area', 'unknown area')}; "
                "not real-time verified."
            ),
            location_note=str(item.get("area", "")),
            realtime_verified=False,
        )
        for item in ranked[:5]
    ]


@tool
def rank_accommodation_candidates(
    candidates: list[dict[str, object]],
    budget_min: int,
    budget_max: int,
    preference_tags: list[str],
) -> list[AccommodationOption]:
    """Rank normalized accommodation candidates for budget and preference fit."""
    return rank_accommodations(candidates, budget_min, budget_max, preference_tags)
