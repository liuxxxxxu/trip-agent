from __future__ import annotations

import json

from pydantic import BaseModel, Field, ValidationError

from travel_planner_agent.schemas import AccommodationOption, PlanRequest


class SelectedHotelRecommendation(BaseModel):
    hotel_id: str = ""
    name: str = ""
    reason: str = Field(min_length=1, max_length=500)


class SelectedHotelRecommendations(BaseModel):
    selections: list[SelectedHotelRecommendation] = Field(default_factory=list, max_length=6)


_BLOCKED_REASON_TERMS = ("mcp", "rag", "json", "payload", "tool", "宸ュ叿", "鏌ヤ环鎴愬姛")


def _normalized(value: str) -> str:
    return "".join(value.split()).casefold()


def _candidate_keys(candidate: AccommodationOption) -> list[tuple[str, str]]:
    keys: list[tuple[str, str]] = []
    if candidate.hotel_id.strip():
        keys.append(("id", _normalized(candidate.hotel_id)))
    if candidate.name.strip():
        keys.append(("name", _normalized(candidate.name)))
    return keys


def _verified_candidates(candidates: list[AccommodationOption]) -> list[AccommodationOption]:
    return [candidate for candidate in candidates if candidate.realtime_verified is True]


def _reason_is_usable(reason: str) -> bool:
    stripped = reason.strip()
    folded = stripped.casefold()
    return bool(stripped) and not any(term in folded for term in _BLOCKED_REASON_TERMS)


def _message_content_text(message: object) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    return str(content)


def _candidate_payload(candidate: AccommodationOption, index: int) -> dict[str, str]:
    return {
        "index": str(index),
        "hotel_id": candidate.hotel_id,
        "name": candidate.name,
        "location_note": candidate.location_note,
        "price_summary": candidate.price_summary,
        "room_summary": candidate.room_summary,
        "cancellation_note": candidate.cancellation_note,
    }


def _selection_prompt(
    candidates: list[AccommodationOption],
    request: PlanRequest,
    *,
    baidu_hotel_context: str,
    lodging_guide_context: str,
    limit: int,
) -> list[dict[str, str]]:
    payload = {
        "request": request.model_dump(mode="json") if hasattr(request, "model_dump") else {},
        "limit": limit,
        "candidates": [
            _candidate_payload(candidate, index)
            for index, candidate in enumerate(candidates, start=1)
        ],
        "baidu_nearby_poi_context": baidu_hotel_context,
        "lodging_guide_context": lodging_guide_context,
    }
    return [
        {
            "role": "system",
            "content": (
                "You select hotel recommendations. Select only from the supplied candidates; "
                "do not invent hotel names, prices, rooms, cancellation policies, or locations. "
                "Return JSON only: {\"selections\":[{\"hotel_id\":\"...\",\"name\":\"...\",\"reason\":\"...\"}]}. "
                "Select at most the requested limit. Each reason must explain the fit for this trip "
                "and must not mention MCP, RAG, JSON, payload, tools, or other internal terms."
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def _parse_selection_response(response: object) -> list[SelectedHotelRecommendation]:
    text = _message_content_text(response).strip()
    if text.startswith("```"):
        text = text[3:]
        if text.lstrip().startswith("json"):
            text = text.lstrip()[4:]
        text = text.strip()
        if text.endswith("```"):
            text = text[:-3].strip()
    return SelectedHotelRecommendations.model_validate_json(text).selections


def _assemble_selected_hotels(
    candidates: list[AccommodationOption],
    selections: list[SelectedHotelRecommendation],
    *,
    limit: int = 6,
) -> list[AccommodationOption]:
    if limit <= 0:
        return []

    by_key: dict[tuple[str, str], AccommodationOption] = {}
    for candidate in _verified_candidates(candidates):
        for key in _candidate_keys(candidate):
            by_key[key] = candidate

    picked: list[AccommodationOption] = []
    seen: set[tuple[str, str]] = set()
    for selection in selections:
        selected_candidate = None
        if selection.hotel_id.strip():
            selected_candidate = by_key.get(("id", _normalized(selection.hotel_id)))
        if selected_candidate is None and selection.name.strip():
            selected_candidate = by_key.get(("name", _normalized(selection.name)))
        if selected_candidate is None:
            continue

        identity = _candidate_keys(selected_candidate)[0]
        if identity in seen or not _reason_is_usable(selection.reason):
            continue
        seen.add(identity)
        picked.append(selected_candidate.model_copy(update={"reason": selection.reason.strip()}))
        if len(picked) == limit:
            break
    return picked


def _assemble_or_fallback(
    candidates: list[AccommodationOption],
    selections: list[SelectedHotelRecommendation],
    *,
    limit: int = 6,
) -> list[AccommodationOption]:
    effective_limit = max(limit, 0)
    if effective_limit == 0:
        return []

    selection_prefix = selections[:effective_limit]
    if not selection_prefix:
        return _verified_candidates(candidates)[:effective_limit]
    assembled = _assemble_selected_hotels(candidates, selection_prefix, limit=effective_limit)
    if len(assembled) == len(selection_prefix):
        return assembled
    return _verified_candidates(candidates)[:effective_limit]


def select_hotel_recommendations(
    candidates: list[AccommodationOption],
    request: PlanRequest,
    config: object,
    *,
    baidu_hotel_context: str = "",
    lodging_guide_context: str = "",
    limit: int = 6,
    model: object | None = None,
) -> list[AccommodationOption]:
    verified_candidates = _verified_candidates(candidates)
    if not verified_candidates:
        return []

    effective_limit = max(limit, 0)
    if effective_limit == 0:
        return []

    try:
        if model is None:
            from travel_planner_agent.agent_factory import build_chat_model

            model = build_chat_model(config)
        prompt = _selection_prompt(
            verified_candidates,
            request,
            baidu_hotel_context=baidu_hotel_context,
            lodging_guide_context=lodging_guide_context,
            limit=effective_limit,
        )
        response = model.invoke(prompt)
        return _assemble_or_fallback(
            candidates,
            _parse_selection_response(response),
            limit=effective_limit,
        )
    except (ValidationError, ValueError, json.JSONDecodeError, AttributeError, TypeError):
        return verified_candidates[:effective_limit]
