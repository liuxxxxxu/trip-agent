# Agent Semantic Hotel Selection Design

## Goal

Keep hotel MCP calls fast and bounded while letting the agent make the
travel-planning judgment: which verified hotel candidates best fit the user,
how to explain the choices, and which unverified area-level suggestions should
fill the report to six accommodation options.

The agent should act as a semantic selector, not as the hotel tool scheduler.
Code owns MCP search, detail lookup limits, timeouts, evidence normalization,
and final verification rules.

## Problem

The current hotel live-evidence path exposes `hotel_searchHotels` and
`hotel_getHotelDetail` directly to the LangChain agent. Asking for six
accommodation recommendations can push the agent toward one search plus many
detail calls, spread across multiple model turns. If hotel evidence validation
fails, the repair path can trigger another full `agent.invoke()`, compounding
latency.

The 12306 path is faster because the sidecar performs deterministic MCP calls
and post-processing outside the agent. Hotel selection needs the same bounded
tool-control shape, with an additional agent step for preference-sensitive
ranking and explanation.

## Recommended Approach

Use a two-stage hotel module:

```text
PlanRequest
  -> live hotel evidence fetcher
     -> hotel_searchHotels once
     -> local candidate filtering and ranking
     -> hotel_getHotelDetail for at most N candidates, concurrently
     -> normalized HotelCandidateEvidence[]
  -> agent semantic hotel selector
     -> selected verified candidate IDs
     -> candidate-specific recommendation rationales
     -> area-level fallback guidance
  -> deterministic composer
     -> exactly up to six AccommodationOption records
     -> verified fields copied only from evidence
     -> unverified area guidance fills missing slots
```

Default limits:

- Search calls: 1 per plan.
- Detail calls: at most 3 per plan.
- Detail execution: concurrent.
- Per-detail timeout: 4 seconds.
- Overall hotel live-evidence budget: 15 to 20 seconds.
- Final display target: 6 accommodation options.

## Alternatives Considered

### Direct Agent Tool Use

The agent keeps `hotel_searchHotels` and `hotel_getHotelDetail` in its tool
list and decides the call sequence.

This maximizes agent autonomy but reintroduces the slow path. It also makes
latency difficult to predict because every tool decision can require another
model turn.

### Fully Deterministic Hotel Selection

Code fetches hotel candidates, ranks them, and writes all final accommodation
recommendations without another agent step.

This is fastest and easiest to test, but loses the agent's ability to weigh
soft preferences such as "quiet", "food-focused", "first visit", "family",
or "close to nightlife" in natural language.

### Bounded Evidence, Agent Semantic Selection

Code controls all real-time calls and hands a compact evidence packet to the
agent for ranking and rationale generation.

This is the recommended approach. It preserves speed and evidence integrity
while using the agent where it is strongest: human preference interpretation.

## Interfaces

### HotelCandidateEvidence

Internal sidecar model produced by deterministic MCP post-processing.

```python
class HotelCandidateEvidence(BaseModel):
    hotel_id: str
    name: str
    area: str = ""
    location_note: str = ""
    price_summary: str = ""
    room_summary: str = ""
    cancellation_note: str = ""
    search_rank: int
    evidence_level: Literal["search_only", "search_and_detail"]
    preference_signals: list[str] = []
```

Rules:

- `hotel_id` and `name` come only from `hotel_searchHotels`.
- `price_summary`, `room_summary`, and `cancellation_note` come only from
  `hotel_getHotelDetail`.
- `evidence_level="search_and_detail"` requires a matching successful detail
  response.
- Empty fields are allowed and should not be paraphrased into verified facts.

### HotelSemanticSelectionRequest

Compact prompt payload passed to the agent.

```python
class HotelSemanticSelectionRequest(BaseModel):
    destination_city: str
    check_in_date: str
    stay_nights: int
    budget_min: int
    budget_max: int
    preference_tags: list[str]
    freeform_requirements: str
    candidates: list[HotelCandidateEvidence]
    fallback_areas: list[str]
    target_count: int = 6
    max_verified_count: int = 3
```

