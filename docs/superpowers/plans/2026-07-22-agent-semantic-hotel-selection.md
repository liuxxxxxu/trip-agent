# Agent Semantic Hotel Selection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a bounded hotel MCP evidence pipeline where code controls live hotel calls and the agent only performs semantic hotel selection and rationale generation.

**Architecture:** Add a focused `live_hotels.py` module that fetches and normalizes hotel MCP evidence, a focused `hotel_semantic_selection.py` module that asks a no-tools structured agent to select candidates, and deterministic composition code that converts the selection into existing `AccommodationOption` records. The orchestrator will remove hotel MCP tools from the main travel agent, run live hotel work outside `agent.invoke()`, and override `report.accommodations` after the base report is produced.

**Tech Stack:** Python 3.11+, Pydantic 2.8+, LangChain 1.0+, LangGraph agent response formats, `langchain-mcp-adapters`, pytest, pytest-asyncio.

## Global Constraints

- Hotel MCP search calls: 1 per plan.
- Hotel detail calls: at most 3 per plan.
- Detail execution: concurrent.
- Per-detail timeout: 4 seconds.
- Overall hotel live-evidence budget: 15 to 20 seconds.
- Final display target: 6 accommodation options.
- The agent must not call hotel MCP tools directly.
- The agent may only choose from provided hotel candidate IDs.
- `price_summary`, `room_summary`, and `cancellation_note` must be copied only from MCP detail evidence.
- Candidates without detail evidence must end as `realtime_verified=false`.
- Missing accommodation slots must be filled with unverified area-level guidance.
- Do not change the desktop report schema or `AccommodationOption` fields.

---

## File Structure

- Create `sidecar/travel_planner_agent/live_hotels.py`: MCP loading, payload decoding, candidate normalization, bounded detail lookup, and fallback area generation.
- Create `sidecar/travel_planner_agent/hotel_semantic_selection.py`: semantic selection schemas, prompt/message construction, no-tools structured model call, validation, and deterministic fallback selection.
- Modify `sidecar/travel_planner_agent/agent_factory.py`: stop attaching hotel MCP tools to the main travel agent; remove hotel direct-tool prompt requirements while keeping honest accommodation guidance instructions.
- Modify `sidecar/travel_planner_agent/agent_runtime.py`: remove hotel evidence validation from the main `PlanReport` repair loop so missing hotel evidence does not trigger a second full `agent.invoke()`.
- Modify `sidecar/travel_planner_agent/agent_orchestrator.py`: run live hotel fetch and semantic selection outside the main agent, then override `report.accommodations`.
- Create `sidecar/tests/test_live_hotels.py`: unit and async tests for MCP payload parsing, candidate extraction, detail caps, timeouts, and composition.
- Create `sidecar/tests/test_hotel_semantic_selection.py`: tests for structured selection validation and fallback behaviour.
- Modify `sidecar/tests/test_agent_factory.py`: update expectations that hotel MCP tools are not attached to the main agent.
- Modify `sidecar/tests/test_agent_runtime.py`: add regression coverage proving hotel evidence failure no longer causes PlanReport repair.
- Modify `sidecar/tests/test_orchestrator.py`: prove live hotel results override report accommodations and failures degrade safely.

---

### Task 1: Add Live Hotel Evidence Models and Payload Parsing

**Files:**
- Create: `sidecar/travel_planner_agent/live_hotels.py`
- Test: `sidecar/tests/test_live_hotels.py`

**Interfaces:**
- Consumes: `PlanRequest` and `AccommodationOption` from `travel_planner_agent.schemas`.
- Produces:
  - `HotelCandidateEvidence(BaseModel)`
  - `mcp_text_payload(result: object) -> dict[str, Any] | list[Any] | None`
  - `hotel_search_candidate_records(payload: object) -> list[dict[str, Any]]`
  - `normalize_hotel_candidate(record: dict[str, Any], search_rank: int) -> HotelCandidateEvidence | None`

- [ ] **Step 1: Write failing tests for payload parsing and candidate extraction**

Add `sidecar/tests/test_live_hotels.py`:

```python
from travel_planner_agent.live_hotels import (
    HotelCandidateEvidence,
    hotel_search_candidate_records,
    mcp_text_payload,
    normalize_hotel_candidate,
)


def test_mcp_text_payload_parses_first_json_text_block():
    assert mcp_text_payload([{"type": "text", "text": "{\"hotels\": []}"}]) == {
        "hotels": []
    }


def test_hotel_search_candidate_records_supports_nested_payloads():
    payload = {
        "success": True,
        "data": {
            "hotels": [
                {
                    "hotelId": "h-1",
                    "hotelName": "West Lake Hotel",
                    "area": "湖滨商圈",
                }
            ]
        },
    }

    records = hotel_search_candidate_records(payload)

    assert records == [
        {
            "hotelId": "h-1",
            "hotelName": "West Lake Hotel",
            "area": "湖滨商圈",
        }
    ]


def test_normalize_hotel_candidate_extracts_identity_and_location_fields():
    candidate = normalize_hotel_candidate(
        {
            "hotelId": "h-1",
            "hotelName": "West Lake Hotel",
            "area": "湖滨商圈",
            "address": "湖滨路 1 号",
            "tags": ["近地铁", "美食"],
        },
        search_rank=1,
    )

    assert isinstance(candidate, HotelCandidateEvidence)
    assert candidate.hotel_id == "h-1"
    assert candidate.name == "West Lake Hotel"
    assert candidate.area == "湖滨商圈"
    assert candidate.location_note == "湖滨路 1 号"
    assert candidate.search_rank == 1
    assert candidate.evidence_level == "search_only"
    assert candidate.preference_signals == ["近地铁", "美食"]


def test_normalize_hotel_candidate_rejects_missing_identity():
    assert normalize_hotel_candidate({"area": "湖滨商圈"}, search_rank=1) is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd sidecar
python -m pytest tests/test_live_hotels.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'travel_planner_agent.live_hotels'`.

- [ ] **Step 3: Implement models and parsing helpers**

Create `sidecar/travel_planner_agent/live_hotels.py`:

```python
from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel


class HotelCandidateEvidence(BaseModel):
    hotel_id: str
    name: str
    area: str = ""
    location_note: str = ""
    price_summary: str = ""
    room_summary: str = ""
    cancellation_note: str = ""
    search_rank: int
    evidence_level: Literal["search_only", "search_and_detail"]
    preference_signals: list[str] = []


def mcp_text_payload(result: object) -> dict[str, Any] | list[Any] | None:
    if not isinstance(result, list) or not result:
        return None
    first = result[0]
    if not isinstance(first, dict):
        return None
    text = first.get("text")
    if not isinstance(text, str):
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, (dict, list)) else None


def hotel_search_candidate_records(payload: object) -> list[dict[str, Any]]:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return []
    if isinstance(payload, list):
        records: list[dict[str, Any]] = []
        for item in payload:
            records.extend(hotel_search_candidate_records(item))
        return records
    if isinstance(payload, dict):
        for key in ("hotels", "results", "data"):
            nested = payload.get(key)
            nested_records = hotel_search_candidate_records(nested)
            if nested_records:
                return nested_records
        if _first_string(payload, ("hotelId", "hotel_id", "id")) or _first_string(
            payload, ("hotelName", "hotel_name", "name")
        ):
            return [payload]
    return []


def normalize_hotel_candidate(
    record: dict[str, Any], search_rank: int
) -> HotelCandidateEvidence | None:
    hotel_id = _first_string(record, ("hotelId", "hotel_id", "id"))
    name = _first_string(record, ("hotelName", "hotel_name", "name"))
    if not hotel_id or not name:
        return None
    return HotelCandidateEvidence(
        hotel_id=hotel_id,
        name=name,
        area=_first_string(record, ("area", "businessArea", "district")) or "",
        location_note=_first_string(record, ("address", "location", "locationNote")) or "",
        search_rank=search_rank,
        evidence_level="search_only",
        preference_signals=_string_list(record.get("tags") or record.get("facilities")),
    )


def _first_string(record: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return str(value)
    return None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]
```

- [ ] **Step 4: Run tests to verify Task 1 passes**

Run:

```bash
cd sidecar
python -m pytest tests/test_live_hotels.py -v
```

Expected: PASS for the four Task 1 tests.

- [ ] **Step 5: Commit Task 1**

```bash
git add sidecar/travel_planner_agent/live_hotels.py sidecar/tests/test_live_hotels.py
git commit -m "feat: normalize live hotel evidence"
```

---

### Task 2: Fetch Live Hotel Evidence with Caps, Concurrency, and Timeouts

**Files:**
- Modify: `sidecar/travel_planner_agent/live_hotels.py`
- Modify: `sidecar/tests/test_live_hotels.py`

**Interfaces:**
- Consumes:
  - `HotelCandidateEvidence`
  - `_load_hotel_mcp_tools(mcp_url: str) -> list[object]` from `travel_planner_agent.agent_factory`
  - `PlanRequest`, `ServiceConfig`
- Produces:
  - `MAX_HOTEL_DETAIL_CALLS = 3`
  - `HOTEL_DETAIL_TIMEOUT_SECONDS = 4.0`
  - `HOTEL_OVERALL_TIMEOUT_SECONDS = 18.0`
  - `fetch_live_hotel_evidence(request: PlanRequest, config: ServiceConfig, progress: Callable[[str, str], None] | None = None) -> list[HotelCandidateEvidence]`
  - `_fetch_live_hotel_evidence_async(request: PlanRequest, config: ServiceConfig) -> list[HotelCandidateEvidence]`

- [ ] **Step 1: Write failing async tests for search args, detail cap, detail merge, and timeout degradation**

Append to `sidecar/tests/test_live_hotels.py`:

```python
from datetime import date
import asyncio

import pytest

from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.live_hotels import (
    MAX_HOTEL_DETAIL_CALLS,
    _fetch_live_hotel_evidence_async,
    fetch_live_hotel_evidence,
)
from travel_planner_agent.schemas import PlanRequest


def sample_request() -> PlanRequest:
    return PlanRequest(
        departure_city="上海",
        destination_city="杭州",
        departure_date=date(2026, 8, 10),
        return_date=date(2026, 8, 12),
        outbound_departure_time_start="08:00",
        outbound_departure_time_end="12:00",
        return_departure_time_start="14:00",
        return_departure_time_end="19:00",
        budget_min=1500,
        budget_max=3000,
        preference_tags=["美食", "近地铁"],
    )


@pytest.mark.asyncio
async def test_fetch_live_hotel_evidence_searches_once_and_caps_detail_calls(monkeypatch):
    calls = {"search": [], "detail": []}

    class FakeTool:
        def __init__(self, name):
            self.name = name

        async def ainvoke(self, args):
            if self.name == "hotel_searchHotels":
                calls["search"].append(args)
                hotels = [
                    {"hotelId": f"h-{index}", "hotelName": f"Hotel {index}", "area": "湖滨商圈"}
                    for index in range(5)
                ]
                return [{"type": "text", "text": json_dumps({"hotels": hotels})}]
            calls["detail"].append(args)
            return [
                {
                    "type": "text",
                    "text": json_dumps(
                        {
                            "hotelId": args["hotelId"],
                            "price_summary": f"{args['hotelId']} price",
                            "room_summary": f"{args['hotelId']} room",
                            "cancellation_note": f"{args['hotelId']} cancel",
                        }
                    ),
                }
            ]

    async def fake_load(url):
        return [FakeTool("hotel_searchHotels"), FakeTool("hotel_getHotelDetail")]

    monkeypatch.setattr("travel_planner_agent.live_hotels._load_hotel_mcp_tools", fake_load)

    evidence = await _fetch_live_hotel_evidence_async(
        sample_request(), ServiceConfig(mcp_hotel_url="http://hotel.example/mcp")
    )

    assert calls["search"] == [
        {"place": "杭州", "checkInDate": "2026-08-10", "stayNights": 2}
    ]
    assert len(calls["detail"]) == MAX_HOTEL_DETAIL_CALLS
    assert [call["hotelId"] for call in calls["detail"]] == ["h-0", "h-1", "h-2"]
    assert evidence[0].evidence_level == "search_and_detail"
    assert evidence[0].price_summary == "h-0 price"
    assert evidence[3].evidence_level == "search_only"
    assert evidence[3].price_summary == ""


@pytest.mark.asyncio
async def test_fetch_live_hotel_evidence_keeps_search_candidate_when_detail_times_out(monkeypatch):
    class FakeTool:
        def __init__(self, name):
            self.name = name

        async def ainvoke(self, args):
            if self.name == "hotel_searchHotels":
                return [
                    {
                        "type": "text",
                        "text": json_dumps({"hotels": [{"hotelId": "h-1", "hotelName": "Slow Hotel"}]}),
                    }
                ]
            await asyncio.sleep(0.05)
            return [{"type": "text", "text": json_dumps({"hotelId": "h-1"})}]

    async def fake_load(url):
        return [FakeTool("hotel_searchHotels"), FakeTool("hotel_getHotelDetail")]

    monkeypatch.setattr("travel_planner_agent.live_hotels._load_hotel_mcp_tools", fake_load)
    monkeypatch.setattr("travel_planner_agent.live_hotels.HOTEL_DETAIL_TIMEOUT_SECONDS", 0.001)

    evidence = await _fetch_live_hotel_evidence_async(
        sample_request(), ServiceConfig(mcp_hotel_url="http://hotel.example/mcp")
    )

    assert len(evidence) == 1
    assert evidence[0].name == "Slow Hotel"
    assert evidence[0].evidence_level == "search_only"
    assert evidence[0].price_summary == ""


def test_fetch_live_hotel_evidence_returns_empty_when_config_missing(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.live_hotels._load_hotel_mcp_tools",
        lambda url: (_ for _ in ()).throw(AssertionError("should not load tools")),
    )

    assert fetch_live_hotel_evidence(sample_request(), ServiceConfig()) == []


def json_dumps(payload):
    import json

    return json.dumps(payload, ensure_ascii=False)
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd sidecar
python -m pytest tests/test_live_hotels.py -v
```

