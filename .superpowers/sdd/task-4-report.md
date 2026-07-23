# Task 4 Report: Agent Factory, Prompt, RAG Limit, And Required Tool Policy

## Status

DONE

## Summary

- Added/updated focused tests for controlled model-facing tools, controlled required evidence, and RAG limit clamping.
- Updated `travel_butler_tools()` to return exactly the controlled public tools:
  - `get_weather_context`
  - `search_train_candidates`
  - `search_hotel_candidates`
  - `search_baidu_places`
  - `retrieve_travel_guide_context`
- Updated `create_travel_butler_agent()` to pass only `travel_butler_tools()` to `create_agent`.
- Preserved MCP loader functions as non-model-facing helpers.
- Set `response_format=None` while keeping `name="travel_butler_agent"`.
- Marked both live transport and hotel evidence as required when creating the agent.
- Updated prompt-visible provider tool names to controlled wrapper names.
- Updated `REQUIRED_TOOL_NAMES` to require controlled train and hotel tool attempts.
- Clamped `retrieve_travel_guide_context` input limit to `1..6`.
- Updated the directly affected registry test for the exact controlled public tool set.

## Red Check

Command:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_agent_factory.py tests/test_agent_runtime.py tests/test_rag.py -q
```

Result before implementation: failed as expected.

Key expected failures:

- Prompt still referenced raw `12306_query-tickets`, `12306_query-ticket-price`, `hotel_searchHotels`, and `hotel_getHotelDetail`.
- Factory exposed an empty/raw MCP-derived tool list instead of controlled public tools.
- Factory still called raw MCP loaders while creating the model-facing agent.
- Factory still used `response_format=PlanReport`.
- Required evidence still accepted old transport tool names and did not require hotel controlled evidence.
- RAG tool passed `limit=100` through instead of clamping to 6.

## Verification

Focused command from the brief:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_agent_factory.py tests/test_agent_runtime.py tests/test_rag.py tests/test_controlled_train_tool.py tests/test_controlled_hotel_tool.py -q
```

Result: `116 passed in 59.93s`.

Additional directly affected registry test:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_tools.py::test_travel_butler_tools_contains_required_agent_tools -q
```

Result: `1 passed in 0.61s`.

## Commit

Commit message:

```text
feat: wire controlled tools into travel agent
```

Commit hash:

```text
a437f1f
```

## Concerns

None.

---

## Review Fix Report

Status: DONE

Fixes applied:

- Enforced `validate_required_evidence()` in `run_agent_with_repair()` before accepting both first and repaired agent outputs.
- Missing required controlled tool attempts now trigger the single repair attempt; repaired required-evidence failure raises the existing clear `Agent did not return a valid PlanReport after one repair attempt` runtime path with the validator reason included.
- Updated realtime transport validation to require successful `search_train_candidates` evidence and match verified transport claims against returned controlled train bundle candidates.
- Updated realtime hotel validation to require successful `search_hotel_candidates` evidence and match verified accommodation claims against returned controlled hotel bundle candidates with `evidence_level=search_and_detail`.
- Removed prompt construction that stored raw MCP tool names and rewrote `TRAVEL_BUTLER_SYSTEM_PROMPT` to name controlled tools directly.
- Updated runtime tests away from `get_transport_context` required evidence and added focused negative coverage for raw MCP names.

Red check:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_agent_factory.py tests/test_agent_runtime.py -q
```

Result before implementation: `12 failed, 40 passed in 18.97s`.

Verification:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_agent_factory.py tests/test_agent_runtime.py tests/test_rag.py tests/test_controlled_train_tool.py tests/test_controlled_hotel_tool.py -q
```

Result: `68 passed in 60.35s (0:01:00)`.

Additional directly affected registry test:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_tools.py::test_travel_butler_tools_contains_required_agent_tools -q
```

Result: `1 passed in 0.59s`.

Production source scan:

```powershell
rg -n "replace\(|12306_query-tickets|12306_query-ticket-price|hotel_searchHotels|hotel_getHotelDetail|get_transport_context" sidecar/travel_planner_agent/agent_factory.py sidecar/travel_planner_agent/agent_runtime.py
```

Result: no matches.

Concerns: None.

---

## Remaining Review Fix Report

Status: DONE

Fixes applied:

- `validate_live_transport_evidence()` now filters successful `search_train_candidates` wrapper results to calls whose args match the current `PlanRequest`: departure city, destination city, departure date, return date, and outbound/return departure time windows. Verified report train options are matched only against those request-matching bundle candidates.
- `validate_live_hotel_evidence()` now filters successful `search_hotel_candidates` wrapper results to calls whose args match the current `PlanRequest`: destination city, check-in date, `stay_nights=max(1, (return_date - departure_date).days)`, budget range, preference tags, and freeform requirements. Verified accommodation claims are matched only against those request-matching bundle candidates and still require `evidence_level=search_and_detail`.
- Added focused negative tests proving wrong-trip train wrapper evidence and wrong-destination hotel wrapper evidence cannot support realtime verified report claims.
- Cleaned the hotel prompt wording to describe one controlled hotel bundle contract instead of duplicating successful search evidence language.

Red check:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_agent_runtime.py -q
```

Result before implementation: `2 failed, 28 passed in 3.46s`.

Expected failing tests:

- `test_live_transport_evidence_rejects_wrong_trip_train_wrapper_bundle`
- `test_live_hotel_evidence_rejects_wrong_destination_hotel_wrapper_bundle`

Verification:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_agent_factory.py tests/test_agent_runtime.py tests/test_rag.py tests/test_controlled_train_tool.py tests/test_controlled_hotel_tool.py -q
```

Result: `70 passed in 29.74s`.

Additional registry focused test:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_tools.py::test_travel_butler_tools_contains_required_agent_tools -q
```

Result: `1 passed in 0.68s`.

Concerns: None.
