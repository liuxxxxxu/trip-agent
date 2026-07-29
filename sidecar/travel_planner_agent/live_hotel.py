from __future__ import annotations

import logging
import json
import asyncio
from collections.abc import Callable

from travel_planner_agent.agent_factory import (
    _with_mcp_invocation_timeout,
    load_hotel_mcp_tools,
    load_hotel_mcp_tools_async,
)
from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.deadline import GenerationDeadline
from travel_planner_agent.schemas import AccommodationOption, PlanRequest

logger = logging.getLogger(__name__)


HOTEL_FETCH_TIMEOUT_SECONDS = 30
HOTEL_SEARCH_POOL_LIMIT = 30
HOTEL_RECOMMENDATION_LIMIT = 6


def format_hotel_evidence_context(options: list[AccommodationOption]) -> str:
    verified = [option for option in options if option.realtime_verified]
    if not verified:
        return ""

    lines = ["Verified live hotel candidates from hotel MCP:"]
    for index, option in enumerate(verified[:HOTEL_RECOMMENDATION_LIMIT], start=1):
        facts = [
            f"name={option.name.strip()}",
            f"location={option.location_note.strip()}",
        ]
        if option.hotel_id.strip():
            facts.append(f"hotel_id={option.hotel_id.strip()}")
        if option.price_summary.strip():
            facts.append(f"price={option.price_summary.strip()}")
        if option.room_summary.strip():
            facts.append(f"room={option.room_summary.strip()}")
        if option.cancellation_note.strip():
            facts.append(f"cancellation={option.cancellation_note.strip()}")
        lines.append(f"{index}. " + "; ".join(facts))
    return "\n".join(lines)


def fetch_live_hotel_options(
    request: PlanRequest,
    config: ServiceConfig,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
) -> list[AccommodationOption]:
    return asyncio.run(
        fetch_live_hotel_options_async(
            request,
            config,
            progress=progress,
            deadline=deadline,
        )
    )


async def fetch_live_hotel_options_async(
    request: PlanRequest,
    config: ServiceConfig,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
) -> list[AccommodationOption]:
    if not getattr(config, "mcp_hotel_url", None):
        logger.warning(
            "live hotel prefetch unavailable: missing MCP_HOTEL_URL for destination_city=%s",
            request.destination_city,
        )
        return []
    if progress is not None:
        progress("hotel", "Querying live hotel candidates.")
    logger.info(
        "live hotel prefetch started destination_city=%s departure_date=%s return_date=%s",
        request.destination_city,
        request.departure_date,
        request.return_date,
    )

    tools = {
        getattr(tool, "name", ""): _with_mcp_invocation_timeout(tool, deadline=deadline)
        for tool in await load_hotel_mcp_tools_async(
            config.mcp_hotel_url,
            mcp_key=config.mcp_hotel_key,
            deadline=deadline,
        )
    }
    search_tool = tools.get("hotel_searchHotels")
    if search_tool is None:
        logger.warning(
            "live hotel prefetch unavailable: hotel_searchHotels tool missing for destination_city=%s",
            request.destination_city,
        )
        return []

    stay_nights = max(1, (request.return_date - request.departure_date).days)
    common_payload = _hotel_common_payload(request, stay_nights)
    collected_options: list[AccommodationOption] = []
    for place, place_type in _hotel_search_places(request):
        try:
            payload = await _invoke_hotel_search_tool_async(
                search_tool,
                {
                    **common_payload,
                    "place": place,
                    "placeType": place_type,
                },
            )
        except Exception as exc:
            logger.info(
                "live hotel search place failed destination_city=%s place=%s place_type=%s error=%s",
                request.destination_city,
                place,
                place_type,
                exc,
            )
            continue
        collected_options.extend(
            _accommodations_from_hotel_payload(payload, search_place=place)
        )
        if len(_dedupe_live_hotel_options(collected_options)) >= HOTEL_RECOMMENDATION_LIMIT:
            break
    ranked = _rank_live_hotel_options(
        collected_options,
        request,
        limit=HOTEL_SEARCH_POOL_LIMIT,
    )
    logger.info(
        "live hotel prefetch completed destination_city=%s candidate_count=%d ranked_count=%d",
        request.destination_city,
        len(collected_options),
        len(ranked),
    )
    if not ranked:
        logger.warning(
            "live hotel prefetch yielded no ranked options destination_city=%s",
            request.destination_city,
        )
    return ranked


