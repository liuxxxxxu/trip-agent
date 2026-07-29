# Prefetched Evidence Hotel Reasons Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make pre-fetched live evidence valid for PlanReport verification, and make verified hotel reasons more human without allowing fabricated facts.

**Architecture:** Introduce a small evidence registry object that carries orchestrator-prefetched transport, hotel, weather, and guide evidence into `run_agent_with_repair_async`. Runtime validators will accept either Agent tool-call evidence or registry evidence. Hotel facts stay deterministic; an LLM rewrite pass only rewrites `AccommodationOption.reason` from those locked facts and falls back to deterministic copy if unavailable.

**Tech Stack:** Python 3, Pydantic models, LangChain/LangGraph agent output messages, pytest.

## Global Constraints

- Local fallback tools (`get_transport_context`, `rank_accommodation_candidates`, `retrieve_travel_guide_context`) must not be treated as live/realtime evidence.
- `realtime_verified=true` for transport requires successful 12306 evidence from Agent tool messages or prefetch evidence.
- `realtime_verified=true` for hotels requires successful hotel MCP evidence from Agent tool messages or prefetch evidence.
- Hotel reason text must not expose internal terms such as MCP, RAG, JSON, or "查价成功".
- Hotel reason text must mention at least one concrete hotel fact already present on the `AccommodationOption`.
- No new network dependency is introduced; reuse existing MCP prefetch and existing model config.

---

## File Structure

- Modify `sidecar/travel_planner_agent/agent_runtime.py`: define prefetched evidence types, thread evidence through validators, and keep existing Agent-message evidence behavior.
- Modify `sidecar/travel_planner_agent/agent_orchestrator.py`: build the evidence registry from prefetch tasks and call the hotel reason rewrite pass for verified hotels with weak/template reasons.
- Modify `sidecar/tests/test_agent_runtime.py`: cover prefetched live transport/hotel validation, and ensure local fallback evidence does not satisfy realtime verification.
- Modify `sidecar/tests/test_orchestrator.py`: cover evidence registry passing and hotel reason rewrite integration.

---

### Task 1: Add Prefetched Evidence Registry

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
- Test: `sidecar/tests/test_agent_runtime.py`

**Interfaces:**
- Produces: `PrefetchedEvidence(live_transport: list[object] = ..., live_hotels: list[object] = ...)`
- Produces: validator keyword parameter `prefetched_evidence: PrefetchedEvidence | None = None`

- [ ] **Step 1: Write failing tests for prefetched hotel and transport evidence**

Add tests that construct a `PlanReport` with `realtime_verified=True` hotel/transport options and no Agent tool messages, then pass matching `PrefetchedEvidence`.

```python
from travel_planner_agent.agent_runtime import PrefetchedEvidence

def test_live_transport_accepts_prefetched_verified_options_without_agent_tool_messages():
    request = sample_request()
    report = sample_report()
    report.transport[0].realtime_verified = True
    validate_live_transport_evidence(
        {"messages": []},
        request,
        report,
        prefetched_evidence=PrefetchedEvidence(live_transport=report.transport),
    )

def test_live_hotel_accepts_prefetched_verified_options_without_agent_tool_messages():
    request = sample_request()
    report = sample_report()
    report.accommodations[0].realtime_verified = True
    validate_live_hotel_evidence(
        {"messages": []},
        request,
        report,
        prefetched_evidence=PrefetchedEvidence(live_hotels=report.accommodations),
    )
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest sidecar/tests/test_agent_runtime.py::test_live_transport_accepts_prefetched_verified_options_without_agent_tool_messages sidecar/tests/test_agent_runtime.py::test_live_hotel_accepts_prefetched_verified_options_without_agent_tool_messages -v`

Expected: FAIL because `PrefetchedEvidence` and validator keyword parameters do not exist.

- [ ] **Step 3: Implement the evidence registry**

Add near existing dataclasses in `agent_runtime.py`:

```python
@dataclass(frozen=True)
class PrefetchedEvidence:
    live_transport: list[object] | None = None
    live_hotels: list[object] | None = None
```

Update validator signatures to accept `prefetched_evidence: PrefetchedEvidence | None = None`.

- [ ] **Step 4: Accept matching prefetched evidence before failing**

For transport, if Agent 12306 evidence is missing, accept only when each verified report option has a matching prefetched option with the same direction and train number and `realtime_verified=True`.

For hotels, if Agent hotel MCP evidence is missing, accept only when each verified report accommodation has a matching prefetched option with the same `hotel_id` or same normalized name, and `realtime_verified=True`.

