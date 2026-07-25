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

## Review-Finding Fix

- Changed accommodation downgrades to clear the hotel name instead of creating a
  synthetic `未取得{city}可核验酒店` name, then filtered non-concrete entries from
  the runtime report.
- Expanded generic-name detection for blank values, `未命名住宿`, `淮南连锁酒店`,
  and `station area chain hotel`.
- Added a frontend filter and a plain empty state so generic guidance and its
  location, reason, and metadata cannot render as hotel cards.

### Verification

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_generic_accommodation_names_are_detected sidecar\tests\test_tools.py::test_downgrade_to_accommodation_guidance_keeps_area_but_not_fake_hotel sidecar\tests\test_agent_runtime.py -v
npm.cmd --prefix apps/desktop run test -- PlanReportView.test.ts
git diff --check
```

Results: 79 focused Python tests passed; 10 desktop tests passed; `git diff --check`
completed with no whitespace errors.

## Re-review Fix: Evidence-Backed Hotel Cards Only

- Updated runtime report filtering so only accommodations with
  `realtime_verified=True` remain in final report data. This removes unverified
  concrete-looking entries such as `Fabricated Hotel`, rather than merely
  clearing their metadata.
- Strengthened the desktop accommodation filter with the same verification
  condition as a defensive display guard.
- Updated the runtime regression to expect `Fabricated Hotel` to be removed,
  and updated the desktop regression to confirm an unverified
  concrete-looking hotel produces no `hotel-card` and shows the empty state.
- Hotel cards continue to contain only name, location, and reason. No booking,
  reservation, or MCP lifecycle behavior was added.

### Re-review Verification

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_generic_accommodation_names_are_detected sidecar\tests\test_tools.py::test_downgrade_to_accommodation_guidance_keeps_area_but_not_fake_hotel sidecar\tests\test_agent_runtime.py -v
npm.cmd --prefix apps/desktop run test -- PlanReportView.test.ts
git diff --check
```

Results: 79 focused Python tests passed; 10 desktop tests passed; `git diff --check`
completed with no whitespace errors.