def _fetch_live_hotel_options(
    request: PlanRequest,
    config: ServiceConfig,
    *,
    deadline: GenerationDeadline | None = None,
) -> list[AccommodationOption]:
    if not getattr(config, "mcp_hotel_url", None):
        return []

    tools = {
        getattr(tool, "name", ""): _with_mcp_invocation_timeout(tool, deadline=deadline)
        for tool in load_hotel_mcp_tools(
            config.mcp_hotel_url,
            mcp_key=config.mcp_hotel_key,
            deadline=deadline,
        )
    }
    search_tool = tools.get("hotel_searchHotels")
    if search_tool is None:
        return []

    stay_nights = max(1, (request.return_date - request.departure_date).days)
    common_payload = _hotel_common_payload(request, stay_nights)
    collected_options: list[AccommodationOption] = []
    for place, place_type in _hotel_search_places(request):
        try:
            payload = search_tool.invoke(
                {
                    **common_payload,
                    "place": place,
                    "placeType": place_type,
                }
            )
        except Exception:
            continue
        collected_options.extend(
            _accommodations_from_hotel_payload(payload, search_place=place)
        )
    return _rank_live_hotel_options(
        collected_options,
        request,
        limit=HOTEL_SEARCH_POOL_LIMIT,
    )


async def _invoke_hotel_search_tool_async(
    search_tool: object,
    payload: dict[str, object],
) -> object:
    ainvoke = getattr(search_tool, "ainvoke", None)
    if callable(ainvoke):
        return await ainvoke(payload)
    return await asyncio.to_thread(search_tool.invoke, payload)


def _hotel_common_payload(
    request: PlanRequest, stay_nights: int
) -> dict[str, object]:
    return {
        "originQuery": f"{request.destination_city}\u4f4f\u5bbf {request.freeform_requirements}".strip(),
        "countryCode": "CN",
        "size": HOTEL_SEARCH_POOL_LIMIT,
        "checkInParam": {
            "checkInDate": request.departure_date.isoformat(),
            "stayNights": stay_nights,
            "adultCount": 2,
        },
    }


def _hotel_search_places(request: PlanRequest) -> list[tuple[str, str]]:
    destination_city = request.destination_city.strip()
    if any("\u4e00" <= char <= "\u9fff" for char in destination_city):
        default_places = [
            (destination_city, "\u57ce\u5e02"),
            (f"{destination_city}\u5e02\u4e2d\u5fc3", "\u5546\u4e1a\u533a"),
            (f"{destination_city}\u6838\u5fc3\u666f\u533a", "\u666f\u533a"),
            (f"{destination_city}\u9ad8\u94c1\u7ad9", "\u706b\u8f66\u7ad9"),
            (f"{destination_city}\u5546\u5708", "\u5546\u4e1a\u533a"),
            (f"{destination_city}\u5730\u94c1\u6cbf\u7ebf", "\u5546\u4e1a\u533a"),
        ]
        return _dedupe_search_places(_explicit_hotel_search_places(request) + default_places)
    default_places = [
        (destination_city, "city"),
        (f"{destination_city} city center", "commercial_area"),
        (f"{destination_city} main station", "train_station"),
        (f"{destination_city} business district", "commercial_area"),
        (f"{destination_city} metro area", "commercial_area"),
    ]
    return _dedupe_search_places(_explicit_hotel_search_places(request) + default_places)


def _explicit_hotel_search_places(request: PlanRequest) -> list[tuple[str, str]]:
    text = request.freeform_requirements.strip()
    city = request.destination_city.strip()
    if not text:
        return []
    hints = [
        ("\u897f\u6e56", "\u666f\u533a"),
        ("\u6e56\u6ee8", "\u5546\u4e1a\u533a"),
        ("\u5e02\u4e2d\u5fc3", "\u5546\u4e1a\u533a"),
        ("\u4e2d\u5fc3", "\u5546\u4e1a\u533a"),
        ("\u666f\u533a", "\u666f\u533a"),
        ("\u9ad8\u94c1\u7ad9", "\u706b\u8f66\u7ad9"),
        ("\u706b\u8f66\u7ad9", "\u706b\u8f66\u7ad9"),
        ("\u5546\u5708", "\u5546\u4e1a\u533a"),
        ("\u5730\u94c1", "\u5546\u4e1a\u533a"),
    ]
    places: list[tuple[str, str]] = []
    for keyword, place_type in hints:
        if keyword in text:
            place = keyword if keyword.startswith(city) else f"{city}{keyword}"
            places.append((place, place_type))
    if "city center" in text.casefold():
        return _dedupe_search_places(
            [
                *places,
                (f"{city} city center", "commercial_area"),
            ]
        )
    return _dedupe_search_places(places)


