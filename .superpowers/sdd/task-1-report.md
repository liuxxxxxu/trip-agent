# Task 1 Report: Shared Controlled Tool Schemas And Taian Fixture

## Status

DONE

## Summary

Implemented shared controlled tool result schemas and the Taian request fixture for the Agent-First Controlled Tools plan.

## Changes

- Added `TrainCandidateBundle` with outbound and return train candidate lists limited to the first 3 options per direction.
- Added `HotelCandidateOption` extending `AccommodationOption` with controlled `evidence_level` values.
- Added `HotelCandidateBundle` with hotel candidates limited to the first 6 options.
- Added schema tests covering train and hotel candidate bundle limiting behavior.
- Added `sidecar/tests/fixtures/generate_plan_taian.request.json`.

## TDD Evidence

Red run:

```text
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_schemas.py -q
2 failed, 13 passed
```

Expected failures:

- `ImportError: cannot import name 'TrainCandidateBundle'`
- `ImportError: cannot import name 'HotelCandidateBundle'`

Green run:

```text
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_schemas.py -q
15 passed in 0.07s
```

Post-commit verification:

```text
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_schemas.py -q
15 passed in 0.05s
```

## Commit

- `6516e8a feat: add controlled tool result schemas`

## Concerns

None.

## Review Fix: Taian Fixture Mojibake

Fixed the Taian smoke request fixture so the intended Chinese scenario values are preserved:

- `departure_city`: `上海`
- `destination_city`: `泰安`
- `preference_tags`: `泰山`, `历史文化`, `轻松`
- `freeform_requirements`: natural Chinese requirements covering 泰山, 岱庙, convenient accommodation/transport, and an unrushed climb

Added `test_taian_fixture_preserves_chinese_request_values` to load `sidecar/tests/fixtures/generate_plan_taian.request.json` through `ProtocolRequest.model_validate_json` and assert the intended values.

Regression red run:

```text
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_schemas.py -q
.......F........                                                         [100%]
FAILED tests/test_schemas.py::test_taian_fixture_preserves_chinese_request_values
AssertionError: assert '涓婃捣' == '上海'
1 failed, 15 passed in 3.36s
```

Fix verification:

```text
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_schemas.py -q
................                                                         [100%]
16 passed in 0.07s
```
