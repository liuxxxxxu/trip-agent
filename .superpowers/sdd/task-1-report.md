# Task 1 Report: Define time-range and candidate contracts

## Delivered

- Added four required `PlanRequest` time-window fields immediately after the date fields.
- Added reusable strict 24-hour `TimeOfDay` validation using
  `^(?:[01]\\d|2[0-3]):[0-5]\\d$`.
- Added lexical start-before-end validation for outbound and return windows with the required error messages.
- Added `outside_requested_time_window`, defaulting to `False`, to Python `TransportOption` and as a required boolean in TypeScript.
- Updated affected `sidecar/tests` request payloads and the desktop app test fixture with `08:00`, `12:00`, `14:00`, `19:00` in field order.
- Added schema coverage for valid windows, malformed times, reversed outbound windows, and the candidate-flag default.

## TDD evidence

Before production changes, `python -m pytest sidecar/tests/test_schemas.py` failed as expected: 5 failures for the missing time-window fields and missing transport candidate flag.

After the minimal schema implementation, the same focused suite passed: 11 passed.

## Verification

- `python -m pytest sidecar/tests/test_schemas.py sidecar/tests/test_agent_runtime.py sidecar/tests/test_stdio_server.py` — 28 passed.
- `npm.cmd --prefix apps/desktop run test -- --run src/App.test.ts` — 1 test passed.
- `git diff --check` — passed.

## Full Python suite limitation

The required `python -m pytest sidecar/tests` command was executed but stopped during collection with 4 errors because this environment does not have `langchain` or `langchain_core` installed. The affected modules are `test_agent_factory.py`, `test_orchestrator.py`, `test_rag.py`, and `test_tools.py`; this is an environment dependency issue, not a Task 1 test assertion failure.

## Contract consumer follow-up

Review identified two TypeScript consumers that needed to satisfy the newly required contracts.

- Initialized the four `PlanRequest` time-window fields to empty strings in `PlannerForm.vue`.
- Added `outside_requested_time_window: false` to every `TransportOption` fixture in `PlanReportView.test.ts`.

### Follow-up TDD and verification

Before these fixes, `npm.cmd --prefix apps/desktop run build` failed with the expected TypeScript errors for the missing `PlanRequest` fields and the three missing `TransportOption` flags. After the minimal updates:

- `npm.cmd --prefix apps/desktop run build` — passed.
- `npm.cmd --prefix apps/desktop run test -- --run src/components/PlanReportView.test.ts src/App.test.ts` — 6 tests passed.
- `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests -q --basetemp sidecar/.pytest-tmp` — 67 passed.
