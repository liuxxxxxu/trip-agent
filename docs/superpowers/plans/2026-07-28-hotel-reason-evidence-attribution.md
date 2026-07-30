# Hotel Reason Evidence Attribution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Allow hotel recommendation reasons to be naturally rewritten while still proving that each realtime hotel reason is grounded in verified hotel evidence.

**Architecture:** Replace the current substring-only hotel reason check with deterministic evidence attribution. Each realtime accommodation must reference at least one stable evidence token derived from its verified fields, and the validator will accept either an explicit token in `evidence_refs` or the existing raw-fact substring path during migration.

**Tech Stack:** Python 3, Pydantic models in `sidecar/travel_planner_agent/schemas.py`, runtime validation in `sidecar/travel_planner_agent/agent_runtime.py`, pytest tests under `sidecar/tests`.

## Global Constraints

- Do not use LLM or embedding similarity inside validation; validation must stay deterministic and unit-testable.
- Keep existing `PlanReport` compatibility during migration: reports without `evidence_refs` can still pass if the reason contains a raw fact substring.
- Do not loosen hotel identity or detail evidence checks in `validate_live_hotel_evidence`.
- Frontend/Rust schema updates are required if `AccommodationOption` gains a new serialized field.
- Repair prompt must teach the Agent how to satisfy attribution without exposing internal MCP/RAG/tooling language to users.

---

## File Structure

- Modify `sidecar/travel_planner_agent/schemas.py`: add `evidence_refs: list[str] = Field(default_factory=list)` to `AccommodationOption`.
- Modify `sidecar/travel_planner_agent/agent_runtime.py`: add helper functions for stable hotel evidence refs and update `validate_hotel_reasons`.
- Modify `sidecar/travel_planner_agent/agent_factory.py`: update the system prompt to ask for user-facing prose plus evidence refs.
- Modify `apps/desktop/src/types.ts`: add `evidence_refs?: string[]` to the frontend `AccommodationOption` type.
- Modify `apps/desktop/src-tauri/src/schema.rs`: add `evidence_refs: Vec<String>` with serde default to Rust schema.
- Modify `sidecar/tests/test_schemas.py`: verify schema defaults and parsing.
- Modify `sidecar/tests/test_agent_runtime.py`: verify rewritten reasons pass when evidence refs are valid and fail when refs are invented.
- Modify relevant Rust/frontend tests only if existing schema compilation or serialization tests require fixture updates.

---

### Task 1: Add Accommodation Evidence Refs To Schemas

**Files:**
- Modify: `sidecar/travel_planner_agent/schemas.py`
- Modify: `sidecar/tests/test_schemas.py`
- Modify: `apps/desktop/src/types.ts`
- Modify: `apps/desktop/src-tauri/src/schema.rs`

**Interfaces:**
- Consumes: existing `AccommodationOption`
- Produces: `AccommodationOption.evidence_refs: list[str]`

- [ ] **Step 1: Add failing Python schema test**

Append to `sidecar/tests/test_schemas.py`:

```python
def test_accommodation_option_defaults_evidence_refs():
    option = AccommodationOption(name="Hotel A", reason="Close to the station")

    assert option.evidence_refs == []


def test_accommodation_option_accepts_evidence_refs():
    option = AccommodationOption.model_validate(
        {
            "name": "Hotel A",
            "reason": "Near the station and has refundable rooms.",
            "realtime_verified": True,
            "location_note": "Hangzhou East Railway Station west square",
            "price_summary": "CNY 420 per night",
            "evidence_refs": ["hotel.location", "hotel.price"],
        }
    )

    assert option.evidence_refs == ["hotel.location", "hotel.price"]
```

- [ ] **Step 2: Run schema tests and verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_schemas.py::test_accommodation_option_defaults_evidence_refs sidecar/tests/test_schemas.py::test_accommodation_option_accepts_evidence_refs -q --basetemp sidecar/.pytest-tmp
```

Expected: FAIL because `AccommodationOption` has no `evidence_refs` field.

- [ ] **Step 3: Add Python schema field**

In `sidecar/travel_planner_agent/schemas.py`, change `AccommodationOption` to:

```python
class AccommodationOption(BaseModel):
    name: str
    reason: str
    location_note: str = ""
    realtime_verified: bool = False
    hotel_id: str = ""
    price_summary: str = ""
    room_summary: str = ""
    cancellation_note: str = ""
    evidence_refs: list[str] = Field(default_factory=list)
```

- [ ] **Step 4: Update frontend TypeScript type**

In `apps/desktop/src/types.ts`, add this field to the accommodation option interface:

```ts
evidence_refs?: string[]
```

- [ ] **Step 5: Update Rust schema**

In `apps/desktop/src-tauri/src/schema.rs`, add this field to the accommodation option struct:

```rust
#[serde(default)]
pub evidence_refs: Vec<String>,
```

- [ ] **Step 6: Run schema verification**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_schemas.py -q --basetemp sidecar/.pytest-tmp
cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml schema
```

