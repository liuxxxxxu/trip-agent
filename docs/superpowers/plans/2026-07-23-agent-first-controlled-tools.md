# Agent-First Controlled Tools Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Re-center the Python sidecar on a main `travel_butler_agent` that directly owns controlled aggregate tools for weather, train tickets, hotels, Baidu Map, and RAG, then returns a Pydantic-validated `PlanReport`.

**Architecture:** Replace raw MCP exposure with legal, bounded wrapper tools. The model chooses tools autonomously; prompts encourage tool use for realtime facts, and runtime validation rejects or repairs realtime claims that lack matching tool evidence. The main agent outputs PlanReport-shaped JSON, which the runtime extracts, normalizes where needed, validates, and repairs once.

**Tech Stack:** Python 3, Pydantic, LangChain `create_agent`, `langchain_core.tools`, `langchain-mcp-adapters`, pytest, Rust/Tauri JSONL protocol, Vue report rendering.

## Global Constraints

- The backend `travel_butler_agent` is the core runtime entity.
- The main Agent tool list must not be empty.
- The main Agent must directly own `search_train_candidates`.
- The main Agent must directly own `search_hotel_candidates`.
- Raw invalid MCP names such as `12306_query-tickets` must not be passed to the model provider.
- RAG retrieval returns at most 5-6 most similar chunks.
- Train candidate output targets 3 outbound and 3 return options.
- Hotel candidate output targets 6 options.
- Slow train or hotel providers degrade inside the wrapper tools without causing unbounded agent loops.
- Final output validates as `PlanReport`.
- Invalid final output receives one repair attempt.
- Tool calls are not forced with `tool_choice=required`.
- Tool evidence is required before any final report section claims realtime verification.
- The Taian fixture is the primary smoke scenario for desktop/sidecar verification.

---

## File Structure

- `sidecar/travel_planner_agent/schemas.py`: add internal Pydantic models for train/hotel aggregate tool results and evidence levels.
- `sidecar/travel_planner_agent/tools/trains.py`: replace fallback-only transport tool with `search_train_candidates`, backed by MCP-12306 through injected/loaded tools and bounded normalization.
- `sidecar/travel_planner_agent/tools/hotels.py`: new RollingGo aggregate tool, with bounded search/detail calls and normalized hotel candidates.
- `sidecar/travel_planner_agent/tools/__init__.py`: expose the Agent-owned tool list: weather, train wrapper, hotel wrapper, Baidu Map, and RAG.
- `sidecar/travel_planner_agent/rag/travel_guide.py`: clamp retrieval limit to 6.
- `sidecar/travel_planner_agent/agent_factory.py`: stop passing raw MCP tools to `create_agent`, use wrapper tools, set `response_format=None`, and update the prompt to prefer controlled tools without forcing them.
- `sidecar/travel_planner_agent/agent_runtime.py`: validate realtime claims against controlled wrapper evidence and legacy traces where available, while keeping one repair attempt.
- `sidecar/travel_planner_agent/agent_orchestrator.py`: remove post-generation deterministic live transport replacement; the Agent must call the wrapper itself.
- `sidecar/tests/fixtures/generate_plan_taian.request.json`: primary Taian smoke fixture.
- `sidecar/tests/test_controlled_train_tool.py`: wrapper behavior tests for 3 outbound + 3 return, fallback, and raw-name hiding.
- `sidecar/tests/test_controlled_hotel_tool.py`: wrapper behavior tests for 6 hotel candidates, evidence levels, and no invented details.
- Existing tests in `sidecar/tests/test_agent_factory.py`, `sidecar/tests/test_agent_runtime.py`, `sidecar/tests/test_rag.py`, `sidecar/tests/test_orchestrator.py`, and `sidecar/tests/test_stdio_server.py` are updated to match the new design.

---

### Task 1: Shared Controlled Tool Schemas And Taian Fixture

**Files:**
- Modify: `sidecar/travel_planner_agent/schemas.py`
- Create: `sidecar/tests/fixtures/generate_plan_taian.request.json`
- Modify: `sidecar/tests/test_schemas.py`

**Interfaces:**
- Produces: `TrainCandidateBundle`, `HotelCandidateOption`, `HotelCandidateBundle`.
- Consumes: existing `TransportOption`, `AccommodationOption`, `PlanRequest`.

