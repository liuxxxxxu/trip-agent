# Report Display, History Delete, and Background Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refine the travel report UI so ticket and hotel recommendations are concise, history entries can be deleted, and `ref_info/Pipi.jpg` becomes the app background.

**Architecture:** Keep generation and report schemas unchanged; this is mostly a presentation and local-history management change. Ticket and hotel count limits live in Vue report components, while history deletion is a real Tauri command backed by `history_store.rs` so removed entries stay removed after restart. The background image is imported through Vite from the existing `ref_info/Pipi.jpg` file and applied through a CSS custom property on the root shell.

**Tech Stack:** Vue 3, TypeScript, Vitest, Vue Test Utils, lucide-vue-next, Rust/Tauri, serde, uuid, cargo test, Vite static asset imports.

## Global Constraints

- Do not change Python sidecar generation behavior or `PlanReport` schema for this request.
- Ticket display must show at most four outbound options and four return options.
- Ticket rows must only show route stations, departure and arrival time, duration, and price.
- Hotel display must show at most six accommodation recommendations.
- History delete must remove the saved local JSON file, not only hide the row in the current UI.
- Do not commit `.superpowers/sdd/*` scratch files.
- Use `ref_info/Pipi.jpg` as the page background image.
- Preserve current Planning, History, and Settings top-level tabs.

---

## File Structure

- Modify `apps/desktop/src/components/report/TicketCards.vue` to limit outbound and return groups to four items and remove extra fields from each ticket row.
- Modify `apps/desktop/src/components/report/AccommodationCards.vue` to limit hotel cards to six items.
- Modify `apps/desktop/src/components/PlanReportView.test.ts` to test the ticket and hotel display limits and the concise ticket fields.
- Modify `apps/desktop/src-tauri/src/history_store.rs` to add a `delete_history_report(directory: &Path, id: &str) -> Result<()>` helper.
- Modify `apps/desktop/src-tauri/src/lib.rs` to expose a `delete_history` Tauri command.
- Modify `apps/desktop/src/api/tauri.ts` to add a `deleteHistory(id: string)` wrapper.
- Modify `apps/desktop/src/components/HistoryView.vue` to render a delete icon button and emit `delete`.
- Modify `apps/desktop/src/App.vue` to handle `HistoryView` delete events, call the new API, and refresh history.
- Modify `apps/desktop/src/App.test.ts` to verify deleting a history entry calls the API and refreshes the list.
- Modify `apps/desktop/src/styles.css` to apply the background image and keep foreground panels readable.

---

### Task 1: Concise Ticket and Hotel Recommendation Counts

**Files:**
- Modify: `apps/desktop/src/components/report/TicketCards.vue`
- Modify: `apps/desktop/src/components/report/AccommodationCards.vue`
- Test: `apps/desktop/src/components/PlanReportView.test.ts`

**Interfaces:**
- Consumes: `TransportOption[]` with existing fields from `apps/desktop/src/types.ts`.
- Consumes: `AccommodationOption[]` with existing fields from `apps/desktop/src/types.ts`.
- Produces: ticket page rendering with at most four `outbound` rows and four `return` rows.
- Produces: hotel page rendering with at most six accommodation cards.

- [ ] **Step 1: Add failing ticket and hotel display tests**

Add these tests inside the existing `describe("PlanReportView", () => { ... })` block in `apps/desktop/src/components/PlanReportView.test.ts`:

```ts
test("ticket page shows four outbound and four return options with concise fields", async () => {
  const manyTickets = Array.from({ length: 5 }, (_, index) => [
    {
      ...completeReport.transport[0],
      direction: "outbound" as const,
      train_no: `G10${index}`,
      departure_station: `出发站${index}`,
      arrival_station: `到达站${index}`,
      departure_time: `08:0${index}`,
      arrival_time: `09:0${index}`,
      duration: `${index + 1} 小时`,
      seat_summary: `余票字段${index}`,
      price_summary: `${100 + index} 元`,
      reason: `去程推荐理由${index}`,
    },
    {
      ...completeReport.transport[1],
      direction: "return" as const,
      train_no: `G20${index}`,
      departure_station: `返程出发站${index}`,
      arrival_station: `返程到达站${index}`,
      departure_time: `18:0${index}`,
      arrival_time: `19:0${index}`,
      duration: `${index + 2} 小时`,
      seat_summary: `返程余票字段${index}`,
      price_summary: `${200 + index} 元`,
      reason: `返程推荐理由${index}`,
    },
  ]).flat();
  const wrapper = mount(PlanReportView, {
    props: { report: { ...completeReport, transport: manyTickets } },
  });

  await wrapper.get('[data-testid="report-nav-tickets"]').trigger("click");

  expect(wrapper.findAll('[data-testid="ticket-row-outbound"]').length).toBe(4);
  expect(wrapper.findAll('[data-testid="ticket-row-return"]').length).toBe(4);
  expect(wrapper.text()).toContain("出发站0 -> 到达站0");
  expect(wrapper.text()).toContain("08:00 -> 09:00");
  expect(wrapper.text()).toContain("1 小时");
  expect(wrapper.text()).toContain("100 元");
  expect(wrapper.text()).not.toContain("出发站4 -> 到达站4");
  expect(wrapper.text()).not.toContain("返程出发站4 -> 返程到达站4");
  expect(wrapper.text()).not.toContain("余票字段0");
  expect(wrapper.text()).not.toContain("去程推荐理由0");
  expect(wrapper.text()).not.toContain("G100");
});

test("hotel page shows at most six recommendations", async () => {
  const accommodations = Array.from({ length: 7 }, (_, index) => ({
    ...completeReport.accommodations[0],
    name: `酒店${index}`,
    hotel_id: `hotel-${index}`,
  }));
  const wrapper = mount(PlanReportView, {
    props: { report: { ...completeReport, accommodations } },
  });

  await wrapper.get('[data-testid="report-nav-hotels"]').trigger("click");

  expect(wrapper.findAll('[data-testid="hotel-card"]').length).toBe(6);
  expect(wrapper.text()).toContain("酒店0");
  expect(wrapper.text()).toContain("酒店5");
  expect(wrapper.text()).not.toContain("酒店6");
});
```

- [ ] **Step 2: Run frontend tests to verify failure**

Run:

```bash
npm --workspace @travel-planner-agent/desktop run test -- PlanReportView.test.ts
```

Expected: FAIL because `data-testid="ticket-row-outbound"`, `data-testid="ticket-row-return"`, `data-testid="hotel-card"`, and the four/six item limits are not implemented yet.

- [ ] **Step 3: Implement ticket count limit and concise ticket rows**

In `apps/desktop/src/components/report/TicketCards.vue`, change the computed slices to four:

```ts
const outboundTransport = computed(() => props.transport.filter((item) => item.direction === "outbound").slice(0, 4));
const returnTransport = computed(() => props.transport.filter((item) => item.direction === "return").slice(0, 4));
```

Remove the unused `displaySeatSummary` function. In the ticket row `<li>`, add the direction-specific test id:

```vue
<li
  v-for="(item, index) in items"
  :key="`transport-${direction}-${item.train_no || 'unknown'}-${index}`"
  class="ticket-row"
  :data-testid="`ticket-row-${direction}`"
>
```

Keep only these fields inside the row:

```vue
<div class="ticket-route">
  <strong>{{ item.departure_station }} -&gt; {{ item.arrival_station }}</strong>
</div>
<dl class="ticket-meta">
  <div><dt>时间</dt><dd>{{ item.departure_time }} -&gt; {{ item.arrival_time }}</dd></div>
  <div><dt>时长</dt><dd>{{ item.duration }}</dd></div>
  <div><dt>票价</dt><dd>{{ item.price_summary }}</dd></div>
</dl>
```

Remove display of `train_no`, `outside_requested_time_window`, `seat_summary`, and `reason` from this component.

- [ ] **Step 4: Implement hotel count limit**

In `apps/desktop/src/components/report/AccommodationCards.vue`, replace the current prop-only script with a computed six-item list:

```ts
import { computed } from "vue";
import type { AccommodationOption } from "../../types";

const props = defineProps<{ accommodations: AccommodationOption[] }>();
const visibleAccommodations = computed(() => props.accommodations.slice(0, 6));
```

Change the `v-for` to use `visibleAccommodations` and add a test id:

```vue
<article
  v-for="(item, index) in visibleAccommodations"
  :key="`accommodation-${item.hotel_id || item.name || 'unnamed'}-${index}`"
  class="decision-card"
  data-testid="hotel-card"
>
```

Keep the empty-state check against the original list:

```vue
<p v-if="accommodations.length === 0" class="decision-card">暂无住宿推荐</p>
```

- [ ] **Step 5: Run focused frontend tests**

Run:

```bash
npm --workspace @travel-planner-agent/desktop run test -- PlanReportView.test.ts
```

Expected: PASS.

- [ ] **Step 6: Commit this task**

