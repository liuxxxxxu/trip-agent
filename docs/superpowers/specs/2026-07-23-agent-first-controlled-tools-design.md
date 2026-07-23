# Agent-First Controlled Tools Design

## Purpose

The project direction is Agent-first. The Python sidecar must behave as an
intelligent travel-planning agent, not as a deterministic workflow that only
uses an LLM for decoration.

The backend `travel_butler_agent` is the core runtime entity. It must directly
own and call tools for weather, train tickets, hotels, attractions, and RAG.
Slow or provider-specific capabilities are exposed to the agent through
controlled wrapper tools, not through raw MCP or vendor tools.

## Goals

- Keep the backend Agent as the center of travel-plan generation.
- Give the Agent direct access to wrapped tools for:
  - HEFENG weather.
  - MCP-12306 train tickets.
  - RollingGo hotel candidates.
  - Baidu Map attraction and POI search.
  - RAG-enhanced travel-guide retrieval.
- Use middleware to orchestrate required tool attempts, runtime budgets,
  context limits, and evidence validation.
- Preserve the `PlanReport` contract as the final Python-to-Rust result.
- Make the current Taian trip history the main acceptance reference.
- Avoid solving latency by removing all Agent tools.

## Non-Goals

- Booking train tickets, hotels, attractions, or other paid services.
- Exposing raw MCP tools directly to the model provider.
- Letting the Agent perform unbounded hotel-detail or train-price loops.
- Rebuilding the RAG index during normal plan generation.
- Replacing the desktop JSONL protocol or Tauri history storage.
- Adding persistent multi-turn memory in this design pass.

## Current Problem

Recent fixes moved the system away from the original Agent-first target. To
avoid provider errors and timeouts, raw MCP tools and heavy RAG were removed
from the main agent loop, and more work shifted into deterministic
post-processing. That improved some failure modes, but it weakened the product
identity: this is supposed to be an intelligent-agent project.

The corrected direction is:

- The Agent directly owns tools.
- Tools are controlled wrappers with legal names, bounded output, timeouts, and
  normalized return schemas.
- Middleware makes the Agent use the required capabilities before final output.
- The runtime validates the final report against `PlanReport`.

## Recommended Architecture

Use one main `travel_butler_agent` with controlled aggregate tools.

```text
PlanRequest
  -> create travel_butler_agent
     -> middleware sets required tool policy and budgets
     -> Agent directly calls wrapped tools
        -> HEFENG weather
        -> MCP-12306 train ticket search
        -> RollingGo hotel candidate search
        -> Baidu Map POI search
        -> Milvus/vector RAG retrieval
     -> Agent produces PlanReport-shaped JSON
  -> runtime extracts JSON
  -> Pydantic validates PlanReport
  -> one repair attempt if invalid
  -> result event or clear error event
```

The main agent tool list must not be empty. It must include train and hotel
wrapper tools.

## Agent-Owned Tools

### `get_weather_context`

Returns normalized weather context for the destination and travel dates.

Provider:

- HEFENG weather.

Rules:

- Return `WeatherSection`.
- Use real forecast only when configured and within provider forecast limits.
- Downgrade to seasonal guidance or unavailable when real forecast data cannot
  be obtained.
- Never mark weather as real forecast unless HEFENG evidence supports it.

### `search_train_candidates`

Controlled wrapper around MCP-12306.

Provider:

- MCP-12306.

Rules:

- The Agent owns and calls this wrapper directly.
- Raw MCP tool names such as `12306_query-tickets` must not be exposed to the
  model provider.
- The wrapper returns a normalized train-candidate object containing:
  - up to 3 outbound candidates;
  - up to 3 return candidates;
  - fare and seat summaries when available;
  - evidence and downgrade metadata.
- If fewer than 3 candidates are available for either direction, return fewer
  candidates and explain why. Do not fabricate candidates to fill the count.
- Candidate ranking should prefer requested departure windows, available seats,
  reasonable duration, and useful station pairs.
- The wrapper owns MCP call timeouts, price lookup limits, result filtering,
  and provider-error downgrades.

### `search_hotel_candidates`

Controlled wrapper around RollingGo.

Provider:

- RollingGo hotel MCP/API.

Rules:

- The Agent owns and calls this wrapper directly.
- The wrapper returns a target of 6 hotel candidates.
- Each candidate must carry an evidence level:
  - `search_only`
  - `search_and_detail`
  - `unavailable_fallback`
- Hotel names and IDs may only come from RollingGo search evidence.
- Price, room, inventory, and cancellation fields may only come from matching
  RollingGo detail evidence.
- If live hotel evidence is unavailable or insufficient, return fewer verified
  candidates plus explicit fallback guidance. Do not invent concrete hotel
  facts.
- The wrapper owns search limits, detail-call caps, detail-call concurrency,
  per-call timeouts, total timeout, and normalized result size.

### `search_baidu_places`

Returns attraction and POI recommendations.

Provider:

- Baidu Map.

Rules:

- Return normalized `Recommendation` records.
- Mark `realtime_verified=true` only when Baidu evidence supports the POI.
- Fall back to area-level attraction guidance when Baidu is unavailable.

### `retrieve_travel_guide_context`

Returns compact RAG evidence for the destination and user preferences.

Provider:

- Prepared vector index, such as Milvus, built from travel-guide source data.

Rules:

- Retrieve only the most similar 5-6 chunks.
- Return compact snippets and metadata, not large raw documents.
- Normal generation must not read the source spreadsheet or rebuild the index.
- If RAG is unavailable, return an explicit unavailable state that the Agent can
  mention as a downgrade.

## Middleware Orchestration

Middleware is a first-class part of the design. It should make the Agent both
capable and bounded.

