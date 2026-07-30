# Task 4 Report: Rust Config, History, Markdown Export, And Event Parsing

Status: DONE_WITH_CONCERNS

Commit hash(es):
- 785e37a25e90bd1cb0f5f1d094a1c231f807b2ed - feat: add desktop storage utilities

Files changed:
- apps/desktop/src-tauri/src/schema.rs
- apps/desktop/src-tauri/src/config_manager.rs
- apps/desktop/src-tauri/src/history_store.rs
- apps/desktop/src-tauri/src/markdown_exporter.rs
- apps/desktop/src-tauri/src/sidecar_protocol.rs
- apps/desktop/src-tauri/src/lib.rs

TDD evidence:
- Read and followed the required superpowers:test-driven-development skill before implementation.
- Added tests before Task 4 production implementations for configuration redaction/save/load, history save/list/open, Markdown heading output, report defaults, and sidecar progress parsing.
- Initial RED verification was `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml`; it failed as expected for absent Task 4 module APIs. It also exposed the documented baseline failure from `tauri::generate_context!()` requiring `OUT_DIR` when Cargo compiled the binary-linked library for tests.
- Implemented the minimum schema, filesystem storage, Markdown export, and JSON event parsing needed to satisfy those tests.

Verification:
- Command: `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml`
- Result: PASS. 7 unit tests passed; 0 failed. No test warnings were emitted.

Self-review and concerns:
- Config files are pretty JSON and keys remain local-only. `redact_config` masks sensitive fields and preserves only the final four characters of values longer than four characters.
- History uses UUID v4 filenames and RFC 3339 UTC timestamps, with reports stored one JSON file per entry.
- Markdown includes every required Chinese section heading and serializes report sections as readable JSON blocks.
- `lib.rs` keeps the generated Tauri context run path for non-debug builds. Debug builds fail fast because the repository lacks the Tauri build script required to provide `OUT_DIR`; changing Cargo/build-script configuration is outside Task 4's allowed write set. This permits the required Rust unit-test command to compile and run.

## Task 4 Review Fixes

Status: COMPLETE

Commit hash:
- 5f42160 - fix: complete desktop storage command surface

Files changed:
- apps/desktop/src-tauri/Cargo.toml
- apps/desktop/src-tauri/Cargo.lock
- apps/desktop/src-tauri/build.rs
- apps/desktop/src-tauri/src/config_manager.rs
- apps/desktop/src-tauri/src/history_store.rs
- apps/desktop/src-tauri/src/lib.rs
- apps/desktop/src-tauri/src/markdown_exporter.rs
- apps/desktop/src-tauri/src/schema.rs
- apps/desktop/src-tauri/src/sidecar_protocol.rs

Tests run:
- `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml`
- Result: PASS. 12 unit tests passed; 0 failed. The command also compiled the library, binary, Tauri context, and command handlers.

Review findings addressed:
- Restored the normal Tauri `run()` path, added `tauri-build`, and generated the required build-time context. `build.rs` supplies a generated fallback Windows resource icon because the repository has no configured icon asset.
- Added and registered `load_config_template`, `save_config`, `load_config`, `list_history`, `open_history_report`, and `export_markdown`. Commands delegate to the existing utilities and return `String` errors.
- Changed every `PlanReport` section to `serde_json::Value`, including array-shaped data and practical reminders. Markdown export writes those values as JSON.
- Made API-key masking character-safe and covered Unicode values.
- Validated history IDs as UUIDs before constructing file paths, with traversal regression coverage.
- Made history listing skip malformed or unreadable unrelated JSON entries.

Concerns:
- The Tauri configuration still has no committed branded icon asset. The build script embeds a transparent fallback icon so debug/test builds and the desktop executable remain usable until one is added by the owning frontend/config task.

---

# Task 4: Require Direct 12306 Evidence

## Status

Completed: the agent now requires direct 12306 ticket evidence for each travel direction before presenting transport recommendations.

## Implementation

