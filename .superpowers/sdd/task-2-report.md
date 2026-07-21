# Task 2 Report: Load Optional Hotel MCP Tools

## Status

Completed.

## Changes

- Added `ServiceConfig.mcp_hotel_url: str | None = None`, exposed it from
  `as_dict`, and loaded it from `MCP_HOTEL_URL` / `mcp_hotel_url` using the
  established environment, app-config, and dotenv precedence.
- Added asynchronous and synchronous hotel MCP loaders. The synchronous loader
  follows the 12306 loader contract: it rejects calls from a running event loop
  and returns an empty list for HTTP, MCP, and OS connection failures.
- Added configured hotel MCP tools to the travel butler agent without changing
  the existing 12306-only transport fallback calculation.
- Increased the tool-call allowance from 16 to 22 and added the required hotel
  real-time evidence guidance to the system prompt.
- Added focused tests for hotel URL loading, configured hotel tool attachment,
  missing-URL loader skipping, and the updated middleware limit.

## TDD Evidence

- The two new configuration tests initially failed because `ServiceConfig`
  lacked `mcp_hotel_url`; after the configuration change they passed.
- The two new agent factory tests initially failed because
  `load_hotel_mcp_tools` did not exist; after the loader and agent wiring were
  added they passed.

## Verification

Command run from `sidecar`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_config.py tests/test_agent_factory.py -v
```

Result: 29 passed in 13.95s.

## Scope and Concerns

- Only the four Task 2 Python configuration/agent/test files are staged for
  commit; no Rust or Vue files were changed.
- Existing untracked Task 1/2 handoff artifacts were preserved and are not part
  of the commit.
- No remaining concerns.

## P2 Prompt Fix

- Updated `TRAVEL_BUTLER_SYSTEM_PROMPT` so `hotel_searchHotels` is explicitly
  destination-bound: `place` matches `destination_city`, `checkInDate` equals
  `departure_date`, and `stayNights` is `max(1, (return_date - departure_date).days)`.
- Updated the prompt test to assert all three bindings and reject the former
  user-specified lodging-area wording.
- Preserved the existing hotel evidence requirements and 12306 behavior.

## P2 Fix Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_factory.py -v
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 22 agent factory tests passed; full sidecar suite passed with 166 tests.

## Review Fixes

- Added deterministic hotel evidence validation in `agent_runtime`. A
  `realtime_verified=true` accommodation now requires a successfully completed
  `hotel_searchHotels` or `hotel_getHotelDetail` MCP call with a non-empty
  result payload.
- Added hotel-capability tracking for factory-created agents. The runtime
  applies this validation only when hotel MCP search/detail tools were loaded,
  while non-verified fallback accommodations remain valid without hotel MCP
  evidence.
- Added direct hotel loader coverage for prefixed HTTP configuration, HTTP/MCP/
  OS connection failures, and running-event-loop rejection. Existing 12306
  behavior remains covered and unchanged.

## Review Fix Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py tests/test_agent_factory.py -v
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -v
```

Results: 49 focused tests passed; full sidecar suite passed with 123 tests.

## Re-review Fixes

- Tightened `validate_live_hotel_evidence` so every accommodation marked
  `realtime_verified=true` must match its own successful hotel MCP evidence.
  Matching accepts a non-empty `hotel_id` in `hotelId`, `hotel_id`, or `id`
  call arguments; a normalized non-empty hotel name in `name`, `hotelName`, or
  `hotel_name`; or a matching name/hotel ID in a successful
  `hotel_searchHotels` payload. A successful call for an unrelated hotel no
  longer qualifies.
- `run_agent_with_repair` now always applies hotel evidence validation. This
  rejects verified hotel claims when tools were unavailable or failed to load,
  while non-verified fallback accommodations continue to require no hotel MCP
  evidence.
- Updated runtime tests to cover matching search payloads, matching detail
  arguments, hotel IDs, unrelated evidence rejection, per-accommodation
  enforcement, and missing hotel capability. Loader tests remain unchanged.

