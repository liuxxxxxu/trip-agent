# Agent Selected Hotel Recommendations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fetch up to 30 verified hotel candidates from Hotel MCP, let an LLM select 6 by candidate id/name and write reasons, then let deterministic code assemble final `AccommodationOption` facts from the verified candidate pool.

**Architecture:** Hotel MCP remains the source of hotel facts. A new hotel selection layer presents a compact candidate list to the model and accepts only selected ids/names plus reasons. Code validates selections against the candidate pool and copies authoritative fields from the original `AccommodationOption` objects, so the model cannot invent hotel names, prices, room summaries, or cancellation policies.

**Tech Stack:** Python 3.11, Pydantic v2, LangChain model interface, Hotel MCP tools, pytest.

## Global Constraints

- Hotel MCP evidence is the only source for `realtime_verified=true` hotel names, ids, locations, prices, room summaries, and cancellation notes.
- The main hotel search should collect up to 30 deduped candidates, but the final report should expose at most 6 recommended hotels.
- The model may only choose candidates by `hotel_id` or `name` and write `reason`.
- Deterministic code must copy `name`, `hotel_id`, `location_note`, `price_summary`, `room_summary`, `cancellation_note`, and `realtime_verified` from the verified candidate pool.
- Model-generated hotel reasons must not expose internal terms such as MCP, RAG, JSON, payload, or tool.
- If the model selects invalid candidates, returns invalid JSON, or writes unusable reasons, fall back to the deterministic top 6 verified candidates.
- Do not add new network dependencies; reuse existing Hotel MCP prefetch and existing model config.

---

## File Structure

- Modify `sidecar/travel_planner_agent/live_hotel.py`: split search pool limit from recommendation limit; allow the Hotel MCP prefetch path to return up to 30 deduped candidates.
- Create `sidecar/travel_planner_agent/hotel_selection.py`: select 6 hotels from a verified candidate pool using a compact LLM prompt, validate selected ids/names, and assemble final `AccommodationOption` objects from source candidates.
- Modify `sidecar/travel_planner_agent/agent_orchestrator.py`: call hotel selection after live hotel prefetch and before evidence context construction; pass selected hotels into `format_hotel_evidence_context` and fallback paths.
- Modify `sidecar/tests/test_live_hotel.py`: cover 30-candidate pool behavior and existing 6-candidate parsing behavior.
- Create `sidecar/tests/test_hotel_selection.py`: cover valid selection, invalid id rejection, deterministic fallback, and fact-field preservation.
- Modify `sidecar/tests/test_orchestrator.py`: cover orchestration wiring from 30-candidate pool to 6 selected hotels.
- Optionally update `docs/question.md`: note the improved hotel flow if interview documentation should reflect the new design.

---

### Task 1: Split Hotel Search Pool Limit From Final Recommendation Limit

**Files:**
- Modify: `sidecar/travel_planner_agent/live_hotel.py`
- Test: `sidecar/tests/test_live_hotel.py`

**Interfaces:**
- Produces: `HOTEL_SEARCH_POOL_LIMIT = 30`
- Keeps: `HOTEL_RECOMMENDATION_LIMIT = 6`
- Produces: `_rank_live_hotel_options(options: list[AccommodationOption], request: PlanRequest, *, limit: int = HOTEL_RECOMMENDATION_LIMIT) -> list[AccommodationOption]`
- Produces: `fetch_live_hotel_options_async(...) -> list[AccommodationOption]` returning up to 30 candidates.

- [ ] **Step 1: Write failing test for 30-candidate Hotel MCP pool**

Append to `sidecar/tests/test_live_hotel.py`:

```python
def test_fetch_live_hotel_options_returns_up_to_thirty_deduped_candidates(monkeypatch):
    class ManyHotelSearchTool:
        name = "hotel_searchHotels"

        def __init__(self):
            self.calls = []

        def invoke(self, args, config=None):
            self.calls.append(args)
            call_index = len(self.calls)
            return {
                "success": True,
                "hotelInformationList": [
                    {
                        "hotelId": f"hotel-{call_index}-{index}",
                        "name": f"杭州候选酒店{call_index}-{index}",
                        "address": f"候选地址{call_index}-{index}",
                        "price": {"message": f"{300 + index} CNY"},
                    }
                    for index in range(8)
                ],
            }

    fake_search = ManyHotelSearchTool()
    monkeypatch.setattr(
        "travel_planner_agent.live_hotel.load_hotel_mcp_tools",
        lambda *args, **kwargs: [fake_search],
    )

    options = _fetch_live_hotel_options(
        sample_request(),
        ServiceConfig(mcp_hotel_url="http://hotel.test/mcp"),
        deadline=None,
    )

    assert len(options) == 30
    assert len({option.hotel_id for option in options}) == 30
```

