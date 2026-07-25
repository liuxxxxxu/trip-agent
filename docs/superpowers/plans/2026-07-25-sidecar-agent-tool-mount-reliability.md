# Sidecar Agent Tool Mount Reliability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ensure the Python sidecar always returns a `result` or explicit `error`, and only mounts tools on the LangChain agent after real-time mountability validation.

**Architecture:** Split tool discovery from agent construction. Build all local and MCP tool candidates, probe each candidate for LangChain mountability with the current chat model, exclude failed tools with progress diagnostics, then create the production agent from the passing tools. External live-data calls keep bounded timeouts and downgrade paths so unavailable tools never prevent a final response.

**Tech Stack:** Python 3.11+ sidecar, LangChain `create_agent`, LangChain MCP adapters, Pydantic, pytest, Rust/Tauri JSONL sidecar protocol.

## Global Constraints

- Do not require a real LLM, real MCP server, Milvus, Baidu, or weather API for unit tests.
- Per generation, every candidate tool must be checked for LangChain agent mountability before being included in `create_agent(...)`.
- A failed tool mount check must be non-fatal and visible through a `progress("tool_validation", "...")` event.
- External data tools must have bounded timeouts and honest fallback behavior.
- The final sidecar behavior must be: successful `ResultEvent` when the LLM is available, otherwise an explicit `ErrorEvent`; never a silent hang.
- Keep changes scoped to the Python sidecar plus existing Rust sidecar timeout tests if needed.

---

## File Structure

- Create: `sidecar/travel_planner_agent/tool_mounting.py`
  - Owns tool candidate metadata, mountability probing, timeout constants, and filtering.
  - Exposes `ToolValidationResult`, `filter_mountable_tools(...)`, and `tool_name(...)`.
- Modify: `sidecar/travel_planner_agent/agent_factory.py`
  - Builds the chat model once.
  - Loads candidate MCP/local tools.
  - Calls `filter_mountable_tools(...)` before final `create_agent(...)`.
  - Emits progress-compatible diagnostics through an optional callback.
- Modify: `sidecar/travel_planner_agent/agent_orchestrator.py`
  - Passes the `progress` callback into `create_travel_butler_agent(...)`.
  - Keeps deterministic 12306/weather post-processing.
- Modify: `sidecar/travel_planner_agent/live_transport.py`
  - Wraps MCP tool loading and `ainvoke` calls in explicit `asyncio.wait_for(...)` budgets.
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
  - Wraps `_invoke_agent(...)` exceptions into clear runtime errors.
  - Optionally records start/end progress around first invoke and repair invoke.
- Test: `sidecar/tests/test_tool_mounting.py`
  - Unit tests for mountability filtering and diagnostics.
- Test: `sidecar/tests/test_agent_factory.py`
  - Tests that only validated tools reach the final production agent.
- Test: `sidecar/tests/test_live_transport.py`
  - Tests MCP ticket and price calls time out and downgrade to `[]`.
- Test: `sidecar/tests/test_orchestrator.py`
  - Tests progress events include tool validation and generation still returns with one bad tool.

---

### Task 1: Add Tool Mountability Filtering

**Files:**
- Create: `sidecar/travel_planner_agent/tool_mounting.py`
- Test: `sidecar/tests/test_tool_mounting.py`

**Interfaces:**
- Consumes: `langchain.agents.create_agent`, `travel_planner_agent.schemas.PlanReport`
- Produces:
  - `tool_name(tool: object) -> str`
  - `ToolValidationResult(name: str, available: bool, reason: str)`
  - `filter_mountable_tools(model: object, tools: list[object], *, create_agent_fn=create_agent, progress: Callable[[str, str], None] | None = None) -> tuple[list[object], list[ToolValidationResult]]`

- [ ] **Step 1: Write failing tests for successful and failed mount checks**

