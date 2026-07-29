# Hotel Evidence Final Fix Report

## Fix

The repaired-report fallback now checks hotel evidence references after evidence-reconciliation sanitization. Invalid references such as `hotel.pool` therefore raise `RuntimeError` instead of escaping in a returned report. Existing fallback sanitization remains available for non-reference hotel-reason failures.

## Tests

1. `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_agent_runtime.py -q -k "rejects_invalid_hotel_evidence_refs_after_repair or accepts_rewritten_hotel_reason_with_evidence_ref or downgrades_only_accommodations_without_hotel_evidence or preserves_verified_partial_hotel_detail" --basetemp sidecar/.pytest-tmp`
   - Result: `4 passed, 114 deselected in 0.59s`
2. `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_agent_factory.py -q -k "keeps_internal_terms_out_of_hotel_reasons" --basetemp sidecar/.pytest-tmp`
   - Result: `1 passed, 36 deselected in 19.91s`
3. `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_schemas.py sidecar/tests/test_agent_runtime.py sidecar/tests/test_agent_factory.py -q --basetemp sidecar/.pytest-tmp`
   - Result: `172 passed in 20.24s`
4. `cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml schema`
   - Result: `3 passed; 0 failed; 27 filtered out` in `src/lib.rs`; all other filtered test targets reported `0 passed; 0 failed`.