Expected: PASS.

- [ ] **Step 7: Commit**

```powershell
git add sidecar/travel_planner_agent/schemas.py sidecar/tests/test_schemas.py apps/desktop/src/types.ts apps/desktop/src-tauri/src/schema.rs
git commit -m "feat: add hotel evidence references"
```

---

### Task 2: Validate Hotel Reasons By Evidence Refs

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
- Modify: `sidecar/tests/test_agent_runtime.py`

**Interfaces:**
- Consumes: `AccommodationOption.evidence_refs: list[str]`
- Produces: `_hotel_evidence_ref_values(accommodation) -> dict[str, str]`
- Produces: `_hotel_reason_has_valid_evidence_ref(accommodation) -> bool`

- [ ] **Step 1: Add failing tests for rewritten reasons**

Append to `sidecar/tests/test_agent_runtime.py`:

```python
def test_validate_hotel_reasons_accepts_rewritten_reason_with_valid_evidence_ref():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="Hotel A",
            reason="This works well for arrival day because it keeps the stay close to the rail hub while leaving budget room for meals.",
            realtime_verified=True,
            location_note="Hangzhou East Railway Station west square",
            price_summary="CNY 420 per night",
            room_summary="Deluxe king room",
            cancellation_note="Free cancellation before 18:00",
            evidence_refs=["hotel.location"],
        )
    ]

    validate_hotel_reasons({}, sample_request(), report)


def test_validate_hotel_reasons_rejects_invented_evidence_ref():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="Hotel A",
            reason="This works well for arrival day because it keeps the stay close to the rail hub.",
            realtime_verified=True,
            location_note="Hangzhou East Railway Station west square",
            price_summary="CNY 420 per night",
            evidence_refs=["hotel.pool"],
        )
    ]

    with pytest.raises(RuntimeError, match="invalid hotel evidence refs"):
        validate_hotel_reasons({}, sample_request(), report)
```

- [ ] **Step 2: Run tests and verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_agent_runtime.py::test_validate_hotel_reasons_accepts_rewritten_reason_with_valid_evidence_ref sidecar/tests/test_agent_runtime.py::test_validate_hotel_reasons_rejects_invented_evidence_ref -q --basetemp sidecar/.pytest-tmp
```

Expected: FAIL because `evidence_refs` is not used by `validate_hotel_reasons`.

- [ ] **Step 3: Add deterministic evidence ref helpers**

Add near `_hotel_reason_mentions_any_fact` in `sidecar/travel_planner_agent/agent_runtime.py`:

```python
def _hotel_evidence_ref_values(accommodation) -> dict[str, str]:
    refs = {
        "hotel.location": accommodation.location_note,
        "hotel.price": accommodation.price_summary,
        "hotel.room": accommodation.room_summary,
        "hotel.cancellation": accommodation.cancellation_note,
    }
    return {
        key: value.strip()
        for key, value in refs.items()
        if isinstance(value, str) and value.strip()
    }


def _hotel_reason_has_valid_evidence_ref(accommodation) -> bool:
    refs = getattr(accommodation, "evidence_refs", [])
    if not refs:
        return False
    valid_refs = set(_hotel_evidence_ref_values(accommodation))
    return bool(valid_refs) and all(ref in valid_refs for ref in refs)
```

- [ ] **Step 4: Update reason validation**

Replace the realtime evidence check in `validate_hotel_reasons` with:

```python
        if accommodation.realtime_verified and not (
            _hotel_reason_has_valid_evidence_ref(accommodation)
            or _hotel_reason_mentions_any_fact(accommodation)
        ):
            errors.append(f"{name}: reason does not cite hotel evidence")
        invalid_refs = [
            ref
            for ref in getattr(accommodation, "evidence_refs", [])
            if ref not in _hotel_evidence_ref_values(accommodation)
        ]
        if invalid_refs:
            errors.append(
                f"{name}: invalid hotel evidence refs: " + ", ".join(invalid_refs)
            )
```

Keep the raw substring path as a migration fallback.

- [ ] **Step 5: Run targeted runtime tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_agent_runtime.py::test_validate_hotel_reasons_accepts_rewritten_reason_with_valid_evidence_ref sidecar/tests/test_agent_runtime.py::test_validate_hotel_reasons_rejects_invented_evidence_ref -q --basetemp sidecar/.pytest-tmp
```

Expected: PASS.

- [ ] **Step 6: Run hotel reason regression tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_agent_runtime.py -q --basetemp sidecar/.pytest-tmp
```

Expected: PASS.

- [ ] **Step 7: Commit**

```powershell
git add sidecar/travel_planner_agent/agent_runtime.py sidecar/tests/test_agent_runtime.py
git commit -m "feat: validate hotel reasons by evidence refs"
```

---

### Task 3: Teach Agent To Emit Evidence Refs

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_factory.py`
- Modify: `sidecar/tests/test_agent_factory.py`

