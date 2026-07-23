# Travel Report Recommendation Detail Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove placeholder preference wording, ensure hotel output targets six detailed items, and make attraction recommendations show concrete location and reasons without changing the protocol schema.

**Architecture:** Tighten the agent prompt so the model is told exactly how to phrase empty-preference summaries and how much detail to include in hotel and attraction recommendations. Then add a lightweight deterministic normalization pass in the sidecar after `PlanReport` extraction/validation to trim hotel lists, replace placeholder text, and leave evidence-backed fields intact. The desktop UI keeps the existing schema and just renders the fields more explicitly.

**Tech Stack:** Python (`pydantic`, `pytest`), Vue 3, Vitest, Tauri desktop app, existing `PlanReport` protocol.

## Global Constraints

- The implementation must stay within the existing `PlanReport`, `AccommodationOption`, and `Recommendation` fields.
- No schema change expected.
- No new schema fields.
- Rebuilding the hotel or attraction retrieval pipeline.
- Introducing a separate hotel ranking model.
- Changing the desktop report layout beyond what is needed to surface the existing fields.
- Inventing hotel facts when the runtime does not have supporting evidence.

---

## File Map

- `sidecar/travel_planner_agent/agent_factory.py`: prompt rules for neutral empty-preference text, six-hotel target, and attraction specificity.
- `sidecar/travel_planner_agent/agent_runtime.py`: post-processing helper that normalizes `PlanReport` fields before returning them.
- `sidecar/tests/test_agent_factory.py`: prompt assertions for the new generation rules.
- `sidecar/tests/test_agent_runtime.py`: unit tests for request text shaping and report normalization.
- `apps/desktop/src/components/report/AccommodationCards.vue`: hotel card rendering for all existing detail fields.
- `apps/desktop/src/components/report/RecommendationList.vue`: attraction card rendering for location note plus reason.
- `apps/desktop/src/components/PlanReportView.test.ts`: regression coverage for hotel count and attraction detail display.

### Task 1: Tighten the agent prompt and request text

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_factory.py`
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
- Modify: `sidecar/tests/test_agent_factory.py`
- Modify: `sidecar/tests/test_agent_runtime.py`

**Interfaces:**
- Consumes: `TRAVEL_BUTLER_SYSTEM_PROMPT`, `build_agent_user_message(request)`, `PlanRequest`
- Produces: prompt lines that require neutral Chinese empty-preference summaries, six-hotel targeting, and attraction `location_note` + `reason`

- [ ] **Step 1: Write the failing tests**

Add these assertions:

```python
def test_system_prompt_mentions_neutral_empty_preference_summary():
    assert "neutral Chinese summary" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "Do not mention missing preferences" in TRAVEL_BUTLER_SYSTEM_PROMPT

def test_system_prompt_targets_six_hotel_items_and_attraction_detail():
    assert "target six accommodation items" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "location_note" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "reason" in TRAVEL_BUTLER_SYSTEM_PROMPT

def test_build_agent_user_message_adds_empty_preference_instruction():
    request = sample_request()
    request.preference_tags = []
    message = build_agent_user_message(request)
    assert "preference_instruction" in message
    assert "neutral Chinese summary" in message
