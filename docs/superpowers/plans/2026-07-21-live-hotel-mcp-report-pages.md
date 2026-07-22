# Live Hotel MCP Report Pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add real-time hotel search/detail data through a project-owned HTTP MCP URL and change the right-side report from one long scroll into focused report pages.

**Architecture:** The Python sidecar owns hotel MCP connection, agent tool loading, prompt rules, and the `AccommodationOption` schema. Rust and TypeScript mirror the new report contract for protocol parsing, history, markdown export, and UI rendering. `PlanReportView.vue` owns report-local page state so the app-level Planning, History, and Settings tabs stay unchanged.

**Tech Stack:** Python 3, LangChain, `langchain-mcp-adapters`, Pydantic, pytest, Rust/Tauri, serde, Vue 3, TypeScript, Vitest, Vue Test Utils, lucide-vue-next.

## Global Constraints

- Add `MCP_HOTEL_URL`; do not assume Codex's own `hotel` MCP configuration is available to the application.
- Use HTTP MCP with `MultiServerMCPClient` and `tool_name_prefix=True`.
- Search hotel candidates first, then fetch room and price details for selected hotels.
- Never mark fallback or invented hotel information as `realtime_verified=true`.
- Keep hotel MCP failure non-fatal; generation must continue with honest non-real-time accommodation guidance.
- Do not implement booking, payment, login, order management, or hotel MCP server lifecycle management.
- Keep app-level tabs unchanged; report page navigation only switches generated report content.
- Preserve existing 12306 behavior.

---

## File Structure

- Modify `sidecar/travel_planner_agent/config.py` to load `MCP_HOTEL_URL`.
- Modify `sidecar/travel_planner_agent/schemas.py` to add `AccommodationOption` and use it in `PlanReport`.
- Modify `sidecar/travel_planner_agent/tools/accommodation.py` to return `AccommodationOption`.
- Modify `sidecar/travel_planner_agent/agent_factory.py` to load optional hotel MCP tools, raise the tool-call budget, and update prompt instructions.
- Modify Python tests in `sidecar/tests/test_config.py`, `sidecar/tests/test_schemas.py`, `sidecar/tests/test_tools.py`, and `sidecar/tests/test_agent_factory.py`.
- Modify Rust protocol files `apps/desktop/src-tauri/src/schema.rs` and `apps/desktop/src-tauri/src/markdown_exporter.rs`.
- Modify Rust tests in `apps/desktop/src-tauri/tests/markdown_export.rs` and any schema fixture tests that deserialize reports.
- Modify `apps/desktop/src/types.ts` to add `AccommodationOption`.
- Modify `apps/desktop/src/components/PlanReportView.vue` for report-local pages.
- Create `apps/desktop/src/components/report/TicketCards.vue`.
- Create `apps/desktop/src/components/report/AccommodationCards.vue`.
- Modify or simplify `apps/desktop/src/components/report/DecisionCards.vue` only if keeping it as a wrapper is useful.
- Modify `apps/desktop/src/components/PlanReportView.test.ts` for page navigation and accommodation field rendering.
- Modify `apps/desktop/src/styles.css` for report navigation and focused page layout.

---

### Task 1: Add the Shared Accommodation Contract

**Files:**
- Modify: `sidecar/travel_planner_agent/schemas.py`
- Modify: `sidecar/travel_planner_agent/tools/accommodation.py`
- Test: `sidecar/tests/test_schemas.py`
- Test: `sidecar/tests/test_tools.py`

**Interfaces:**
- Produces: `AccommodationOption(BaseModel)` with fields `name: str`, `reason: str`, `location_note: str = ""`, `realtime_verified: bool = False`, `hotel_id: str = ""`, `price_summary: str = ""`, `room_summary: str = ""`, `cancellation_note: str = ""`.
- Produces: `PlanReport.accommodations: list[AccommodationOption]`.
- Consumes: Existing `Recommendation` stays available for attractions and map results.

- [ ] **Step 1: Write failing schema tests**

Add these tests to `sidecar/tests/test_schemas.py`:

```python
from travel_planner_agent.schemas import AccommodationOption, PlanReport


def test_accommodation_option_defaults_optional_hotel_fields():
    option = AccommodationOption(name="湖滨酒店", reason="位置适合步行游览")

    assert option.location_note == ""
    assert option.realtime_verified is False
    assert option.hotel_id == ""
    assert option.price_summary == ""
    assert option.room_summary == ""
    assert option.cancellation_note == ""


def test_plan_report_accepts_accommodation_options():
    report = PlanReport.model_validate(
        {
            "overview": {
                "destination": "杭州",
                "date_range": "2026-08-10 至 2026-08-12",
                "trip_days": 3,
                "budget_range": "1500-3000 元",
                "preference_fit": "适合轻松旅行",
            },
            "transport": [],
            "weather": {
                "mode": "seasonal_guidance",
                "summary": "季节性建议",
                "packing_notes": [],
            },
            "accommodations": [
                {
                    "name": "湖滨酒店",
                    "reason": "靠近西湖",
                    "location_note": "湖滨商圈",
                    "realtime_verified": True,
                    "hotel_id": "12345",
                    "price_summary": "约 680 元/晚，含税费",
                    "room_summary": "高级大床房，可售",
                    "cancellation_note": "入住前一日可免费取消",
                }
            ],
            "attractions": [],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": [],
        }
    )

    assert report.accommodations[0].hotel_id == "12345"
    assert report.accommodations[0].price_summary == "约 680 元/晚，含税费"
```

- [ ] **Step 2: Run schema tests to verify failure**

Run:

```bash
cd sidecar
python -m pytest tests/test_schemas.py::test_accommodation_option_defaults_optional_hotel_fields tests/test_schemas.py::test_plan_report_accepts_accommodation_options -v
```

Expected: FAIL because `AccommodationOption` is not defined.

- [ ] **Step 3: Implement the Python schema**

In `sidecar/travel_planner_agent/schemas.py`, add:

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
```

Then change:

```python
accommodations: list[Recommendation]
```

to:

```python
accommodations: list[AccommodationOption]
```

- [ ] **Step 4: Update the accommodation tool return type**

In `sidecar/travel_planner_agent/tools/accommodation.py`, change the import and constructors:

```python
from travel_planner_agent.schemas import AccommodationOption
```

Return `list[AccommodationOption]` from `rank_accommodations` and `rank_accommodation_candidates`, and construct fallback items like:

```python
AccommodationOption(
    name=str(item.get("name", "未命名住宿")),
    reason=(
        f"Area-level fallback recommendation for {item.get('area', 'unknown area')}; "
        "not real-time verified."
    ),
    location_note=str(item.get("area", "")),
    realtime_verified=False,
)
```

- [ ] **Step 5: Update tool tests**

In `sidecar/tests/test_tools.py`, import `AccommodationOption` and update assertions that accommodation ranking returns the new type:

```python
from travel_planner_agent.schemas import AccommodationOption, Recommendation, WeatherSection
```

Add to `test_accommodation_ranking_prefers_budget_and_location_fit`:

```python
assert isinstance(ranked[0], AccommodationOption)
assert ranked[0].price_summary == ""
assert ranked[0].room_summary == ""
assert ranked[0].cancellation_note == ""
```

In `test_accommodation_tool_wrapper_delegates_to_ranker`, make the fake return:

```python
return [AccommodationOption(name="Transit Hotel", reason="ranked")]
```

- [ ] **Step 6: Run focused Python tests**

Run:

```bash
cd sidecar
python -m pytest tests/test_schemas.py tests/test_tools.py -v
```

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add sidecar/travel_planner_agent/schemas.py sidecar/travel_planner_agent/tools/accommodation.py sidecar/tests/test_schemas.py sidecar/tests/test_tools.py
git commit -m "feat: add accommodation option schema"
```

---

### Task 2: Load Optional Hotel MCP Tools

**Files:**
- Modify: `sidecar/travel_planner_agent/config.py`
- Modify: `sidecar/travel_planner_agent/agent_factory.py`
- Test: `sidecar/tests/test_config.py`
- Test: `sidecar/tests/test_agent_factory.py`

