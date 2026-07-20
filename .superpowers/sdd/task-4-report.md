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