```python
# sidecar/tests/test_tool_mounting.py
from travel_planner_agent.tool_mounting import filter_mountable_tools


class FakeTool:
    def __init__(self, name):
        self.name = name


def test_filter_mountable_tools_keeps_tools_that_langchain_accepts():
    calls = []

    def fake_create_agent(**kwargs):
        calls.append(kwargs["tools"][0].name)
        return object()

    kept, results = filter_mountable_tools(
        object(),
        [FakeTool("get_weather_context"), FakeTool("search_baidu_places")],
        create_agent_fn=fake_create_agent,
    )

    assert [tool.name for tool in kept] == ["get_weather_context", "search_baidu_places"]
    assert [(result.name, result.available) for result in results] == [
        ("get_weather_context", True),
        ("search_baidu_places", True),
    ]
    assert calls == ["get_weather_context", "search_baidu_places"]


def test_filter_mountable_tools_excludes_tools_that_cannot_mount_and_reports_progress():
    events = []

    def fake_create_agent(**kwargs):
        if kwargs["tools"][0].name == "broken_tool":
            raise ValueError("schema rejected")
        return object()

    kept, results = filter_mountable_tools(
        object(),
        [FakeTool("get_weather_context"), FakeTool("broken_tool")],
        create_agent_fn=fake_create_agent,
        progress=lambda stage, message: events.append((stage, message)),
    )

    assert [tool.name for tool in kept] == ["get_weather_context"]
    assert [(result.name, result.available) for result in results] == [
        ("get_weather_context", True),
        ("broken_tool", False),
    ]
    assert any(stage == "tool_validation" and "broken_tool unavailable" in message for stage, message in events)
```

- [ ] **Step 2: Run tests and verify failure**

Run: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tool_mounting.py -v`

Expected: FAIL because `travel_planner_agent.tool_mounting` does not exist.

- [ ] **Step 3: Implement mountability filtering**

```python
# sidecar/travel_planner_agent/tool_mounting.py
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from langchain.agents import create_agent

from travel_planner_agent.schemas import PlanReport


@dataclass(frozen=True)
class ToolValidationResult:
    name: str
    available: bool
    reason: str


def tool_name(tool: object) -> str:
    name = getattr(tool, "name", None)
    return name if isinstance(name, str) and name else type(tool).__name__


def filter_mountable_tools(
    model: object,
    tools: list[object],
    *,
    create_agent_fn=create_agent,
    progress: Callable[[str, str], None] | None = None,
) -> tuple[list[object], list[ToolValidationResult]]:
    kept: list[object] = []
    results: list[ToolValidationResult] = []
    for tool in tools:
        name = tool_name(tool)
        try:
            create_agent_fn(
                model=model,
                tools=[tool],
                system_prompt="Validate that this tool can be mounted.",
                response_format=PlanReport,
                name=f"tool_mount_probe_{name}",
            )
        except Exception as exc:
            reason = f"{type(exc).__name__}: {exc}"
            results.append(ToolValidationResult(name=name, available=False, reason=reason))
            if progress is not None:
                progress("tool_validation", f"{name} unavailable for agent mounting: {reason}")
            continue
        kept.append(tool)
        results.append(ToolValidationResult(name=name, available=True, reason="mountable"))
        if progress is not None:
            progress("tool_validation", f"{name} available for agent mounting.")
    return kept, results
```

- [ ] **Step 4: Run tests and verify pass**

Run: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tool_mounting.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/tool_mounting.py sidecar/tests/test_tool_mounting.py
git commit -m "feat: validate agent tool mountability"
```

---

### Task 2: Wire Mount Validation Into Agent Factory

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_factory.py:136-164`
- Modify: `sidecar/travel_planner_agent/agent_orchestrator.py:40-47`
- Test: `sidecar/tests/test_agent_factory.py`
- Test: `sidecar/tests/test_orchestrator.py`

**Interfaces:**
- Consumes: `filter_mountable_tools(model, tools, progress=progress)`
- Produces: `create_travel_butler_agent(config: ServiceConfig | None = None, progress: Callable[[str, str], None] | None = None)`

- [ ] **Step 1: Write failing factory test**

```python
def test_create_travel_butler_agent_filters_unmountable_tools(monkeypatch):
    from travel_planner_agent.config import ServiceConfig
    from travel_planner_agent.agent_factory import create_travel_butler_agent

    captured = {}
    fake_model = object()
    good_tool = type("Tool", (), {"name": "get_weather_context"})()
    bad_tool = type("Tool", (), {"name": "broken_tool"})()
    events = []

    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: fake_model)
    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", lambda url: [])
    monkeypatch.setattr("travel_planner_agent.agent_factory.load_hotel_mcp_tools", lambda url: [])
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.travel_butler_tools",
        lambda include_transport_fallback=True: [good_tool, bad_tool],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.filter_mountable_tools",
        lambda model, tools, progress=None: ([good_tool], []),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.create_agent",
        lambda **kwargs: captured.update(kwargs) or type("Agent", (), {})(),
    )

    create_travel_butler_agent(
        ServiceConfig(llm_model="openai:gpt-4.1-mini"),
        progress=lambda stage, message: events.append((stage, message)),
    )

    assert captured["model"] is fake_model
    assert captured["tools"] == [good_tool]