**Interfaces:**
- Consumes: `AccommodationOption.evidence_refs`
- Produces: system prompt instructions for `hotel.location`, `hotel.price`, `hotel.room`, `hotel.cancellation`

- [ ] **Step 1: Add failing prompt test**

Append to `sidecar/tests/test_agent_factory.py`:

```python
def test_travel_butler_prompt_mentions_hotel_evidence_refs():
    assert "evidence_refs" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "hotel.location" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "hotel.price" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "hotel.room" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "hotel.cancellation" in TRAVEL_BUTLER_SYSTEM_PROMPT
```

If `TRAVEL_BUTLER_SYSTEM_PROMPT` is not imported in the test file, add:

```python
from travel_planner_agent.agent_factory import TRAVEL_BUTLER_SYSTEM_PROMPT
```

- [ ] **Step 2: Run prompt test and verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_agent_factory.py::test_travel_butler_prompt_mentions_hotel_evidence_refs -q --basetemp sidecar/.pytest-tmp
```

Expected: FAIL because prompt does not mention `evidence_refs`.

- [ ] **Step 3: Update agent prompt**

Add this requirement to the hotel section of `TRAVEL_BUTLER_SYSTEM_PROMPT`:

```text
- accommodations may use natural, user-facing rewritten prose in reason, but every realtime_verified=true hotel must include evidence_refs with at least one of: hotel.location, hotel.price, hotel.room, hotel.cancellation. Only include a ref when the corresponding field is populated from verified hotel evidence. Do not mention evidence_refs, MCP, RAG, JSON, payload, or tool names in the user-facing reason.
```

- [ ] **Step 4: Run prompt test**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_agent_factory.py::test_travel_butler_prompt_mentions_hotel_evidence_refs -q --basetemp sidecar/.pytest-tmp
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add sidecar/travel_planner_agent/agent_factory.py sidecar/tests/test_agent_factory.py
git commit -m "docs: instruct agent to cite hotel evidence refs"
```

---

### Task 4: Verify End-To-End Repair Behavior

**Files:**
- Modify: `sidecar/tests/test_agent_runtime.py`

**Interfaces:**
- Consumes: `run_agent_with_repair_async(...)`
- Produces: regression coverage that rewritten hotel reasons with valid refs do not trigger repair

- [ ] **Step 1: Add no-repair test for valid rewritten reason**

Append to `sidecar/tests/test_agent_runtime.py`:

```python
async def test_run_agent_with_repair_accepts_rewritten_hotel_reason_with_evidence_ref():
    calls = []
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="Hotel A",
            reason="A practical arrival-day base because it keeps the stay close to the rail hub while preserving budget flexibility.",
            realtime_verified=True,
            location_note="Hangzhou East Railway Station west square",
            price_summary="CNY 420 per night",
            room_summary="Deluxe king room",
            cancellation_note="Free cancellation before 18:00",
            evidence_refs=["hotel.location"],
        )
    ]

    class FakeAgent:
        async def ainvoke(self, payload, config=None):
            calls.append((payload, config))
            return {
                "structured_response": report,
                "messages": [],
            }

    returned = await run_agent_with_repair_async(
        FakeAgent(),
        sample_request(),
        lambda stage, message: None,
        prefetched_evidence=PrefetchedEvidence(live_hotels=report.accommodations),
    )

    assert returned == report
    assert len(calls) == 1
```

- [ ] **Step 2: Run end-to-end test**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_agent_runtime.py::test_run_agent_with_repair_accepts_rewritten_hotel_reason_with_evidence_ref -q --basetemp sidecar/.pytest-tmp
```

Expected: PASS.

- [ ] **Step 3: Run focused full verification**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_schemas.py sidecar/tests/test_agent_runtime.py sidecar/tests/test_agent_factory.py -q --basetemp sidecar/.pytest-tmp
cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml schema
```

Expected: PASS.

- [ ] **Step 4: Commit**

```powershell
git add sidecar/tests/test_agent_runtime.py
git commit -m "test: cover hotel reason evidence refs in repair flow"
```

---

## Self-Review

**Spec coverage:** The plan fixes the substring false negative by adding deterministic `evidence_refs`, keeps the old substring path for compatibility, updates Python/Rust/TypeScript schemas, teaches the Agent to emit refs, and verifies repair behavior.

**Placeholder scan:** No placeholders remain. Each task has concrete files, code snippets, commands, expected outcomes, and commit commands.

**Type consistency:** `evidence_refs` is consistently named across Python, TypeScript, and Rust. Helper signatures in Task 2 match the validation call sites.
