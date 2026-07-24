from __future__ import annotations

import requests
from langchain_core.tools import tool

from travel_planner_agent.config import ServiceConfig, load_service_config
from travel_planner_agent.schemas import Recommendation

BAIDU_PLACES_URL = "https://api.map.baidu.com/place/v2/search"


def _preference_text(preference_tags: list[str]) -> str:
    return "、".join(preference_tags) if preference_tags else "首次到访"


def _build_attraction_reason(
    destination_city: str,
    preference_tags: list[str],
    location_note: str,
    rating: str | None,
) -> str:
    parts = [
        f"百度地图实时POI显示这是{destination_city}的可核验景点。",
        "历史文化：适合作为了解当地城市记忆、人文脉络或代表性景观的停留点。",
        "游览价值：适合安排为半日内的核心参观点，并与周边餐饮或步行街区组合。",
        f"偏好匹配：与{_preference_text(preference_tags)}偏好相关。",
    ]
    if location_note:
        parts.append(f"地点：{location_note}。")
    if rating:
        parts.append(f"评分 {rating}。")
    return "".join(parts)


def build_area_level_attractions(destination_city: str, preference_tags: list[str]) -> list[Recommendation]:
    tags = _preference_text(preference_tags)
    return [
        Recommendation(
            name=f"{destination_city}核心景区",
            reason=(
                f"未取得实时POI验证，按{tags}偏好提供区域级建议；"
                "出行前请用地图核对开放时间和位置。"
            ),
            location_note="核心城区或主要景区片区",
            realtime_verified=False,
        )
    ]


def _extract_rating(item: dict[str, object]) -> str | None:
    detail_info = item.get("detail_info")
    if isinstance(detail_info, dict):
        rating = detail_info.get("overall_rating")
        if rating is not None:
            return str(rating)
    rating = item.get("overall_rating")
    return str(rating) if rating is not None else None


def fetch_baidu_attractions(
    destination_city: str,
    preference_tags: list[str],
    config: ServiceConfig,
) -> list[Recommendation]:
    if not config.baidu_ak:
        return build_area_level_attractions(destination_city, preference_tags)

    query = " ".join(part for part in [destination_city, *preference_tags] if part).strip() or destination_city
    params: dict[str, object] = {
        "query": query,
        "region": destination_city,
        "output": "json",
        "scope": 2,
        "page_size": 10,
        "page_num": 0,
        "ak": config.baidu_ak,
    }
    if preference_tags:
        params["tag"] = "、".join(preference_tags)

    try:
        response = requests.get(BAIDU_PLACES_URL, params=params, timeout=20)
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return build_area_level_attractions(destination_city, preference_tags)

    if not isinstance(payload, dict) or payload.get("status") not in (0, "0"):
        return build_area_level_attractions(destination_city, preference_tags)

    results: list[dict[str, object]] = []
    raw_results = payload.get("results")
    if isinstance(raw_results, list):
        results = [item for item in raw_results if isinstance(item, dict)]

    recommendations: list[Recommendation] = []
    for item in results[:5]:
        name = str(item.get("name") or f"{destination_city} attraction")
        location_note = str(item.get("address") or item.get("area") or "")
        rating = _extract_rating(item)
        recommendations.append(
            Recommendation(
                name=name,
                reason=_build_attraction_reason(destination_city, preference_tags, location_note, rating),
                location_note=location_note,
                realtime_verified=True,
            )
        )

    return recommendations or build_area_level_attractions(destination_city, preference_tags)


@tool
def search_baidu_places(destination_city: str, preference_tags: list[str]) -> list[Recommendation]:
    """Return normalized attraction recommendations for a destination."""
    return fetch_baidu_attractions(destination_city, preference_tags, load_service_config())