```

- [ ] **Step 2: Run the focused tests to verify they fail**

Run:

```bash
python -m pytest sidecar/tests/test_agent_factory.py::test_system_prompt_mentions_neutral_empty_preference_summary sidecar/tests/test_agent_factory.py::test_system_prompt_targets_six_hotel_items_and_attraction_detail sidecar/tests/test_agent_runtime.py::test_build_agent_user_message_adds_empty_preference_instruction -v
```

Expected: FAIL because the prompt and request text do not yet contain the new rules.

- [ ] **Step 3: Implement the minimal prompt and request-text changes**

Update `TRAVEL_BUTLER_SYSTEM_PROMPT` so it explicitly says:

```python
TRAVEL_BUTLER_SYSTEM_PROMPT = """# Role
You are a practical, evidence-aware travel planning agent. Return only a complete JSON object that can be validated as PlanReport.

# Preference Rules
- When preference tags are empty, write a neutral Chinese summary.
- Do not mention missing preferences.
- Do not output English placeholder text.

# Hotel Rules
- Target six accommodation items when the source evidence allows it.
- Use name, location_note, price_summary, room_summary, cancellation_note, and reason when available.
- Do not invent hotel facts.

# Attraction Rules
- Every attraction should include location_note and reason.
"""
```

Update `build_agent_user_message(request)` so empty preferences add a neutral instruction line instead of implying a missing-value placeholder:

```python
def build_agent_user_message(request: PlanRequest) -> str:
    preferences = ", ".join(request.preference_tags) if request.preference_tags else "none"
    preference_instruction = (
        "preference_instruction: write a neutral Chinese summary; do not mention missing preferences"
        if not request.preference_tags
        else "preference_instruction: use the provided preference tags naturally"
    )
    freeform = request.freeform_requirements.strip() or "none"
    return "\n".join(
        [
            "Generate a one-shot structured travel plan for this PlanRequest.",
            f"departure_city: {request.departure_city}",
            f"destination_city: {request.destination_city}",
            f"departure_date: {request.departure_date}",
            f"return_date: {request.return_date}",
            f"outbound_departure_time_start: {request.outbound_departure_time_start}",
            f"outbound_departure_time_end: {request.outbound_departure_time_end}",
            f"return_departure_time_start: {request.return_departure_time_start}",
            f"return_departure_time_end: {request.return_departure_time_end}",
            f"budget_min: {request.budget_min}",
            f"budget_max: {request.budget_max}",
            f"preference_tags: {preferences}",
            preference_instruction,
            f"freeform_requirements: {freeform}",
        ]
    )
```

- [ ] **Step 4: Run the focused tests again**

Run:

```bash
python -m pytest sidecar/tests/test_agent_factory.py::test_system_prompt_mentions_neutral_empty_preference_summary sidecar/tests/test_agent_factory.py::test_system_prompt_targets_six_hotel_items_and_attraction_detail sidecar/tests/test_agent_runtime.py::test_build_agent_user_message_adds_empty_preference_instruction -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/agent_factory.py sidecar/travel_planner_agent/agent_runtime.py sidecar/tests/test_agent_factory.py sidecar/tests/test_agent_runtime.py
git commit -m "feat: tighten travel report generation rules"
```

### Task 2: Add deterministic report normalization

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
- Modify: `sidecar/tests/test_agent_runtime.py`
- Modify import list in `sidecar/tests/test_agent_runtime.py` to include `Recommendation`

**Interfaces:**
- Consumes: `PlanReport`, `PlanRequest`, `run_agent_with_repair(...)`
- Produces: a helper such as `normalize_plan_report_for_display(report, request)` that returns the same `PlanReport` object with neutralized preference text, trimmed hotels, and placeholder cleanup

- [ ] **Step 1: Write the failing tests**

Add tests that pin the exact behavior:

```python
def test_normalize_plan_report_replaces_placeholder_preference_text():
    request = sample_request()
    request.preference_tags = []
    report = sample_report()
    report.overview.preference_fit = "No specific preferences; general leisure trip"
    normalized = normalize_plan_report_for_display(report, request)
    assert normalized.overview.preference_fit == "按常规休闲节奏安排行程，兼顾交通便利与游览舒适度"

def test_normalize_plan_report_trims_hotels_to_six_and_keeps_order():
    request = sample_request()
    request.preference_tags = ["轻松"]
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name=f"酒店{index}",
            reason=f"理由{index}",
            location_note=f"区域{index}",
            price_summary=f"约 {600 + index} 元/晚",
            room_summary=f"标准间{index}",
            cancellation_note=f"规则{index}",
        )
        for index in range(7)
    ]
    normalized = normalize_plan_report_for_display(report, request)
    assert len(normalized.accommodations) == 6
    assert normalized.accommodations[0].name == "酒店0"
    assert normalized.accommodations[5].name == "酒店5"