Expected: FAIL with missing `fetch_live_hotel_evidence` and `_fetch_live_hotel_evidence_async`.

- [ ] **Step 3: Implement bounded live hotel fetching**

Update `sidecar/travel_planner_agent/live_hotels.py`:

```python
from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel

from travel_planner_agent.agent_factory import _load_hotel_mcp_tools
from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.schemas import PlanRequest

MAX_HOTEL_DETAIL_CALLS = 3
HOTEL_DETAIL_TIMEOUT_SECONDS = 4.0
HOTEL_OVERALL_TIMEOUT_SECONDS = 18.0


class HotelCandidateEvidence(BaseModel):
    hotel_id: str
    name: str
    area: str = ""
    location_note: str = ""
    price_summary: str = ""
    room_summary: str = ""
    cancellation_note: str = ""
    search_rank: int
    evidence_level: Literal["search_only", "search_and_detail"]
    preference_signals: list[str] = []


def mcp_text_payload(result: object) -> dict[str, Any] | list[Any] | None:
    if not isinstance(result, list) or not result:
        return None
    first = result[0]
    if not isinstance(first, dict):
        return None
    text = first.get("text")
    if not isinstance(text, str):
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, (dict, list)) else None


def hotel_search_candidate_records(payload: object) -> list[dict[str, Any]]:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return []
    if isinstance(payload, list):
        records: list[dict[str, Any]] = []
        for item in payload:
            records.extend(hotel_search_candidate_records(item))
        return records
    if isinstance(payload, dict):
        for key in ("hotels", "results", "data"):
            nested = payload.get(key)
            nested_records = hotel_search_candidate_records(nested)
            if nested_records:
                return nested_records
        if _first_string(payload, ("hotelId", "hotel_id", "id")) or _first_string(
            payload, ("hotelName", "hotel_name", "name")
        ):
            return [payload]
    return []


def normalize_hotel_candidate(
    record: dict[str, Any], search_rank: int
) -> HotelCandidateEvidence | None:
    hotel_id = _first_string(record, ("hotelId", "hotel_id", "id"))
    name = _first_string(record, ("hotelName", "hotel_name", "name"))
    if not hotel_id or not name:
        return None
    return HotelCandidateEvidence(
        hotel_id=hotel_id,
        name=name,
        area=_first_string(record, ("area", "businessArea", "district")) or "",
        location_note=_first_string(record, ("address", "location", "locationNote")) or "",
        search_rank=search_rank,
        evidence_level="search_only",
        preference_signals=_string_list(record.get("tags") or record.get("facilities")),
    )


async def _fetch_live_hotel_evidence_async(
    request: PlanRequest, config: ServiceConfig
) -> list[HotelCandidateEvidence]:
    if not config.mcp_hotel_url:
        return []
    return await asyncio.wait_for(
        _fetch_live_hotel_evidence_without_overall_timeout(request, config),
        timeout=HOTEL_OVERALL_TIMEOUT_SECONDS,
    )


async def _fetch_live_hotel_evidence_without_overall_timeout(
    request: PlanRequest, config: ServiceConfig
) -> list[HotelCandidateEvidence]:
    tools = {
        tool.name: tool
        for tool in await _load_hotel_mcp_tools(config.mcp_hotel_url or "")
        if isinstance(getattr(tool, "name", None), str)
    }
    search_tool = tools.get("hotel_searchHotels")
    detail_tool = tools.get("hotel_getHotelDetail")
    if search_tool is None:
        return []

    stay_nights = max(1, (request.return_date - request.departure_date).days)
    search_payload = mcp_text_payload(
        await search_tool.ainvoke(
            {
                "place": request.destination_city,
                "checkInDate": request.departure_date.isoformat(),
                "stayNights": stay_nights,
            }
        )
    )
    candidates = [
        candidate
        for index, record in enumerate(hotel_search_candidate_records(search_payload), start=1)
        if (candidate := normalize_hotel_candidate(record, index)) is not None
    ]
    if detail_tool is None or not candidates:
        return candidates

    detail_results = await asyncio.gather(
        *[
            _fetch_hotel_detail(detail_tool, candidate)
            for candidate in candidates[:MAX_HOTEL_DETAIL_CALLS]
        ]
    )
    details_by_id = {
        hotel_id: detail
        for hotel_id, detail in detail_results
        if hotel_id and isinstance(detail, dict)
    }
    return [
        _candidate_with_detail(candidate, details_by_id.get(candidate.hotel_id))
        for candidate in candidates
    ]


async def _fetch_hotel_detail(
    detail_tool: object, candidate: HotelCandidateEvidence
) -> tuple[str, dict[str, Any] | None]:
    try:
        result = await asyncio.wait_for(
            detail_tool.ainvoke({"hotelId": candidate.hotel_id, "hotelName": candidate.name}),
            timeout=HOTEL_DETAIL_TIMEOUT_SECONDS,
        )
    except Exception:
        return candidate.hotel_id, None
    payload = mcp_text_payload(result)
    return candidate.hotel_id, payload if isinstance(payload, dict) else None


def _candidate_with_detail(
    candidate: HotelCandidateEvidence, detail: dict[str, Any] | None
) -> HotelCandidateEvidence:
    if not detail:
        return candidate
    price_summary = _first_scalar(detail, ("price_summary", "priceSummary", "price", "totalPrice"))
    room_summary = _first_scalar(detail, ("room_summary", "roomSummary", "room", "roomName", "availableRoom"))
    cancellation_note = _first_scalar(
        detail, ("cancellation_note", "cancellationNote", "cancelPolicy", "cancellation")
    )
    if not any((price_summary, room_summary, cancellation_note)):
        return candidate
    return candidate.model_copy(
        update={
            "price_summary": price_summary or "",
            "room_summary": room_summary or "",
            "cancellation_note": cancellation_note or "",
            "evidence_level": "search_and_detail",
        }
    )


def fetch_live_hotel_evidence(
    request: PlanRequest,
    config: ServiceConfig,
    progress: Callable[[str, str], None] | None = None,
) -> list[HotelCandidateEvidence]:
    if not config.mcp_hotel_url:
        return []
    if progress is not None:
        progress("hotels", "Querying bounded live hotel candidates.")
    try:
        return asyncio.run(_fetch_live_hotel_evidence_async(request, config))
    except Exception as exc:
        if progress is not None:
            progress("hotels", f"Live hotel query unavailable: {exc}")
        return []


def _first_string(record: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return str(value)
    return None


def _first_scalar(payload: object, keys: tuple[str, ...]) -> str | None:
    if isinstance(payload, dict):
        for key in keys:
            if value := _scalar_string(payload.get(key)):
                return value
        for value in payload.values():
            if nested := _first_scalar(value, keys):
                return nested
    if isinstance(payload, list):
        for value in payload:
            if nested := _first_scalar(value, keys):
                return nested
    return None


def _scalar_string(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return None


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]
```