- [ ] **Step 2: Run the failing test**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_live_hotel.py::test_fetch_live_hotel_options_returns_up_to_thirty_deduped_candidates -v
```

Expected: FAIL because current `_rank_live_hotel_options` truncates to `HOTEL_RECOMMENDATION_LIMIT` of 6.

- [ ] **Step 3: Implement separate pool and recommendation limits**

In `sidecar/travel_planner_agent/live_hotel.py`, change constants:

```python
HOTEL_SEARCH_POOL_LIMIT = 30
HOTEL_RECOMMENDATION_LIMIT = 6
```

Change `_hotel_common_payload`:

```python
"size": HOTEL_SEARCH_POOL_LIMIT,
```

Change `_rank_live_hotel_options` signature and return:

```python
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
```

Update `fetch_live_hotel_options_async` and `_fetch_live_hotel_options`:

```python
return _rank_live_hotel_options(
    collected_options,
    request,
    limit=HOTEL_SEARCH_POOL_LIMIT,
)
```

- [ ] **Step 4: Run live hotel tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_live_hotel.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add sidecar/travel_planner_agent/live_hotel.py sidecar/tests/test_live_hotel.py
git commit -m "feat: expand hotel MCP candidate pool"
```

---

### Task 2: Add Deterministic Hotel Selection Assembly Layer

**Files:**
- Create: `sidecar/travel_planner_agent/hotel_selection.py`
- Test: `sidecar/tests/test_hotel_selection.py`

**Interfaces:**
- Produces: `SelectedHotelRecommendation(BaseModel)` with fields `hotel_id: str = ""`, `name: str = ""`, `reason: str`.
- Produces: `select_hotel_recommendations(candidates: list[AccommodationOption], request: PlanRequest, config: object, *, baidu_hotel_context: str = "", lodging_guide_context: str = "", limit: int = 6) -> list[AccommodationOption]`
- Produces: `_assemble_selected_hotels(candidates: list[AccommodationOption], selections: list[SelectedHotelRecommendation], *, limit: int = 6) -> list[AccommodationOption]`

- [ ] **Step 1: Write tests for valid model selection and fact-field preservation**

Create `sidecar/tests/test_hotel_selection.py`:

```python
from travel_planner_agent.hotel_selection import (
    SelectedHotelRecommendation,
    _assemble_selected_hotels,
)
from travel_planner_agent.schemas import AccommodationOption


def hotel(index: int) -> AccommodationOption:
    return AccommodationOption(
        name=f"杭州候选酒店{index}",
        reason="provider reason",
        location_note=f"地址{index}",
        realtime_verified=True,
        hotel_id=f"hotel-{index}",
        price_summary=f"CNY {300 + index}",
        room_summary=f"房型{index}",
        cancellation_note=f"取消政策{index}",
    )


def test_assemble_selected_hotels_preserves_provider_facts_and_replaces_reason():
    candidates = [hotel(1), hotel(2)]
    selected = _assemble_selected_hotels(
        candidates,
        [
            SelectedHotelRecommendation(
                hotel_id="hotel-2",
                reason="靠近用户指定片区，价格和房型信息清晰，适合作为本次住宿候选。",
            )
        ],
        limit=6,
    )

    assert len(selected) == 1
    assert selected[0].hotel_id == "hotel-2"
    assert selected[0].name == "杭州候选酒店2"
    assert selected[0].price_summary == "CNY 302"
    assert selected[0].room_summary == "房型2"
    assert selected[0].cancellation_note == "取消政策2"
    assert selected[0].reason.startswith("靠近用户指定片区")
```

- [ ] **Step 2: Write tests for invalid selections and deterministic fallback**

Append:

```python
def test_assemble_selected_hotels_ignores_unknown_ids_and_names():
    selected = _assemble_selected_hotels(
        [hotel(1)],
        [
            SelectedHotelRecommendation(
                hotel_id="missing",
                name="不存在酒店",
                reason="这条不应该进入结果。",
            )
        ],
        limit=6,
    )

    assert selected == []


def test_assemble_selected_hotels_limits_to_six_and_dedupes():
    candidates = [hotel(index) for index in range(1, 10)]
    selected = _assemble_selected_hotels(
        candidates,
        [
            SelectedHotelRecommendation(hotel_id=f"hotel-{index}", reason=f"推荐理由{index}")
            for index in [1, 2, 2, 3, 4, 5, 6, 7]
        ],
        limit=6,
    )

    assert [option.hotel_id for option in selected] == [
        "hotel-1",
        "hotel-2",
        "hotel-3",
        "hotel-4",
        "hotel-5",
        "hotel-6",
    ]
```

- [ ] **Step 3: Run tests to verify they fail**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_hotel_selection.py -v
```

Expected: FAIL because `hotel_selection.py` does not exist.

- [ ] **Step 4: Implement the deterministic selection assembly**

Create `sidecar/travel_planner_agent/hotel_selection.py`:

```python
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


_BLOCKED_REASON_TERMS = ("MCP", "RAG", "JSON", "payload", "tool", "工具", "查价成功")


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
```

- [ ] **Step 5: Run hotel selection tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_hotel_selection.py -v
```

Expected: PASS.

- [ ] **Step 6: Commit**

```powershell
git add sidecar/travel_planner_agent/hotel_selection.py sidecar/tests/test_hotel_selection.py
git commit -m "feat: assemble selected hotel recommendations"
```

---

### Task 3: Add LLM Hotel Selection From the 30-Candidate Pool

**Files:**
- Modify: `sidecar/travel_planner_agent/hotel_selection.py`
- Test: `sidecar/tests/test_hotel_selection.py`

**Interfaces:**
- Produces: `select_hotel_recommendations(...) -> list[AccommodationOption]`
- Consumes: `_assemble_selected_hotels(...)`

- [ ] **Step 1: Write tests for model-selected hotels**

Append to `sidecar/tests/test_hotel_selection.py`:

```python
class FakeHotelSelectionModel:
    def invoke(self, prompt):
        return type(
            "Message",
            (),
            {
                "content": json.dumps(
                    {
                        "selections": [
                            {
                                "hotel_id": "hotel-3",
                                "reason": "离核心游览片区更近，价格信息明确，适合作为轻松行程的住宿选择。",
                            },
                            {
                                "hotel_id": "hotel-1",
                                "reason": "地址和房型信息完整，适合控制预算并减少抵达后的筛选成本。",
                            },
                        ]
                    },
                    ensure_ascii=False,
                )
            },
        )()


def test_select_hotel_recommendations_uses_model_ids_and_preserves_facts():
    from travel_planner_agent.hotel_selection import select_hotel_recommendations

    candidates = [hotel(index) for index in range(1, 5)]
    selected = select_hotel_recommendations(
        candidates,
        request=type(
            "Request",
            (),
            {
                "model_dump": lambda self, mode="json": {
                    "destination_city": "杭州",
                    "budget_min": 1000,
                    "budget_max": 2500,
                    "preference_tags": ["轻松"],
                    "freeform_requirements": "想住西湖附近",
                }
            },
        )(),
        config=object(),
        model=FakeHotelSelectionModel(),
        limit=6,
    )

    assert [option.hotel_id for option in selected] == ["hotel-3", "hotel-1"]
    assert selected[0].name == "杭州候选酒店3"
    assert selected[0].price_summary == "CNY 303"
```

- [ ] **Step 2: Write fallback test when model output is invalid**

Append:

```python
class InvalidHotelSelectionModel:
    def invoke(self, prompt):
        return type("Message", (), {"content": "not json"})()


def test_select_hotel_recommendations_falls_back_to_first_six_candidates_on_invalid_model_output():
    from travel_planner_agent.hotel_selection import select_hotel_recommendations

    candidates = [hotel(index) for index in range(1, 9)]
    selected = select_hotel_recommendations(
        candidates,
        request=type("Request", (), {"model_dump": lambda self, mode="json": {}})(),
        config=object(),
        model=InvalidHotelSelectionModel(),
        limit=6,
    )

    assert [option.hotel_id for option in selected] == [
        "hotel-1",
        "hotel-2",
        "hotel-3",
        "hotel-4",
        "hotel-5",
        "hotel-6",
    ]
```

