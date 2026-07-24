# Task 3 Report: Concrete Hotel Output and Three-Field Hotel Cards

## Status

Completed and self-reviewed.

## Changes

- Added generic accommodation-name detection and downgrade helpers in
  `sidecar/travel_planner_agent/tools/accommodation.py`.
- Downgraded generic hotel names in the agent runtime before handling ordinary
  non-real-time recommendations, preserving area guidance while clearing
  unverified hotel details.
- Replaced the accommodation fallback reason with readable Chinese guidance.
- Simplified hotel cards to show only name, location, and reason.
- Updated runtime and desktop assertions for the new concrete-hotel contract.

## TDD Evidence

1. Added the specified helper tests and ran them before implementation.
   They failed with an `ImportError` because the helpers did not exist.
2. Added the helper/runtime implementation. The English generic-name assertion
   initially failed because whitespace had been removed from the input but not
   from the marker. Normalizing marker whitespace fixed the required behavior.
3. Updated the desktop report-view test before the template change. It failed
   because room, price, and cancellation details were still rendered.
4. Removed the metadata block and reran the focused suite.

## Verification

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_generic_accommodation_names_are_detected sidecar\tests\test_tools.py::test_downgrade_to_accommodation_guidance_keeps_area_but_not_fake_hotel sidecar\tests\test_agent_runtime.py -v
npm.cmd --prefix apps/desktop run test -- PlanReportView.test.ts
```

Results: 79 Python tests passed; 9 desktop tests passed.

## Self-Review

- Confirmed generic names are downgraded before evidence-status handling.
- Confirmed downgrades preserve an existing area and clear hotel identity,
  price, room, cancellation, and real-time verification fields.
- Confirmed only the three requested fields remain in hotel cards.
- Ran `git diff --check`; no whitespace errors found.
