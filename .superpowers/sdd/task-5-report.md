# Task 5 Report: Ticket candidates by direction

## Delivered

- Split transport candidates into fixed outbound and return sections.
- Limit each direction to three cards.
- Show each candidate's seat summary and the `时段外备选` label when applicable.
- Replace the combined transport empty state with `暂未获得去程车次` and `暂未获得返程车次`.
- Leave the accommodation section unchanged.

## TDD evidence

1. Added the grouping, seat-summary, out-of-window-label, and direction-empty-state assertions.
2. Ran `npm.cmd test -- PlanReportView.test.ts` before implementation: it failed because the prior view omitted seat summaries and used a single combined empty state.
3. Implemented the smallest presentation-only change, then reran the focused test successfully.

## Verification

- `npm.cmd test -- PlanReportView.test.ts` — 1 file, 6 tests passed.
- `npm.cmd test` — 3 files, 14 tests passed.
- `npm.cmd run build` — `vue-tsc --noEmit` and Vite production build passed.

## Scope

Only the desktop report component and its test were changed; no schema, sidecar, or backend work was included.

## Review follow-up

- Corrected the accommodation-preservation test after the two transport grids shifted the accommodation grid from index 1 to index 2.
- Re-ran the focused report test (6 passed), full frontend suite (14 passed), and production build (passed).
