# Live 12306 MCP Ticket Candidates Implementation Plan

> Reconstructed note: this file was previously untracked, so git had no copy to restore. This version preserves the plan artifact from the available spec, handoff, and SDD reports.

## Goal

Replace placeholder train recommendations with live ticket candidates from the local `drfccv/mcp-server-12306` MCP container. The app should present up to three outbound and three return candidates with real train, timetable, seat, fare, and requested-time-window context.

## Source Spec

- `docs/superpowers/specs/2026-07-20-live-12306-mcp-ticket-candidates-design.md`
- `docs/superpowers/handoffs/2026-07-20-12306-agent-fallback-bug.md`

## Constraints

- Use the MCP server through LangChain MCP adapters; do not implement a separate 12306 HTTP client.
- The app must still run when the MCP server is unavailable.
- Live ticket data may be marked `realtime_verified=true` only when backed by successful 12306 tool evidence.
- The local fallback transport tool must not satisfy live evidence when the 12306 MCP tools are available.
- The desktop UI should group candidates by direction and clearly label out-of-window alternatives.

## Task 1: Extend Request And Report Contracts

Files:

- `sidecar/travel_planner_agent/schemas.py`
- `apps/desktop/src/types.ts`
- `sidecar/tests/test_schemas.py`

Steps:

- [ ] Add required outbound and return time-window fields to `PlanRequest`.
- [ ] Validate exact `HH:MM` formatting.
- [ ] Validate each range has `start < end`.
- [ ] Add an `outside_requested_time_window` flag to transport candidates.
- [ ] Mirror the new fields in TypeScript types.
- [ ] Verify schema tests cover valid ranges, invalid formats, reversed ranges, and report round trips.

## Task 2: Add Planner Form Time Windows

Files:

- `apps/desktop/src/components/PlannerForm.vue`
- `apps/desktop/src/components/PlannerForm.test.ts`
- `sidecar/tests/fixtures/generate_plan.request.json`
- `sidecar/tests/protocol_smoke.py`

Steps:

- [ ] Add start/end controls for outbound departure time.
- [ ] Add start/end controls for return departure time.
- [ ] Block submit until both ranges are complete and valid.
- [ ] Include the four time fields in submitted payloads.
- [ ] Update smoke fixtures to include required time fields.
- [ ] Verify frontend form tests and protocol smoke tests.

## Task 3: Load Optional 12306 MCP Tools

Files:

- `sidecar/travel_planner_agent/config.py`
- `sidecar/travel_planner_agent/agent_factory.py`
- `sidecar/pyproject.toml`
- `sidecar/tests/test_config.py`
- `sidecar/tests/test_agent_factory.py`

Steps:

- [ ] Add `MCP_12306_URL` / `mcp_12306_url` configuration with default `http://127.0.0.1:8000/mcp`.
- [ ] Use `MultiServerMCPClient` with Streamable HTTP transport.
- [ ] Load tools from server name `12306`.
- [ ] Keep local fallback tools when MCP loading fails or returns no ticket tool.
- [ ] Surface programming errors, but downgrade HTTP/MCP/OS transport failures.
- [ ] Verify config precedence: environment, app config, dotenv, default.

## Task 4: Require Direct 12306 Evidence

Files:

- `sidecar/travel_planner_agent/agent_factory.py`
- `sidecar/travel_planner_agent/agent_runtime.py`
- `sidecar/tests/test_agent_factory.py`
- `sidecar/tests/test_agent_runtime.py`

Steps:

- [ ] Put the four time-window values into the agent user message.
- [ ] Update the system prompt to require `12306_query-tickets` for outbound and return.
- [ ] Require `12306_query-ticket-price` for selected trains.
- [ ] Raise tool-call budget enough for ticket searches, fare lookups, and existing evidence tools.
- [ ] Validate ticket evidence by direction, date, station/city, and successful result payload.
- [ ] Validate fare evidence for every `realtime_verified` train.
- [ ] Ensure local `get_transport_context` cannot satisfy live 12306 evidence.

## Task 5: Present Ticket Candidates By Direction

Files:

- `apps/desktop/src/components/report/DecisionCards.vue`
- `apps/desktop/src/components/PlanReportView.test.ts`
- `apps/desktop/src/styles.css`

Steps:

- [ ] Render separate outbound and return candidate groups.
- [ ] Limit each direction to three candidates.
- [ ] Show train number, station pair, departure/arrival time, duration, seat summary, fare summary, and reason.
- [ ] Label `outside_requested_time_window` candidates as out-of-window alternatives.
- [ ] Show direction-specific empty states when no live candidates are available.
- [ ] Preserve the accommodation section unchanged.

## Task 6: Deterministic Live Transport Override

Files:

- `sidecar/travel_planner_agent/live_transport.py`
- `sidecar/travel_planner_agent/agent_orchestrator.py`
- `sidecar/tests/test_live_transport.py`
- `sidecar/tests/test_orchestrator.py`

Steps:

- [ ] Query outbound and return ticket candidates through the MCP ticket tool.
- [ ] Rank in-window purchasable options before high-speed/EMU trains, shorter duration, and time-window closeness.
- [ ] Fill fewer-than-three in-window candidates with nearest purchasable out-of-window alternatives.
- [ ] Query fare data for selected candidates.
- [ ] Override generated transport with deterministic live candidates when available.
- [ ] Preserve honest non-real-time fallback when MCP is unavailable, empty, or partially unavailable.

## Task 7: Documentation And Verification

Files:

- `README.md`
- `docs/superpowers/specs/2026-07-20-live-12306-mcp-ticket-candidates-design.md`

Steps:

- [ ] Document Docker pull/run commands for `drfccv/mcp-server-12306:latest`.
- [ ] Document default MCP URL and overrides.
- [ ] Document that unavailable live transport must be presented as non-real-time guidance.
- [ ] Verify MCP schema exposes ticket and fare tools.
- [ ] Run the full project verification command.

## Verification Commands

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests -q --basetemp sidecar/.pytest-tmp
cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml
npm.cmd --workspace @travel-planner-agent/desktop run test
npm.cmd --workspace @travel-planner-agent/desktop run build
D:\anaconda\envs\langchain1.2\python.exe sidecar/tests/protocol_smoke.py
npm.cmd run test
```

## Completion Notes

The current implementation history indicates the plan was executed across sidecar MCP loading, runtime evidence hardening, frontend grouped ticket cards, documentation, and final verification. Future cleanup should keep this plan file with the other `docs/superpowers/plans` artifacts unless the user explicitly asks to archive or delete plan history.
