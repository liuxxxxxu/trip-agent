from __future__ import annotations

import json
import queue
import threading
from collections.abc import Callable
from typing import cast

from travel_planner_agent.agent_factory import (
    _with_mcp_invocation_timeout,
    load_hotel_mcp_tools,
)
from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.deadline import GenerationDeadline
from travel_planner_agent.schemas import AccommodationOption, PlanRequest


HOTEL_FETCH_TIMEOUT_SECONDS = 30


def fetch_live_hotel_options(
    request: PlanRequest,
    config: ServiceConfig,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
) -> list[AccommodationOption]:
    if not getattr(config, "mcp_hotel_url", None):
        return []
    if progress is not None:
        progress("hotel", "Querying live hotel candidates.")

    result_queue: queue.Queue[tuple[bool, object]] = queue.Queue(maxsize=1)

    def invoke() -> None:
        try:
            result_queue.put((True, _fetch_live_hotel_options(request, config, deadline)))
        except Exception as error:
            result_queue.put((False, error))

    threading.Thread(target=invoke, daemon=True).start()
    timeout = (
        deadline.capped_timeout(HOTEL_FETCH_TIMEOUT_SECONDS, "hotel fetch")
        if deadline is not None
        else HOTEL_FETCH_TIMEOUT_SECONDS
    )
    try:
        succeeded, result = result_queue.get(timeout=timeout)
    except queue.Empty:
        if progress is not None:
            progress("hotel", "Live hotel query timed out; continuing without hotel fallback.")
        return []
    if not succeeded:
        if progress is not None:
            progress("hotel", f"Live hotel query unavailable: {result}")
        return []
    return cast(list[AccommodationOption], result)


def _fetch_live_hotel_options(
    request: PlanRequest,
    config: ServiceConfig,
    deadline: GenerationDeadline | None,
) -> list[AccommodationOption]:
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
    common_payload = {
        "originQuery": f"{request.destination_city}\u4f4f\u5bbf {request.freeform_requirements}".strip(),
        "countryCode": "CN",
        "size": 3,
        "checkInParam": {
            "checkInDate": request.departure_date.isoformat(),
            "stayNights": stay_nights,
            "adultCount": 2,
        },
    }
    collected_options: list[AccommodationOption] = []
    search_places = _hotel_search_places(request)
    for place, place_type in search_places:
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
        collected_options.extend(_accommodations_from_hotel_payload(payload))
    return _rank_live_hotel_options(collected_options, request)


def _hotel_search_places(request: PlanRequest) -> list[tuple[str, str]]:
    destination_city = request.destination_city.strip()
    if any("\u4e00" <= char <= "\u9fff" for char in destination_city):
        default_places = [
            (destination_city, "\u57ce\u5e02"),
            (f"{destination_city}\u5e02\u4e2d\u5fc3", "\u5546\u4e1a\u533a"),
            (f"{destination_city}\u6838\u5fc3\u666f\u533a", "\u666f\u533a"),
            (f"{destination_city}\u9ad8\u94c1\u7ad9", "\u706b\u8f66\u7ad9"),
            (f"{destination_city}\u5546\u5708", "\u5546\u4e1a\u533a"),
        ]
        return _dedupe_search_places(_explicit_hotel_search_places(request) + default_places)
    default_places = [
        (destination_city, "city"),
        (f"{destination_city} city center", "commercial_area"),
        (f"{destination_city} main station", "train_station"),
        (f"{destination_city} business district", "commercial_area"),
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
) -> list[AccommodationOption]:
    deduped = _dedupe_live_hotel_options(options)
    preference_text = f"{request.destination_city} {request.freeform_requirements}".casefold()
    ranked = sorted(
        deduped,
        key=lambda option: _live_hotel_score(option, preference_text),
        reverse=True,
    )
    return ranked[:3]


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


def _accommodations_from_hotel_payload(payload: object) -> list[AccommodationOption]:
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
        reason_parts = ["\u9152\u5e97 MCP \u5b9e\u65f6\u641c\u7d22\u8fd4\u56de\u7684\u5019\u9009\u9152\u5e97"]
        if address:
            reason_parts.append(f"\u5730\u5740\uff1a{address}")
        if price_summary:
            reason_parts.append(price_summary)
        options.append(
            AccommodationOption(
                name=name,
                reason="\uff1b".join(reason_parts),
                location_note=address,
                realtime_verified=True,
                hotel_id=str(hotel_id or ""),
                price_summary=price_summary,
            )
        )
    return options[:3]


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