## Re-review Fix Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py tests/test_agent_factory.py -v
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -v
```

Results: 53 focused tests passed; full sidecar suite passed with 127 tests.

## Latest Re-review Fixes

- `realtime_verified=true` accommodations now require two independent successful
  evidence matches: a `hotel_searchHotels` result containing an exact normalized
  hotel ID or name in a candidate record, and a `hotel_getHotelDetail` call with
  matching exact normalized hotel ID or name arguments.
- Search candidate extraction accepts a top-level list or a `hotels`, `results`,
  or `data` list. It reads identity fields only (`hotelId`, `hotel_id`, `id`,
  `name`, `hotelName`, `hotel_name`); descriptive, address, and nearby text
  cannot qualify an accommodation.
- Added regression coverage for search-only, detail-only, unrelated search plus
  matching detail, and substring text false positives. Positive two-phase and
  hotel-ID paths remain covered; non-verified fallback accommodations still
  require no hotel evidence.

## Latest Re-review Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 34 runtime tests passed; full sidecar suite passed with 128 tests.

## Final Re-review Fixes

- Made hotel detail evidence identity-safe. When an accommodation has a
  non-empty `hotel_id`, both the search candidate and detail call must match
  that exact normalized ID; a same-name record or argument with another ID
  cannot qualify it.
- Detail result payloads now participate in identity validation. When a detail
  payload exposes likely identity fields (`hotelId`, `hotel_id`, `id`, `name`,
  `hotelName`, or `hotel_name`), those fields must identify the selected hotel.
  Payloads without identity fields remain valid when the detail call itself is
  an exact identity match.
- Added regressions for cross-ID, same-name detail calls and mismatched IDs in
  detail result payloads. Existing matching-ID, name-only, search/detail phase,
  and 12306 behavior remain covered.

## Final Re-review Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 36 runtime tests passed; full sidecar suite passed with 130 tests.

## Post Re-review Fixes

- Search candidates now establish the canonical hotel identity for each verified
  accommodation. When a candidate exposes an ID, both the detail call and its
  result payload must expose that same ID; a same-name detail for another ID
  cannot qualify an accommodation whose report omitted `hotel_id`.
- Name-only detail matching is retained only when neither the report nor its
  matching search candidate provides an ID.
- Hotel evidence now records message positions. A matching detail call must be
  issued after the successful matching search result, which rejects reversed or
  concurrently-issued search/detail evidence.
- Added regressions for an omitted report ID with same-name conflicting search
  and detail IDs, plus detail evidence that precedes its matching search.

## Post Re-review Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 38 runtime tests passed; full sidecar suite passed with 132 tests.

## Hotel Name Evidence Fix

- Tightened matching for verified accommodations with a canonical `hotel_id`:
  an ID match now also requires every non-empty hotel name supplied by the
  matching search candidate, detail call arguments, or detail result payload
  to equal `AccommodationOption.name` after whitespace/case normalization.
  Evidence that omits a name remains valid when its canonical ID matches.
- Added a regression test proving that an accommodation reporting an invented
  name with a real matching `hotel_id` is rejected even when both search and
  detail evidence use that ID.
- Preserved the existing ordered search-before-detail requirement, canonical ID
  behavior, and all 12306 validation behavior.

## Hotel Name Evidence Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py::test_live_hotel_evidence_rejects_matching_hotel_id_with_wrong_reported_name -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 1 regression test passed; 39 runtime tests passed; full sidecar suite
passed with 133 tests.

## Identity Alias and Nested Detail Fix

- Hotel evidence records now reject conflicting non-empty normalized aliases for
  both IDs (`hotelId`, `hotel_id`, `id`) and names (`name`, `hotelName`,
  `hotel_name`). This applies consistently to search candidates, detail call
  arguments, and detail payload identity records.
- Canonical hotel detail validation now checks every identity-bearing payload
  record. A nested `data` name must match the reported accommodation name even
  when the top-level record identifies the canonical hotel but omits its name.
- Added regressions covering contradictory search ID/name aliases,
  contradictory detail argument and payload aliases, and a top-level canonical
  ID with a nested wrong detail name.

## Identity Alias and Nested Detail Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 44 runtime tests passed; full sidecar suite passed with 138 tests.

## Deep Detail Identity and Specification Clarification Fix

- Detail payload identity traversal now walks the full nested JSON structure.
  It validates identity-bearing hotel records at every depth while excluding
  unrelated nested objects such as room records that only use a generic `name`
  field.
- Added a regression proving that a detail payload of
  `{hotelId: "selected-1", data: {hotel: {hotelName: "Other Hotel"}}}` is
  rejected when the report claims `West Lake Hotel`.
- Clarified the design specification: `realtime_verified=true` requires both
  matching `hotel_searchHotels` and subsequent matching `hotel_getHotelDetail`
  evidence. Search-only evidence may remain only as non-real-time or partial
  guidance.

## Deep Detail Identity Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 45 runtime tests passed; full sidecar suite passed with 139 tests.

## Summary Evidence Hardening Fix

- `realtime_verified=true` accommodations now require non-empty
  `price_summary`, `room_summary`, and `cancellation_note`; each must exactly
  equal a decoded detail-payload scalar after whitespace/case normalization.
- Replaced substring containment so `Refundable` cannot match
  `Non-refundable`, and `CNY 350` cannot match `CNY 3500`.
- Added regressions for each empty summary field, both false positives, and
  retained the positive copied-value case. Updated existing verified fixtures
  with matching detail values to preserve the prior hotel-evidence coverage.
- Removed unused `_hotel_detail_data_categories`,
  `_hotel_detail_category_for_key`, and `_has_structured_value` helpers.
- Updated the hotel prompt to require all three exact detail values for a
  verified accommodation. 12306 behavior is unchanged.

## Summary Evidence Hardening Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 69 runtime tests passed; full sidecar suite passed with 165 tests.

## Latest Review P1 Fixes

- Updated the hotel prompt contract: `realtime_verified=true` now requires
  matching successful `hotel_searchHotels` evidence followed by matching
  successful `hotel_getHotelDetail` evidence; the prior search-or-detail rule
  was removed.
- Restricted deep detail identity traversal to root/direct `data` records or
  records with explicit hotel-specific identity keys. Nested room records such
  as `data.hotel.rooms[].name` no longer act as hotel names, while nested
  `hotelName` / hotel-ID mismatches continue to be rejected.
- Decoded single standard MCP/LangChain JSON text content blocks before hotel
  search/detail validation, including `content=[{"type": "text", "text":
  "{...}"}]` results.
- Added regressions for the prompt contract, nested hotel-room payloads, and
  positive JSON text-block search/detail evidence. Existing negative identity
  coverage remains intact.

## Latest Review P1 Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_factory.py::test_system_prompt_requires_ordered_search_and_detail_hotel_evidence tests/test_agent_runtime.py::test_live_hotel_evidence_accepts_detail_rooms_under_hotel_payload tests/test_agent_runtime.py::test_live_hotel_evidence_accepts_json_text_content_blocks -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 3 focused regressions passed; 47 runtime tests passed; full sidecar
suite passed with 142 tests.

## Latest Review Follow-up Fixes

- Verified accommodations that report non-empty `price_summary`, `room_summary`,
  or `cancellation_note` now require corresponding non-empty structured detail
  payload fields. Identity-only detail payloads cannot support fabricated room,
  price, or cancellation claims.
- Successful `hotel_searchHotels` evidence is now request-bound when the tool
  supplies location, check-in, or stay-night arguments. It rejects a mismatched
  place, date, or night count while continuing to accept omitted optional args
  and obvious lodging-area hints from the request.
- MCP content decoding now scans every text block and retains every valid JSON
  candidate, allowing metadata text plus structured JSON responses to validate.
- Added regression coverage for identity-only detail payloads, mismatched search
  request arguments, and multi-block metadata/JSON content. Existing identity,
  order, and 12306 tests remain intact.

## Latest Review Follow-up Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py::test_live_hotel_evidence_rejects_identity_only_detail_for_claimed_room_and_price tests/test_agent_runtime.py::test_live_hotel_evidence_rejects_search_evidence_for_a_different_request tests/test_agent_runtime.py::test_live_hotel_evidence_decodes_json_from_multiple_text_content_blocks -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 5 focused regressions passed; 52 runtime tests passed; full sidecar
suite passed with 147 tests.

## Latest Review P1 Required Search-Argument Fix

- Tightened hotel search evidence binding: a successful `hotel_searchHotels`
  call now qualifies only when it contains a recognized non-empty destination
  argument that matches the request, a recognized check-in argument matching
  `departure_date`, and a recognized stay-night argument matching
  `max(1, trip_days - 1)`.
- Added regression coverage for omitted place, omitted check-in date, omitted
  stay nights, and an empty argument object. Each case rejects
  `realtime_verified=true` hotel evidence.
- Updated successful hotel-message fixtures to include the required request
  arguments while retaining the existing hotel identity/detail and 12306 tests.

## Latest Review P1 Required Search-Argument Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py::test_live_hotel_evidence_rejects_search_evidence_with_required_request_args_omitted -v
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -v
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -v
```

