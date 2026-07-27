# Task 2 Report: Deterministic Hotel Selection Assembly Layer

## Status

DONE

## Requirements handled

- Added `SelectedHotelRecommendation` with the required `hotel_id`, `name`, and validated `reason` fields.
- Added `SelectedHotelRecommendations` with a maximum of six selections.
- Added deterministic `_assemble_selected_hotels` behavior:
  - Matches by normalized `hotel_id` first, then normalized name.
  - Ignores unknown selections.
  - Rejects blank or blocked reasons.
  - Deduplicates selections while preserving model order.
  - Caps output at the requested limit.
  - Preserves provider-supplied hotel facts and replaces only `reason`.
- Did not implement LLM invocation or `select_hotel_recommendations`; that remains assigned to Task 3.
- Added focused tests for fact preservation, unknown selection rejection, deduplication, and the six-item limit.

## Test evidence

Initial test-first run:

```text
ModuleNotFoundError: No module named 'travel_planner_agent.hotel_selection'
```

Final run:

```text
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_hotel_selection.py -v
3 passed in 0.03s
```

`git diff --check` completed without whitespace errors.

## Commit

`0f9b46e feat: assemble selected hotel recommendations`

## Concerns

The working tree contains unrelated pre-existing changes and untracked files; they were left untouched. The brief's embedded sample strings were encoding-corrupted, so the focused tests use equivalent valid ASCII fixture values while asserting the required behavior.

## Fix evidence

- Added the public `select_hotel_recommendations` interface with deterministic first-`limit` fallback behavior and no model invocation or prompt parsing.
- Made blocked internal-tooling term checks case-insensitive for MCP, RAG, JSON, payload, and tool; added lowercase regression coverage.
- Verification: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_hotel_selection.py -v` passed with 5 tests; `git diff --check` passed.

- Re-review fix: deterministic fallback now returns only candidates with `realtime_verified is True`, and selection assembly matches only verified candidates.
- Added `_assemble_or_fallback` for usable model selections with deterministic verified-candidate fallback when selections are invalid or blocked.
- Added mixed verified/unverified coverage for public fallback, unverified selection rejection, and invalid/blocked selection fallback.

- Final edge-case fix: `_assemble_or_fallback` now accepts assembled selections only when the effective selection prefix is fully valid and usable; mixed valid/unknown and mixed valid/blocked selections fall back to the deterministic verified prefix.
- Final edge-case fix: `_assemble_selected_hotels` returns `[]` for non-positive limits.
- Verification: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_hotel_selection.py -v` passed with 11 tests; `git diff --check` passed.

- Empty-selection fix: _assemble_or_fallback now treats an empty selection response as unusable and falls back to the deterministic verified prefix; added regression coverage.
- Verification: D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_hotel_selection.py -v passed with 12 tests; git diff --check -- sidecar/travel_planner_agent/hotel_selection.py sidecar/tests/test_hotel_selection.py reported only Git line-ending conversion warnings.