- [ ] **Step 1: Write failing schema tests**

Add tests to `sidecar/tests/test_schemas.py`:

```python
def test_train_candidate_bundle_limits_three_each_direction():
    from travel_planner_agent.schemas import TrainCandidateBundle, TransportOption

    option = TransportOption(
        direction="outbound",
        train_no="G1",
        departure_station="Shanghai Hongqiao",
        arrival_station="Taian",
        departure_time="09:00",
        arrival_time="13:00",
        duration="04:00",
        seat_summary="second_class: available",
        price_summary="CNY 540",
        reason="MCP-12306 evidence",
        realtime_verified=True,
    )

    bundle = TrainCandidateBundle(
        outbound=[option.model_copy(update={"train_no": f"G{i}"}) for i in range(4)],
        return_=[option.model_copy(update={"direction": "return", "train_no": f"G{i}"}) for i in range(4)],
        evidence_status="available",
        message="ok",
    )

    assert [item.train_no for item in bundle.outbound] == ["G0", "G1", "G2"]
    assert [item.train_no for item in bundle.return_] == ["G0", "G1", "G2"]


def test_hotel_candidate_bundle_limits_six_candidates():
    from travel_planner_agent.schemas import HotelCandidateBundle, HotelCandidateOption

    candidates = [
        HotelCandidateOption(
            name=f"Hotel {index}",
            reason="RollingGo search evidence",
            hotel_id=f"h-{index}",
            evidence_level="search_only",
        )
        for index in range(7)
    ]

    bundle = HotelCandidateBundle(
        candidates=candidates,
        evidence_status="available",
        message="ok",
    )

    assert len(bundle.candidates) == 6
    assert bundle.candidates[-1].name == "Hotel 5"
```

- [ ] **Step 2: Run schema tests and verify failure**

Run from `sidecar`:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_schemas.py -q
```

Expected: FAIL because `TrainCandidateBundle`, `HotelCandidateBundle`, and `HotelCandidateOption` do not exist.

- [ ] **Step 3: Add schema models**

Add to `sidecar/travel_planner_agent/schemas.py` near the existing report section models:

```python
class TrainCandidateBundle(BaseModel):
    outbound: list[TransportOption] = Field(default_factory=list, max_length=3)
    return_: list[TransportOption] = Field(
        default_factory=list,
        max_length=3,
        alias="return",
        serialization_alias="return",
    )
    evidence_status: Literal["available", "partial", "unavailable"]
    message: str = ""

    model_config = {"populate_by_name": True}


class HotelCandidateOption(AccommodationOption):
    evidence_level: Literal[
        "search_only",
        "search_and_detail",
        "unavailable_fallback",
    ] = "search_only"


class HotelCandidateBundle(BaseModel):
    candidates: list[HotelCandidateOption] = Field(default_factory=list, max_length=6)
    evidence_status: Literal["available", "partial", "unavailable"]
    message: str = ""
```

- [ ] **Step 4: Add Taian request fixture**

Create `sidecar/tests/fixtures/generate_plan_taian.request.json`:

```json
{"id":"smoke_taian_001","type":"generate_plan","payload":{"departure_city":"上海","destination_city":"泰安","departure_date":"2026-07-24","return_date":"2026-07-26","outbound_departure_time_start":"08:00","outbound_departure_time_end":"12:00","return_departure_time_start":"11:00","return_departure_time_end":"14:00","budget_min":2000,"budget_max":5000,"preference_tags":["泰山","历史文化","轻松"],"freeform_requirements":"希望围绕泰山和岱庙安排行程，住宿交通方便，爬山不要太赶。"}}
```

- [ ] **Step 5: Run tests and commit**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_schemas.py -q
```

Expected: PASS.

Commit:

```powershell
git add sidecar/travel_planner_agent/schemas.py sidecar/tests/test_schemas.py sidecar/tests/fixtures/generate_plan_taian.request.json
git commit -m "feat: add controlled tool result schemas"
```

---

### Task 2: Controlled MCP-12306 Train Wrapper Tool

**Files:**
- Modify: `sidecar/travel_planner_agent/tools/trains.py`
- Create: `sidecar/tests/test_controlled_train_tool.py`