- [ ] **Step 3: Run tests to verify they fail**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_hotel_selection.py -v
```

Expected: FAIL because `select_hotel_recommendations` is missing or incomplete.

- [ ] **Step 4: Implement selection prompt, parser, and fallback**

Extend `sidecar/travel_planner_agent/hotel_selection.py`:

```python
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
                "你是酒店推荐选择器。只能从用户给定 candidates 中选择酒店，"
                "不得新增酒店名、价格、房型、取消政策或位置。"
                "只返回 JSON：{\"selections\":[{\"hotel_id\":\"...\",\"name\":\"...\",\"reason\":\"...\"}]}。"
                "最多选择 limit 家。reason 必须说明为什么适合本次行程，不要出现 MCP、RAG、JSON、payload、tool 等内部词。"
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def _parse_selection_response(response: object) -> list[SelectedHotelRecommendation]:
    text = _message_content_text(response).strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:].strip()
    return SelectedHotelRecommendations.model_validate_json(text).selections


def _fallback_hotels(
    candidates: list[AccommodationOption],
    *,
    limit: int,
) -> list[AccommodationOption]:
    return candidates[:limit]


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
    if not candidates:
        return []
    try:
        if model is None:
            from travel_planner_agent.agent_factory import build_chat_model

            model = build_chat_model(config)
        prompt = _selection_prompt(
            candidates,
            request,
            baidu_hotel_context=baidu_hotel_context,
            lodging_guide_context=lodging_guide_context,
            limit=limit,
        )
        response = model.invoke(prompt)
        selected = _assemble_selected_hotels(
            candidates,
            _parse_selection_response(response),
            limit=limit,
        )
        return selected or _fallback_hotels(candidates, limit=limit)
    except (ValidationError, ValueError, json.JSONDecodeError, AttributeError, TypeError):
        return _fallback_hotels(candidates, limit=limit)
```

- [ ] **Step 5: Run hotel selection tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_hotel_selection.py -v
```

Expected: PASS.

- [ ] **Step 6: Commit**

```powershell
git add sidecar/travel_planner_agent/hotel_selection.py sidecar/tests/test_hotel_selection.py
git commit -m "feat: select hotels from verified candidate pool"
```

---

### Task 4: Wire Hotel Selection Into Orchestrator

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_orchestrator.py`
- Test: `sidecar/tests/test_orchestrator.py`

**Interfaces:**
- Consumes: `select_hotel_recommendations(candidates, request, config, baidu_hotel_context=..., lodging_guide_context=..., limit=6)`
- Produces: `selected_live_hotels` used in hotel evidence context and hotel fallback.

- [ ] **Step 1: Write orchestrator test that selected hotels, not the full pool, reach the Agent context**

Add to `sidecar/tests/test_orchestrator.py`:

```python
def test_generate_plan_passes_selected_hotel_candidates_to_agent(monkeypatch):
    hotel_pool = [
        AccommodationOption(
            name=f"酒店{index}",
            reason="provider reason",
            location_note=f"地址{index}",
            realtime_verified=True,
            hotel_id=f"hotel-{index}",
            price_summary=f"CNY {300 + index}",
        )
        for index in range(1, 9)
    ]
    selected = [hotel_pool[2], hotel_pool[0]]
    evidence_contexts = []

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.load_service_config",
        lambda: object(),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda *args, **kwargs: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_hotel_options",
        lambda *args, **kwargs: hotel_pool,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(status="unavailable", snippets=[]),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.select_hotel_recommendations",
        lambda *args, **kwargs: selected,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.create_travel_butler_agent",
        lambda *args, **kwargs: object(),
    )

    def fake_run_agent(agent, request, progress, *, evidence_context, deadline=None):
        evidence_contexts.append(evidence_context)
        report = sample_report()
        report.accommodations = []
        return report

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        fake_run_agent,
    )

    report = generate_plan(sample_request(), lambda *_: None)

    assert "hotel-3" in evidence_contexts[0]
    assert "hotel-1" in evidence_contexts[0]
    assert "hotel-8" not in evidence_contexts[0]
    assert [option.hotel_id for option in report.accommodations] == ["hotel-3", "hotel-1"]
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_orchestrator.py::test_generate_plan_passes_selected_hotel_candidates_to_agent -v
```

Expected: FAIL because `select_hotel_recommendations` is not wired.

- [ ] **Step 3: Wire selected hotels before evidence context construction**

In `agent_orchestrator.py`, import:

```python
from travel_planner_agent.hotel_selection import select_hotel_recommendations
```

In `generate_plan_async`, after `baidu_hotel_context` and `lodging_guide_context` are available, add:

```python
selected_live_hotels = select_hotel_recommendations(
    live_hotels,
    request,
    config,
    baidu_hotel_context=baidu_hotel_context,
    lodging_guide_context=lodging_guide_context,
)
hotel_evidence_context = format_hotel_evidence_context(selected_live_hotels)
```

Use `selected_live_hotels` instead of `live_hotels` for fallback:

```python
if not report.accommodations and selected_live_hotels:
    report.accommodations = selected_live_hotels
    used_live_hotel_fallback = True