- [ ] **Step 4: Run tests to verify Task 2 passes**

Run:

```bash
cd sidecar
python -m pytest tests/test_live_hotels.py -v
```

Expected: PASS for all live hotel tests.

- [ ] **Step 5: Commit Task 2**

```bash
git add sidecar/travel_planner_agent/live_hotels.py sidecar/tests/test_live_hotels.py
git commit -m "feat: fetch bounded live hotel evidence"
```

---

### Task 3: Add No-Tools Agent Semantic Hotel Selector

**Files:**
- Create: `sidecar/travel_planner_agent/hotel_semantic_selection.py`
- Create: `sidecar/tests/test_hotel_semantic_selection.py`

**Interfaces:**
- Consumes:
  - `HotelCandidateEvidence` from `travel_planner_agent.live_hotels`
  - `PlanRequest`, `AccommodationOption`
  - `build_chat_model(config: ServiceConfig)`
- Produces:
  - `AreaAccommodationGuidance(BaseModel)`
  - `HotelSemanticSelection(BaseModel)`
  - `HotelSemanticSelectionRequest(BaseModel)`
  - `build_hotel_semantic_selection_message(payload: HotelSemanticSelectionRequest) -> str`
  - `select_hotels_semantically(request: PlanRequest, candidates: list[HotelCandidateEvidence], config: ServiceConfig, progress: Callable[[str, str], None] | None = None) -> HotelSemanticSelection`
  - `fallback_hotel_semantic_selection(request: PlanRequest, candidates: list[HotelCandidateEvidence]) -> HotelSemanticSelection`

- [ ] **Step 1: Write failing tests for schema validation, prompt restrictions, and fallback selection**

Create `sidecar/tests/test_hotel_semantic_selection.py`:

```python
from datetime import date

from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.hotel_semantic_selection import (
    HotelSemanticSelection,
    HotelSemanticSelectionRequest,
    build_hotel_semantic_selection_message,
    fallback_hotel_semantic_selection,
    select_hotels_semantically,
)
from travel_planner_agent.live_hotels import HotelCandidateEvidence
from travel_planner_agent.schemas import PlanRequest


def sample_request() -> PlanRequest:
    return PlanRequest(
        departure_city="上海",
        destination_city="杭州",
        departure_date=date(2026, 8, 10),
        return_date=date(2026, 8, 12),
        outbound_departure_time_start="08:00",
        outbound_departure_time_end="12:00",
        return_departure_time_start="14:00",
        return_departure_time_end="19:00",
        budget_min=1500,
        budget_max=3000,
        preference_tags=["美食", "近地铁"],
        freeform_requirements="希望晚上吃饭方便",
    )


def candidate(hotel_id: str, rank: int, evidence_level: str = "search_and_detail"):
    return HotelCandidateEvidence(
        hotel_id=hotel_id,
        name=f"Hotel {hotel_id}",
        area="湖滨商圈",
        price_summary="CNY 350 including tax" if evidence_level == "search_and_detail" else "",
        room_summary="Deluxe room available" if evidence_level == "search_and_detail" else "",
        cancellation_note="Free cancellation before 18:00" if evidence_level == "search_and_detail" else "",
        search_rank=rank,
        evidence_level=evidence_level,
    )


def test_build_hotel_semantic_selection_message_contains_restrictions():
    payload = HotelSemanticSelectionRequest(
        destination_city="杭州",
        check_in_date="2026-08-10",
        stay_nights=2,
        budget_min=1500,
        budget_max=3000,
        preference_tags=["美食"],
        freeform_requirements="近地铁",
        candidates=[candidate("h-1", 1)],
        fallback_areas=["湖滨商圈"],
    )

    message = build_hotel_semantic_selection_message(payload)

    assert "Do not call tools" in message
    assert "selected_hotel_ids" in message
    assert "h-1" in message
    assert "不要创造新的酒店名称" in message


def test_fallback_hotel_semantic_selection_picks_verified_candidates_first():
    selection = fallback_hotel_semantic_selection(
        sample_request(),
        [
            candidate("h-1", 1, "search_only"),
            candidate("h-2", 2, "search_and_detail"),
            candidate("h-3", 3, "search_and_detail"),
            candidate("h-4", 4, "search_and_detail"),
            candidate("h-5", 5, "search_and_detail"),
        ],
    )

    assert selection.selected_hotel_ids == ["h-2", "h-3", "h-4"]
    assert "h-2" in selection.hotel_rationales
    assert selection.area_guidance
    assert selection.area_guidance[0].area


def test_select_hotels_semantically_uses_structured_model_output(monkeypatch):
    expected = HotelSemanticSelection(
        selected_hotel_ids=["h-1"],
        hotel_rationales={"h-1": "更适合美食和近地铁偏好。"},
        area_guidance=[],
    )
    captured = {}

    class FakeModel:
        def with_structured_output(self, schema):
            captured["schema"] = schema
            return self

        def invoke(self, message):
            captured["message"] = message
            return expected

    monkeypatch.setattr(
        "travel_planner_agent.hotel_semantic_selection.build_chat_model",
        lambda config: FakeModel(),
    )

    selection = select_hotels_semantically(
        sample_request(),
        [candidate("h-1", 1)],
        ServiceConfig(llm_model="gpt-4.1-mini"),
    )

    assert selection == expected
    assert captured["schema"] is HotelSemanticSelection
    assert "Do not call tools" in captured["message"]


def test_select_hotels_semantically_falls_back_when_model_fails(monkeypatch):
    class BrokenModel:
        def with_structured_output(self, schema):
            return self

        def invoke(self, message):
            raise RuntimeError("model unavailable")

    monkeypatch.setattr(
        "travel_planner_agent.hotel_semantic_selection.build_chat_model",
        lambda config: BrokenModel(),
    )

    selection = select_hotels_semantically(
        sample_request(),
        [candidate("h-1", 1)],
        ServiceConfig(llm_model="gpt-4.1-mini"),
    )

    assert selection.selected_hotel_ids == ["h-1"]
    assert "h-1" in selection.hotel_rationales
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd sidecar
python -m pytest tests/test_hotel_semantic_selection.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'travel_planner_agent.hotel_semantic_selection'`.