**Interfaces:**
- Consumes: `TrainCandidateBundle`, `TransportOption`, `ServiceConfig`.
- Produces: `search_train_candidates(departure_city, destination_city, departure_date, return_date, outbound_departure_time_start, outbound_departure_time_end, return_departure_time_start, return_departure_time_end) -> TrainCandidateBundle`.

- [ ] **Step 1: Write failing wrapper tests**

Create `sidecar/tests/test_controlled_train_tool.py`:

```python
from datetime import date

from travel_planner_agent.schemas import TrainCandidateBundle
from travel_planner_agent.tools.trains import search_train_candidates


def test_search_train_candidates_returns_three_each_direction(monkeypatch):
    from travel_planner_agent.tools import trains

    def fake_fetch(*args, **kwargs):
        return TrainCandidateBundle.model_validate(
            {
                "outbound": [
                    {
                        "direction": "outbound",
                        "train_no": f"G12{i}",
                        "departure_station": "上海虹桥",
                        "arrival_station": "泰安",
                        "departure_time": f"0{i}:30",
                        "arrival_time": f"1{i}:30",
                        "duration": "04:00",
                        "seat_summary": "second_class: available",
                        "price_summary": "CNY 540",
                        "reason": "MCP-12306 evidence",
                        "realtime_verified": True,
                    }
                    for i in range(4)
                ],
                "return": [
                    {
                        "direction": "return",
                        "train_no": f"G98{i}",
                        "departure_station": "泰安",
                        "arrival_station": "上海虹桥",
                        "departure_time": f"1{i}:30",
                        "arrival_time": f"2{i}:30",
                        "duration": "04:00",
                        "seat_summary": "second_class: available",
                        "price_summary": "CNY 540",
                        "reason": "MCP-12306 evidence",
                        "realtime_verified": True,
                    }
                    for i in range(4)
                ],
                "evidence_status": "available",
                "message": "ok",
            }
        )

    monkeypatch.setattr(trains, "fetch_train_candidate_bundle", fake_fetch)

    bundle = search_train_candidates.invoke(
        {
            "departure_city": "上海",
            "destination_city": "泰安",
            "departure_date": date(2026, 7, 24),
            "return_date": date(2026, 7, 26),
            "outbound_departure_time_start": "08:00",
            "outbound_departure_time_end": "12:00",
            "return_departure_time_start": "11:00",
            "return_departure_time_end": "14:00",
        }
    )

    assert len(bundle.outbound) == 3
    assert len(bundle.return_) == 3
    assert bundle.evidence_status == "available"


def test_search_train_candidates_degrades_when_fetch_fails(monkeypatch):
    from travel_planner_agent.tools import trains

    def fail_fetch(*args, **kwargs):
        raise RuntimeError("mcp unavailable")

    monkeypatch.setattr(trains, "fetch_train_candidate_bundle", fail_fetch)

    bundle = search_train_candidates.invoke(
        {
            "departure_city": "上海",
            "destination_city": "泰安",
            "departure_date": date(2026, 7, 24),
            "return_date": date(2026, 7, 26),
            "outbound_departure_time_start": "08:00",
            "outbound_departure_time_end": "12:00",
            "return_departure_time_start": "11:00",
            "return_departure_time_end": "14:00",
        }
    )

    assert bundle.evidence_status == "unavailable"
    assert bundle.outbound == []
    assert bundle.return_ == []
    assert "mcp unavailable" in bundle.message
```

- [ ] **Step 2: Run wrapper tests and verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_controlled_train_tool.py -q
```

Expected: FAIL because `search_train_candidates` and `fetch_train_candidate_bundle` do not exist.

- [ ] **Step 3: Implement wrapper surface**

In `sidecar/travel_planner_agent/tools/trains.py`, add:

```python
from datetime import date

from travel_planner_agent.schemas import TrainCandidateBundle


def fetch_train_candidate_bundle(
    departure_city: str,
    destination_city: str,
    departure_date: date,
    return_date: date,
    outbound_departure_time_start: str,
    outbound_departure_time_end: str,
    return_departure_time_start: str,
    return_departure_time_end: str,
) -> TrainCandidateBundle:
    return TrainCandidateBundle(
        outbound=[],
        return_=[],
        evidence_status="unavailable",
        message="MCP-12306 candidate search is unavailable.",
    )


