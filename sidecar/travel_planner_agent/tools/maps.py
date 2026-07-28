from __future__ import annotations

import asyncio
import json

import requests
from langchain_core.tools import StructuredTool

from travel_planner_agent.config import ServiceConfig, load_service_config
from travel_planner_agent.schemas import AccommodationOption, Recommendation
from travel_planner_agent.tools.wikimedia_images import fetch_wikimedia_image

BAIDU_PLACES_URL = "https://api.map.baidu.com/place/v2/search"
MIN_ATTRACTION_COUNT = 6
BAIDU_ATTRACTION_PAGE_SIZE = 10
BAIDU_ATTRACTION_MAX_PAGES = 3


def _preference_text(preference_tags: list[str]) -> str:
    return "、".join(preference_tags) if preference_tags else "首次到访"


def _build_attraction_reason(
    destination_city: str,
    preference_tags: list[str],
    location_note: str,
    rating: str | None,
    history_culture_metadata: list[str],
) -> str:
    metadata_text = "；".join(history_culture_metadata)
    if metadata_text:
        history_culture = f"历史文化：百度地图返回的历史文化相关信息为{metadata_text}；可结合官方介绍补充背景。"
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


def _extract_history_culture_metadata(item: dict[str, object]) -> list[str]:
    sources: list[dict[str, object]] = [item]
    detail_info = item.get("detail_info")
    if isinstance(detail_info, dict):
        sources.append(detail_info)

    history_culture_keys = (
        "history",
        "culture",
        "historical_culture",
        "heritage",
        "cultural_relic",
        "cultural_heritage",
        "历史",
        "文化",
        "历史文化",
        "文物",
    )
    history_culture_markers = (
        "历史",
        "文化",
        "文物",
        "遗址",
        "古迹",
        "古建筑",
        "古城",
        "纪念",
        "博物馆",
        "人文",
        "传统",
        "非遗",
        "historical",
        "cultural",
        "heritage",
        "museum",
        "ancient",
        "archaeological",
        "memorial",
    )
    descriptive_keys = (
        "description",
        "intro",
        "introduction",
        "summary",
        "detail",
    )
    generic_category_values = {
        "museum",
        "heritage",
        "memorial",
        "博物馆",
        "遗产",
        "纪念馆",
    }
    values: list[str] = []
    for source in sources:
        for key in (*descriptive_keys, *history_culture_keys):
            value = source.get(key)
            candidates = [value] if isinstance(value, str) else value if isinstance(value, list) else []
            for candidate in candidates:
                if not isinstance(candidate, str):
                    continue
                candidate = candidate.strip()
                normalized_candidate = candidate.casefold()
                is_substantive = len(candidate) >= 20 or sum("\u4e00" <= char <= "\u9fff" for char in candidate) >= 8
                if (
                    candidate
                    and is_substantive
                    and normalized_candidate not in generic_category_values
                    and (
                        key in history_culture_keys
                        or any(marker in normalized_candidate for marker in history_culture_markers)
                    )
                ):
                    values.append(candidate)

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


def _normalized_attraction_name(name: str) -> str:
    return "".join(name.split()).casefold()


def _build_recommendation_from_baidu_item(
    item: dict[str, object],
    destination_city: str,
    preference_tags: list[str],
) -> Recommendation | None:
    raw_name = item.get("name")
    if not isinstance(raw_name, str) or not raw_name.strip():
        return None
    name = raw_name.strip()
    location_note = str(item.get("address") or item.get("area") or "")
    rating = _extract_rating(item)
    history_culture_metadata = _extract_history_culture_metadata(item)
    return Recommendation(
        name=name,
        reason=_build_attraction_reason(
            destination_city,
            preference_tags,
            location_note,
            rating,
            history_culture_metadata,
        ),
        location_note=location_note,
        realtime_verified=True,
    )


def _enrich_recommendation_image(recommendation: Recommendation, destination_city: str) -> None:
    try:
        image = fetch_wikimedia_image(recommendation.name, destination_city)
    except Exception:
        return
    if image is None:
        return
    recommendation.image_url = image.image_url
    recommendation.image_source = image.image_source
    recommendation.image_credit = image.image_credit
    recommendation.image_license = image.image_license
    recommendation.image_page_url = image.image_page_url


