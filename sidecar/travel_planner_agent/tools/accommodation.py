from __future__ import annotations

from langchain_core.tools import tool

from travel_planner_agent.schemas import AccommodationOption

GENERIC_ACCOMMODATION_MARKERS = (
    "附近连锁酒店",
    "周边酒店",
    "商圈酒店",
    "住宿策略",
    "住宿建议",
    "连锁酒店",
    "未命名住宿",
    "可核验酒店",
    "station area chain hotel",
    "accommodation guidance",
    "hotel guidance",
)


def is_generic_accommodation_name(name: str) -> bool:
    normalized = "".join(name.split()).casefold()
    return not normalized or any(
        "".join(marker.split()).casefold() in normalized
        for marker in GENERIC_ACCOMMODATION_MARKERS
    )


def downgrade_to_accommodation_guidance(
    accommodation: AccommodationOption,
    destination_city: str,
) -> None:
    original_location = accommodation.location_note.strip()
    accommodation.name = ""
    accommodation.location_note = original_location or f"{destination_city}核心交通或商圈区域"
    accommodation.reason = (
        "未取得具体酒店证据；建议优先在该区域筛选真实酒店名称、评分和交通距离后再预订。"
    )
    accommodation.realtime_verified = False
    accommodation.hotel_id = ""
    accommodation.price_summary = ""
    accommodation.room_summary = ""
    accommodation.cancellation_note = ""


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
                f"{item.get('area', '推荐区域')}位置与预算较匹配；"
                "该条为非实时住宿建议，预订前请核对真实酒店。"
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