Results: 4 required-argument regressions passed; 56 runtime tests passed; full
sidecar suite passed with 151 tests.

## Request-Bound Stay Nights and Detail Summary Fix

- Hotel search request validation now derives `stayNights` from
  `max(1, (request.return_date - request.departure_date).days)` rather than
  `report.overview.trip_days`.
- Every non-empty realtime-verified `price_summary`, `room_summary`, and
  `cancellation_note` must now appear after normalization in the serialized,
  decoded matching hotel detail payload. Category-shaped fields alone no longer
  certify fabricated summaries.
- Updated the hotel prompt to require request-derived stay nights and concise
  detail-payload values copied without paraphrasing or invention.
- Added regressions for a wrong report trip-day count, fabricated price/room/
  cancellation summaries, and a positive payload-copied summaries case. The
  existing multi-text-block positive fixture now uses its exact decoded room
  value.

## Request-Bound Stay Nights and Detail Summary Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 61 runtime tests passed; full sidecar suite passed with 156 tests.

## Latest Review Fixes

- Detail-summary validation now extracts and normalizes scalar payload values
  recursively, excluding JSON property names from evidence matching. A summary
  of `price`, `room`, or `policy` no longer passes merely because the matching
  detail payload has a `price`, `room`, or `cancellationPolicy` key.
