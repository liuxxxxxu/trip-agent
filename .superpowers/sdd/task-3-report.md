# Task 3 Report: Baidu Pagination and Image Enrichment

## Status

DONE

## Implementation

- Added Wikimedia image lookup integration to `sidecar/travel_planner_agent/tools/maps.py`.
- Added bounded Baidu pagination with `BAIDU_ATTRACTION_MAX_PAGES = 3`, page size 10, and a six-attraction target.
- Added whitespace-insensitive, case-insensitive attraction-name deduplication across pages.
- Kept verified POIs when fewer than six are available after all pages, and retained the area-level fallback when no verified POIs are returned.
- Added image metadata enrichment for matched Wikimedia images.
- Updated tool-wrapper JSON expectations for the Recommendation image metadata fields.

## Tests

The new focused regression tests were first run before implementation and failed as expected because `maps.py` did not expose `fetch_wikimedia_image`.

After implementation, the following focused tests passed:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_fetch_baidu_attractions_returns_first_six_valid_pois sidecar\tests\test_tools.py::test_fetch_baidu_attractions_requests_next_page_when_first_page_has_too_few sidecar\tests\test_tools.py::test_fetch_baidu_attractions_deduplicates_names_across_pages sidecar\tests\test_tools.py::test_fetch_baidu_attractions_returns_verified_pois_when_all_pages_still_under_target sidecar\tests\test_tools.py::test_fetch_baidu_attractions_enriches_wikimedia_image_fields sidecar\tests\test_tools.py::test_maps_tool_wrapper_delegates_and_returns_recommendations -v
```

Result: 6 passed.

Full verification command:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py sidecar\tests\test_wikimedia_images.py -q
```

Result: 39 passed in 0.63s.

## Commit

- `7e0e496 feat: page baidu attractions and enrich images`

## Scope

The commit contains only the requested files:

- `sidecar/travel_planner_agent/tools/maps.py`
- `sidecar/tests/test_tools.py`

Pre-existing unrelated working-tree changes were preserved and were not staged or committed.

## Review-Finding Fix

- Wrapped Wikimedia image lookup failures in `_enrich_recommendation_image` so a failed lookup leaves the recommendation's image fields empty and does not discard the verified Baidu POI.
- Added `test_fetch_baidu_attractions_keeps_pois_when_wikimedia_lookup_raises` covering the raised-exception path and empty image metadata.

### Verification

Focused regression command:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_fetch_baidu_attractions_keeps_pois_when_wikimedia_lookup_raises -v
```

Result: 1 passed in 0.62s.

Task 3 focused test group:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_fetch_baidu_attractions_returns_first_six_valid_pois sidecar\tests\test_tools.py::test_fetch_baidu_attractions_requests_next_page_when_first_page_has_too_few sidecar\tests\test_tools.py::test_fetch_baidu_attractions_deduplicates_names_across_pages sidecar\tests\test_tools.py::test_fetch_baidu_attractions_returns_verified_pois_when_all_pages_still_under_target sidecar\tests\test_tools.py::test_fetch_baidu_attractions_enriches_wikimedia_image_fields sidecar\tests\test_tools.py::test_maps_tool_wrapper_delegates_and_returns_recommendations -v
```

Result: 6 passed in 0.67s.
