# Task 6 Report: Richer Baidu Attraction Recommendations

## Status

DONE

## Implementation

- Added `_preference_text` to consistently join preference tags and provide a first-visit fallback.
- Added `_build_attraction_reason`, producing Baidu POI, historical-cultural, sightseeing-value, preference-match, location, and optional rating sections.
- Updated Baidu-backed recommendations to use the richer reason builder.
- Updated area-level fallback copy to readable Chinese while preserving its unverified status and location note.
- Added assertions covering the required reason sections and rating output.

## TDD Evidence

1. Added the five required reason assertions.
2. Ran the focused test before implementation: it failed because the existing reason was terse English and did not contain the new sections.
3. Implemented the minimal helper-based behavior.
4. Ran the two required attraction tests: `2 passed`.
5. Ran the full `sidecar/tests/test_tools.py` module: `24 passed`.

## Self-Review

- The production diff is limited to `sidecar/travel_planner_agent/tools/maps.py`.
- The test diff is limited to the specified Baidu attraction test in `sidecar/tests/test_tools.py`.
- Existing request parameters, rating extraction, location normalization, fallback behavior, and `realtime_verified` flags remain intact.
- `git diff --check` completed without whitespace errors.

## Commit

- `fd74b3f fix: enrich attraction recommendations`

## Concerns

None. The worktree contains pre-existing unrelated Task 1-5 report/brief changes, which were not modified or staged.

## Review Follow-up

- Updated attraction reasons to extract scalar Baidu POI `tag`, `category`, `type`, and descriptive detail fields from both the result and `detail_info` payloads.
- Historical-cultural and sightseeing-value sections now cite returned metadata when available; otherwise they explicitly limit the claim to fields Baidu confirmed and direct users to official context, opening times, transport, and itinerary constraints.
- Removed unsupported universal claims that every POI has historical-cultural importance or is a half-day core attraction.
- Strengthened both area-fallback tests with readable Chinese copy and replacement-character checks while preserving `realtime_verified=False`.

## Review Test Summary

- Focused attraction tests: `4 passed`.
- Full `sidecar/tests/test_tools.py`: `25 passed`.
- `git diff --check`: passed with no whitespace errors.

## Second Re-review Fix

- Restricted historical-cultural evidence to explicitly named history/culture fields or values with clear historical-cultural markers. Generic Baidu `tag`, `category`, and `type` metadata no longer becomes a historical-cultural claim.
- Kept generic metadata on the cautious path: Baidu confirms the POI identity, location, and rating when supplied, but does not provide enough historical-cultural detail.
- Strengthened both area-level fallback tests to check readable Chinese in all visible fields (`name`, `reason`, and `location_note`) and reject replacement-character and common mojibake markers.

## Second Re-review Test Summary

- Focused attraction tests: `4 passed`.
- Full `sidecar/tests/test_tools.py`: `25 passed`.
- `git diff --check`: passed with no whitespace errors.

## Third Re-review Fix

- Removed `tag`, `category`, and `type` from historical-cultural evidence extraction. Only substantive values from explicit history/culture or descriptive fields can support that section.
- Added coverage proving generic `tag`, `category`, and `type` values of `museum` retain the cautious no-evidence wording.
- Added an empty-preference fallback test that verifies the visible reason uses `首次到访` and that all visible fields are free of replacement-character and common mojibake markers.

## Third Re-review Test Summary

- Focused attraction tests: `6 passed`.
- Full `sidecar/tests/test_tools.py`: `27 passed`.
- `git diff --check`: passed with no whitespace errors.