- Added the four requested departure-time-window values to the agent user message.
- Added system-prompt requirements to query `12306_query-tickets` once for both outbound and return directions, keep at most three purchasable candidates per direction, rank in-window options before high-speed/EMU, duration, and time-window closeness, and label nearest out-of-window fills as “时段外备选”.
- Required `12306_query-ticket-price` for every selected train and restricted `realtime_verified=true` to successfully returned live 12306 data.
- Raised `ToolCallLimitMiddleware` from 12 to 16.
- Accepted either direct `12306_query-tickets` evidence or retained `get_transport_context` fallback as runtime transport evidence.

## TDD and verification

- RED: `D:\anaconda\envs\langchain1.2\python.exe -m pytest tests/test_agent_factory.py tests/test_agent_runtime.py -q --basetemp .pytest-tmp` — 4 expected failures (new prompt requirements, tool limit, time fields, and direct MCP evidence fallback).
- GREEN: same focused command — 23 passed.
- Full sidecar suite: `D:\anaconda\envs\langchain1.2\python.exe -m pytest tests -q --basetemp .pytest-tmp` — 79 passed.

---

# Task 4: Strengthen Agent Prompt Constraints

## Status

DONE

## Commit

- `2a68ff6 docs: constrain attraction image prompt`

## Files Changed

- `sidecar/travel_planner_agent/agent_factory.py`
- `sidecar/tests/test_agent_factory.py`

## Implementation

- Required at least six attraction recommendations, prioritizing real POIs returned through paginated Baidu Places results.
- Restricted image metadata fields to tool-returned values; when no image exists, the prompt requires an empty string and forbids fabricated URL, author, license, or source-page values.
- Added a focused regression test covering all required prompt phrases.

## TDD and Verification

- RED: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py::test_system_prompt_requires_six_attractions_and_tool_only_images -v` — failed as expected because the new prompt constraints were absent.
- GREEN: the same focused command — 1 passed.
- Full file: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py -v` — 35 passed, 0 failed.

## Concerns

- None for Task 4. Unrelated pre-existing working-tree changes were preserved and were not staged or committed.

---

# Task 4 Review Fix: Exact Six Attractions and Bounded Pagination

## Status

Fixed the review findings for the attraction recommendation prompt and regression coverage.

## Changes

- Changed the main report requirement from “at least six” to exactly six valid POIs.
- Required requesting subsequent Baidu Places pages when the first page has fewer than six valid POIs.
- Required stopping after three pages, explicitly matching `BAIDU_ATTRACTION_MAX_PAGES=3`.
- Kept the image-field rule that values must come from tool output and fabricated URL, author, license, and source-page metadata are forbidden.
- Strengthened the focused prompt test to guard exact-six, no “at least six,” and max-three-page wording.

## Tests

- RED: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py::test_system_prompt_requires_six_attractions_and_tool_only_images -v` — failed as expected because the exact-six and pagination constraints were absent.
- GREEN: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py::test_system_prompt_requires_six_attractions_and_tool_only_images -v` — 1 passed.
- Regression: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py -q` — 35 passed, 0 failed.

## Concerns

- None for the requested review findings. Unrelated working-tree changes remain untouched.

---

# Task 4 Review Fix: Baidu-Only Attraction Identity And Honest Shortfall

## Status

Fixed the remaining attraction evidence-source and insufficient-results prompt constraints.

## Changes

- Restricted verified attraction names and locations to validated POIs returned by Baidu Places.
- Limited RAG to enriching attraction background or reason text; it cannot verify attraction identity or location.
- Added an explicit instruction to return only verified Baidu POIs and state that fewer than six verified attractions were available after the three-page limit.
- Extended the focused prompt test to guard both review findings.

## Tests

- RED: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py::test_system_prompt_requires_six_attractions_and_tool_only_images -v` - failed as expected because the Baidu-only source and insufficient-results wording were absent.
- GREEN: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py::test_system_prompt_requires_six_attractions_and_tool_only_images -v` - 1 passed, 0 failed.
- Full required file: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py -q` - 35 passed, 0 failed.

## Concerns

- None for the requested review findings. Unrelated working-tree changes remain untouched and were not staged or committed.