def test_normalize_plan_report_leaves_attraction_location_and_reason_intact():
    request = sample_request()
    request.preference_tags = ["历史文化"]
    report = sample_report()
    report.attractions = [
        Recommendation(name="断桥", reason="适合从容游览", location_note="断桥", realtime_verified=True)
    ]
    normalized = normalize_plan_report_for_display(report, request)
    assert normalized.attractions[0].location_note == "断桥"
    assert normalized.attractions[0].reason == "适合从容游览"
```

- [ ] **Step 2: Run the focused tests to verify they fail**

Run:

```bash
python -m pytest sidecar/tests/test_agent_runtime.py::test_normalize_plan_report_replaces_placeholder_preference_text sidecar/tests/test_agent_runtime.py::test_normalize_plan_report_trims_hotels_to_six_and_keeps_order sidecar/tests/test_agent_runtime.py::test_normalize_plan_report_leaves_attraction_location_and_reason_intact -v
```

Expected: FAIL because the normalization helper does not exist yet.

- [ ] **Step 3: Implement the normalization helper and call it before every successful return**

Add a focused helper in `agent_runtime.py`:

```python
DEFAULT_EMPTY_PREFERENCE_FIT = "按常规休闲节奏安排行程，兼顾交通便利与游览舒适度"
PLACEHOLDER_PHRASES = (
    "No specific preferences; general leisure trip",
    "general leisure trip",
)

def normalize_plan_report_for_display(report: PlanReport, request: PlanRequest) -> PlanReport:
    if not request.preference_tags:
        preference_fit = report.overview.preference_fit.strip()
        if not preference_fit or any(phrase in preference_fit for phrase in PLACEHOLDER_PHRASES):
            report.overview.preference_fit = DEFAULT_EMPTY_PREFERENCE_FIT

    report.accommodations = report.accommodations[:6]

    for accommodation in report.accommodations:
        accommodation.location_note = _normalize_display_text(accommodation.location_note)
        accommodation.reason = _normalize_display_text(accommodation.reason)
        accommodation.price_summary = _normalize_display_text(accommodation.price_summary)
        accommodation.room_summary = _normalize_display_text(accommodation.room_summary)
        accommodation.cancellation_note = _normalize_display_text(accommodation.cancellation_note)

    for attraction in report.attractions:
        attraction.location_note = _normalize_display_text(attraction.location_note)
        attraction.reason = _normalize_display_text(attraction.reason)

    return report

def _normalize_display_text(value: str) -> str:
    text = value.strip()
    for phrase in PLACEHOLDER_PHRASES:
        text = text.replace(phrase, "")
    return " ".join(text.split())
```

Then call it in `run_agent_with_repair()` right after `extract_plan_report(...)` and validation, before each return.

- [ ] **Step 4: Run the focused tests again**

Run:

```bash
python -m pytest sidecar/tests/test_agent_runtime.py::test_normalize_plan_report_replaces_placeholder_preference_text sidecar/tests/test_agent_runtime.py::test_normalize_plan_report_trims_hotels_to_six_and_keeps_order sidecar/tests/test_agent_runtime.py::test_normalize_plan_report_leaves_attraction_location_and_reason_intact -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/agent_runtime.py sidecar/tests/test_agent_runtime.py
git commit -m "feat: normalize travel report display fields"
```

### Task 3: Make the desktop show the existing hotel and attraction details clearly

**Files:**
- Modify: `apps/desktop/src/components/report/AccommodationCards.vue`
- Modify: `apps/desktop/src/components/report/RecommendationList.vue`
- Modify: `apps/desktop/src/components/PlanReportView.test.ts`

**Interfaces:**
- Consumes: `AccommodationOption[]`, `Recommendation[]`
- Produces: visible hotel cards and attraction cards that always surface `location_note` and `reason` when present

- [ ] **Step 1: Write the failing frontend tests**

Add a hotel and attraction detail regression:

```ts
test("hotel page renders detail fields for the first six accommodations", async () => {
  const accommodations = Array.from({ length: 7 }, (_, index) => ({
    ...completeReport.accommodations[0],
    name: `酒店${index}`,
    location_note: `区域${index}`,
    price_summary: `约 ${600 + index} 元/晚`,
    room_summary: `标准间${index}`,
    cancellation_note: `规则${index}`,
    reason: `理由${index}`,
  }));
  const wrapper = mount(PlanReportView, { props: { report: { ...completeReport, accommodations } } });
  await wrapper.get('[data-testid="report-nav-hotels"]').trigger("click");
  expect(wrapper.findAll('[data-testid="hotel-card"]').length).toBe(6);
  expect(wrapper.text()).toContain("区域0");
  expect(wrapper.text()).toContain("理由0");
  expect(wrapper.text()).toContain("约 600 元/晚");
});