**Interfaces:**
- Consumes: `AccommodationOption` from Task 1.
- Produces: `ServiceConfig.mcp_hotel_url: str | None`.
- Produces: `load_hotel_mcp_tools(mcp_url: str) -> list[object]`.
- Produces: `create_travel_butler_agent` includes hotel MCP tools when `mcp_hotel_url` is configured and loading succeeds.

- [ ] **Step 1: Write failing config tests**

Add to `sidecar/tests/test_config.py`:

```python
from travel_planner_agent.config import load_service_config


def test_load_service_config_reads_hotel_mcp_url_from_env(monkeypatch):
    monkeypatch.setenv("MCP_HOTEL_URL", "http://127.0.0.1:9001/mcp")

    config = load_service_config()

    assert config.mcp_hotel_url == "http://127.0.0.1:9001/mcp"


def test_load_service_config_leaves_hotel_mcp_url_empty_when_missing(monkeypatch):
    monkeypatch.delenv("MCP_HOTEL_URL", raising=False)

    config = load_service_config(path=None)

    assert config.mcp_hotel_url is None
```

- [ ] **Step 2: Run config tests to verify failure**

Run:

```bash
cd sidecar
python -m pytest tests/test_config.py::test_load_service_config_reads_hotel_mcp_url_from_env tests/test_config.py::test_load_service_config_leaves_hotel_mcp_url_empty_when_missing -v
```

Expected: FAIL because `mcp_hotel_url` is missing.

- [ ] **Step 3: Implement config loading**

In `sidecar/travel_planner_agent/config.py`, update `ServiceConfig`:

```python
mcp_hotel_url: str | None = None
```

Update `as_dict`:

```python
"mcp_hotel_url": self.mcp_hotel_url,
```

Update `load_service_config`:

```python
mcp_hotel_url=config_value("MCP_HOTEL_URL", "mcp_hotel_url"),
```

- [ ] **Step 4: Write failing agent factory tests**

Add to `sidecar/tests/test_agent_factory.py`:

```python
from travel_planner_agent.config import ServiceConfig


class _FakeTool:
    def __init__(self, name):
        self.name = name


def test_create_agent_attaches_hotel_mcp_tools(monkeypatch):
    captured = {}

    def fake_load_12306(url):
        return []

    def fake_load_hotel(url):
        captured["hotel_url"] = url
        return [_FakeTool("hotel_searchHotels"), _FakeTool("hotel_getHotelDetail")]

    def fake_create_agent(**kwargs):
        captured["tools"] = kwargs["tools"]
        captured["middleware"] = kwargs["middleware"]
        captured["system_prompt"] = kwargs["system_prompt"]
        return object()

    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", fake_load_12306)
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

    tool_names = {tool.name for tool in captured["tools"]}
    assert captured["hotel_url"] == "http://127.0.0.1:9001/mcp"
    assert {"hotel_searchHotels", "hotel_getHotelDetail"}.issubset(tool_names)
    assert "hotel_searchHotels" in captured["system_prompt"]


def test_create_agent_skips_hotel_loader_when_url_missing(monkeypatch):
    called = {"hotel": False}

    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", lambda url: [])
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.load_hotel_mcp_tools",
        lambda url: called.__setitem__("hotel", True) or [],
    )
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.create_agent", lambda **kwargs: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.mark_live_transport_required", lambda agent, required: None)

    create_travel_butler_agent(ServiceConfig(llm_model="openai:gpt-4.1-mini"))

    assert called["hotel"] is False
```

- [ ] **Step 5: Run agent factory tests to verify failure**

Run:

```bash
cd sidecar
python -m pytest tests/test_agent_factory.py::test_create_agent_attaches_hotel_mcp_tools tests/test_agent_factory.py::test_create_agent_skips_hotel_loader_when_url_missing -v
```

Expected: FAIL because `load_hotel_mcp_tools` does not exist.

- [ ] **Step 6: Implement hotel MCP loading**

In `sidecar/travel_planner_agent/agent_factory.py`, add:

```python
async def _load_hotel_mcp_tools(mcp_url: str) -> list[object]:
    client = MultiServerMCPClient(
        {"hotel": {"url": mcp_url, "transport": "http"}},
        tool_name_prefix=True,
    )
    return await client.get_tools(server_name="hotel")


def load_hotel_mcp_tools(mcp_url: str) -> list[object]:
    """Synchronously load optional hotel tools outside a running event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError(
            "load_hotel_mcp_tools cannot be called from a running event loop."
        )

    try:
        return asyncio.run(_load_hotel_mcp_tools(mcp_url))
    except (httpx.HTTPError, McpError, OSError):
        return []
```

Update middleware:

```python
ToolCallLimitMiddleware(run_limit=22),
```

In `create_travel_butler_agent`, add:

```python
hotel_mcp_tools = (
    load_hotel_mcp_tools(loaded_config.mcp_hotel_url)
    if loaded_config.mcp_hotel_url
    else []
)
```

and include `*hotel_mcp_tools` in the `tools` list after local tools and before
or after 12306 tools. Keep 12306 fallback logic based only on 12306 tools.

- [ ] **Step 7: Update the system prompt hotel section**

Add this section to `TRAVEL_BUTLER_SYSTEM_PROMPT`:

```text
# 酒店实时依据
- 如果可用，必须先调用 `hotel_searchHotels` 查询目的地或用户指定住宿区域的酒店候选，入住日期使用 `departure_date`，入住晚数使用行程天数减一且至少为 1 晚。
- 从酒店候选中选择最多 3 个预算、位置和偏好匹配的酒店。
- 对每个入选酒店，在有 hotelId 或酒店名称时调用 `hotel_getHotelDetail` 查询实时房型、价税、可售状态和退改规则。
- `accommodations` 使用 AccommodationOption 字段填写：`price_summary` 写价格和税费摘要，`room_summary` 写房型和可售状态，`cancellation_note` 写退改规则。
- 只有成功的 hotel MCP 搜索或详情数据才能支撑 `realtime_verified=true`。本地排序、区域建议、RAG 或模型常识不得标为实时核验。
- 不得编造酒店名、房型、价格、库存或退改规则；酒店工具不可用时给出区域级住宿建议。
```

- [ ] **Step 8: Run focused Python tests**

Run:

```bash
cd sidecar
python -m pytest tests/test_config.py tests/test_agent_factory.py -v
```

Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add sidecar/travel_planner_agent/config.py sidecar/travel_planner_agent/agent_factory.py sidecar/tests/test_config.py sidecar/tests/test_agent_factory.py
git commit -m "feat: load hotel mcp tools"
```

---

### Task 3: Mirror AccommodationOption in Rust and Markdown Export

**Files:**
- Modify: `apps/desktop/src-tauri/src/schema.rs`
- Modify: `apps/desktop/src-tauri/src/markdown_exporter.rs`
- Modify: `apps/desktop/src-tauri/src/sidecar_manager.rs` test fixture if needed
- Test: `apps/desktop/src-tauri/tests/markdown_export.rs`
- Test: existing Rust test fixtures that build `PlanReport`

**Interfaces:**
- Consumes: Python `AccommodationOption` fields from Task 1.
- Produces: Rust `AccommodationOption` struct with serde-compatible snake_case fields.
- Produces: Markdown export includes optional hotel price, room, and cancellation details.

- [ ] **Step 1: Write failing markdown export test**

In `apps/desktop/src-tauri/tests/markdown_export.rs`, add or update a fixture
with:

```rust
accommodations: vec![Recommendation {
    name: "湖滨酒店".to_string(),
    reason: "靠近西湖，适合步行游览".to_string(),
    location_note: "湖滨商圈".to_string(),
    realtime_verified: true,
    hotel_id: "12345".to_string(),
    price_summary: "约 680 元/晚，含税费".to_string(),
    room_summary: "高级大床房，可售".to_string(),
    cancellation_note: "入住前一日可免费取消".to_string(),
}],
```

If the existing Rust struct is named `Recommendation`, first let this fail; the
implementation step will rename or replace it with `AccommodationOption`.

Assert markdown contains:

```rust
assert!(markdown.contains("约 680 元/晚，含税费"));
assert!(markdown.contains("高级大床房，可售"));
assert!(markdown.contains("入住前一日可免费取消"));
```

- [ ] **Step 2: Run Rust markdown test to verify failure**

Run:

```bash
cd apps/desktop/src-tauri
cargo test markdown_export --test markdown_export
```

Expected: FAIL because Rust accommodation fields do not exist.

- [ ] **Step 3: Implement Rust schema**

In `apps/desktop/src-tauri/src/schema.rs`, add:

```rust
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct AccommodationOption {
    pub name: String,
    pub reason: String,
    #[serde(default)]
    pub location_note: String,
    #[serde(default)]
    pub realtime_verified: bool,
    #[serde(default)]
    pub hotel_id: String,
    #[serde(default)]
    pub price_summary: String,
    #[serde(default)]
    pub room_summary: String,
    #[serde(default)]
    pub cancellation_note: String,
}
```

Change `PlanReport`:

```rust
pub accommodations: Vec<AccommodationOption>,
```

Keep `Recommendation` for attractions.

- [ ] **Step 4: Update markdown exporter**

In `apps/desktop/src-tauri/src/markdown_exporter.rs`, make the accommodation
section render optional fields when non-empty:

```rust
if !item.location_note.is_empty() {
    lines.push(format!("- 位置：{}", item.location_note));
}
if !item.room_summary.is_empty() {
    lines.push(format!("- 房型：{}", item.room_summary));
}
if !item.price_summary.is_empty() {
    lines.push(format!("- 价格：{}", item.price_summary));
}
if !item.cancellation_note.is_empty() {
    lines.push(format!("- 退改：{}", item.cancellation_note));
}
lines.push(format!("- 理由：{}", item.reason));
```

Use the existing exporter style for headings and bullets.

- [ ] **Step 5: Update Rust fixtures**

Where Rust tests instantiate accommodation entries, use:

```rust
AccommodationOption {
    name: "湖滨酒店".to_string(),
    reason: "靠近西湖".to_string(),
    location_note: "湖滨商圈".to_string(),
    realtime_verified: true,
    hotel_id: "12345".to_string(),
    price_summary: "约 680 元/晚，含税费".to_string(),
    room_summary: "高级大床房，可售".to_string(),
    cancellation_note: "入住前一日可免费取消".to_string(),
}
```

For fixtures deserializing JSON, add the new fields only where the test needs
them. Because serde defaults are present, older history JSON without those
fields should still parse.

- [ ] **Step 6: Run Rust tests**

Run:

```bash
cd apps/desktop/src-tauri
cargo test
```

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add apps/desktop/src-tauri/src/schema.rs apps/desktop/src-tauri/src/markdown_exporter.rs apps/desktop/src-tauri/src/sidecar_manager.rs apps/desktop/src-tauri/tests/markdown_export.rs
git commit -m "feat: export hotel accommodation details"
```

---

### Task 4: Add Report-Local Pages in Vue

**Files:**
- Modify: `apps/desktop/src/types.ts`
- Modify: `apps/desktop/src/components/PlanReportView.vue`
- Create: `apps/desktop/src/components/report/TicketCards.vue`
- Create: `apps/desktop/src/components/report/AccommodationCards.vue`
- Modify: `apps/desktop/src/components/report/DecisionCards.vue` or stop using it from `PlanReportView.vue`
- Modify: `apps/desktop/src/components/report/reportPresentation.ts`
- Modify: `apps/desktop/src/styles.css`
- Test: `apps/desktop/src/components/PlanReportView.test.ts`

**Interfaces:**
- Consumes: `AccommodationOption` fields from Tasks 1 and 3.
- Produces: TypeScript `AccommodationOption`.
- Produces: report pages `overview | tickets | hotels | itinerary | attractions | budget`.

- [ ] **Step 1: Write failing frontend tests for page navigation**

In `apps/desktop/src/components/PlanReportView.test.ts`, add tests:

```ts
test("renders overview page by default", () => {
  const wrapper = mount(PlanReportView, { props: { report: completeReport } });

  expect(wrapper.get('[data-testid="report-page-overview"]').isVisible()).toBe(true);
  expect(wrapper.text()).toContain("杭州");
  expect(wrapper.text()).not.toContain("G7501");
});

test("switches to ticket page", async () => {
  const wrapper = mount(PlanReportView, { props: { report: completeReport } });

  await wrapper.get('[data-testid="report-nav-tickets"]').trigger("click");

  expect(wrapper.get('[data-testid="report-page-tickets"]').isVisible()).toBe(true);
  expect(wrapper.text()).toContain("G7501");
});

test("switches to hotel page and renders room price cancellation details", async () => {
  const wrapper = mount(PlanReportView, { props: { report: completeReport } });

  await wrapper.get('[data-testid="report-nav-hotels"]').trigger("click");

  expect(wrapper.get('[data-testid="report-page-hotels"]').isVisible()).toBe(true);
  expect(wrapper.text()).toContain("高级大床房，可售");
  expect(wrapper.text()).toContain("约 680 元/晚，含税费");
  expect(wrapper.text()).toContain("入住前一日可免费取消");
});
```

Update `completeReport.accommodations[0]` in the same test file:

```ts
{
  name: "湖滨步行区酒店",
  reason: "靠近西湖与地铁，适合轻松旅行",
  location_note: "湖滨商圈",
  realtime_verified: true,
  hotel_id: "12345",
  price_summary: "约 680 元/晚，含税费",
  room_summary: "高级大床房，可售",
  cancellation_note: "入住前一日可免费取消",
}
```

- [ ] **Step 2: Run frontend tests to verify failure**

Run:

```bash
cd apps/desktop
npm test -- PlanReportView.test.ts
```

Expected: FAIL because report nav buttons and pages do not exist.

- [ ] **Step 3: Update TypeScript types**

In `apps/desktop/src/types.ts`, add:

```ts
export interface AccommodationOption {
  name: string;
  reason: string;
  location_note: string;
  realtime_verified: boolean;
  hotel_id: string;
  price_summary: string;
  room_summary: string;
  cancellation_note: string;
}
```

Change `PlanReport`:

```ts
accommodations: AccommodationOption[];
```

Keep `Recommendation` for attractions.

- [ ] **Step 4: Create TicketCards component**

Create `apps/desktop/src/components/report/TicketCards.vue`:

```vue
<script setup lang="ts">
import { computed } from "vue";
import type { TransportOption } from "../../types";
import { transportLabel } from "./reportPresentation";

const props = defineProps<{ transport: TransportOption[] }>();

const outboundTransport = computed(() => props.transport.filter((item) => item.direction === "outbound").slice(0, 3));
const returnTransport = computed(() => props.transport.filter((item) => item.direction === "return").slice(0, 3));
</script>

<template>
  <section aria-label="车票信息">
    <h2>往返交通</h2>
    <div class="decision-grid">
      <article
        v-for="([direction, items]) in [['outbound', outboundTransport], ['return', returnTransport]] as const"
        :key="direction"
        :data-testid="`transport-${direction}`"
        class="decision-card"
      >
        <p class="card-kicker">{{ transportLabel(direction) }}</p>
        <h3>{{ transportLabel(direction) }}车票候选</h3>
        <ol v-if="items.length" class="ticket-list">
          <li v-for="(item, index) in items" :key="`transport-${direction}-${item.train_no || 'unknown'}-${index}`" class="ticket-row">
            <div class="ticket-route">
              <strong>{{ item.departure_station }} -> {{ item.arrival_station }}</strong>
              <span>{{ item.train_no }}</span>
            </div>
            <p v-if="item.outside_requested_time_window" class="card-kicker">时段外备选</p>
            <dl class="ticket-meta">
              <div><dt>时间</dt><dd>{{ item.departure_time }} -> {{ item.arrival_time }}</dd></div>
              <div><dt>耗时</dt><dd>{{ item.duration }}</dd></div>
              <div><dt>余票</dt><dd>{{ item.seat_summary }}</dd></div>
              <div><dt>票价</dt><dd>{{ item.price_summary }}</dd></div>
            </dl>
          </li>
        </ol>
        <p v-else>暂未获得{{ transportLabel(direction) }}车次</p>
      </article>
    </div>
  </section>
</template>
```