@tool
def search_train_candidates(
    departure_city: str,
    destination_city: str,
    departure_date: date,
    return_date: date,
    outbound_departure_time_start: str,
    outbound_departure_time_end: str,
    return_departure_time_start: str,
    return_departure_time_end: str,
) -> TrainCandidateBundle:
    """Return bounded MCP-12306 train candidates: up to 3 outbound and 3 return options."""
    try:
        return fetch_train_candidate_bundle(
            departure_city=departure_city,
            destination_city=destination_city,
            departure_date=departure_date,
            return_date=return_date,
            outbound_departure_time_start=outbound_departure_time_start,
            outbound_departure_time_end=outbound_departure_time_end,
            return_departure_time_start=return_departure_time_start,
            return_departure_time_end=return_departure_time_end,
        )
    except Exception as exc:
        return TrainCandidateBundle(
            outbound=[],
            return_=[],
            evidence_status="unavailable",
            message=f"MCP-12306 candidate search unavailable: {exc}",
        )
```

Keep `get_transport_context` for backward compatibility until Task 4 removes it from the Agent tool list.

- [ ] **Step 4: Run tests and commit**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_controlled_train_tool.py tests/test_schemas.py -q
```

Expected: PASS.

Commit:

```powershell
git add sidecar/travel_planner_agent/tools/trains.py sidecar/tests/test_controlled_train_tool.py
git commit -m "feat: add controlled train candidate tool"
```

---

### Task 3: Controlled RollingGo Hotel Wrapper Tool

**Files:**
- Create: `sidecar/travel_planner_agent/tools/hotels.py`
- Modify: `sidecar/travel_planner_agent/tools/__init__.py`
- Create: `sidecar/tests/test_controlled_hotel_tool.py`

**Interfaces:**
- Consumes: `HotelCandidateBundle`, `HotelCandidateOption`, `ServiceConfig`.
- Produces: `search_hotel_candidates(destination_city, check_in_date, stay_nights, budget_min, budget_max, preference_tags, freeform_requirements) -> HotelCandidateBundle`.

- [ ] **Step 1: Write failing hotel wrapper tests**

Create `sidecar/tests/test_controlled_hotel_tool.py`:

```python
from datetime import date

from travel_planner_agent.schemas import HotelCandidateBundle
from travel_planner_agent.tools.hotels import search_hotel_candidates


def test_search_hotel_candidates_returns_six_candidates(monkeypatch):
    from travel_planner_agent.tools import hotels

    def fake_fetch(*args, **kwargs):
        return HotelCandidateBundle.model_validate(
            {
                "candidates": [
                    {
                        "name": f"泰安酒店 {index}",
                        "reason": "RollingGo search evidence",
                        "location_note": "泰山附近",
                        "realtime_verified": index < 3,
                        "hotel_id": f"h-{index}",
                        "price_summary": "CNY 400" if index < 3 else "",
                        "room_summary": "Standard room" if index < 3 else "",
                        "cancellation_note": "Free cancellation" if index < 3 else "",
                        "evidence_level": "search_and_detail" if index < 3 else "search_only",
                    }
                    for index in range(7)
                ],
                "evidence_status": "available",
                "message": "ok",
            }
        )

    monkeypatch.setattr(hotels, "fetch_hotel_candidate_bundle", fake_fetch)

    bundle = search_hotel_candidates.invoke(
        {
            "destination_city": "泰安",
            "check_in_date": date(2026, 7, 24),
            "stay_nights": 2,
            "budget_min": 2000,
            "budget_max": 5000,
            "preference_tags": ["泰山", "历史文化"],
            "freeform_requirements": "住宿交通方便",
        }
    )

    assert len(bundle.candidates) == 6
    assert bundle.candidates[0].evidence_level == "search_and_detail"


def test_search_hotel_candidates_degrades_without_inventing_details(monkeypatch):
    from travel_planner_agent.tools import hotels

    def fail_fetch(*args, **kwargs):
        raise RuntimeError("rollinggo unavailable")

    monkeypatch.setattr(hotels, "fetch_hotel_candidate_bundle", fail_fetch)

    bundle = search_hotel_candidates.invoke(
        {
            "destination_city": "泰安",
            "check_in_date": date(2026, 7, 24),
            "stay_nights": 2,
            "budget_min": 2000,
            "budget_max": 5000,
            "preference_tags": ["泰山", "历史文化"],
            "freeform_requirements": "住宿交通方便",
        }
    )

    assert bundle.evidence_status == "unavailable"
    assert bundle.candidates == []
    assert "rollinggo unavailable" in bundle.message
```