- [ ] **Step 5: Run tests**

Run: `python -m pytest sidecar/tests/test_agent_runtime.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add sidecar/travel_planner_agent/agent_runtime.py sidecar/tests/test_agent_runtime.py
git commit -m "feat: validate prefetched live evidence"
```

---

### Task 2: Thread Prefetched Evidence Through Agent Runtime

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
- Modify: `sidecar/travel_planner_agent/agent_orchestrator.py`
- Test: `sidecar/tests/test_orchestrator.py`

**Interfaces:**
- Consumes: `PrefetchedEvidence`
- Produces: `_run_agent_for_generation(..., prefetched_evidence: PrefetchedEvidence | None = None) -> PlanReport`

- [ ] **Step 1: Write failing orchestrator test**

Patch `_run_agent_for_generation` and assert it receives live prefetch objects in `prefetched_evidence`.

```python
async def fake_run_agent(agent, request, progress, *, evidence_context, prefetched_evidence, deadline=None):
    captured["prefetched_evidence"] = prefetched_evidence
    return PlanReport.model_validate(valid_report_payload)
```

Assert:

```python
assert captured["prefetched_evidence"].live_transport == live_transport
assert captured["prefetched_evidence"].live_hotels == live_hotels
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest sidecar/tests/test_orchestrator.py::test_generate_plan_passes_prefetched_evidence_to_agent_runtime -v`

Expected: FAIL because `_run_agent_for_generation` does not accept or pass `prefetched_evidence`.

- [ ] **Step 3: Update function signatures**

In `agent_runtime.py`, update:

```python
async def run_agent_with_repair_async(..., prefetched_evidence: PrefetchedEvidence | None = None) -> PlanReport:
```

and pass it into all calls to `validate_live_transport_evidence`, `validate_live_hotel_evidence`, `_remove_unsupported_transport`, and `_downgrade_accommodations_to_non_realtime_guidance`.

In `agent_orchestrator.py`, create:

```python
prefetched_evidence = PrefetchedEvidence(
    live_transport=live_transport,
    live_hotels=live_hotels,
)
```

and pass it to `_run_agent_for_generation`.

- [ ] **Step 4: Run tests**

Run: `python -m pytest sidecar/tests/test_agent_runtime.py sidecar/tests/test_orchestrator.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/agent_runtime.py sidecar/travel_planner_agent/agent_orchestrator.py sidecar/tests/test_orchestrator.py
git commit -m "feat: pass prefetched evidence into agent validation"
```

---

### Task 3: Prevent Local Fallbacks From Satisfying Realtime Evidence

**Files:**
- Modify: `sidecar/tests/test_agent_runtime.py`
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`

**Interfaces:**
- Consumes: `PrefetchedEvidence`
- Produces: explicit behavior that `realtime_verified=False` prefetch entries never support realtime report claims.

- [ ] **Step 1: Write failing/guard tests**

Add tests where `PrefetchedEvidence.live_transport` or `live_hotels` contains matching names but `realtime_verified=False`.

```python
with pytest.raises(RuntimeError, match="realtime_verified"):
    validate_live_transport_evidence(
        {"messages": []},
        request,
        report,
        prefetched_evidence=PrefetchedEvidence(live_transport=fallback_transport),
    )
```

- [ ] **Step 2: Run tests**

Run: `python -m pytest sidecar/tests/test_agent_runtime.py::test_local_transport_fallback_does_not_satisfy_realtime_evidence sidecar/tests/test_agent_runtime.py::test_local_accommodation_fallback_does_not_satisfy_realtime_evidence -v`

Expected: PASS after Task 1 if implementation already checks `realtime_verified`; otherwise FAIL and fix.

- [ ] **Step 3: Tighten matching helpers if needed**

Ensure prefetched matching helpers require:

```python
getattr(candidate, "realtime_verified", False) is True
```

- [ ] **Step 4: Commit**

```bash
git add sidecar/travel_planner_agent/agent_runtime.py sidecar/tests/test_agent_runtime.py
git commit -m "test: reject local fallback as realtime evidence"
```

---

### Task 4: Use the Hotel Reason Rewrite Agent for Weak Verified Reasons

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_orchestrator.py`
- Test: `sidecar/tests/test_orchestrator.py`

**Interfaces:**
- Consumes: `_rewrite_hotel_reasons_with_agent_async(accommodations, request, config, *, baidu_hotel_context, lodging_guide_context, deadline=None) -> bool`
- Produces: verified hotel reasons rewritten before deterministic fallback cleanup.

- [ ] **Step 1: Write failing integration test**