- [ ] **Step 5: Create AccommodationCards component**

Create `apps/desktop/src/components/report/AccommodationCards.vue`:

```vue
<script setup lang="ts">
import type { AccommodationOption } from "../../types";

defineProps<{ accommodations: AccommodationOption[] }>();
</script>

<template>
  <section aria-label="酒店信息">
    <h2>酒店信息</h2>
    <div class="decision-grid">
      <article v-for="(item, index) in accommodations" :key="`accommodation-${item.hotel_id || item.name || 'unnamed'}-${index}`" class="decision-card">
        <p class="card-kicker">住宿推荐</p>
        <h3>{{ item.name }}</h3>
        <p v-if="item.location_note">{{ item.location_note }}</p>
        <dl v-if="item.room_summary || item.price_summary || item.cancellation_note" class="hotel-meta">
          <div v-if="item.room_summary"><dt>房型</dt><dd>{{ item.room_summary }}</dd></div>
          <div v-if="item.price_summary"><dt>价格</dt><dd>{{ item.price_summary }}</dd></div>
          <div v-if="item.cancellation_note"><dt>退改</dt><dd>{{ item.cancellation_note }}</dd></div>
        </dl>
        <p class="card-reason">{{ item.reason }}</p>
      </article>
      <p v-if="accommodations.length === 0" class="decision-card">暂未获得住宿推荐</p>
    </div>
  </section>
</template>
```

- [ ] **Step 6: Update PlanReportView page state**

In `apps/desktop/src/components/PlanReportView.vue`, replace one-long-scroll
rendering with:

```vue
<script setup lang="ts">
import { ref, watch } from "vue";
import type { PlanReport } from "../types";
import AccommodationCards from "./report/AccommodationCards.vue";
import BudgetSummary from "./report/BudgetSummary.vue";
import DailyTimeline from "./report/DailyTimeline.vue";
import RecommendationList from "./report/RecommendationList.vue";
import TicketCards from "./report/TicketCards.vue";
import { needsVerification } from "./report/reportPresentation";
import TripHero from "./report/TripHero.vue";
import VerificationNotice from "./report/VerificationNotice.vue";

const props = defineProps<{ report: PlanReport }>();

type ReportPage = "overview" | "tickets" | "hotels" | "itinerary" | "attractions" | "budget";

const activePage = ref<ReportPage>("overview");
const pages: { id: ReportPage; label: string }[] = [
  { id: "overview", label: "旅行计划" },
  { id: "tickets", label: "车票信息" },
  { id: "hotels", label: "酒店信息" },
  { id: "itinerary", label: "每日行程" },
  { id: "attractions", label: "景点推荐" },
  { id: "budget", label: "预算提醒" },
];

watch(
  () => props.report,
  () => {
    activePage.value = "overview";
  },
);
</script>

<template>
  <section class="report-view" aria-label="旅行计划报告">
    <nav class="report-page-nav" aria-label="报告内容">
      <button
        v-for="page in pages"
        :key="page.id"
        :class="{ active: activePage === page.id }"
        :data-testid="`report-nav-${page.id}`"
        type="button"
        @click="activePage = page.id"
      >
        {{ page.label }}
      </button>
    </nav>

    <section v-if="activePage === 'overview'" data-testid="report-page-overview" class="report-page">
      <TripHero :overview="report.overview" :weather="report.weather" />
      <VerificationNotice
        v-if="needsVerification(report.transport, report.accommodations, report.attractions)"
        :reminders="report.practical_reminders"
      />
    </section>

    <section v-else-if="activePage === 'tickets'" data-testid="report-page-tickets" class="report-page">
      <TicketCards :transport="report.transport" />
    </section>

    <section v-else-if="activePage === 'hotels'" data-testid="report-page-hotels" class="report-page">
      <AccommodationCards :accommodations="report.accommodations" />
    </section>

    <section v-else-if="activePage === 'itinerary'" data-testid="report-page-itinerary" class="report-page">
      <DailyTimeline :days="report.daily_itinerary" />
    </section>

    <section v-else-if="activePage === 'attractions'" data-testid="report-page-attractions" class="report-page">
      <RecommendationList :attractions="report.attractions" />
    </section>

    <section v-else data-testid="report-page-budget" class="report-page">
      <BudgetSummary :items="report.budget_estimate" />
      <VerificationNotice
        v-if="needsVerification(report.transport, report.accommodations, report.attractions)"
        :reminders="report.practical_reminders"
      />
    </section>
  </section>
</template>
```