```

Keep the existing post-generation template rewrite block as a safety net, but it should now rarely run because selected hotels already have model-written reasons.

- [ ] **Step 4: Run orchestrator test**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_orchestrator.py::test_generate_plan_passes_selected_hotel_candidates_to_agent -v
```

Expected: PASS.

- [ ] **Step 5: Run broader Python sidecar tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_live_hotel.py sidecar/tests/test_hotel_selection.py sidecar/tests/test_orchestrator.py -v
```

Expected: PASS.

- [ ] **Step 6: Commit**

```powershell
git add sidecar/travel_planner_agent/agent_orchestrator.py sidecar/tests/test_orchestrator.py
git commit -m "feat: let agent select verified hotel recommendations"
```

---

### Task 5: Update Interview Documentation and Run Final Verification

**Files:**
- Modify: `docs/question.md`
- Modify: `docs/evidence-validation-handoff.md`
- Test: repository verification commands

**Interfaces:**
- Documents the new hotel flow:
  `Hotel MCP 30 candidate pool -> deterministic dedupe/rank -> model selects ids/reasons -> deterministic assembly -> PlanReport`

- [ ] **Step 1: Update `docs/question.md` hotel sections**

In `docs/question.md`, update the hotel-related answers to state:

```text
Hotel MCP now collects a wider verified candidate pool, up to 30 deduped hotels.
The model does not author hotel facts directly. It selects up to 6 candidates by hotel_id/name and writes only reason text.
Code assembles final AccommodationOption values from the verified candidate pool, preserving authoritative name, id, location, price, room, cancellation, and realtime_verified fields.
```

- [ ] **Step 2: Update `docs/evidence-validation-handoff.md`**

Add a note under "Recommended Direction":

```text
For hotels, prefer a 30-candidate MCP pool with model-selected 6 recommendations. Validation should check selected ids/names against the pool, and final facts should be copied from the pool rather than generated by the model.
```

- [ ] **Step 3: Run focused Python tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_live_hotel.py sidecar/tests/test_hotel_selection.py sidecar/tests/test_orchestrator.py sidecar/tests/test_agent_runtime.py -v
```

Expected: PASS.

- [ ] **Step 4: Run full repository verification**

Run:

```powershell
npm.cmd run test
```

Expected: PASS for Python, Rust, frontend, build, and smoke checks.

- [ ] **Step 5: Commit**

```powershell
git add docs/question.md docs/evidence-validation-handoff.md
git commit -m "docs: describe selected hotel recommendation flow"
```

---

## Self-Review

- Spec coverage: The plan covers the five requested steps: Hotel MCP fetches 30 candidates, code dedupes/ranks, Agent selects 6 by id/name, code fills final facts, Agent only writes reason.
- Placeholder scan: No TBD/TODO placeholders remain; each task names files, interfaces, commands, and expected outcomes.
- Type consistency: `AccommodationOption`, `PlanRequest`, and `SelectedHotelRecommendation` signatures are consistent across tasks. The plan keeps `HOTEL_RECOMMENDATION_LIMIT=6` and adds `HOTEL_SEARCH_POOL_LIMIT=30`.