### HotelSemanticSelection

Structured agent output for the semantic step.

```python
class HotelSemanticSelection(BaseModel):
    selected_hotel_ids: list[str]
    hotel_rationales: dict[str, str]
    area_guidance: list[AreaAccommodationGuidance]

class AreaAccommodationGuidance(BaseModel):
    area: str
    reason: str
    location_note: str = ""
```

Rules:

- `selected_hotel_ids` may only reference provided candidates.
- A selected ID is verified in the final report only when its candidate has
  `evidence_level="search_and_detail"`.
- `hotel_rationales` may explain fit, trade-offs, and preference alignment.
  It must not invent price, inventory, room type, or cancellation facts.
- `area_guidance.area` should come from `fallback_areas` or from candidate
  area values. It must not be a concrete hotel name.

## Data Flow

1. `generate_plan()` loads config and creates the normal travel agent without
   hotel MCP tools.
2. The sidecar starts live hotel evidence fetching outside the agent. This can
   run concurrently with weather and 12306 live transport fetching.
3. `run_agent_with_repair()` generates the base `PlanReport`. The prompt no
   longer requires the agent to call hotel MCP tools directly.
4. The semantic hotel selector receives the normalized hotel evidence packet
   plus the user request.
5. The deterministic composer builds `report.accommodations`:
   - selected verified candidates first, using exact MCP evidence fields;
   - selected search-only candidates only as unverified if allowed;
   - area-level guidance options until the list reaches six items;
   - no fabricated concrete hotel facts.
6. The final report is returned with existing frontend and markdown export
   fields unchanged.

## Agent Prompt Shape

The semantic selector prompt should be narrow:

- Choose the hotel candidates that best fit the user's budget, preferences,
  route convenience, and freeform requirements.
- Return only the structured `HotelSemanticSelection` schema.
- Do not call tools.
- Do not create new hotel names.
- Do not copy unavailable fields.
- Use concise Chinese rationales for user-facing reasons.

This can be implemented with the existing chat model directly or with a small
separate LangChain agent that has no tools and a stricter response format.

## Verification and Safety

The deterministic composer validates the semantic selection before mutating
the final report:

- Drop unknown hotel IDs.
- Deduplicate selected IDs.
- Enforce `max_verified_count`.
- Copy verified detail fields directly from `HotelCandidateEvidence`.
- Convert candidates without detail evidence to `realtime_verified=false`.
- Trim the final list to six items.
- Fill missing slots with area-level guidance.

Hotel evidence failure should not trigger the full PlanReport repair loop.
Only invalid PlanReport structure should invoke repair. Invalid or incomplete
hotel semantic output should degrade to deterministic local ranking plus
area-level guidance.

## Error Handling

- Hotel MCP URL missing: skip live hotel fetch and let area-level guidance fill
  accommodations.
- Search failure: return no verified hotels and emit a progress message.
- Empty search result: use area-level guidance.
- Detail timeout or partial failure: keep search candidates but do not mark
  them real-time verified unless detail evidence exists.
- Semantic selector failure: use deterministic ranking of verified candidates
  and generic area rationales.

## Test Plan

- Unit tests for candidate extraction from hotel search payloads.
- Unit tests for detail-field extraction and evidence-level assignment.
- Async tests proving detail calls are capped and executed concurrently.
- Timeout tests proving slow details degrade without blocking the full report.
- Semantic selection validation tests for unknown IDs, duplicates, and
  over-limit verified selections.
- Orchestrator tests proving live hotel results override
  `report.accommodations` after the base agent report.
- Regression test proving hotel evidence failure does not call
  `agent.invoke()` a second time.
- Existing report rendering tests continue to pass because
  `AccommodationOption` is unchanged.

## Non-goals

- Booking, payment, login, order creation, or reservation state.
- Scraping OTA pages directly in the desktop app.
- Forcing exactly six verified hotels.
- Letting the agent invent hotel names or real-time commercial details.
- Changing the desktop report schema.