- [ ] **Step 7: Add report navigation CSS**

In `apps/desktop/src/styles.css`, add:

```css
.report-page-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  border-bottom: 1px solid #dce3e6;
  padding-bottom: 10px;
}

.report-page-nav button {
  min-height: 34px;
  border: 1px solid #c9d5d3;
  border-radius: 5px;
  background: #fff;
  color: #38515b;
  padding: 0 10px;
  font-size: 13px;
  font-weight: 600;
}

.report-page-nav button.active {
  border-color: #23766d;
  background: #edf7f5;
  color: #174e48;
}

.report-page {
  display: grid;
  gap: 16px;
}

.hotel-meta {
  display: grid;
  gap: 8px;
  margin: 12px 0;
}

.hotel-meta dt {
  color: #687783;
  font-size: 12px;
}

.hotel-meta dd {
  margin: 2px 0 0;
  font-weight: 700;
  overflow-wrap: anywhere;
}
```

- [ ] **Step 8: Run frontend tests**

Run:

```bash
cd apps/desktop
npm test -- PlanReportView.test.ts
```

Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add apps/desktop/src/types.ts apps/desktop/src/components/PlanReportView.vue apps/desktop/src/components/report/TicketCards.vue apps/desktop/src/components/report/AccommodationCards.vue apps/desktop/src/components/report/DecisionCards.vue apps/desktop/src/components/report/reportPresentation.ts apps/desktop/src/components/PlanReportView.test.ts apps/desktop/src/styles.css
git commit -m "feat: add report page navigation"
```

---

### Task 5: End-to-End Verification and Cleanup

**Files:**
- Modify only files required by failing tests from Tasks 1-4.
- Test: root test command and focused package commands.

**Interfaces:**
- Consumes: all earlier task outputs.
- Produces: a verified implementation with hotel MCP fields preserved through Python, Rust, and Vue.

- [ ] **Step 1: Run Python test suite**

Run:

```bash
cd sidecar
python -m pytest -v
```

Expected: PASS.

- [ ] **Step 2: Run Rust test suite**

Run:

```bash
cd apps/desktop/src-tauri
cargo test
```

Expected: PASS.

- [ ] **Step 3: Run frontend tests**

Run:

```bash
cd apps/desktop
npm test -- --run
```

Expected: PASS.

- [ ] **Step 4: Run project-level test command**

Run:

```bash
npm test
```

Expected: PASS for the combined repository checks.

- [ ] **Step 5: Inspect final diff**

Run:

```bash
git status --short
git diff --stat
```

Expected: only intentional implementation files are modified; no generated
artifacts, local config files, or unrelated files are present.

- [ ] **Step 6: Commit final fixes if needed**

If Step 1-5 required additional fixes, commit only those files:

```bash
git add <fixed-files>
git commit -m "test: verify hotel mcp report pages"
```

Skip this commit if there were no uncommitted fixes.

---

## Self-Review Notes

- Spec coverage: Tasks 1-2 cover hotel MCP config, tool loading, schema, prompt,
  and fallback constraints. Task 3 covers Rust protocol/export. Task 4 covers
  report-local pages and hotel card presentation. Task 5 covers verification.
- Placeholder scan: The plan avoids unresolved placeholder language and names concrete files,
  fields, functions, commands, and expected outcomes.
- Type consistency: Python `AccommodationOption`, Rust `AccommodationOption`,
  and TypeScript `AccommodationOption` use the same snake_case field names in
  serialized contracts.