```bash
git add apps/desktop/src/components/report/TicketCards.vue apps/desktop/src/components/report/AccommodationCards.vue apps/desktop/src/components/PlanReportView.test.ts
git commit -m "feat: refine report recommendation display"
```

---

### Task 2: Add Real History Delete Support

**Files:**
- Modify: `apps/desktop/src-tauri/src/history_store.rs`
- Modify: `apps/desktop/src-tauri/src/lib.rs`
- Modify: `apps/desktop/src/api/tauri.ts`
- Modify: `apps/desktop/src/components/HistoryView.vue`
- Modify: `apps/desktop/src/App.vue`
- Test: `apps/desktop/src/App.test.ts`

**Interfaces:**
- Produces: Rust helper `delete_history_report(directory: &Path, id: &str) -> Result<()>`.
- Produces: Tauri command `delete_history(app: tauri::AppHandle, id: String) -> Result<(), String>`.
- Produces: TypeScript API wrapper `deleteHistory(id: string): Promise<void>`.
- Produces: `HistoryView` event `delete: [entry: HistoryEntry]`.

- [ ] **Step 1: Add failing Rust storage tests**

In `apps/desktop/src-tauri/src/history_store.rs`, update the test import:

```rust
use super::{delete_history_report, history_title, list_history, open_history_report, save_report};
```

Add these tests in the existing `#[cfg(test)] mod tests` block:

```rust
#[test]
fn deletes_a_saved_report() {
    let directory = tempfile::tempdir().unwrap();
    let report = PlanReport::default();
    let entry = save_report(directory.path(), "Weekend in Shanghai", &report).unwrap();

    delete_history_report(directory.path(), &entry.id).unwrap();

    assert_eq!(list_history(directory.path()).unwrap().len(), 0);
    assert!(open_history_report(directory.path(), &entry.id).is_err());
}

#[test]
fn rejects_non_uuid_history_ids_before_deleting_files() {
    let directory = tempfile::tempdir().unwrap();

    let error = delete_history_report(directory.path(), "../config").unwrap_err();

    assert!(error.to_string().contains("invalid history report id"));
}
```

- [ ] **Step 2: Run Rust test to verify failure**

Run:

```bash
cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml history_store::tests::deletes_a_saved_report history_store::tests::rejects_non_uuid_history_ids_before_deleting_files
```

Expected: FAIL because `delete_history_report` does not exist.

- [ ] **Step 3: Implement the Rust storage helper**

In `apps/desktop/src-tauri/src/history_store.rs`, add this function below `open_history_report`:

```rust
pub fn delete_history_report(directory: &Path, id: &str) -> Result<()> {
    let id = Uuid::parse_str(id).map_err(|_| anyhow!("invalid history report id: {id}"))?;
    let path = directory.join(format!("{id}.json"));
    if !path.exists() {
        return Err(anyhow!("history report not found: {id}"));
    }
    fs::remove_file(path)?;
    Ok(())
}
```

- [ ] **Step 4: Expose the Tauri command**

In `apps/desktop/src-tauri/src/lib.rs`, add `delete_history_report` to the `history_store` imports:

```rust
use history_store::{
    delete_history_report, history_title, list_history as list_history_files,
    open_history_report as open_history_report_file, save_report,
};
```

Add this command near the existing history commands:

```rust
#[tauri::command]
fn delete_history(app: tauri::AppHandle, id: String) -> Result<(), String> {
    delete_history_report(&app_paths(&app)?.history_directory, &id)
        .map_err(|error| error.to_string())
}
```

Add it to `tauri::generate_handler!`:

```rust
delete_history,
```

- [ ] **Step 5: Add the TypeScript API wrapper**

In `apps/desktop/src/api/tauri.ts`, add:

```ts
export const deleteHistory = (id: string) =>
  invoke<void>("delete_history", { id });
```

- [ ] **Step 6: Add failing App interaction test**

In `apps/desktop/src/App.test.ts`, add `deleteHistory` to the hoisted mock:

```ts
deleteHistory: vi.fn(),
```

Add this default mock in `beforeEach`:

```ts
api.deleteHistory.mockResolvedValue(undefined);
```

Add this test:

