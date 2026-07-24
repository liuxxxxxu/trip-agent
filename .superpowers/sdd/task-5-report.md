# Task 5 Report: Agent Prompt and Tool Menu Grounding

## Implementation

- Replaced the travel-butler system prompt with readable Chinese constraints for time-window-aware first and last days, hotel naming evidence, attraction depth, 12306 train numbers, and trip-date-only weather.
- Restored `travel_butler_tools()` to the agent tool menu alongside hotel MCP tools.
- Kept the local transport fallback conditional: it is included only when a live `12306_query-tickets` tool is unavailable.
- Updated focused agent-factory tests for the new prompt contract and local tool behavior.

## TDD Evidence

1. Added the two Task 5 tests before production changes.
2. Ran the required focused command. Both tests failed as expected because the old prompt lacked the new constraints and the tool menu was empty.
3. Implemented the prompt and tool-menu changes.
4. Re-ran the focused command: both tests passed.

## Verification

Command:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py -v
```

Result: 21 passed.

## Self-Review

- Confirmed local weather, Baidu Places, RAG, accommodation ranking, and conditional transport fallback are present in the agent menu.
- Confirmed live 12306 MCP tools are still not passed directly to `create_agent` and continue to set the live-transport requirement flag.
- Confirmed the active prompt has all Task 5 constraints and no longer contains the superseded prompt.
- Ran `git diff --check` after removing trailing blank lines.

## Review Fix

- Added loaded 12306 MCP tools to the `create_agent` tool menu between hotel MCP tools and local tools.
- Retained the existing conditional local fallback behavior: `get_transport_context` is omitted only when `12306_query-tickets` is available.
- Updated the live-12306 test to require the loaded MCP tool in the menu while continuing to require the local transport fallback to be absent.

## Review Fix Verification

Command:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py -v
```

Result: 21 passed in 46.62s.