- [ ] **Step 2: Run hotel tests and verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_controlled_hotel_tool.py -q
```

Expected: FAIL because `travel_planner_agent.tools.hotels` does not exist.

- [ ] **Step 3: Implement hotel wrapper surface**

Create `sidecar/travel_planner_agent/tools/hotels.py`:

```python
from __future__ import annotations

from datetime import date

from langchain_core.tools import tool

from travel_planner_agent.schemas import HotelCandidateBundle


def fetch_hotel_candidate_bundle(
    destination_city: str,
    check_in_date: date,
    stay_nights: int,
    budget_min: int,
    budget_max: int,
    preference_tags: list[str],
    freeform_requirements: str,
) -> HotelCandidateBundle:
    return HotelCandidateBundle(
        candidates=[],
        evidence_status="unavailable",
        message="RollingGo hotel candidate search is unavailable.",
    )


@tool
def search_hotel_candidates(
    destination_city: str,
    check_in_date: date,
    stay_nights: int,
    budget_min: int,
    budget_max: int,
    preference_tags: list[str],
    freeform_requirements: str,
) -> HotelCandidateBundle:
    """Return bounded RollingGo hotel candidates: target 6 options with evidence levels."""
    try:
        return fetch_hotel_candidate_bundle(
            destination_city=destination_city,
            check_in_date=check_in_date,
            stay_nights=max(1, stay_nights),
            budget_min=budget_min,
            budget_max=budget_max,
            preference_tags=preference_tags,
            freeform_requirements=freeform_requirements,
        )
    except Exception as exc:
        return HotelCandidateBundle(
            candidates=[],
            evidence_status="unavailable",
            message=f"RollingGo hotel candidate search unavailable: {exc}",
        )
```

- [ ] **Step 4: Export hotel wrapper in the tool package**

In `sidecar/travel_planner_agent/tools/__init__.py`, import `search_hotel_candidates` and include it in `travel_butler_tools()`.

- [ ] **Step 5: Run tests and commit**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_controlled_hotel_tool.py tests/test_schemas.py -q
```

Expected: PASS.

Commit:

```powershell
git add sidecar/travel_planner_agent/tools/hotels.py sidecar/travel_planner_agent/tools/__init__.py sidecar/tests/test_controlled_hotel_tool.py
git commit -m "feat: add controlled hotel candidate tool"
```

---

### Task 4: Agent Factory, Prompt, RAG Limit, And Required Tool Policy

**Files:**
- Modify: `sidecar/travel_planner_agent/tools/__init__.py`
- Modify: `sidecar/travel_planner_agent/rag/travel_guide.py`
- Modify: `sidecar/travel_planner_agent/agent_factory.py`
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
- Modify: `sidecar/tests/test_agent_factory.py`
- Modify: `sidecar/tests/test_agent_runtime.py`
- Modify: `sidecar/tests/test_rag.py`

**Interfaces:**
- Consumes: `travel_butler_tools()`, `search_train_candidates`, `search_hotel_candidates`.
- Produces: main agent configured with controlled tools and `response_format=None`.

- [ ] **Step 1: Write failing factory/runtime/RAG tests**

Update tests with these expectations:

```python
def test_create_travel_butler_agent_owns_controlled_tools(monkeypatch):
    from travel_planner_agent.config import ServiceConfig
    from travel_planner_agent.agent_factory import create_travel_butler_agent

    captured = {}
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_travel_butler_middleware", lambda: ())
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_plan_report_checkpointer", lambda: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.create_agent", lambda **kwargs: captured.update(kwargs) or object())

    create_travel_butler_agent(ServiceConfig(llm_model="openai:gpt-4.1-mini"))

    tool_names = {tool.name for tool in captured["tools"]}
    assert {"get_weather_context", "search_train_candidates", "search_hotel_candidates", "search_baidu_places", "retrieve_travel_guide_context"} <= tool_names
    assert "12306_query-tickets" not in tool_names
    assert "hotel_searchHotels" not in tool_names
    assert captured["response_format"] is None
```

