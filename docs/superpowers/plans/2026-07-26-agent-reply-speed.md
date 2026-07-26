# Agent Reply Speed Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the app show generated travel-plan results sooner by removing avoidable post-generation blocking work.

**Architecture:** Keep the generation path focused on the model result, then update history in the background with local state changes instead of a full reload. Preserve the existing Rust sidecar and Tauri command boundary; only trim the slow UI follow-up work.

**Tech Stack:** Vue 3, TypeScript, Tauri, Rust, Vitest

## Global Constraints

- Do not block the visible report on history persistence work.
- Keep the current Rust sidecar architecture.
- Preserve existing plan/history/report data shapes.

---

### Task 1: Render the result before history work finishes

**Files:**
- Modify: `apps/desktop/src/App.vue:55-69`
- Test: `apps/desktop/src/App.test.ts`

**Interfaces:**
- Consumes: `generatePlan(request)`, `saveHistory(report)`
- Produces: a `createPlan()` flow that shows the report as soon as generation resolves

- [ ] **Step 1: Write the failing test**

```ts
test("shows the generated report before history persistence finishes", async () => {
  const saveHistoryPending = new Promise<unknown>(() => {});
  api.saveHistory.mockReturnValueOnce(saveHistoryPending);
  const wrapper = mount(App);
  await flushPromises();

  wrapper.findComponent(PlannerForm).vm.$emit("submit-plan", request);
  await flushPromises();

  expect(wrapper.text()).toContain("杭州");
  expect(wrapper.text()).not.toContain("正在生成");
});
```

- [ ] **Step 2: Run the targeted test and verify it fails**

Run: `npm --workspace @travel-planner-agent/desktop run test -- --runInBand src/App.test.ts`
Expected: the new test fails because the UI stays in the generating state until history writes finish

- [ ] **Step 3: Update the implementation**

```ts
async function createPlan(request: PlanRequest) {
  generating.value = true;
  progress.value = null;
  error.value = "";
  try {
    const generated = await generatePlan(request);
    report.value = generated;
    generating.value = false;
    void persistGeneratedReport(generated);
  } catch (reason) {
    error.value = `生成失败：${String(reason)}`;
    generating.value = false;
  }
}

async function persistGeneratedReport(generated: PlanReport) {
  try {
    const saved = await saveHistory(generated);
    historyEntries.value = [saved, ...historyEntries.value.filter((entry) => entry.id !== saved.id)];
  } catch (reason) {
    error.value = `保存历史记录失败：${String(reason)}`;
  }
}
```

- [ ] **Step 4: Run the targeted test and verify it passes**

Run: `npm --workspace @travel-planner-agent/desktop run test -- --runInBand src/App.test.ts`
Expected: the new test passes and existing App tests still pass

- [ ] **Step 5: Commit**

```bash
git add apps/desktop/src/App.vue apps/desktop/src/App.test.ts
git commit -m "perf: show generated reports sooner"
```

### Task 2: Remove full history reloads after save and delete

**Files:**
- Modify: `apps/desktop/src/App.vue:71-117`
- Test: `apps/desktop/src/App.test.ts`

**Interfaces:**
- Consumes: `saveHistory(report)`, `deleteHistory(id)`, `listHistory()`
- Produces: local list updates that avoid extra `listHistory()` calls after save/delete

- [ ] **Step 1: Write the failing tests**

```ts
test("adds a saved history entry without refreshing the full list", async () => {
  const savedEntry = { id: "6d83e652-2f80-44da-8834-e2dd91fabd90", title: "杭州 · 2026-08-10 至 2026-08-12", created_at: "2026-07-18T00:00:00Z", report };
  api.saveHistory.mockResolvedValueOnce(savedEntry);
  const wrapper = mount(App);
  await flushPromises();

  wrapper.findComponent(PlannerForm).vm.$emit("submit-plan", request);
  await flushPromises();

  expect(api.listHistory).toHaveBeenCalledOnce();
  expect(wrapper.text()).toContain(savedEntry.title);
});

test("removes a history entry without reloading the full list", async () => {
  const historyEntry = { id: "6d83e652-2f80-44da-8834-e2dd91fabd90", title: "History entry", created_at: "2026-07-18T00:00:00Z", report };
  api.listHistory.mockResolvedValueOnce([historyEntry]);
  const wrapper = mount(App);
  await flushPromises();

  await wrapper.get("#history-tab").trigger("click");
  await flushPromises();
  await wrapper.get('[data-testid="delete-history"]').trigger("click");
  await flushPromises();

  expect(api.listHistory).toHaveBeenCalledTimes(1);
  expect(wrapper.text()).not.toContain(historyEntry.title);
});
```

- [ ] **Step 2: Run the targeted test and verify it fails**

Run: `npm --workspace @travel-planner-agent/desktop run test -- --runInBand src/App.test.ts`
Expected: both tests fail because the app still refreshes history from disk

- [ ] **Step 3: Update the implementation**

```ts
async function createPlan(request: PlanRequest) {
  generating.value = true;
  progress.value = null;
  error.value = "";
  try {
    const generated = await generatePlan(request);
    report.value = generated;
    generating.value = false;
    void persistGeneratedReport(generated);
  } catch (reason) {
    error.value = `生成失败：${String(reason)}`;
    generating.value = false;
  }
}

async function persistGeneratedReport(generated: PlanReport) {
  try {
    const saved = await saveHistory(generated);
    historyEntries.value = [saved, ...historyEntries.value.filter((entry) => entry.id !== saved.id)];
  } catch (reason) {
    error.value = `保存历史记录失败：${String(reason)}`;
  }
}

async function removeHistory(entry: HistoryEntry) {
  if (deletingHistoryId.value || !window.confirm("确定要删除这条历史记录吗？")) {
    return;
  }

  deletingHistoryId.value = entry.id;
  error.value = "";
  try {
    await deleteHistory(entry.id);
    historyEntries.value = historyEntries.value.filter((item) => item.id !== entry.id);
  } catch (reason) {
    error.value = `删除历史记录失败：${String(reason)}`;
  } finally {
    deletingHistoryId.value = null;
  }
}
```

- [ ] **Step 4: Run the targeted test and verify it passes**

Run: `npm --workspace @travel-planner-agent/desktop run test -- --runInBand src/App.test.ts`
Expected: all App tests pass, including the new no-refresh assertions

- [ ] **Step 5: Commit**

```bash
git add apps/desktop/src/App.vue apps/desktop/src/App.test.ts
git commit -m "perf: avoid full history refreshes"
```

### Task 3: Verify the performance-sensitive paths still pass

**Files:**
- Modify: `apps/desktop/src/App.test.ts`
- Verify: `apps/desktop/src-tauri/src/history_store.rs`

**Interfaces:**
- Consumes: the existing Tauri commands and history store behavior
- Produces: confirmation that the response-speed change did not break the app

- [ ] **Step 1: Keep the App tests aligned with the new flow**

```ts
expect(api.saveHistory).toHaveBeenCalledWith(report);
expect(api.deleteHistory).toHaveBeenCalledWith(historyEntry.id);
```

- [ ] **Step 2: Run the frontend test file**

Run: `npm --workspace @travel-planner-agent/desktop run test -- --runInBand src/App.test.ts`
Expected: 0 failing tests

- [ ] **Step 3: Run the Rust tests that cover history and sidecar plumbing**

Run: `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml history_store sidecar_manager`
Expected: 0 failing tests

- [ ] **Step 4: Commit**

```bash
git add apps/desktop/src/App.test.ts apps/desktop/src-tauri/src/history_store.rs
git commit -m "test: cover faster response flow"
```