Required responsibilities:

- Enforce or inspect required tool attempts before final output:
  - weather;
  - train candidates;
  - hotel candidates;
  - Baidu places;
  - RAG retrieval.
- Cap model calls and tool calls to prevent runaway loops.
- Apply per-tool and whole-generation time budgets.
- Trim tool results before they enter model context.
- Record tool evidence so final report validation can distinguish verified
  data from fallback guidance.
- Prevent raw provider payloads from leaking into the final report.
- Trigger one structured-output repair attempt when the final JSON fails
  `PlanReport` validation.

The middleware should not silently fabricate missing evidence. If a required
tool fails, the run can still complete, but the report must label the affected
section as unavailable, seasonal, fallback, or not realtime-verified.

## Structured Output Contract

`PlanReport` remains the final output contract.

Current provider behavior showed that relying directly on
`create_agent(... response_format=PlanReport)` can fail with the active
provider/tool/thinking combination. The observed compatibility issue was not a
schema design failure; it was a provider integration failure.

Therefore the implementation strategy is:

1. Prompt and middleware require the Agent to return PlanReport-shaped JSON.
2. Runtime extracts assistant JSON from the agent result.
3. Runtime normalizes known harmless shape variants where appropriate.
4. Runtime validates with Pydantic `PlanReport`.
5. Runtime makes one repair attempt if validation fails.
6. Runtime returns a clear protocol error if repair still fails.

Native provider structured output can be revisited later only after it is
proven compatible with tool use and the selected model provider.

## Evidence Rules

Final report fields must be evidence-aware.

- `TransportOption.realtime_verified=true` requires successful
  `search_train_candidates` evidence for that train and direction.
- `AccommodationOption.realtime_verified=true` requires successful
  `search_hotel_candidates` evidence for that hotel, including detail evidence
  for price, room, and cancellation fields.
- `WeatherSection.mode="real_forecast"` requires HEFENG forecast evidence for
  the trip window.
- `Recommendation.realtime_verified=true` requires Baidu Map evidence for that
  POI.
- RAG snippets may support narrative planning, reminders, and route reasoning,
  but must not be treated as live ticket, live hotel, or live weather evidence.

The Agent may interpret trade-offs and write user-facing explanations, but it
must not invent live facts.

## Taian Acceptance Reference

The main smoke and acceptance scenario should use the current desktop history's
Taian trip as the reference instead of the older Hangzhou request.

Observed history reference:

- History file:
  `C:\Users\Administrator\AppData\Roaming\local.travel-planner-agent\history\bafc6aac-5323-44de-83fb-71af7db48cb2.json`
- Destination: Taian.
- Date range: 2026-07-24 to 2026-07-26.
- Departure city inferred from report content: Shanghai.
- Budget range: 2000-5000 CNY.
- Expected transport shape: 3 outbound train candidates and 3 return train
  candidates when MCP-12306 evidence is available.
- Expected hotel shape: 6 hotel candidates when RollingGo evidence is
  available or partially available.

The history file is a generated report, not the original request envelope.
Implementation should add a dedicated fixture, for example:

```text
sidecar/tests/fixtures/generate_plan_taian.request.json
```

That fixture should become the primary live smoke request. Hangzhou may remain
as a secondary regression fixture.

## Acceptance Criteria

- `travel_butler_agent` is built with a non-empty tool list.
- The main Agent directly owns `search_train_candidates`.
- The main Agent directly owns `search_hotel_candidates`.
- The main Agent also owns weather, Baidu Map, and RAG tools.
- Raw invalid MCP names are not passed to the model provider.
- RAG retrieval returns at most 5-6 most similar chunks.
- Train candidate output targets 3 outbound and 3 return options.
- Hotel candidate output targets 6 options.
- Slow train or hotel providers degrade inside the wrapper tools without
  causing unbounded agent loops.
- Middleware tracks required tool attempts and evidence availability.
- Final output validates as `PlanReport`.
- Invalid final output receives one repair attempt.
- Tool evidence is required before any final report section claims realtime
  verification.
- The Taian fixture is the primary smoke scenario for desktop/sidecar
  verification.

## Test Strategy

Python tests should cover:

- Agent factory includes all controlled wrapper tools.
- Agent factory does not expose raw MCP-12306 or RollingGo tool names.
- Train wrapper returns at most 3 outbound and 3 return candidates.
- Train wrapper degrades honestly when MCP-12306 is missing, slow, or fails.
- Hotel wrapper returns up to 6 candidates and never invents detail fields.
- Hotel wrapper enforces detail-call limits and timeouts internally.
- RAG tool returns no more than 6 chunks.
- Middleware detects missing required tool attempts.
- Middleware/evidence validation rejects realtime claims without matching tool
  evidence.
- Runtime validates final output as `PlanReport`.
- Runtime performs exactly one repair attempt for invalid PlanReport JSON.
- The Taian fixture produces a `result` event or a clear downgraded report
  within the accepted timeout budget.

Desktop/Rust tests should cover:

- The JSONL protocol remains compatible.
- The desktop can render 3 outbound, 3 return, and 6 hotel candidates.
- Empty or downgraded sections render honest fallback states.
- Saved history still stores the final `PlanReport` without raw agent traces.

## Implementation Notes

- Prefer changing the public tool surface before changing UI behavior.
- Keep provider-specific parsing inside wrapper modules.
- Keep the Agent prompt short enough that tool evidence fits comfortably.
- Progress events should name meaningful stages such as agent startup, required
  tool calls, report generation, validation, and repair.
- Generated reports should remain concise and practical; raw evidence belongs
  in tool traces or normalized internal structures, not in user-facing prose.
