from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from travel_planner_agent.schemas import AccommodationOption, PlanRequest


class SelectedHotelRecommendation(BaseModel):
    hotel_id: str = ""
    name: str = ""
    reason: str = Field(min_length=1, max_length=500)


class SelectedHotelRecommendations(BaseModel):
    selections: list[SelectedHotelRecommendation] = Field(default_factory=list, max_length=6)


_BLOCKED_REASON_TERMS = ("MCP", "RAG", "JSON", "payload", "tool", "宸ュ叿", "鏌ヤ环鎴愬姛")


def _normalized(value: str) -> str:
    return "".join(value.split()).casefold()


def _candidate_keys(candidate: AccommodationOption) -> list[tuple[str, str]]:
    keys: list[tuple[str, str]] = []
    if candidate.hotel_id.strip():
        keys.append(("id", _normalized(candidate.hotel_id)))
    if candidate.name.strip():
        keys.append(("name", _normalized(candidate.name)))
    return keys


def _reason_is_usable(reason: str) -> bool:
    stripped = reason.strip()
    return bool(stripped) and not any(term in stripped for term in _BLOCKED_REASON_TERMS)


def _assemble_selected_hotels(
    candidates: list[AccommodationOption],
    selections: list[SelectedHotelRecommendation],
    *,
    limit: int = 6,
) -> list[AccommodationOption]:
    by_key: dict[tuple[str, str], AccommodationOption] = {}
    for candidate in candidates:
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