- Retained the positive rule: a non-empty summary remains valid when it appears
  in an extracted detail payload value.
- Corrected the stale hotel prompt wording. Hotel `stayNights` now explicitly
  derives from request dates using
  `max(1, (return_date - departure_date).days)`, not itinerary/trip days.

## Latest Review Fix Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py::test_live_hotel_evidence_rejects_detail_summaries_found_only_in_property_names tests/test_agent_runtime.py::test_live_hotel_evidence_accepts_detail_summaries_copied_from_payload tests/test_agent_factory.py::test_system_prompt_derives_hotel_stay_nights_from_request_dates -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 5 focused tests passed; full sidecar suite passed with 160 tests.

## Latest Review P1 Place-Binding Fix

- Restricted `hotel_searchHotels` request binding to the normalized requested
  destination only: the supplied place must exactly match `destination_city` or
  start with it after normalization and case folding.
- Removed freeform-requirement text from place authorization. A mention such as
  "avoid Nanjing" can no longer authorize Nanjing hotel evidence for a
  Hangzhou request.
- Added a regression proving that a Hangzhou request with "avoid Nanjing" and
  a Nanjing hotel search rejects `realtime_verified=true` accommodation output.
- Preserved the existing hotel evidence and 12306 behavior; no Rust or Vue
  files changed.

## Latest Review P1 Place-Binding Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py::test_live_hotel_evidence_rejects_place_mentioned_only_in_freeform_requirement -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 1 focused regression passed; 70 runtime tests passed; full sidecar
suite passed with 166 tests.

## Latest Review Repair and Destination Matching Fix

- `run_agent_with_repair` now returns a structurally valid repaired report when
  hotel evidence still fails after the one repair attempt. Every accommodation
  is converted to honest non-real-time guidance: verification is false, hotel
  identity and room/price/cancellation fields are cleared, and the name and
  reason no longer present unsupported hotel details as live data.