- [ ] **Step 3: Implement semantic selection module**

Create `sidecar/travel_planner_agent/hotel_semantic_selection.py`:

```python
from __future__ import annotations

import json
from collections.abc import Callable

from pydantic import BaseModel, Field

from travel_planner_agent.agent_factory import build_chat_model
from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.live_hotels import HotelCandidateEvidence
from travel_planner_agent.schemas import PlanRequest

TARGET_ACCOMMODATION_COUNT = 6
MAX_VERIFIED_HOTEL_COUNT = 3


class AreaAccommodationGuidance(BaseModel):
    area: str
    reason: str
    location_note: str = ""


class HotelSemanticSelection(BaseModel):
    selected_hotel_ids: list[str] = Field(default_factory=list)
    hotel_rationales: dict[str, str] = Field(default_factory=dict)
    area_guidance: list[AreaAccommodationGuidance] = Field(default_factory=list)


class HotelSemanticSelectionRequest(BaseModel):
    destination_city: str
    check_in_date: str
    stay_nights: int
    budget_min: int
    budget_max: int
    preference_tags: list[str]
    freeform_requirements: str = ""
    candidates: list[HotelCandidateEvidence]
    fallback_areas: list[str]
    target_count: int = TARGET_ACCOMMODATION_COUNT
    max_verified_count: int = MAX_VERIFIED_HOTEL_COUNT


def build_hotel_semantic_selection_message(
    payload: HotelSemanticSelectionRequest,
) -> str:
    return "\n".join(
        [
            "Select hotel accommodations from the provided evidence packet.",
            "Do not call tools.",
            "Return only HotelSemanticSelection structured output.",
            "不要创造新的酒店名称、价格、房型、库存或退改规则。",
            "Only use selected_hotel_ids from the provided candidates.",
            "Explain fit in concise Chinese for user-facing rationales.",
            json.dumps(payload.model_dump(), ensure_ascii=False, indent=2),
        ]
    )


def fallback_hotel_semantic_selection(
    request: PlanRequest, candidates: list[HotelCandidateEvidence]
) -> HotelSemanticSelection:
    selected = [
        candidate
        for candidate in sorted(candidates, key=lambda item: item.search_rank)
        if candidate.evidence_level == "search_and_detail"
    ][:MAX_VERIFIED_HOTEL_COUNT]
    areas = fallback_areas_for_request(request, candidates)
    return HotelSemanticSelection(
        selected_hotel_ids=[candidate.hotel_id for candidate in selected],
        hotel_rationales={
            candidate.hotel_id: (
                f"该酒店有实时详情证据，位置在{candidate.area or request.destination_city}，"
                "可作为优先比较选项。"
            )
            for candidate in selected
        },
        area_guidance=[
            AreaAccommodationGuidance(
                area=area,
                reason=f"{area}适合作为住宿备选，预订前请核验实时价格和可售房型。",
                location_note=area,
            )
            for area in areas
        ],
    )


def select_hotels_semantically(
    request: PlanRequest,
    candidates: list[HotelCandidateEvidence],
    config: ServiceConfig,
    progress: Callable[[str, str], None] | None = None,
) -> HotelSemanticSelection:
    if progress is not None:
        progress("hotels", "Selecting hotel recommendations from live evidence.")
    if not candidates or not config.llm_model:
        return fallback_hotel_semantic_selection(request, candidates)

    payload = HotelSemanticSelectionRequest(
        destination_city=request.destination_city,
        check_in_date=request.departure_date.isoformat(),
        stay_nights=max(1, (request.return_date - request.departure_date).days),
        budget_min=request.budget_min,
        budget_max=request.budget_max,
        preference_tags=request.preference_tags,
        freeform_requirements=request.freeform_requirements,
        candidates=candidates,
        fallback_areas=fallback_areas_for_request(request, candidates),
    )
    try:
        model = build_chat_model(config).with_structured_output(HotelSemanticSelection)
        selection = model.invoke(build_hotel_semantic_selection_message(payload))
        return (
            selection
            if isinstance(selection, HotelSemanticSelection)
            else HotelSemanticSelection.model_validate(selection)
        )
    except Exception as exc:
        if progress is not None:
            progress("hotels", f"Hotel semantic selection unavailable: {exc}")
        return fallback_hotel_semantic_selection(request, candidates)


def fallback_areas_for_request(
    request: PlanRequest, candidates: list[HotelCandidateEvidence]
) -> list[str]:
    candidate_areas = []
    for candidate in candidates:
        if candidate.area and candidate.area not in candidate_areas:
            candidate_areas.append(candidate.area)
    defaults = [
        f"{request.destination_city}市中心",
        f"{request.destination_city}景区周边",
        f"{request.destination_city}地铁沿线",
        f"{request.destination_city}交通枢纽周边",
    ]
    for area in defaults:
        if area not in candidate_areas:
            candidate_areas.append(area)
    return candidate_areas[:TARGET_ACCOMMODATION_COUNT]
```

- [ ] **Step 4: Run tests to verify Task 3 passes**

Run:

```bash
cd sidecar
python -m pytest tests/test_hotel_semantic_selection.py -v
```

Expected: PASS for all semantic selection tests.

- [ ] **Step 5: Commit Task 3**

```bash
git add sidecar/travel_planner_agent/hotel_semantic_selection.py sidecar/tests/test_hotel_semantic_selection.py
git commit -m "feat: select hotels semantically"
```

---

### Task 4: Compose Accommodation Options from Evidence and Semantic Selection

**Files:**
- Modify: `sidecar/travel_planner_agent/hotel_semantic_selection.py`
- Modify: `sidecar/tests/test_hotel_semantic_selection.py`

**Interfaces:**
- Consumes:
  - `HotelSemanticSelection`
  - `HotelCandidateEvidence`
  - `PlanRequest`
- Produces:
  - `compose_accommodation_options(request: PlanRequest, candidates: list[HotelCandidateEvidence], selection: HotelSemanticSelection, target_count: int = 6, max_verified_count: int = 3) -> list[AccommodationOption]`

- [ ] **Step 1: Write failing tests for deterministic composition and validation**

Append to `sidecar/tests/test_hotel_semantic_selection.py`:

