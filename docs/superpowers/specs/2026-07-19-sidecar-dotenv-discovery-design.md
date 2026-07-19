# Desktop Sidecar `.env` Discovery Design

## Goal

Make the desktop launcher explicitly select a user-owned `.env` file for the Python sidecar. This lets an existing `EMBED_DIMENSION` value configure Milvus indexing without bundling secrets into the application.

## Scope

- Add an explicit `TRAVEL_PLANNER_DOTENV_PATH` handoff from Rust to the sidecar.
- Load that file in Python when present.
- Support source-development and packaged-executable locations.
- Preserve the existing configuration precedence and all existing settings.

Out of scope: copying or bundling `.env` files, adding configuration UI fields, changing API keys, and changing Milvus or embedding behavior.

## Resolution policy

The Rust launcher finds the first existing candidate in this order:

1. `.env` beside the desktop executable, for a packaged application.
2. `.env` in the project resource root, for source development.

If a candidate exists, Rust passes its absolute path as `TRAVEL_PLANNER_DOTENV_PATH` to the child process. If neither exists, Rust does not set the variable and Python retains its existing default lookup behavior.

The sidecar configuration loader treats `TRAVEL_PLANNER_DOTENV_PATH` as the explicit dotenv path when `load_service_config()` receives no explicit test path. It does not expose the path or secret values in diagnostics.

## Configuration precedence

The source order remains unchanged:

1. Process environment variables
2. Desktop-owned `config.json`
3. Resolved `.env`

Consequently, a desktop config value still overrides an `.env` value, while the user-owned `.env` supplies `EMBED_DIMENSION=4096` when the desktop config does not contain that field.

## Components

- `apps/desktop/src-tauri/src/sidecar_manager.rs`: resolve the candidate dotenv path and inject it only when the file exists.
- `sidecar/travel_planner_agent/config.py`: use the injected path before its legacy default path.

The path selection belongs to Rust because it knows both the executable location and the source resource root. Python only loads the path it receives.

## Error handling

Missing `.env` remains non-fatal. Existing sidecar validation still reports a missing `EMBED_DIMENSION` only when no higher-priority source provides it. An unreadable/invalid dotenv file follows the current `dotenv_values` behavior and does not reveal secrets.

## Verification

- Rust unit tests cover packaged-adjacent `.env`, development-root `.env`, candidate precedence, and absence of a dotenv file.
- Python tests cover `TRAVEL_PLANNER_DOTENV_PATH` supplying `EMBED_DIMENSION` and preserving process/config precedence.
- Relevant Rust and Python test suites pass.
