# Task 3 Report: Bound 12306 MCP Loading and Tool Invocation

## Status

Implemented Task 3 in the Python sidecar. The change is limited to live 12306 MCP loading and tool invocation in `sidecar/travel_planner_agent/live_transport.py`, plus the timeout regression test in `sidecar/tests/test_live_transport.py`.

## Changes

- Added `MCP_LOAD_TIMEOUT_SECONDS = 8`.
- Added `MCP_TOOL_TIMEOUT_SECONDS = 20`.
- Added `_call_mcp_tool(tool, payload)`, which bounds `tool.ainvoke(payload)` with `asyncio.wait_for`.
- Routed ticket and fare MCP calls through `_call_mcp_tool`.
- Bounded `_load_12306_mcp_tools` with `MCP_LOAD_TIMEOUT_SECONDS`.
- Added a hanging-tool test that verifies `TimeoutError` is raised when the invocation exceeds the configured timeout.

## TDD Evidence

The new timeout test was run before the production helper existed and failed during collection because `_call_mcp_tool` could not be imported. After the implementation, the focused test passed.

## Verification

- `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\\tests\\test_live_transport.py::test_call_mcp_tool_times_out -v` — passed.
- `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\\tests\\test_live_transport.py -v` — 7 passed.
- `D:\anaconda\envs\langchain1.2\python.exe -m py_compile sidecar\\travel_planner_agent\\live_transport.py sidecar\\tests\\test_live_transport.py` — passed.

## Review Fix: MCP Loading Timeout Regression Test

- Added `test_fetch_live_transport_options_downgrades_when_mcp_loading_times_out` to cover a hanging `_load_12306_mcp_tools` call through the public synchronous boundary.
- The test sets `MCP_LOAD_TIMEOUT_SECONDS` to `0.01`, asserts the result is `[]`, and asserts a transport-unavailable progress message is emitted.
- No production code changes were necessary.

### Verification

- `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\\tests\\test_live_transport.py::test_fetch_live_transport_options_downgrades_when_mcp_loading_times_out -v` - passed (1 passed).
- `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\\tests\\test_live_transport.py -v` - passed (8 passed).

## Behavior and Concerns

Timeouts propagate out of the async transport workflow and are handled by the existing `fetch_live_transport_options` boundary, which reports the unavailable live query and returns an empty option list. No changes were made to `agent_factory` or `agent_runtime`; no real LLM, MCP server, or external API is required by the tests.

## Fix: Bound Mounted Remote MCP Tool Invocation

- Added `MCP_TOOL_TIMEOUT_SECONDS = 20` in `agent_factory.py`.
- Wrapped all loaded 12306 and hotel MCP tools before candidate validation and final `create_agent` construction.
- The wrapper is a `BaseTool` proxy that preserves the original `name`, `description`, and `args_schema`, delegates other attributes with `__getattr__`, and bounds `ainvoke(...)` with `asyncio.wait_for(...)`.
- The synchronous `BaseTool` path routes through the same bounded async call using `asyncio.run(...)`; callers already in an event loop must use `ainvoke(...)`, as required by normal async usage.
- Timeout exceptions intentionally propagate from the tool call so the agent/runtime can emit an explicit failure instead of hanging.
- Added fake-tool coverage that proves a hanging `ainvoke` fails promptly and that 12306 and hotel proxies are passed through both mount validation and final agent creation. No real LLM, MCP server, or external API was used.

### TDD Evidence