def _dedupe_search_places(places: list[tuple[str, str]]) -> list[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    deduped: list[tuple[str, str]] = []
    for place, place_type in places:
        key = (place.strip(), place_type.strip())
        if not key[0] or key in seen:
            continue
        seen.add(key)
        deduped.append(key)
    return deduped


def _rank_live_hotel_options(
    options: list[AccommodationOption],
    request: PlanRequest,
    *,
    limit: int = HOTEL_RECOMMENDATION_LIMIT,
) -> list[AccommodationOption]:
    deduped = _dedupe_live_hotel_options(options)
    preference_text = f"{request.destination_city} {request.freeform_requirements}".casefold()
    ranked = sorted(
        deduped,
        key=lambda option: _live_hotel_score(option, preference_text),
        reverse=True,
    )
    return ranked[:limit]


def _dedupe_live_hotel_options(
    options: list[AccommodationOption],
) -> list[AccommodationOption]:
    by_identity: dict[tuple[str, str], AccommodationOption] = {}
    for option in options:
        identity = _hotel_option_identity(option)
        if identity is None:
            continue
        existing = by_identity.get(identity)
        if existing is None or _hotel_option_richness(option) > _hotel_option_richness(existing):
            by_identity[identity] = option
    return list(by_identity.values())


def _hotel_option_identity(option: AccommodationOption) -> tuple[str, str] | None:
    hotel_id = option.hotel_id.strip()
    if hotel_id:
        return ("id", hotel_id.casefold())
    name = option.name.strip()
    if name:
        return ("name", name.casefold())
    return None


def _hotel_option_richness(option: AccommodationOption) -> int:
    return sum(
        1
        for value in (
            option.hotel_id,
            option.name,
            option.location_note,
            option.price_summary,
            option.room_summary,
            option.cancellation_note,
        )
        if value.strip()
    )


def _live_hotel_score(option: AccommodationOption, preference_text: str) -> float:
    score = float(_hotel_option_richness(option))
    searchable = f"{option.name} {option.location_note}".casefold()
    if option.realtime_verified:
        score += 4.0
    if option.price_summary.strip():
        score += 1.0
    city_trip_keywords = (
        "\u5e02\u4e2d\u5fc3",
        "\u4e2d\u5fc3",
        "\u666f\u533a",
        "\u6e56\u6ee8",
        "\u897f\u6e56",
        "\u5546\u5708",
        "\u5730\u94c1",
        "\u9ad8\u94c1",
        "\u706b\u8f66\u7ad9",
    )
    if any(keyword in searchable for keyword in city_trip_keywords):
        score += 1.0
    if any(
        keyword in preference_text and keyword in searchable
        for keyword in city_trip_keywords
    ):
        score += 3.0
    return score


def _accommodations_from_hotel_payload(
    payload: object,
    *,
    search_place: str = "",
) -> list[AccommodationOption]:
    parsed = _parse_hotel_payload(payload)
    if not isinstance(parsed, dict) or parsed.get("success") is False:
        return []
    hotels = parsed.get("hotelInformationList")
    if not isinstance(hotels, list):
        return []

    options: list[AccommodationOption] = []
    for hotel in hotels:
        if not isinstance(hotel, dict):
            continue
        name = hotel.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        address = str(hotel.get("address") or "")
        price = hotel.get("price")
        price_summary = ""
        if isinstance(price, dict):
            price_summary = str(price.get("message") or "")
        hotel_id = hotel.get("hotelId")
        reason = _hotel_recommendation_reason(
            search_place=search_place,
            address=address,
            price_summary=price_summary,
        )
        options.append(
            AccommodationOption(
                name=name,
                reason=reason,
                location_note=address,
                realtime_verified=True,
                hotel_id=str(hotel_id or ""),
                price_summary=price_summary,
            )
        )
    return options[:HOTEL_SEARCH_POOL_LIMIT]


def _hotel_recommendation_reason(
    *,
    search_place: str = "",
    address: str = "",
    price_summary: str = "",
) -> str:
    place = search_place.strip()
    clean_address = address.strip()
    clean_price = price_summary.strip()
    reason_parts: list[str] = []

    if place:
        reason_parts.append(
            f"靠近{place}，适合作为住宿落点，去主要游玩区、车站或商圈时更容易安排出行节奏"
        )
    else:
        reason_parts.append(
            "位置线索较完整，适合作为城市住宿候选，方便后续结合行程路线比较通勤成本"
        )
    if clean_address:
        reason_parts.append(
            f"地址在{clean_address}，便于提前评估打车、地铁或步行距离"
        )
    if clean_price:
        reason_parts.append(
            f"当前查到{clean_price}，适合用来和同片区酒店比较预算与性价比"
        )
    reason_parts.append("预订前建议再核对房型、取消政策和实时库存")
    return "；".join(reason_parts)


def _parse_hotel_payload(payload: object) -> object:
    if isinstance(payload, list):
        for block in payload:
            if not (
                isinstance(block, dict)
                and block.get("type") == "text"
                and isinstance(block.get("text"), str)
            ):
                continue
            try:
                return json.loads(block["text"])
            except json.JSONDecodeError:
                continue
    if isinstance(payload, str):
        try:
            return json.loads(payload)
        except json.JSONDecodeError:
            return payload
    return payload