Patch `_rewrite_hotel_reasons_with_agent_async` to replace a stock hotel reason and assert it is called when a verified hotel has template-like text.

```python
async def fake_rewrite(accommodations, request, config, *, baidu_hotel_context, lodging_guide_context, deadline=None):
    accommodations[0].reason = f"{accommodations[0].location_note} 附近餐饮选择更从容，适合把晚间安排留得松一点。"
    return True
```

Assert returned report contains the rewritten reason.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest sidecar/tests/test_orchestrator.py::test_generate_plan_rewrites_stock_verified_hotel_reasons_with_agent -v`

Expected: FAIL because the rewrite agent is not called for Agent-returned stock reasons.

- [ ] **Step 3: Call rewrite agent before deterministic fallback**

After `_fallback_apply_weather(report, live_weather)`, add:

```python
if any(
    option.realtime_verified and _hotel_reason_reads_like_stock_template(option.reason)
    for option in report.accommodations
):
    rewritten = await _rewrite_hotel_reasons_with_agent_async(
        report.accommodations,
        request,
        config,
        baidu_hotel_context=baidu_hotel_context,
        lodging_guide_context=lodging_guide_context,
        deadline=deadline,
    )
    if not rewritten:
        _rewrite_stock_hotel_reasons(
            report.accommodations,
            destination_city=request.destination_city,
            baidu_hotel_context=baidu_hotel_context,
            lodging_guide_context=lodging_guide_context,
        )
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest sidecar/tests/test_orchestrator.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/agent_orchestrator.py sidecar/tests/test_orchestrator.py
git commit -m "feat: rewrite verified hotel reasons from evidence"
```

---

### Task 5: Strengthen Hotel Reason Quality Validation

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
- Test: `sidecar/tests/test_agent_runtime.py`

**Interfaces:**
- Consumes: `validate_hotel_reasons(agent_output, request, report, ...)`
- Produces: stricter rejection of generic but non-stock hotel reasons.

- [ ] **Step 1: Add tests for generic reason copy**

Add examples that do not contain the existing exact stock phrases but still fail because they mention no concrete hotel fact.

```python
report.accommodations[0].reason = "这家适合做城市住宿落点，后续可以结合路线灵活安排。"
with pytest.raises(RuntimeError, match="reason does not mention hotel evidence"):
    validate_hotel_reasons({}, sample_request(), report)
```

- [ ] **Step 2: Run test**

Run: `python -m pytest sidecar/tests/test_agent_runtime.py::test_validate_hotel_reasons_rejects_generic_fact_free_reason -v`

Expected: FAIL if current validation only catches exact stock phrases.

- [ ] **Step 3: Implement generic fact-free rejection**

Keep `_hotel_reason_mentions_any_fact()` as the core rule for verified hotels. Add generic phrase markers only if the fact rule does not catch enough cases.

- [ ] **Step 4: Run full runtime tests**

Run: `python -m pytest sidecar/tests/test_agent_runtime.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/agent_runtime.py sidecar/tests/test_agent_runtime.py
git commit -m "test: require hotel reasons to cite concrete facts"
```

---

### Task 6: End-to-End Verification

**Files:**
- No new files.

**Interfaces:**
- Consumes all previous tasks.
- Produces verified behavior across runtime, orchestrator, and schema boundaries.

- [ ] **Step 1: Run Python tests**

Run: `python -m pytest sidecar/tests -v`

Expected: PASS.

- [ ] **Step 2: Run frontend/Rust checks only if touched by the branch**

If no frontend or Rust files changed, skip this step and note it in the final report.

- [ ] **Step 3: Inspect diff**

Run: `git diff -- sidecar/travel_planner_agent/agent_runtime.py sidecar/travel_planner_agent/agent_orchestrator.py sidecar/tests/test_agent_runtime.py sidecar/tests/test_orchestrator.py`

Expected: Diff only contains prefetched evidence validation, hotel reason rewrite wiring, and tests.

- [ ] **Step 4: Commit plan file**

```bash
git add docs/superpowers/plans/2026-07-27-prefetched-evidence-hotel-reasons.md
git commit -m "docs: plan prefetched evidence hotel reasons"
```

---

## Self-Review

- Spec coverage: The plan covers the contradiction between prefetched evidence and Agent tool-message validation, preserves non-realtime behavior for local fallback tools, and adds a controlled path for more human hotel recommendations.
- Placeholder scan: No TBD/TODO placeholders are used.
- Type consistency: `PrefetchedEvidence` and `prefetched_evidence` are consistently named across runtime and orchestrator tasks.
