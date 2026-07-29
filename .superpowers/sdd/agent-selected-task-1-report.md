# Task 1 Report

Status: DONE_WITH_CONCERNS

## Changes

- Added `HOTEL_SEARCH_POOL_LIMIT = 30` while retaining `HOTEL_RECOMMENDATION_LIMIT = 6`.
- Changed the Hotel MCP request payload size to 30.
- Added an explicit `limit` parameter to `_rank_live_hotel_options`, defaulting to 6.
- Updated synchronous and asynchronous live hotel fetches to return up to 30 deduplicated, ranked candidates.
- Added the 30-candidate deduplication regression test.

## Verification

- Focused test failed before implementation with `len(options) == 6` instead of 30.
- Focused test passed after implementation: 1 passed.
- Full live hotel test suite passed: 12 passed.
- `git diff --check` passed.

## Second Fix Review Findings

- Capped final `report.accommodations` to `HOTEL_RECOMMENDATION_LIMIT` after agent output and fallback resolution, covering populated agent responses as well as live-hotel fallback responses.
- Added a regression for an agent-produced 30-hotel accommodation list being capped to six.

Verification:

- `D:\\anaconda\\envs\\langchain1.2\\python.exe -m pytest sidecar/tests/test_orchestrator.py::test_generate_plan_caps_agent_accommodations_at_recommendation_limit sidecar/tests/test_orchestrator.py -k accommodation -q` -> 4 passed, 29 deselected.
- `D:\\anaconda\\envs\\langchain1.2\\python.exe -m pytest sidecar/tests/test_orchestrator.py -q` -> 32 passed.
- `git diff --check` reports pre-existing whole-file line-ending whitespace warnings in `sidecar/tests/test_orchestrator.py`; no unrelated files were modified by this fix.

## Concern

The test snippet in the brief contained a malformed f-string with a missing opening `{` before `call_index`. The delimiter was corrected so the required test could execute; no behavioral value was changed.

## Commit

The requested commit was created with subject `feat: expand hotel MCP candidate pool`.

## Fix Review Findings

- Removed the per-provider six-item truncation from `_accommodations_from_hotel_payload()`; each payload now contributes up to `HOTEL_SEARCH_POOL_LIMIT` candidates before global dedupe and ranking.
- Capped the live-hotel fallback in `agent_orchestrator.py` at `HOTEL_RECOMMENDATION_LIMIT`.
- Added regressions for a 30-hotel provider payload and a 30-hotel fallback response.

Verification:

- `D:\\anaconda\\envs\\langchain1.2\\python.exe -m pytest sidecar/tests/test_live_hotel.py sidecar/tests/test_orchestrator.py -q` -> 44 passed.
- `git diff --check` passed.

## Final Review Fix

- Restored `agent_orchestrator.py` behavior from `43d871a`, removing the unrelated EvidenceBundle, transport-candidate, and hotel-reason strategy changes from `f29b6bb`.
- Kept the live-hotel fallback cap and added the final `report.accommodations` cap after fallback and reason handling.
- Added the populated-agent accommodation-cap regression and normalized `test_orchestrator.py` line endings to LF.

Verification:

- Focused cap tests: 2 passed.
- `D:\\anaconda\\envs\\langchain1.2\\python.exe -m pytest sidecar/tests/test_live_hotel.py sidecar/tests/test_orchestrator.py -q` -> 43 passed.