```ts
test("deletes a history entry and refreshes the list", async () => {
  const historyEntry = {
    id: "6d83e652-2f80-44da-8834-e2dd91fabd90",
    title: "杭州 · 2026-08-10 至 2026-08-12",
    created_at: "2026-07-18T00:00:00Z",
    report,
  };
  api.listHistory.mockResolvedValueOnce([historyEntry]).mockResolvedValueOnce([]);
  const wrapper = mount(App);
  await flushPromises();

  await wrapper.get("#history-tab").trigger("click");
  await flushPromises();
  await wrapper.get('[data-testid="delete-history"]').trigger("click");
  await flushPromises();

  expect(api.deleteHistory).toHaveBeenCalledWith(historyEntry.id);
  expect(api.listHistory).toHaveBeenCalledTimes(2);
});
```

- [ ] **Step 7: Run App test to verify failure**

Run:

```bash
npm --workspace @travel-planner-agent/desktop run test -- App.test.ts
```

Expected: FAIL because `HistoryView` does not render `data-testid="delete-history"` and `App.vue` does not handle deletion.

- [ ] **Step 8: Add delete UI to HistoryView**

In `apps/desktop/src/components/HistoryView.vue`, add `Trash2` to the icon import:

```ts
import { Download, FolderOpen, RefreshCw, Trash2 } from "lucide-vue-next";
```

Change emits to:

```ts
defineEmits<{ refresh: []; open: [entry: HistoryEntry]; export: [entry: HistoryEntry]; delete: [entry: HistoryEntry] }>();
```

Add a delete button inside `.history-actions`:

```vue
<button
  class="icon-button danger-button"
  type="button"
  title="删除历史记录"
  data-testid="delete-history"
  @click="$emit('delete', entry)"
>
  <Trash2 :size="17" />
</button>
```

- [ ] **Step 9: Wire deletion in App.vue**

In `apps/desktop/src/App.vue`, add `deleteHistory` to the API import:

```ts
deleteHistory,
```

Add this function near `exportHistory`:

```ts
async function removeHistory(entry: HistoryEntry) {
  error.value = "";
  try {
    await deleteHistory(entry.id);
    await refreshHistory();
  } catch (reason) {
    error.value = `删除历史记录失败：${String(reason)}`;
  }
}
```

Add the event handler to `HistoryView`:

```vue
@delete="removeHistory"
```

- [ ] **Step 10: Add delete button styling**

In `apps/desktop/src/styles.css`, add:

```css
.danger-button { color: #a53f3f; border-color: #e0bcbc; }
.danger-button:hover { background: #fff3f2; }
```

- [ ] **Step 11: Run focused tests**

Run:

```bash
cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml history_store
npm --workspace @travel-planner-agent/desktop run test -- App.test.ts
```

Expected: PASS.

- [ ] **Step 12: Commit this task**

```bash
git add apps/desktop/src-tauri/src/history_store.rs apps/desktop/src-tauri/src/lib.rs apps/desktop/src/api/tauri.ts apps/desktop/src/components/HistoryView.vue apps/desktop/src/App.vue apps/desktop/src/App.test.ts apps/desktop/src/styles.css
git commit -m "feat: add history deletion"
```

---

### Task 3: Apply Pipi.jpg as the Page Background

**Files:**
- Modify: `apps/desktop/src/App.vue`
- Modify: `apps/desktop/src/styles.css`
- Test: `apps/desktop/src/App.test.ts`

**Interfaces:**
- Consumes: `ref_info/Pipi.jpg`.
- Produces: `.app-shell` inline CSS variable `--app-bg-image`.
- Produces: readable foreground panels over the background image.

- [ ] **Step 1: Add failing background import test**

In `apps/desktop/src/App.test.ts`, add:

```ts
test("applies the Pipi reference image as the app background", async () => {
  const wrapper = mount(App);
  await flushPromises();

  expect(wrapper.get(".app-shell").attributes("style")).toContain("--app-bg-image");
  expect(wrapper.get(".app-shell").attributes("style")).toContain("Pipi");
});
```

- [ ] **Step 2: Run App test to verify failure**

Run:

```bash
npm --workspace @travel-planner-agent/desktop run test -- App.test.ts
```

Expected: FAIL because `.app-shell` has no inline background custom property.

- [ ] **Step 3: Import the image in App.vue**

In `apps/desktop/src/App.vue`, add the import after component imports:

```ts
import pipiBackground from "../../../ref_info/Pipi.jpg";
```

Add a computed style object:

```ts
const shellStyle = computed(() => ({
  "--app-bg-image": `url("${pipiBackground}")`,
}));
```

Change the shell element:

```vue
<main class="app-shell" :style="shellStyle">
```

- [ ] **Step 4: Apply readable background CSS**

In `apps/desktop/src/styles.css`, update `body` and `.app-shell`:

```css
body {
  margin: 0;
  min-width: 960px;
  background: #edf0f2;
}

.app-shell {
  min-height: 100vh;
  padding: 20px;
  background:
    linear-gradient(rgb(237 240 242 / 82%), rgb(237 240 242 / 90%)),
    var(--app-bg-image);
  background-size: cover;
  background-position: center;
  background-attachment: fixed;
}
```

Keep existing panel backgrounds as solid or near-solid white so form fields, history rows, and report content remain readable.

- [ ] **Step 5: Run focused frontend tests and build**

Run:

```bash
npm --workspace @travel-planner-agent/desktop run test -- App.test.ts
npm --workspace @travel-planner-agent/desktop run build
```

Expected: PASS. The build must prove Vite resolves `../../../ref_info/Pipi.jpg`.

- [ ] **Step 6: Commit this task**

```bash
git add apps/desktop/src/App.vue apps/desktop/src/styles.css apps/desktop/src/App.test.ts
git commit -m "feat: apply reference background image"
```

---

### Task 4: Full Verification and Manual UI Check

**Files:**
- No new source files.
- Review: `apps/desktop/src/components/report/TicketCards.vue`
- Review: `apps/desktop/src/components/report/AccommodationCards.vue`
- Review: `apps/desktop/src/components/HistoryView.vue`
- Review: `apps/desktop/src/App.vue`
- Review: `apps/desktop/src/styles.css`

**Interfaces:**
- Consumes: all previous task outputs.
- Produces: verified app behavior for concise report display, history deletion, and background image rendering.

- [ ] **Step 1: Run full automated verification**

Run:

```bash
npm test
```

Expected: PASS for Python, Rust, frontend tests, frontend build, and protocol smoke.

- [ ] **Step 2: Start the frontend dev server for visual QA**

Run:

```bash
npm --workspace @travel-planner-agent/desktop run dev -- --host 127.0.0.1 --port 1420
```

Expected: Vite prints a local URL using `127.0.0.1:1420`. If port 1420 is already occupied, rerun with `--port 1421`.

- [ ] **Step 3: Check the report pages manually**

Open the local URL and verify:

```text
Ticket page:
- Outbound section contains no more than 4 rows.
- Return section contains no more than 4 rows.
- Each ticket row shows route stations, departure-arrival time, duration, and price only.
- Train number, seat inventory, outside-window note, and recommendation reason are not shown.

Hotel page:
- The page contains no more than 6 hotel cards.
- Each visible card keeps existing hotel fields when present: name, location, room, price, cancellation, reason.

History page:
- Each history row has open, export, and delete icon buttons.
- Clicking delete removes the row and it stays gone after refresh.

Global page:
- Pipi.jpg is visible as the page background.
- Foreground panels remain readable.
```

- [ ] **Step 4: Stop the dev server**

Stop the process started in Step 2 with `Ctrl+C` in that terminal.

- [ ] **Step 5: Inspect git status**

Run:

```bash
git status --short
```

Expected: only intended source/test files are modified, plus existing untracked `.superpowers/sdd/*` files if they were already present. Do not stage `.superpowers/sdd/*`.

- [ ] **Step 6: Final commit if previous task commits were not made**

If Tasks 1-3 were implemented without separate commits, create one scoped commit:

```bash
git add apps/desktop/src/components/report/TicketCards.vue apps/desktop/src/components/report/AccommodationCards.vue apps/desktop/src/components/PlanReportView.test.ts apps/desktop/src-tauri/src/history_store.rs apps/desktop/src-tauri/src/lib.rs apps/desktop/src/api/tauri.ts apps/desktop/src/components/HistoryView.vue apps/desktop/src/App.vue apps/desktop/src/App.test.ts apps/desktop/src/styles.css
git commit -m "feat: refine report UI and history"
```

Expected: commit succeeds without staging `.superpowers/sdd/*` or unrelated files.

---

## Self-Review

- Spec coverage: Task 1 covers concise ticket display, four outbound/return rows, and six hotel recommendations. Task 2 covers real history deletion. Task 3 covers `ref_info/Pipi.jpg` as background. Task 4 covers full verification and manual QA.
- Placeholder scan: no implementation step relies on unresolved placeholders; every code-facing step includes exact file paths, snippets, commands, and expected outcomes.
- Type consistency: Rust helper, Tauri command, TypeScript API wrapper, Vue event name, and test names are consistent: `delete_history_report`, `delete_history`, `deleteHistory`, and `delete`.