```

- [ ] **Step 2: Write failing orchestrator test**

```python
def test_generate_plan_passes_progress_to_agent_factory(monkeypatch):
    from travel_planner_agent.agent_orchestrator import generate_plan
    from travel_planner_agent.schemas import PlanReport
    from sidecar.tests.test_orchestrator import sample_request

    received = {}
    report = PlanReport.model_validate({
        "overview": {"destination": "Hangzhou", "date_range": "2026-08-10 to 2026-08-12", "trip_days": 3, "budget_range": "1500-3000 CNY", "preference_fit": "relaxed"},
        "transport": [],
        "weather": {"mode": "unavailable", "summary": "unavailable", "packing_notes": []},
        "accommodations": [],
        "attractions": [],
        "daily_itinerary": [],
        "budget_estimate": [],
        "practical_reminders": [],
    })

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.fetch_live_transport_options", lambda request, config, progress: [])
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.fetch_weather_section", lambda request, progress: None)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.run_agent_with_repair", lambda agent, request, progress, evidence_context="": report)

    def fake_create(config, progress=None):
        received["config"] = config
        progress("tool_validation", "fake tool available")
        return object()

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", fake_create)
    events = []

    generate_plan(sample_request(), lambda stage, message: events.append((stage, message)))

    assert received["config"] == "config"
    assert ("tool_validation", "fake tool available") in events
```

- [ ] **Step 3: Run tests and verify failure**

Run: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py::test_create_travel_butler_agent_filters_unmountable_tools sidecar\tests\test_orchestrator.py::test_generate_plan_passes_progress_to_agent_factory -v`

Expected: FAIL because `create_travel_butler_agent` does not accept `progress` and does not call `filter_mountable_tools`.

- [ ] **Step 4: Implement factory wiring**

```python
# sidecar/travel_planner_agent/agent_factory.py
from collections.abc import Callable
from travel_planner_agent.tool_mounting import filter_mountable_tools


def create_travel_butler_agent(
    config: ServiceConfig | None = None,
    progress: Callable[[str, str], None] | None = None,
):
    loaded_config = config or load_service_config()
    model = build_chat_model(loaded_config)
    mcp_tools = load_12306_mcp_tools(loaded_config.mcp_12306_url)
    hotel_mcp_tools = (
        load_hotel_mcp_tools(loaded_config.mcp_hotel_url)
        if loaded_config.mcp_hotel_url
        else []
    )
    requires_live_transport_evidence = any(
        getattr(tool, "name", None) == "12306_query-tickets" for tool in mcp_tools
    )
    requires_live_hotel_evidence = any(
        getattr(tool, "name", None) in {"hotel_searchHotels", "hotel_getHotelDetail"}
        for tool in hotel_mcp_tools
    )
    local_tools = travel_butler_tools(
        include_transport_fallback=not requires_live_transport_evidence
    )
    candidate_tools = [*hotel_mcp_tools, *mcp_tools, *local_tools]
    tools, _ = filter_mountable_tools(model, candidate_tools, progress=progress)
    agent = create_agent(
        model=model,
        tools=tools,
        system_prompt=TRAVEL_BUTLER_SYSTEM_PROMPT,
        middleware=build_travel_butler_middleware(),
        checkpointer=build_plan_report_checkpointer(),
        response_format=PlanReport,
        name="travel_butler_agent",
    )
    mark_live_transport_required(
        agent,
        requires_live_transport_evidence
        and any(getattr(tool, "name", None) == "12306_query-tickets" for tool in tools),
    )
    mark_live_hotel_required(
        agent,
        requires_live_hotel_evidence
        and any(getattr(tool, "name", None) in {"hotel_searchHotels", "hotel_getHotelDetail"} for tool in tools),
    )
    return agent
```

```python
# sidecar/travel_planner_agent/agent_orchestrator.py
agent = create_travel_butler_agent(config, progress=progress)
```

- [ ] **Step 5: Run tests and verify pass**