- Before implementation: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py::test_bounded_mcp_tool_times_out_while_preserving_mount_schema sidecar\tests\test_agent_factory.py::test_create_agent_validates_and_mounts_wrapped_remote_mcp_tools -v` failed during collection because `MCP_TOOL_TIMEOUT_SECONDS` and `_with_mcp_invocation_timeout` did not yet exist.
- After implementation, each new test passed in isolation.

### Verification

- `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py -v` - passed (26 passed).
- `D:\anaconda\envs\langchain1.2\python.exe -m py_compile sidecar\travel_planner_agent\agent_factory.py sidecar\tests\test_agent_factory.py` - passed.

## Review Fix: Agent Invocation Timeout

- Added `AGENT_INVOCATION_TIMEOUT_SECONDS = 120` in `agent_runtime`.
- `_invoke_agent` now accepts a `phase`, runs `agent.invoke(...)` in a daemon worker thread, and returns its result through a queue.
- A timeout raises `RuntimeError` with the phase and configured timeout; provider exceptions are wrapped as `RuntimeError` with the phase and original error text.
- Initial generation and repair calls pass `initial generation` and `repair` respectively, so `stdio_server` can emit its existing explicit `ErrorEvent` path rather than waiting for the Rust process timeout.
- Added fake hanging-agent and raw invoke-exception regression tests. No real LLM, MCP, or external API is used.

### Verification

- `D:\anaconda\envs\langchain1.2\python.exe -m pytest tests\test_agent_runtime.py -k 'times_out_hanging_initial_generation_promptly or wraps_initial_generation_invoke_exception' -v` - passed (2 passed).
- `D:\anaconda\envs\langchain1.2\python.exe -m pytest tests\test_agent_runtime.py -v` - passed (91 passed).
- `D:\anaconda\envs\langchain1.2\python.exe -m py_compile travel_planner_agent\agent_runtime.py tests\test_agent_runtime.py` - passed.

## Re-review Fix: Factory MCP Load Timeouts

- Added the factory-local `MCP_LOAD_TIMEOUT_SECONDS = 8` constant to avoid importing `live_transport` and creating a circular dependency.
- Wrapped both the 12306 and hotel asynchronous loaders in `asyncio.wait_for(...)` inside the coroutine supplied to `asyncio.run(...)`.
- Downgrade loader timeouts to `[]`, matching existing optional remote-tool failure behavior.
- Added 12306 and hotel timeout regression tests with slow cancellable loaders and a prompt public-wrapper completion assertion.
- Tightened the live transport loading timeout test: its fake loader returns `[]` after a long sleep, and the public entry point must return `[]` with unavailable progress within 0.5 seconds.

### Verification

- `D:\anaconda\envs\langchain1.2\python.exe -m pytest tests\test_agent_factory.py::test_load_12306_mcp_tools_returns_promptly_when_loading_times_out tests\test_agent_factory.py::test_load_hotel_mcp_tools_returns_promptly_when_loading_times_out tests\test_live_transport.py::test_fetch_live_transport_options_downgrades_when_mcp_loading_times_out -v` - passed (3 passed).
- `D:\anaconda\envs\langchain1.2\python.exe -m pytest tests\test_agent_factory.py tests\test_live_transport.py -v` - passed (32 passed).

## Final Review Fix: Mounted Proxy Sync Contract and Terminal Timeout Protocol

- Updated `_McpToolTimeoutProxy._run(...)` to accept LangChain's positional or expanded-keyword invocation convention and reconstruct the original MCP payload.
- The proxy now delegates to an underlying synchronous `invoke(payload, config=...)` when available, bounds it in a daemon worker thread, and otherwise uses the existing bounded async `ainvoke(...)` path through `asyncio.run(...)`.
- Added synchronous proxy success and timeout tests using `proxy.invoke({"from_station": "上海"})`; both assert the caller returns or raises promptly.
- Strengthened the live transport loader timeout test so its fake loader records `CancelledError`, then asserts cancellation was observed.
- Added a `process_line(...)` integration test that runs an agent-runtime invocation timeout and asserts the emitted protocol stream contains an explicit `ErrorEvent` with `GENERATION_FAILED`.

### Verification

- `D:\anaconda\envs\langchain1.2\python.exe -m pytest tests\test_agent_factory.py::test_bounded_mcp_tool_sync_invoke_forwards_dict_payload tests\test_agent_factory.py::test_bounded_mcp_tool_sync_invoke_times_out tests\test_live_transport.py::test_fetch_live_transport_options_downgrades_when_mcp_loading_times_out tests\test_stdio_server.py::test_process_line_emits_error_for_agent_runtime_invocation_timeout -v` - passed (4 passed).
- `D:\anaconda\envs\langchain1.2\python.exe -m pytest tests\test_agent_factory.py tests\test_live_transport.py tests\test_stdio_server.py -v` - passed (47 passed).

## Final MCP StructuredTool Compatibility Fix

- `_McpToolTimeoutProxy._run(...)` now catches `NotImplementedError` from an underlying synchronous `invoke(...)` and falls back to the existing bounded `ainvoke(...)` path through `asyncio.run(...)` when no event loop is running.
- Added regressions using a real coroutine-only `langchain_core.tools.StructuredTool`: synchronous proxy invocation returns the coroutine result, and the same fallback obeys the configured timeout.

### Verification

- `D:\anaconda\python.exe -m pytest tests\test_agent_factory.py -v` - passed (30 passed).