```python
from travel_planner_agent.hotel_semantic_selection import compose_accommodation_options


def test_compose_accommodation_options_copies_verified_fields_and_fills_to_six():
    candidates = [
        candidate("h-1", 1, "search_and_detail"),
        candidate("h-2", 2, "search_only"),
    ]
    selection = HotelSemanticSelection(
        selected_hotel_ids=["h-1", "h-2"],
        hotel_rationales={
            "h-1": "适合美食和近地铁偏好。",
            "h-2": "位置可比较，但缺少实时详情。",
        },
        area_guidance=[
            {"area": "武林广场", "reason": "预算选择更多。"},
            {"area": "西溪湿地周边", "reason": "适合安静休息。"},
            {"area": "杭州东站周边", "reason": "返程方便。"},
            {"area": "湖滨商圈", "reason": "吃饭和夜游方便。"},
        ],
    )

    options = compose_accommodation_options(sample_request(), candidates, selection)

    assert len(options) == 6
    assert options[0].name == "Hotel h-1"
    assert options[0].realtime_verified is True
    assert options[0].hotel_id == "h-1"
    assert options[0].price_summary == "CNY 350 including tax"
    assert options[0].room_summary == "Deluxe room available"
    assert options[0].cancellation_note == "Free cancellation before 18:00"
    assert options[1].name == "杭州 accommodation guidance"
    assert options[1].realtime_verified is False
    assert options[1].hotel_id == ""
    assert options[1].price_summary == ""
    assert options[1].room_summary == ""
    assert options[1].cancellation_note == ""


def test_compose_accommodation_options_drops_unknown_duplicate_and_overlimit_ids():
    candidates = [
        candidate("h-1", 1, "search_and_detail"),
        candidate("h-2", 2, "search_and_detail"),
        candidate("h-3", 3, "search_and_detail"),
        candidate("h-4", 4, "search_and_detail"),
    ]
    selection = HotelSemanticSelection(
        selected_hotel_ids=["unknown", "h-1", "h-1", "h-2", "h-3", "h-4"],
        hotel_rationales={"h-1": "首选", "h-2": "次选", "h-3": "第三"},
        area_guidance=[],
    )

    options = compose_accommodation_options(sample_request(), candidates, selection)

    verified = [option for option in options if option.realtime_verified]
    assert [option.hotel_id for option in verified] == ["h-1", "h-2", "h-3"]
    assert len(options) == 6
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd sidecar
python -m pytest tests/test_hotel_semantic_selection.py::test_compose_accommodation_options_copies_verified_fields_and_fills_to_six tests/test_hotel_semantic_selection.py::test_compose_accommodation_options_drops_unknown_duplicate_and_overlimit_ids -v
```

Expected: FAIL with missing `compose_accommodation_options`.

- [ ] **Step 3: Implement deterministic composer**

Update `sidecar/travel_planner_agent/hotel_semantic_selection.py`:

```python
from travel_planner_agent.schemas import AccommodationOption, PlanRequest


def compose_accommodation_options(
    request: PlanRequest,
    candidates: list[HotelCandidateEvidence],
    selection: HotelSemanticSelection,
    target_count: int = TARGET_ACCOMMODATION_COUNT,
    max_verified_count: int = MAX_VERIFIED_HOTEL_COUNT,
) -> list[AccommodationOption]:
    candidates_by_id = {candidate.hotel_id: candidate for candidate in candidates}
    options: list[AccommodationOption] = []
    seen_ids: set[str] = set()
    verified_count = 0

    for hotel_id in selection.selected_hotel_ids:
        if hotel_id in seen_ids:
            continue
        seen_ids.add(hotel_id)
        candidate = candidates_by_id.get(hotel_id)
        if candidate is None:
            continue
        if candidate.evidence_level != "search_and_detail" or verified_count >= max_verified_count:
            options.append(_area_guidance_option(request, candidate.area, selection.hotel_rationales.get(hotel_id, "")))
            continue
        verified_count += 1
        options.append(
            AccommodationOption(
                name=candidate.name,
                reason=selection.hotel_rationales.get(hotel_id)
                or f"该酒店位于{candidate.area or request.destination_city}，有实时详情证据。",
                location_note=candidate.location_note or candidate.area,
                realtime_verified=True,
                hotel_id=candidate.hotel_id,
                price_summary=candidate.price_summary,
                room_summary=candidate.room_summary,
                cancellation_note=candidate.cancellation_note,
            )
        )

    for guidance in selection.area_guidance:
        if len(options) >= target_count:
            break
        options.append(
            AccommodationOption(
                name=f"{request.destination_city} accommodation guidance",
                reason=guidance.reason,
                location_note=guidance.location_note or guidance.area,
                realtime_verified=False,
            )
        )

    for area in fallback_areas_for_request(request, candidates):
        if len(options) >= target_count:
            break
        options.append(
            AccommodationOption(
                name=f"{request.destination_city} accommodation guidance",
                reason=f"{area}适合作为住宿备选，预订前请核验实时价格和可售房型。",
                location_note=area,
                realtime_verified=False,
            )
        )

    return options[:target_count]


def _area_guidance_option(
    request: PlanRequest, area: str, reason: str
) -> AccommodationOption:
    guidance_area = area or request.destination_city
    return AccommodationOption(
        name=f"{request.destination_city} accommodation guidance",
        reason=reason or f"{guidance_area}可作为住宿备选，预订前请核验实时价格和可售房型。",
        location_note=guidance_area,
        realtime_verified=False,
    )
```

- [ ] **Step 4: Run tests to verify Task 4 passes**

Run:

```bash
cd sidecar
python -m pytest tests/test_hotel_semantic_selection.py -v
```

Expected: PASS for all semantic selection tests.

- [ ] **Step 5: Commit Task 4**

```bash
git add sidecar/travel_planner_agent/hotel_semantic_selection.py sidecar/tests/test_hotel_semantic_selection.py
git commit -m "feat: compose hotel accommodation options"
```

---

### Task 5: Remove Hotel MCP Tools from the Main Agent

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_factory.py`
- Modify: `sidecar/tests/test_agent_factory.py`

**Interfaces:**
- Consumes: existing `create_travel_butler_agent(config: ServiceConfig | None = None)`.
- Produces: main travel agent with `tools=[]` for remote MCP-backed hotel/12306 direct calls, and `requires_live_hotel_evidence=False`.

- [ ] **Step 1: Update factory tests to expect no hotel MCP tools attached**

Replace `test_create_agent_attaches_hotel_mcp_tools` in `sidecar/tests/test_agent_factory.py` with:

```python
def test_create_agent_keeps_hotel_mcp_tools_out_of_main_agent(monkeypatch):
    captured = {}
    fake_agent = type("Agent", (), {})()

    def fake_load_hotel(url):
        captured["hotel_url"] = url
        return [_FakeTool("hotel_searchHotels"), _FakeTool("hotel_getHotelDetail")]

    def fake_create_agent(**kwargs):
        captured["tools"] = kwargs["tools"]
        captured["system_prompt"] = kwargs["system_prompt"]
        return fake_agent

    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", lambda url: [])
    monkeypatch.setattr("travel_planner_agent.agent_factory.load_hotel_mcp_tools", fake_load_hotel)
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.create_agent", fake_create_agent)
    monkeypatch.setattr("travel_planner_agent.agent_factory.mark_live_transport_required", lambda agent, required: None)

    create_travel_butler_agent(
        ServiceConfig(
            llm_model="openai:gpt-4.1-mini",
            mcp_hotel_url="http://127.0.0.1:9001/mcp",
        )
    )

    assert captured["hotel_url"] == "http://127.0.0.1:9001/mcp"
    assert captured["tools"] == []
    assert "Do not call hotel MCP tools directly" in captured["system_prompt"]
    assert fake_agent.requires_live_hotel_evidence is False