Run: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py sidecar\tests\test_orchestrator.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add sidecar/travel_planner_agent/agent_factory.py sidecar/travel_planner_agent/agent_orchestrator.py sidecar/tests/test_agent_factory.py sidecar/tests/test_orchestrator.py
git commit -m "fix: mount only validated agent tools"
```

---

### Task 3: Bound 12306 MCP Loading and Tool Invocation

**Files:**
- Modify: `sidecar/travel_planner_agent/live_transport.py:133-239`
- Test: `sidecar/tests/test_live_transport.py`

**Interfaces:**
- Consumes: MCP tools with `ainvoke(payload)`.
- Produces bounded helpers:
  - `MCP_LOAD_TIMEOUT_SECONDS = 8`
  - `MCP_TOOL_TIMEOUT_SECONDS = 20`
  - `_call_mcp_tool(tool: object, payload: dict[str, object]) -> object`

- [ ] **Step 1: Write failing timeout test**

```python
import asyncio
from travel_planner_agent.live_transport import _call_mcp_tool


class HangingTool:
    name = "12306_query-tickets"

    async def ainvoke(self, payload):
        await asyncio.sleep(10)
        return [{"text": "{}"}]


async def test_call_mcp_tool_times_out(monkeypatch):
    monkeypatch.setattr("travel_planner_agent.live_transport.MCP_TOOL_TIMEOUT_SECONDS", 0.01)

    with pytest.raises(TimeoutError):
        await _call_mcp_tool(HangingTool(), {"from_station": "上海"})
```

- [ ] **Step 2: Run test and verify failure**

Run: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_live_transport.py::test_call_mcp_tool_times_out -v`

Expected: FAIL because `_call_mcp_tool` does not exist.

- [ ] **Step 3: Implement bounded MCP calls**

```python
MCP_LOAD_TIMEOUT_SECONDS = 8
MCP_TOOL_TIMEOUT_SECONDS = 20


async def _call_mcp_tool(tool: object, payload: dict[str, object]) -> object:
    return await asyncio.wait_for(tool.ainvoke(payload), timeout=MCP_TOOL_TIMEOUT_SECONDS)
```

Replace:

```python
ticket_result = await ticket_tool.ainvoke({...})
```

with:

```python
ticket_result = await _call_mcp_tool(ticket_tool, {...})
```

Replace price `ainvoke(...)` the same way.

Wrap tool loading:

```python
loaded_tools = await asyncio.wait_for(
    _load_12306_mcp_tools(config.mcp_12306_url),
    timeout=MCP_LOAD_TIMEOUT_SECONDS,
)
```

- [ ] **Step 4: Run tests and verify pass**

Run: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_live_transport.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/live_transport.py sidecar/tests/test_live_transport.py
git commit -m "fix: bound live transport MCP calls"
```

---

### Task 4: Make Agent Runtime Fail Explicitly Instead of Hanging Silently

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_runtime.py:999-1149`
- Test: `sidecar/tests/test_agent_runtime.py`

**Interfaces:**
- Consumes: `agent.invoke(payload, config=...)`.
- Produces: clearer `RuntimeError("Agent invocation failed during <phase>: ...")` messages.

- [ ] **Step 1: Write failing invoke-error test**

```python
def test_run_agent_with_repair_wraps_first_invoke_error():
    from travel_planner_agent.agent_runtime import run_agent_with_repair

    class FailingAgent:
        def invoke(self, payload, config=None):
            raise TimeoutError("model timed out")

    with pytest.raises(RuntimeError, match="Agent invocation failed during first_generation"):
        run_agent_with_repair(FailingAgent(), sample_request(), lambda stage, message: None)
```

- [ ] **Step 2: Run test and verify failure**

Run: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_runtime.py::test_run_agent_with_repair_wraps_first_invoke_error -v`

Expected: FAIL because the raw `TimeoutError` is not wrapped with phase context.

- [ ] **Step 3: Implement phase-aware invoke wrapper**

```python
def _invoke_agent(agent, message: str, thread_id: str, *, phase: str) -> object:
    try:
        return agent.invoke(
            {"messages": [{"role": "user", "content": message}]},
            config={"configurable": {"thread_id": thread_id}},
        )
    except Exception as exc:
        raise RuntimeError(f"Agent invocation failed during {phase}: {exc}") from exc
