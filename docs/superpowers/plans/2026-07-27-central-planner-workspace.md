# Central Planner Workspace Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convert the planner tab into a central canvas workflow: input-first before generation, progress-first while generating, report-first after generation with a collapsible edit panel.

**Architecture:** Keep existing Vue components and Tauri API contracts. Add app-level state for the last submitted `PlanRequest`, expose it as a generated-report summary, and allow `PlannerForm` to rehydrate from that request when editing.

**Tech Stack:** Vue 3, TypeScript, Vite, Vitest, @vue/test-utils.

## Global Constraints

- Do not change the backend `PlanRequest` or `PlanReport` contracts.
- Keep existing planner, history, settings, and report component responsibilities.
- Avoid new dependencies.
- Preserve all existing tests.

---

### Task 1: Planner Form Rehydration

**Files:**
- Modify: `apps/desktop/src/components/PlannerForm.vue`
- Modify: `apps/desktop/src/components/PlannerForm.test.ts`

**Interfaces:**
- Consumes: `PlanRequest`
- Produces: optional prop `initialRequest?: PlanRequest`

- [x] Add a failing test that mounts `PlannerForm` with `initialRequest` and expects city, date, time, budget, preference, and freeform fields to render those values.
- [x] Implement `initialRequest` support by assigning request fields into the reactive form on mount and when the prop changes.
- [x] Run `npm --workspace @travel-planner-agent/desktop run test -- PlannerForm.test.ts`.

### Task 2: Central Planner Workflow

**Files:**
- Modify: `apps/desktop/src/App.vue`
- Modify: `apps/desktop/src/App.test.ts`

**Interfaces:**
- Consumes: `PlanRequest`, `PlanReport`
- Produces: `lastRequest`, `editingRequest`, generated-plan summary bar, edit-condition toggle

- [x] Add failing tests for empty input canvas, generated report summary, collapsed form after generation, and reopening the form with `修改条件`.
- [x] Set `lastRequest` when generation starts and collapse the form when the report is ready.
- [x] Show a central input canvas when no report exists, a progress canvas while generating, and a report canvas after generation.
- [x] Run `npm --workspace @travel-planner-agent/desktop run test -- App.test.ts`.

### Task 3: Layout Styling

**Files:**
- Modify: `apps/desktop/src/styles.css`

**Interfaces:**
- Consumes: app classes from `App.vue`
- Produces: central canvas, criteria summary, progress workspace, report-focused layout, responsive stacking

- [x] Add CSS for central planner shell, input canvas, criteria summary, report canvas, and edit panel.
- [x] Ensure the layout stacks cleanly below desktop widths.
- [x] Run full frontend tests and build.