```

- [ ] **Step 2: Run the changed factory test to verify it fails**

Run:

```bash
cd sidecar
python -m pytest tests/test_agent_factory.py::test_create_agent_keeps_hotel_mcp_tools_out_of_main_agent -v
```

Expected: FAIL because hotel tools are still in `captured["tools"]` or the prompt does not contain the new instruction.

- [ ] **Step 3: Update `create_travel_butler_agent` and hotel prompt text**

In `sidecar/travel_planner_agent/agent_factory.py`, change the hotel prompt section to remove instructions requiring `hotel_searchHotels` and `hotel_getHotelDetail` tool calls from the main agent. Include this exact English guardrail so the test is stable:

```python
# Hotel accommodation guidance
- Do not call hotel MCP tools directly in this main planning agent.
- Provide area-level accommodation guidance unless deterministic live hotel evidence is injected by the orchestrator after generation.
- Never invent hotel names, room types, prices, inventory, or cancellation rules.
```

Then change `create_travel_butler_agent` so it still probes hotel tool availability if `mcp_hotel_url` is set, but does not attach those tools and does not require hotel evidence from the main agent:

```python
    hotel_mcp_tools = (
        load_hotel_mcp_tools(loaded_config.mcp_hotel_url)
        if loaded_config.mcp_hotel_url
        else []
    )
    requires_live_hotel_evidence = False
    tools = []
```

Keep the existing `load_hotel_mcp_tools` function because `live_hotels.py` uses `_load_hotel_mcp_tools` for deterministic fetching and tests still cover loader behaviour.

- [ ] **Step 4: Run relevant factory tests**

Run:

```bash
cd sidecar
python -m pytest tests/test_agent_factory.py -v
```

Expected: PASS. If existing prompt-string tests fail because they assert the old direct hotel tool instructions, update those tests to assert the new guardrail text and the continued “no fabrication” accommodation rule.

- [ ] **Step 5: Commit Task 5**

```bash
git add sidecar/travel_planner_agent/agent_factory.py sidecar/tests/test_agent_factory.py
git commit -m "refactor: keep hotel tools out of main agent"
```

---

### Task 6: Stop Hotel Evidence Failures from Triggering Full PlanReport Repair

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
- Modify: `sidecar/tests/test_agent_runtime.py`

**Interfaces:**
- Consumes: `run_agent_with_repair(agent, request, progress) -> PlanReport`.
- Produces: repair only for schema or structural PlanReport errors; hotel realtime evidence problems are downgraded in-place without a second `agent.invoke()`.

- [ ] **Step 1: Add regression test for no repair on unsupported hotel evidence**

Append to `sidecar/tests/test_agent_runtime.py`:

```python
def test_run_agent_with_repair_does_not_reinvoke_for_hotel_evidence_failure():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    class FakeAgent:
        def __init__(self):
            self.calls = 0

        def invoke(self, payload, config=None):
            self.calls += 1
            return {"structured_response": report, "messages": []}

    agent = FakeAgent()

    returned = run_agent_with_repair(agent, sample_request(), lambda stage, message: None)

    assert agent.calls == 1
    assert returned.accommodations[0].realtime_verified is False
    assert returned.accommodations[0].hotel_id == ""
    assert returned.accommodations[0].price_summary == ""
    assert returned.accommodations[0].room_summary == ""
    assert returned.accommodations[0].cancellation_note == ""
```

- [ ] **Step 2: Run the regression test to verify it fails**

Run:

```bash
cd sidecar
python -m pytest tests/test_agent_runtime.py::test_run_agent_with_repair_does_not_reinvoke_for_hotel_evidence_failure -v
```

Expected: FAIL with `agent.calls == 2`.

- [ ] **Step 3: Change runtime validation flow**

In `sidecar/travel_planner_agent/agent_runtime.py`, update `run_agent_with_repair` so successful `PlanReport` extraction always downgrades unsupported hotel details and returns without repair. The first validation block should look like:

```python
    try:
        progress("validation", "Validating structured PlanReport output.")
        report = extract_plan_report(first_output)
        _downgrade_accommodations_to_non_realtime_guidance(
            first_output, report, request
        )
        return report
    except (ValidationError, ValueError) as first_error:
        progress("repair", "Repairing invalid structured report once.")
```

Then update the repaired-output block the same way:

```python
        try:
            progress("validation", "Validating repaired PlanReport output.")
            report = extract_plan_report(repaired_output)
            _downgrade_accommodations_to_non_realtime_guidance(
                repaired_output, report, request
            )
            return report
        except (ValidationError, ValueError) as repair_error:
```

Remove the `except RuntimeError:` branch at the end of `run_agent_with_repair` because hotel runtime errors no longer control repair. Keep `validate_live_hotel_evidence` and helper functions in the file for tests and defensive use by older evidence-path tests.

- [ ] **Step 4: Run targeted runtime tests**

Run:

```bash
cd sidecar
python -m pytest tests/test_agent_runtime.py::test_run_agent_with_repair_does_not_reinvoke_for_hotel_evidence_failure tests/test_agent_runtime.py::test_run_agent_with_repair_returns_valid_report_after_first_invalid_output tests/test_agent_runtime.py::test_run_agent_with_repair_raises_clear_error_after_repair_failure -v
```

Expected: PASS.

- [ ] **Step 5: Commit Task 6**

```bash
git add sidecar/travel_planner_agent/agent_runtime.py sidecar/tests/test_agent_runtime.py
git commit -m "fix: avoid repair for hotel evidence downgrade"
```

---

### Task 7: Connect Live Hotel Fetch and Semantic Selection in the Orchestrator

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_orchestrator.py`
- Modify: `sidecar/tests/test_orchestrator.py`

**Interfaces:**
- Consumes:
  - `fetch_live_hotel_evidence(request, config, progress) -> list[HotelCandidateEvidence]`
  - `select_hotels_semantically(request, candidates, config, progress) -> HotelSemanticSelection`
  - `compose_accommodation_options(request, candidates, selection) -> list[AccommodationOption]`
