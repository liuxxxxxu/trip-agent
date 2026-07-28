# Final Fix Report

## 2026-07-28 Attraction Wikimedia Images Review Fixes

Status: DONE

Changes:

- Reconciled report attractions from successful `search_baidu_places` payloads in tool order. Tool data is authoritative for attraction identity, location, verification, and all image metadata; the model may contribute only the matched recommendation reason.
- Normalized and deduplicated verified Baidu attractions, capped output at six, restored model-omitted tool results, removed unsupported attractions, and added an honest practical reminder when fewer than six verified results are available.
- Removed the prompt contradiction by allowing fewer than six attractions only after the bounded three-page Baidu search returns a verified shortfall.
- Ranked Wikidata candidates by place/city match, inspected candidates in order, and continued past candidates without `P18`.
- Hid failed attraction images client-side while retaining Wikimedia attribution.

Tests:

- `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_wikimedia_images.py sidecar\tests\test_agent_runtime.py -q` - 118 passed.
- `npm --workspace @travel-planner-agent/desktop run test -- PlanReportView.test.ts` - 16 passed.
- `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py::test_system_prompt_requires_six_attractions_and_tool_only_images -q` - 1 passed.

Concerns: None.
