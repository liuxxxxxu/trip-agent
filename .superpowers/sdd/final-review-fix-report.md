# Final Review Fix Report

## Status

DONE_WITH_CONCERNS

## Commit hash

Implementation commit: `1bd001a45e93b6367f88edfa8eefb172c2d87d5e`
(`fix: address final review blockers`)

## Files changed

- Root/setup: `.gitignore`, `README.md`, `package.json`, `package-lock.json`
- Rust/Tauri: `apps/desktop/src-tauri/tauri.conf.json`, `src/app_paths.rs`,
  `src/config_manager.rs`, `src/history_store.rs`, `src/lib.rs`,
  `src/markdown_exporter.rs`, `src/plan_command.rs`, `src/schema.rs`,
  `src/sidecar_manager.rs`, and `tests/markdown_export.rs`
- Vue: `apps/desktop/src/App.vue`, `src/App.test.ts`, `src/api/tauri.ts`,
  `src/types.ts`, `src/components/GenerationProgress.vue`, and
  `src/components/PlanReportView.test.ts`
- Python: `sidecar/travel_planner_agent/agent_orchestrator.py`, `config.py`,
  `schemas.py`, `stdio_server.py`, `tools/weather.py`, plus focused tests and
  `sidecar/tests/protocol_smoke.py`
- Report: `.superpowers/sdd/final-review-fix-report.md`

## Findings

1. **Sidecar path/package:** Rust resolves an absolute packaged resource path,
   then a `CARGO_MANIFEST_DIR`-anchored development path. Tauri bundles the
   Python package as `sidecar/travel_planner_agent`. The Rust cwd regression test
   starts resolution from `apps/desktop`, where a relative `sidecar` does not
   exist.
2. **History persistence:** Added and invoked `save_history` after successful
   generation, then refreshes history. Rust titles entries from destination and
   date-range metadata and tests the title contract.
3. **Credential safety:** Config lives in Tauri's OS app-config directory.
   Loads/saves return redacted keys; saving an unchanged redacted placeholder
   preserves the stored secret. Rust passes only the config path to the local
   child, and Python loads it without writing secrets to stdout.
4. **Trusted storage paths:** Config, history, and default Markdown exports no
   longer accept frontend-selected filesystem paths. Export ids are UUID
   validated and resolved under the app-owned exports directory.
5. **Progress/timeout:** Python emits progress immediately through its JSONL
   sink. Rust forwards progress as `plan-progress`, uses a total 120-second
   deadline, and kills/reaps timed-out children. Focused tests cover immediate
   emission and timeout kill behavior.
6. **Fallback provenance:** Missing weather data is `unavailable`; only dates
   beyond available forecast data use `seasonal_guidance`. Production fallback
   accommodations are generic areas with no fictional hotel names or ratings.
7. **Report contracts:** Rust and TypeScript now define concrete overview,
   transport, weather, recommendation, itinerary, budget, and reminder shapes.
   Rust parses a representative Python result into that contract.
8. **Clean-clone setup:** Root npm workspaces install desktop dependencies. Root
   tests now include Python, Rust, Vue, frontend build, and protocol smoke; the
   root lockfile is committed. The RAG test creates its own workbook fixture and
   no longer requires untracked `ref_info` data.
9. **Trip limits:** Pydantic limits trips to 30 inclusive days, cities to 50
   characters, preference tags to 10 items/30 characters each, and freeform
   requirements to 1,000 characters.
10. **RAG:** Deliberately documented as preparatory. Integrating it would require
    committing and packaging an approved guide dataset; the current `ref_info`
    directory is untracked, so claiming RAG provenance would make clean clones
    and packaged builds misleading.

## Verification

- `npm.cmd run test` - PASS: Python 17 passed; Rust 18 unit tests and 1
  integration test passed; Vue 3 passed; frontend typecheck/Vite build passed;
  protocol smoke emitted 6 JSON events ending in `result`.
- `npm.cmd --prefix apps/desktop run build` - PASS: `vue-tsc --noEmit` and Vite
  production build completed; 1,575 modules transformed.
- `D:\anaconda\envs\langchain1.2\python.exe -m travel_planner_agent < sidecar/tests/fixtures/generate_plan.request.json`
  from the repository root after the documented editable install - PASS:
  stdout contained 6 JSON-only lines, final event `result`, stderr empty.
- `cargo fmt --manifest-path apps/desktop/src-tauri/Cargo.toml -- --check` - PASS.
- `git diff --check` - PASS.

## Remaining concerns

- The bundle includes Python source, but the MVP still depends on the fixed
  preinstalled Python environment and its dependencies; it is not a standalone
  Python executable bundle.
- Secrets remain plaintext at rest in the OS app-config directory. The UI does
  not receive stored plaintext after load/save, but OS credential-vault storage
  is outside this MVP.
- RAG remains preparatory until an approved guide dataset is tracked and bundled.
- `npm.cmd install --package-lock-only` reported 5 dependency audit findings
  (3 moderate, 1 high, 1 critical); resolving them may require dependency
  upgrades beyond this bounded review pass.

## Trip Evidence Quality Follow-up

- Agent-generated verified transport now requires matching 12306 ticket and fare evidence; unsupported verified options are removed after repair failure.
- Deterministic weather is authoritative for all modes, with distinct unavailable, beyond-window, partial, and zero-overlap states.
- Verified hotel locations must be nonempty and match hotel search/detail payload values; the desktop also hides empty-location cards.
- Nameless Baidu POIs are filtered, and provider-backed chain hotel names are not rejected solely for containing `连锁酒店`.
- Verification: sidecar 190 passed; desktop 24 passed; `git diff --check` passed.

## Agent-Selected Hotel Final Review Fix

### Findings fixed

1. Selected verified hotel objects now replace planner-authored accommodations. Provider-backed identity, location, price, room, cancellation, and verification fields are authoritative; selected model reasons are retained. Unchanged provider fallback reasons may still receive deterministic evidence-based enrichment.
2. Selection model construction and invocation now fall back to the deterministic verified prefix for any ordinary exception.
3. Blocked hotel reasons include the Chinese terms `工具` and `查价成功`.

### Regressions

- Planner-altered fields for a selected hotel are restored from the verified provider object.
- A selection model `RuntimeError` returns the verified six-hotel prefix.
- Reasons containing both Chinese blocked terms are rejected.

### Verification

- `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_hotel_selection.py sidecar/tests/test_orchestrator.py -v` - PASS: 49 passed.