```python
def test_validate_required_evidence_requires_controlled_train_and_hotel_tools():
    from travel_planner_agent.agent_runtime import validate_required_evidence

    validate_required_evidence(
        {
            "messages": [
                {"type": "tool_call", "name": "get_weather_context"},
                {"type": "tool_call", "name": "search_train_candidates"},
                {"type": "tool_call", "name": "search_hotel_candidates"},
                {"type": "tool_call", "name": "search_baidu_places"},
                {"type": "tool_call", "name": "retrieve_travel_guide_context"},
            ]
        }
    )
```

```python
def test_retrieve_travel_guide_context_clamps_limit_to_six(monkeypatch):
    from travel_planner_agent.rag import travel_guide

    captured = {}

    def fake_retrieve(destination_city, limit=5, config=None):
        captured["limit"] = limit
        return travel_guide.GuideRetrievalResult(status="no_context", snippets=[], message="none")

    monkeypatch.setattr(travel_guide, "retrieve_guide_context", fake_retrieve)

    travel_guide.retrieve_travel_guide_context.invoke({"destination_city": "泰安", "limit": 100})

    assert captured["limit"] == 6
```

- [ ] **Step 2: Run focused tests and verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_agent_factory.py tests/test_agent_runtime.py tests/test_rag.py -q
```

Expected: FAIL because current factory exposes raw hotel tools/empty tools, uses raw transport names, and RAG does not clamp the LangChain tool input.

- [ ] **Step 3: Update tool registry**

Ensure `travel_butler_tools()` returns exactly the controlled public tools:

```python
def travel_butler_tools() -> list[BaseTool]:
    return [
        get_weather_context,
        search_train_candidates,
        search_hotel_candidates,
        search_baidu_places,
        retrieve_travel_guide_context,
    ]
```

- [ ] **Step 4: Update RAG limit clamp**

In `retrieve_travel_guide_context`, call:

```python
bounded_limit = min(max(1, int(limit)), 6)
return retrieve_guide_context(destination_city, limit=bounded_limit)
```

- [ ] **Step 5: Update agent factory**

In `create_travel_butler_agent()`:

- Do not call `load_12306_mcp_tools()` or `load_hotel_mcp_tools()` to build the model-facing tool list.
- Set `tools = travel_butler_tools()`.
- Set `response_format=None`.
- Keep `name="travel_butler_agent"`.
- Mark live evidence required because the controlled wrappers are present:

```python
mark_live_transport_required(agent, True)
mark_live_hotel_required(agent, True)
```

Rewrite the prompt references so it names `search_train_candidates` and `search_hotel_candidates`, not raw provider tools.

- [ ] **Step 6: Replace required-attempt policy with claim validation**

In `agent_runtime.py`, change:

```python
REQUIRED_TOOL_NAMES = {
    "weather": {"get_weather_context"},
    "transport": {"search_train_candidates"},
    "hotel": {"search_hotel_candidates"},
    "map_or_attraction": {"search_baidu_places"},
    "rag": {"retrieve_travel_guide_context"},
}
```

- [ ] **Step 7: Run focused tests and commit**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_agent_factory.py tests/test_agent_runtime.py tests/test_rag.py tests/test_controlled_train_tool.py tests/test_controlled_hotel_tool.py -q
```

Expected: PASS.

Commit:

```powershell
git add sidecar/travel_planner_agent/tools/__init__.py sidecar/travel_planner_agent/rag/travel_guide.py sidecar/travel_planner_agent/agent_factory.py sidecar/travel_planner_agent/agent_runtime.py sidecar/tests/test_agent_factory.py sidecar/tests/test_agent_runtime.py sidecar/tests/test_rag.py
git commit -m "feat: wire controlled tools into travel agent"
```

---

### Task 5: Runtime Contract, Orchestrator Cleanup, And Taian Smoke Path

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
- Modify: `sidecar/travel_planner_agent/agent_orchestrator.py`
- Modify: `sidecar/tests/test_agent_runtime.py`
- Modify: `sidecar/tests/test_orchestrator.py`
- Modify: `sidecar/tests/test_stdio_server.py`

**Interfaces:**
- Consumes: controlled tool names and bundles from Tasks 1-4.
- Produces: one repair attempt for invalid PlanReport JSON and no deterministic post-generation transport replacement.

- [ ] **Step 1: Write failing runtime/orchestrator tests**

Add/update tests to assert:

```python
def test_run_agent_with_repair_repairs_invalid_plan_report_once():
    from travel_planner_agent.agent_runtime import run_agent_with_repair

    calls = []
    valid = sample_report()

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append(payload)
            if len(calls) == 1:
                return {"messages": [{"content": "{\"overview\": {\"destination\": \"泰安\"}}"}]}
            return {
                "messages": [
                    {"type": "tool_call", "name": "get_weather_context"},
                    {"type": "tool_call", "name": "search_train_candidates"},
                    {"type": "tool_call", "name": "search_hotel_candidates"},
                    {"type": "tool_call", "name": "search_baidu_places"},
                    {"type": "tool_call", "name": "retrieve_travel_guide_context"},
                ],
                "structured_response": valid,
            }

    assert run_agent_with_repair(FakeAgent(), sample_request(), lambda *_: None) == valid
    assert len(calls) == 2
```

```python
def test_generate_plan_does_not_replace_agent_transport_after_generation(monkeypatch):
    from travel_planner_agent.agent_orchestrator import generate_plan

    report = sample_report()
    report.transport = []

    class FakeAgent:
        def invoke(self, payload, config=None):
            return {
                "structured_response": report,
                "messages": [
                    {"type": "tool_call", "name": "get_weather_context"},
                    {"type": "tool_call", "name": "search_train_candidates"},
                    {"type": "tool_call", "name": "search_hotel_candidates"},
                    {"type": "tool_call", "name": "search_baidu_places"},
                    {"type": "tool_call", "name": "retrieve_travel_guide_context"},
                ],
            }

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config: FakeAgent())
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: object())

    returned = generate_plan(sample_request(), lambda *_: None)

    assert returned.transport == []
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_agent_runtime.py tests/test_orchestrator.py tests/test_stdio_server.py -q
```

Expected: FAIL where runtime extraction and orchestrator still reflect the old flow.

- [ ] **Step 3: Update runtime extraction and validation**

Make `extract_plan_report()` accept:

- `PlanReport` instance.
- `{"structured_response": ...}`.
- assistant message `content` containing JSON text.

Then validate realtime claims before accepting the first report. Missing tool attempts are allowed when the report does not claim realtime verification; unsupported realtime claims trigger one repair attempt. Keep the existing clear error after failed repair.

- [ ] **Step 4: Simplify orchestrator**

In `agent_orchestrator.generate_plan()`:

- Load config.
- Create `travel_butler_agent`.
- Return `run_agent_with_repair(agent, request, progress)`.
- Remove post-generation `fetch_live_transport_options()` replacement from this path.
- Keep deterministic weather helper only if still covered by existing tests outside generation; do not call it after the Agent report.

- [ ] **Step 5: Run full focused Python suite**

Run from `sidecar`:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_schemas.py tests/test_controlled_train_tool.py tests/test_controlled_hotel_tool.py tests/test_agent_factory.py tests/test_agent_runtime.py tests/test_rag.py tests/test_orchestrator.py tests/test_stdio_server.py -q
```

Expected: PASS.

- [ ] **Step 6: Run Taian protocol smoke without live providers**

Run:

```powershell
$env:PYTHONIOENCODING='utf-8'
$fixture = Join-Path (Get-Location) 'tests\fixtures\generate_plan_taian.request.json'
Get-Content -Raw -LiteralPath $fixture |
  D:\anaconda\envs\langchain1.2\python.exe -m travel_planner_agent
```

Expected: Either a `result` event with a valid `PlanReport`, or a clear `error` event if LLM/provider credentials are unavailable. The command must not expose raw MCP tool-name provider errors.

- [ ] **Step 7: Commit**

Commit:

```powershell
git add sidecar/travel_planner_agent/agent_runtime.py sidecar/travel_planner_agent/agent_orchestrator.py sidecar/tests/test_agent_runtime.py sidecar/tests/test_orchestrator.py sidecar/tests/test_stdio_server.py
git commit -m "feat: validate controlled agent runtime contract"
```

---

## Final Verification

After all tasks:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_schemas.py tests/test_controlled_train_tool.py tests/test_controlled_hotel_tool.py tests/test_agent_factory.py tests/test_agent_runtime.py tests/test_rag.py tests/test_orchestrator.py tests/test_stdio_server.py -q
```

Then run the Taian smoke command from Task 5.

If frontend files are touched unexpectedly, also run:

```powershell
npm.cmd --prefix apps/desktop run test
```