def fetch_baidu_attractions(
    destination_city: str,
    preference_tags: list[str],
    config: ServiceConfig,
) -> list[Recommendation]:
    if not config.baidu_ak:
        return build_area_level_attractions(destination_city, preference_tags)

    query = " ".join(part for part in [destination_city, *preference_tags] if part).strip() or destination_city
    recommendations: list[Recommendation] = []
    seen_names: set[str] = set()
    any_successful_response = False

    for page_num in range(BAIDU_ATTRACTION_MAX_PAGES):
        params: dict[str, object] = {
            "query": query,
            "region": destination_city,
            "output": "json",
            "scope": 2,
            "page_size": BAIDU_ATTRACTION_PAGE_SIZE,
            "page_num": page_num,
            "ak": config.baidu_ak,
        }
        if preference_tags:
            params["tag"] = "\u3001".join(preference_tags)

        try:
            response = requests.get(BAIDU_PLACES_URL, params=params, timeout=20)
            response.raise_for_status()
            payload = response.json()
        except Exception:
            continue

        if not isinstance(payload, dict) or payload.get("status") not in (0, "0"):
            continue

        any_successful_response = True
        raw_results = payload.get("results")
        if not isinstance(raw_results, list):
            continue

        for item in raw_results:
            if not isinstance(item, dict):
                continue
            recommendation = _build_recommendation_from_baidu_item(
                item,
                destination_city,
                preference_tags,
            )
            if recommendation is None:
                continue
            normalized_name = _normalized_attraction_name(recommendation.name)
            if not normalized_name or normalized_name in seen_names:
                continue
            seen_names.add(normalized_name)
            _enrich_recommendation_image(recommendation, destination_city)
            recommendations.append(recommendation)
            if len(recommendations) >= MIN_ATTRACTION_COUNT:
                return recommendations[:MIN_ATTRACTION_COUNT]

    if recommendations:
        return recommendations
    if any_successful_response:
        return build_area_level_attractions(destination_city, preference_tags)
    return build_area_level_attractions(destination_city, preference_tags)


async def fetch_baidu_attractions_async(
    destination_city: str,
    preference_tags: list[str],
    config: ServiceConfig,
) -> list[Recommendation]:
    return await asyncio.to_thread(
        fetch_baidu_attractions,
        destination_city,
        preference_tags,
        config,
    )


def fetch_baidu_hotel_area_context(
    destination_city: str,
    hotel_options: list[AccommodationOption],
    config: ServiceConfig,
) -> str:
    baidu_ak = getattr(config, "baidu_ak", "")
    if not baidu_ak:
        return ""

    verified_hotels = [
        option
        for option in hotel_options
        if option.realtime_verified and (option.location_note.strip() or option.name.strip())
    ]
    if not verified_hotels:
        return ""

    lines = ["Baidu nearby POI context for hotel candidates:"]
    for option in verified_hotels[:3]:
        anchor = option.location_note.strip() or option.name.strip()
        params: dict[str, object] = {
            "query": f"{anchor} \u5468\u8fb9 \u5730\u94c1 \u666f\u70b9 \u5546\u5708",
            "region": destination_city,
            "output": "json",
            "scope": 2,
            "page_size": 5,
            "page_num": 0,
            "ak": baidu_ak,
        }
        try:
            response = requests.get(BAIDU_PLACES_URL, params=params, timeout=20)
            response.raise_for_status()
            payload = response.json()
        except Exception:
            continue

        if not isinstance(payload, dict) or payload.get("status") not in (0, "0"):
            continue
        raw_results = payload.get("results")
        if not isinstance(raw_results, list):
            continue

        pois: list[str] = []
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            address = item.get("address") or item.get("area") or ""
            poi_text = name.strip()
            if isinstance(address, str) and address.strip():
                poi_text = f"{poi_text}({address.strip()})"
            pois.append(poi_text)
            if len(pois) == 3:
                break
        if pois:
            lines.append(f"- {option.name.strip()}: " + "\u3001".join(pois))

    return "\n".join(lines) if len(lines) > 1 else ""


def _search_baidu_places(destination_city: str, preference_tags: list[str]) -> str:
    """Return normalized attraction recommendations for a destination."""
    recommendations = fetch_baidu_attractions(
        destination_city, preference_tags, load_service_config()
    )
    return json.dumps(
        [recommendation.model_dump() for recommendation in recommendations],
        ensure_ascii=False,
    )


async def _asearch_baidu_places(destination_city: str, preference_tags: list[str]) -> str:
    """Return normalized attraction recommendations for a destination."""
    recommendations = await fetch_baidu_attractions_async(
        destination_city, preference_tags, load_service_config()
    )
    return json.dumps(
        [recommendation.model_dump() for recommendation in recommendations],
        ensure_ascii=False,
    )


search_baidu_places = StructuredTool.from_function(
    func=_search_baidu_places,
    coroutine=_asearch_baidu_places,
    name="search_baidu_places",
    description="Return normalized attraction recommendations for a destination.",
)