test("attraction page shows location note and reason", async () => {
  const wrapper = mount(PlanReportView, { props: { report: completeReport } });
  await wrapper.get('[data-testid="report-nav-attractions"]').trigger("click");
  expect(wrapper.text()).toContain("断桥");
  expect(wrapper.text()).toContain("适合从容游览");
});
```

- [ ] **Step 2: Run the focused test to verify it fails**

Run:

```bash
npm --workspace @travel-planner-agent/desktop run test -- apps/desktop/src/components/PlanReportView.test.ts
```

Expected: FAIL because the new assertions are not yet satisfied.

- [ ] **Step 3: Update the Vue components to render the existing fields plainly**

In `AccommodationCards.vue`, keep the six-item slice and render a small definition list that always shows the hotel’s `location_note`, `price_summary`, `room_summary`, `cancellation_note`, and `reason` when present:

```vue
<article class="decision-card" data-testid="hotel-card">
  <h3>{{ item.name }}</h3>
  <dl v-if="item.location_note || item.price_summary || item.room_summary || item.cancellation_note || item.reason" class="hotel-meta">
    <div v-if="item.location_note"><dt>位置</dt><dd>{{ item.location_note }}</dd></div>
    <div v-if="item.price_summary"><dt>价格</dt><dd>{{ item.price_summary }}</dd></div>
    <div v-if="item.room_summary"><dt>房型</dt><dd>{{ item.room_summary }}</dd></div>
    <div v-if="item.cancellation_note"><dt>退改</dt><dd>{{ item.cancellation_note }}</dd></div>
    <div v-if="item.reason"><dt>推荐理由</dt><dd>{{ item.reason }}</dd></div>
  </dl>
</article>
```

In `RecommendationList.vue`, keep the list compact and make sure both the location note and reason are shown:

```vue
<article class="recommendation-list__item">
  <h3>{{ item.name }}</h3>
  <p v-if="item.location_note">位置：{{ item.location_note }}</p>
  <p>{{ item.reason }}</p>
</article>
```

- [ ] **Step 4: Run the focused test again**

Run:

```bash
npm --workspace @travel-planner-agent/desktop run test -- apps/desktop/src/components/PlanReportView.test.ts
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add apps/desktop/src/components/report/AccommodationCards.vue apps/desktop/src/components/report/RecommendationList.vue apps/desktop/src/components/PlanReportView.test.ts
git commit -m "feat: show detailed hotel and attraction recommendations"
```

### Task 4: Run the full verification sweep

**Files:**
- No code changes expected

**Interfaces:**
- Consumes: the updated backend prompt, normalization helper, and frontend rendering
- Produces: verified behavior across Python and desktop tests

- [ ] **Step 1: Run the Python test slice**

Run:

```bash
python -m pytest sidecar/tests/test_agent_factory.py sidecar/tests/test_agent_runtime.py -q
```

Expected: PASS.

- [ ] **Step 2: Run the desktop component tests**

Run:

```bash
npm --workspace @travel-planner-agent/desktop run test
```

Expected: PASS.

- [ ] **Step 3: Run the repo-level regression set if time allows**

Run:

```bash
npm run test:python && npm run test:frontend && npm run test:rust && npm run test:smoke
```

Expected: PASS.

- [ ] **Step 4: Confirm no uncommitted code changes remain except intended work**

Run:

```bash
git status --short
```

Expected: only the planned commit history or a clean working tree.