- Hotel search destination binding now uses normalized equality after city
  suffix normalization. Arbitrary prefix values such as
  `Hangzhou-not-the-requested-city` no longer qualify as evidence for
  `Hangzhou`.
- Added regressions for two consecutive verified-but-unsupported hotel outputs
  returning sanitized guidance, and for rejecting the destination prefix case.
  Existing hotel evidence validation and 12306 behavior are unchanged.

## Latest Review Repair and Destination Matching Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py::test_live_hotel_evidence_rejects_destination_prefix_match tests/test_agent_runtime.py::test_run_agent_with_repair_downgrades_accommodations_after_two_failed_hotel_evidence_attempts -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 2 focused regressions passed; 70 runtime tests passed; full sidecar
suite passed with 166 tests.

## Per-Accommodation Hotel Evidence Fix

- Changed repair fallback degradation to validate each verified accommodation
  independently against the repaired output's hotel MCP evidence.
- Fully evidenced accommodations retain their live identity and hotel details;
  only verified accommodations without valid evidence are converted to
  non-real-time guidance. Existing non-verified fallback accommodations are
  left unchanged.
- Added a mixed-evidence regression with a fully evidenced `West Lake Hotel`
  and an unsupported verified hotel. It confirms the first remains
  `realtime_verified=true` with its price, room, and cancellation details,
  while the second is downgraded and cleared of unsupported live details.
- 12306 validation behavior is unchanged.

## Per-Accommodation Hotel Evidence Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py::test_run_agent_with_repair_downgrades_only_accommodations_without_hotel_evidence -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py tests/test_agent_factory.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 1 mixed-evidence regression test passed; 93 runtime/factory tests
passed; full sidecar suite passed with 167 tests.

## Partial Hotel Detail P1 Fix

- Reworked verified hotel detail-summary validation so it checks only populated
  `price_summary`, `room_summary`, and `cancellation_note` values against exact
  normalized scalar values from the matching detail payload. Missing detail
  fields may now remain empty.
- A verified hotel with all three detail summaries empty remains invalid, so a
  realtime claim always displays at least one detail grounded in the payload.
- Added regressions for a price-and-room-only detail payload being preserved by
  `run_agent_with_repair`, and for rejecting a populated cancellation note that
  is absent from the detail payload.
- Updated the hotel prompt to leave unavailable detail fields empty while
  requiring every populated field to be copied exactly from detail-tool scalar
  values. Existing ordered request-bound search/detail and 12306 behavior are
  unchanged.

## Partial Hotel Detail P1 Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py::test_live_hotel_evidence_accepts_populated_partial_detail_summaries_from_payload tests/test_agent_runtime.py::test_live_hotel_evidence_rejects_populated_cancellation_note_absent_from_payload tests/test_agent_runtime.py::test_run_agent_with_repair_preserves_verified_partial_hotel_detail tests/test_agent_factory.py::test_system_prompt_requires_ordered_search_and_detail_hotel_evidence -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 4 focused regressions passed; 72 runtime tests passed; full sidecar
suite passed with 168 tests.

## P1 Ordering Fix

- Hotel evidence now accepts a successful tool result only when it appears in a
  later message than its matching call. This chronology check is enabled for
  `hotel_searchHotels` and `hotel_getHotelDetail` only; existing generic and
  12306 evidence behavior is unchanged.
- Added a regression that rejects a successful search result emitted before its
  matching search call.
- Added a repair-path regression that downgrades a verified accommodation when
  a successful detail result is emitted before its matching detail call.

## P1 Ordering Fix Verification

Commands run from `sidecar` with `D:\anaconda\envs\langchain1.2\python.exe`:

```powershell
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py::test_live_hotel_evidence_rejects_search_result_that_precedes_its_call tests/test_agent_runtime.py::test_run_agent_with_repair_downgrades_detail_result_that_precedes_its_call -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest tests/test_agent_runtime.py -q
& 'D:\anaconda\envs\langchain1.2\python.exe' -m pytest -q
```

Results: 2 targeted ordering regressions passed; 74 runtime tests passed; full
sidecar suite passed with 170 tests.
