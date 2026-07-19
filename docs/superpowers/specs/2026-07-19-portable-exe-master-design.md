# Portable EXE Master Design

## Goal

Make `master` a minimal, buildable source snapshot of the current Travel
Planner Agent desktop application, including the bundled travel-guide
spreadsheet required for RAG indexing.

## Snapshot boundary

The `master` snapshot contains only the application source, package and lock
files, protocol examples, automated tests, README, ignore rules, the RAG
indexer, and `ref_info/travel_guide.xlsx`.

It excludes local credentials, generated build outputs, local vector stores,
review reports, handoffs, planning artefacts, and reference material that the
application does not load at runtime.

## Runtime packaging

Tauri bundles the Python package to `resources/sidecar/travel_planner_agent`
and the spreadsheet to `resources/ref_info/travel_guide.xlsx`.

The Rust sidecar launcher sets `TRAVEL_PLANNER_RESOURCE_DIR` to the common
`resources` directory. The sidecar resolves the spreadsheet at
`$TRAVEL_PLANNER_RESOURCE_DIR/ref_info/travel_guide.xlsx`, indexes it into the
configured Milvus service, then handles planning requests. User credentials
remain in the app-owned configuration file and are never committed or bundled.

## Integration approach

1. Commit the selected current-worktree runtime fixes and their tests on the
   feature branch, without adding `.env` or process artefacts.
2. Build a clean `master` snapshot from application files only, rather than
   merging historical implementation and review commits wholesale.
3. Run the complete test suite, build the Tauri application, and launch the
   resulting EXE to verify startup and bundled-resource discovery.

## Acceptance criteria

- `master` contains all application source files required by the root test and
  build scripts.
- `master` contains `ref_info/travel_guide.xlsx` and the Tauri resource mapping
  that preserves its runtime path.
- `master` contains no `.env`, generated output, local Milvus data, or
  Superpowers review and handoff files.
- `npm.cmd test` succeeds from a clean `master` checkout.
- Tauri compiles the release EXE; any installer-only prerequisite is reported
  separately.