- Produces: `generate_plan()` overrides `report.accommodations` when deterministic composition returns options.

- [ ] **Step 1: Write failing orchestrator tests for hotel override and failure degradation**

Append to `sidecar/tests/test_orchestrator.py`:

```python
def test_generate_plan_overrides_report_with_semantic_live_hotels(monkeypatch):
    report = sample_report()
    evidence = ["evidence"]
    selection = "selection"
    composed = PlanReport.model_validate(
        {
            **report.model_dump(),
            "accommodations": [
                {
                    "name": "West Lake Hotel",
                    "reason": "适合美食和近地铁偏好。",
                    "location_note": "湖滨商圈",
                    "realtime_verified": True,
                    "hotel_id": "h-1",
                    "price_summary": "CNY 350 including tax",
                    "room_summary": "Deluxe room available",
                    "cancellation_note": "Free cancellation before 18:00",
                }
            ],
        }
    ).accommodations
    captured = {}

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress: report,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress: None,
    )

    def fake_fetch_hotels(request, config, progress):
        captured["fetch_config"] = config
        return evidence

    def fake_select_hotels(request, hotel_evidence, config, progress):
        captured["select_evidence"] = hotel_evidence
        return selection

    def fake_compose(request, hotel_evidence, semantic_selection):
        captured["compose_selection"] = semantic_selection
        return composed

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.fetch_live_hotel_evidence", fake_fetch_hotels)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.select_hotels_semantically", fake_select_hotels)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.compose_accommodation_options", fake_compose)

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert captured["fetch_config"] == "config"
    assert captured["select_evidence"] == evidence
    assert captured["compose_selection"] == selection
    assert generated.accommodations == composed


def test_generate_plan_keeps_base_accommodations_when_live_hotel_evidence_empty(monkeypatch):
    report = sample_report()
    report.accommodations = [
        {
            "name": "杭州 accommodation guidance",
            "reason": "区域建议",
            "location_note": "湖滨商圈",
            "realtime_verified": False,
        }
    ]
    report = PlanReport.model_validate(report.model_dump())

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress: report,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress: None,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_hotel_evidence",
        lambda request, config, progress: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.select_hotels_semantically",
        lambda *args: (_ for _ in ()).throw(AssertionError("should not select without evidence")),
    )

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert generated.accommodations == report.accommodations
```

- [ ] **Step 2: Run orchestrator hotel tests to verify they fail**

Run:

```bash
cd sidecar
python -m pytest tests/test_orchestrator.py::test_generate_plan_overrides_report_with_semantic_live_hotels tests/test_orchestrator.py::test_generate_plan_keeps_base_accommodations_when_live_hotel_evidence_empty -v
```

Expected: FAIL because the orchestrator does not import or call the hotel functions yet.

- [ ] **Step 3: Wire hotel flow into `generate_plan`**

Update imports in `sidecar/travel_planner_agent/agent_orchestrator.py`:

```python
from travel_planner_agent.hotel_semantic_selection import (
    compose_accommodation_options,
    select_hotels_semantically,
)
from travel_planner_agent.live_hotels import fetch_live_hotel_evidence
```

Update `generate_plan()` after the base report is created. Keep transport and weather overrides as they are, and add hotel override before returning:

```python
    live_hotels = fetch_live_hotel_evidence(request, config, progress)
    if live_hotels:
        hotel_selection = select_hotels_semantically(
            request, live_hotels, config, progress
        )
        accommodations = compose_accommodation_options(
            request, live_hotels, hotel_selection
        )
        if accommodations:
            report.accommodations = accommodations
```

- [ ] **Step 4: Run orchestrator tests**

Run:

```bash
cd sidecar
python -m pytest tests/test_orchestrator.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit Task 7**

```bash
git add sidecar/travel_planner_agent/agent_orchestrator.py sidecar/tests/test_orchestrator.py
git commit -m "feat: compose semantic hotel recommendations"
```

---

### Task 8: Final Regression Verification and Documentation Alignment

**Files:**
- Modify: `docs/superpowers/specs/2026-07-22-agent-semantic-hotel-selection-design.md` only if implementation reveals a necessary clarification.

**Interfaces:**
- Consumes: all previous task outputs.
- Produces: verified implementation with hotel tool calls outside the main agent and accommodation display schema unchanged.

- [ ] **Step 1: Run focused Python test suite**

Run:

```bash
cd sidecar
python -m pytest tests/test_live_hotels.py tests/test_hotel_semantic_selection.py tests/test_agent_factory.py tests/test_agent_runtime.py tests/test_orchestrator.py -v
```

Expected: PASS.

- [ ] **Step 2: Run full sidecar test suite**

Run:

```bash
cd sidecar
python -m pytest -v
```

Expected: PASS.

- [ ] **Step 3: Run desktop report tests to confirm schema compatibility**

Run:

```bash
cd apps/desktop
npm test -- PlanReportView
```

Expected: PASS. The tests should continue to pass because `AccommodationOption` is unchanged.

- [ ] **Step 4: Inspect changed files**

Run:

```bash
git diff --stat
git diff -- sidecar/travel_planner_agent/live_hotels.py sidecar/travel_planner_agent/hotel_semantic_selection.py sidecar/travel_planner_agent/agent_factory.py sidecar/travel_planner_agent/agent_runtime.py sidecar/travel_planner_agent/agent_orchestrator.py
```

Expected: diff shows only the planned hotel selection changes, prompt changes, runtime repair change, and orchestrator wiring.

- [ ] **Step 5: Commit verification or spec clarifications if needed**

If Step 4 shows no doc changes, do not create an empty commit. If the spec was clarified, commit it:

```bash
git add docs/superpowers/specs/2026-07-22-agent-semantic-hotel-selection-design.md
git commit -m "docs: clarify semantic hotel selection implementation"
```

Expected: either no commit is needed, or one docs-only commit is created.

---

## Self-Review

- Spec coverage: Tasks 1-2 implement deterministic MCP evidence fetching, detail caps, concurrency, and timeout degradation. Task 3 implements no-tools agent semantic selection. Task 4 implements deterministic composition and evidence safety. Task 5 removes hotel MCP tools from the main agent. Task 6 prevents hotel evidence failures from triggering full repair. Task 7 wires the flow into the orchestrator. Task 8 verifies compatibility and regression behaviour.
- Placeholder scan: This plan intentionally avoids placeholder terms and gives concrete test names, commands, expected outcomes, functions, and file paths.
- Type consistency: `HotelCandidateEvidence`, `HotelSemanticSelectionRequest`, `HotelSemanticSelection`, `AreaAccommodationGuidance`, `fetch_live_hotel_evidence`, `select_hotels_semantically`, and `compose_accommodation_options` are introduced before later tasks consume them.
