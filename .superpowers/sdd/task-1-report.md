# Task 1 Report: Add Tool Mountability Filtering

## Status

Implemented Task 1 only.

## Changes

- Added `sidecar/travel_planner_agent/tool_mounting.py`.
- Added `ToolValidationResult` with tool name, availability, and probe reason.
- Added `tool_name()` with a safe type-name fallback for unnamed tools.
- Added `filter_mountable_tools()` to probe each candidate independently through the injected LangChain `create_agent` function.
- Failed probes are excluded without aborting the remaining candidates.
- Optional progress callbacks receive `tool_validation` events for both available and unavailable tools.
- Added `sidecar/tests/test_tool_mounting.py` covering accepted tools, rejected tools, filtering, structured results, and failure diagnostics.

## TDD Evidence

1. Tests were written before the production helper.
2. The initial run failed during collection with `ModuleNotFoundError: No module named 'travel_planner_agent.tool_mounting'`.
3. The minimal helper implementation was added.
4. The focused test run passed: `2 passed`.

## Verification

- Focused: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\\tests\\test_tool_mounting.py -v` -> 2 passed.
- Full sidecar suite: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\\tests -q` -> 205 passed.
- `git diff --check` completed without whitespace errors.

## Scope Review

- `agent_factory.py` was not modified; wiring the filter into production agent creation remains Task 2.
- No real LLM, MCP server, Milvus, Baidu service, or weather API is needed by these tests.
- No timeout or runtime behavior from later tasks was changed.