```

Update calls:

```python
first_output = _invoke_agent(agent, message, thread_id, phase="first_generation")
repaired_output = _invoke_agent(agent, repair_message, thread_id, phase="repair_generation")
```

- [ ] **Step 4: Run tests and verify pass**

Run: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_runtime.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/agent_runtime.py sidecar/tests/test_agent_runtime.py
git commit -m "fix: surface agent invocation failures"
```

---

### Task 5: Add End-to-End Sidecar Smoke Validation With Tool Diagnostics

**Files:**
- Modify: `sidecar/tests/protocol_smoke.py`
- Create: `sidecar/tests/test_sidecar_live_smoke.py`

**Interfaces:**
- Consumes: JSONL sidecar protocol.
- Produces: a smoke test that proves a request emits progress and then a terminal `result` or `error`.

- [ ] **Step 1: Write smoke test using fake generation**

```python
import json

from travel_planner_agent.stdio_server import handle_line
from travel_planner_agent.schemas import PlanReport


def test_sidecar_protocol_emits_tool_validation_before_result():
    request_line = json.dumps({
        "id": "smoke_tool_validation",
        "type": "generate_plan",
        "payload": {
            "departure_city": "上海",
            "destination_city": "杭州",
            "departure_date": "2026-08-10",
            "return_date": "2026-08-12",
            "outbound_departure_time_start": "08:00",
            "outbound_departure_time_end": "12:00",
            "return_departure_time_start": "14:00",
            "return_departure_time_end": "19:00",
            "budget_min": 1500,
            "budget_max": 3000,
        },
    })

    def fake_generate(request, progress):
        progress("tool_validation", "get_weather_context available for agent mounting.")
        return PlanReport.model_validate({
            "overview": {"destination": "杭州", "date_range": "2026-08-10 to 2026-08-12", "trip_days": 3, "budget_range": "1500-3000 CNY", "preference_fit": "relaxed"},
            "transport": [],
            "weather": {"mode": "unavailable", "summary": "unavailable", "packing_notes": []},
            "accommodations": [],
            "attractions": [],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": [],
        })

    events = [json.loads(line) for line in handle_line(request_line, fake_generate)]

    assert any(event["type"] == "progress" and event["stage"] == "tool_validation" for event in events)
    assert events[-1]["type"] == "result"
```

- [ ] **Step 2: Run smoke test**

Run: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_sidecar_live_smoke.py -v`

Expected: PASS after Task 2.

- [ ] **Step 3: Add manual live verification command**

Run from repo root:

```powershell
$env:PYTHONPATH='sidecar'
Get-Content sidecar\tests\fixtures\generate_plan.request.json |
  D:\anaconda\envs\langchain1.2\python.exe -m travel_planner_agent
```

Expected:
- At least one JSON line with `"stage":"tool_validation"`.
- A terminal JSON line with `"type":"result"` when the configured LLM works.
- A terminal JSON line with `"type":"error"` when the configured LLM rejects auth or provider calls.
- No command-level hang past the Rust 420-second timeout.

- [ ] **Step 4: Commit**

```bash
git add sidecar/tests/protocol_smoke.py sidecar/tests/test_sidecar_live_smoke.py
git commit -m "test: verify sidecar tool diagnostics"
```

---

## Verification Checklist

- [ ] `D:\anaconda\envs\langchain1.2\python.exe -c "from travel_planner_agent.config import load_service_config; print(load_service_config().as_dict())"` shows the updated model provider, base URL, and masked API key.
- [ ] `D:\anaconda\envs\langchain1.2\python.exe -c "import langchain_openai; print('langchain_openai ok')"` returns promptly.
- [ ] `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tool_mounting.py sidecar\tests\test_agent_factory.py sidecar\tests\test_live_transport.py sidecar\tests\test_agent_runtime.py sidecar\tests\test_orchestrator.py -v` passes.
- [ ] Manual JSONL sidecar run emits `tool_validation` progress for each candidate local and MCP tool.
- [ ] Manual JSONL sidecar run ends with `result` for the updated valid model configuration.

## Self-Review

- Spec coverage: The plan validates every candidate tool before agent mounting, bounds MCP calls, and verifies final sidecar response behavior.
- Placeholder scan: No task depends on unspecified code or future design.
- Type consistency: `filter_mountable_tools(...)`, `ToolValidationResult`, and `create_travel_butler_agent(..., progress=None)` are defined before later tasks consume them.
