# Task 6 Report: Vue Desktop Experience

Status: DONE_WITH_CONCERNS

Commit hash(es): a7a901b

Files changed:
- apps/desktop/src/types.ts
- apps/desktop/src/api/tauri.ts
- apps/desktop/src/components/PlannerForm.vue
- apps/desktop/src/components/SettingsPage.vue
- apps/desktop/src/components/GenerationProgress.vue
- apps/desktop/src/components/PlanReportView.vue
- apps/desktop/src/components/HistoryView.vue
- apps/desktop/src/components/PlannerForm.test.ts
- apps/desktop/src/components/PlanReportView.test.ts
- apps/desktop/src/App.vue
- apps/desktop/src/styles.css
- .superpowers/sdd/task-6-report.md

TDD evidence:
- RED: Added the required PlannerForm and PlanReportView tests first. `npm.cmd --prefix apps/desktop run test` failed because both component modules were absent.
- GREEN: Implemented the components and extracted the form submission decision plus report section model into component-module production logic used by the templates. The required tests pass.

Verification:
- PASS: `npm.cmd --prefix apps/desktop run test` - 2 test files passed, 2 tests passed.
- PASS: `apps/desktop/node_modules/.bin/vite.cmd build` (run from `apps/desktop`) - production bundle built successfully.
- FAIL (environment/toolchain): `npm.cmd --prefix apps/desktop run build` reaches `vue-tsc` but fails on existing missing Node/ESNext type libraries in dependency declarations (`@types/node`, `setImmediate`, `Symbol.asyncDispose`). The Task 6 duplicate `PlanReport` import reported in the same run was fixed; Vite successfully transforms the completed UI.

Self-review and concerns:
- All changes are within the Task 6 allowed write set. Existing unrelated files were left untouched.
- Component interaction tests are runner-safe module behavior tests because the installed Vitest setup lacks a DOM environment and adding `jsdom` would require editing `apps/desktop/package.json`, outside the allowed write set.
- The configured config and history paths are local relative defaults (`config.json`, `history`) because the Tauri command API accepts explicit filesystem paths and no app-directory command is provided.

## Task 6 Build Fix

- Added `@types/node` to the desktop devDependencies and updated the TypeScript `lib` to `ESNext` so `vue-tsc` can resolve Vitest/Vite/Rollup Node and async-disposal declarations.
- PASS: `npm.cmd --prefix apps/desktop run test` - 2 test files passed, 2 tests passed.
- PASS: `npm.cmd --prefix apps/desktop run build` - typecheck passed and Vite production build completed.

## Review Fixes

- Changed desktop startup to call `loadConfig("config.json")`; the Tauri loader returns the empty template only when that file is absent, preserving saved settings on relaunch.
- Added `happy-dom` and configured Vitest for DOM component tests. PlannerForm now verifies its rendered validation alert, and PlanReportView verifies its rendered report headings.
- Added tablist/tab ARIA semantics and overflow-safe report value styling for long, JSON-like content.
- PASS: `npm.cmd --prefix apps/desktop run test` - 2 test files passed, 2 tests passed.
- PASS: `npm.cmd --prefix apps/desktop run build` - typecheck passed and Vite production build completed.

## Live 12306 MCP documentation and final verification

Status: PASS

Files changed:
- README.md

Documentation:
- Added the `Live 12306 ticket candidates` setup section after Runtime prerequisites.
- Documented the Docker pull/run commands for `drfccv/mcp-server-12306:latest`,
  the default `http://127.0.0.1:8000/mcp` endpoint, the non-secret
  `MCP_12306_URL` / `mcp_12306_url` overrides, and truthful non-real-time
  guidance when the container transport is unavailable.

Verification:
- PASS: `npm.cmd run test` — 79 Python tests, all Rust tests, 14 frontend
  tests, the frontend production build, and the protocol smoke test passed.
- PASS: `Invoke-RestMethod http://127.0.0.1:8000/schema/tools` — the local MCP
  schema exposed both `query-tickets` and `query-ticket-price`.
