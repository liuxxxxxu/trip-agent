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
    poi_metadata: list[str],
) -> str:
    metadata_text = "；".join(poi_metadata)
    if metadata_text:
        history_culture = f"历史文化：百度地图返回的分类或详情为{metadata_text}；可结合官方介绍补充历史文化背景。"
        sightseeing_value = (
            f"游览价值：可将{metadata_text}作为筛选线索；"
            "请结合开放时间、交通和个人行程安排游览时长。"
        )
    else:
        confirmed_fields = ["POI名称"]
        if location_note:
            confirmed_fields.append("位置")
        if rating:
            confirmed_fields.append("评分")
        history_culture = f"历史文化：百度地图本次仅确认{'、'.join(confirmed_fields)}；可结合官方介绍补充历史文化背景。"
        sightseeing_value = "游览价值：请结合开放时间、交通和个人行程安排游览时长。"
    parts = [
        f"百度地图实时POI显示这是{destination_city}的可核验景点。",
        history_culture,
        sightseeing_value,
        f"偏好匹配：检索条件包含{_preference_text(preference_tags)}；建议再核对是否符合偏好。",
    ]
    if location_note:
        parts.append(f"地点：{location_note}。")
    if rating:
        parts.append(f"评分 {rating}。")
    return "".join(parts)


def _extract_poi_metadata(item: dict[str, object]) -> list[str]:
    sources: list[dict[str, object]] = [item]
    detail_info = item.get("detail_info")
    if isinstance(detail_info, dict):
        sources.append(detail_info)

    values: list[str] = []
    for source in sources:
        for key in ("tag", "category", "type", "detail", "description", "introduction"):
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                values.append(value.strip())
            elif isinstance(value, list):
                values.extend(str(part).strip() for part in value if isinstance(part, str) and part.strip())

    return list(dict.fromkeys(values))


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
        poi_metadata = _extract_poi_metadata(item)
        recommendations.append(
            Recommendation(
                name=name,
                reason=_build_attraction_reason(
                    destination_city,
                    preference_tags,
                    location_note,
                    rating,
                    poi_metadata,
                ),
                location_note=location_note,
                realtime_verified=True,
            )
        )

    return recommendations or build_area_level_attractions(destination_city, preference_tags)


@tool
def search_baidu_places(destination_city: str, preference_tags: list[str]) -> list[Recommendation]:
    """Return normalized attraction recommendations for a destination."""
    return fetch_baidu_attractions(destination_city, preference_tags, load_service_config())
