# Live Hotel MCP and Report Pages Design

## Goal

Add real-time hotel recommendations to the travel planner through a project-owned
HTTP MCP connection, and change the right-side report area from one long scroll
into report-internal pages. The user should first see a travel-plan overview,
then switch to focused pages such as train tickets, hotels, itinerary,
attractions, and budget reminders.

## Confirmed Product Behavior

- The project uses a new `MCP_HOTEL_URL` configuration value for the hotel MCP
  HTTP endpoint.
- The Python sidecar loads hotel MCP tools during agent creation, just as it
  already does for the 12306 MCP service.
- Hotel planning uses two real-time steps: search hotel candidates, then fetch
  room and price details for selected hotels.
- The report shows hotel room, price, availability, and cancellation details as
  dedicated fields instead of burying them in the recommendation reason.
- If the hotel MCP is unavailable, empty, or partially fails, the report falls
  back to honest non-real-time accommodation guidance.
- The right report pane no longer renders every report section in one long
  column. It renders a report-local navigation bar and one selected content page
  at a time.
- The default report page is the travel-plan overview.

## Architecture

```text
Planner form
  -> PlanRequest
  -> Python sidecar config
  -> MultiServerMCPClient for 12306 and optional hotel MCP
  -> LangChain agent
  -> PlanReport with AccommodationOption[]
  -> PlanReportView report pages
```

### Hotel MCP Connection

`ServiceConfig` gains `mcp_hotel_url: str | None`, loaded from
`MCP_HOTEL_URL` or `mcp_hotel_url`. Unlike `MCP_12306_URL`, it has no required
default. When the value is missing, the sidecar keeps the existing local
accommodation ranking fallback.

When `MCP_HOTEL_URL` is present, agent creation attempts to load tools with:

```python
MultiServerMCPClient(
    {"hotel": {"url": mcp_hotel_url, "transport": "http"}},
    tool_name_prefix=True,
)
```

The expected prefixed tools are:

- `hotel_searchHotels`
- `hotel_getHotelDetail`
- `hotel_getHotelSearchTags`

Connection failure, MCP errors, or HTTP errors return an empty hotel tool list
and do not block plan generation.

### Tool Menu

When hotel MCP tools are available, the agent receives both the hotel MCP tools
and the existing local `rank_accommodation_candidates` helper. The local helper
remains useful for normalized ranking and fallback, but the system prompt must
make the priority clear:

1. use hotel MCP search and detail tools for real-time hotel recommendations;
2. use local accommodation ranking only for fallback or for ranking MCP-returned
   normalized candidates when useful;
3. never mark local-only accommodation guidance as real-time verified.

The tool-call limit increases from 16 to a larger value such as 22. This leaves
room for two 12306 searches, up to six train-price lookups, one hotel search,
up to three hotel-detail lookups, and the existing weather, map, RAG, and
repair paths.

## Data Contract

Introduce an `AccommodationOption` schema and use it for
`PlanReport.accommodations`.

```python
class AccommodationOption(BaseModel):
    name: str
    reason: str
    location_note: str = ""
    realtime_verified: bool = False
    hotel_id: str = ""
    price_summary: str = ""
    room_summary: str = ""
    cancellation_note: str = ""
```

The new type deliberately preserves the common recommendation fields so current
report validation, verification notices, markdown export, and list rendering can
be adapted without a broad rewrite.

`hotel_id` is a string in the app contract even if the MCP search result returns
a numeric ID. This avoids cross-language integer/null friction and lets the UI
use it only as optional provenance, not as user-facing text.

## Agent Behavior

The system prompt adds a hotel evidence section:

1. Call `hotel_searchHotels` for the destination or a user-specified lodging
   area. Use `departure_date` as check-in date and the trip length minus one as
   stay nights, with a minimum of one night.
2. Pass budget and preference information when possible. If the MCP tag metadata
   is available, the agent may map preferences to supported hotel tags.
3. Select up to three hotel candidates. Prefer hotels that fit budget,
   location, traveler preferences, and reliable real-time price data.
4. Call `hotel_getHotelDetail` for every selected hotel when an ID or name is
   available.
5. Fill `price_summary`, `room_summary`, and `cancellation_note` from real MCP
   search/detail evidence.
6. Set `realtime_verified=true` only when the hotel recommendation has matching
   successful `hotel_searchHotels` evidence followed by matching successful
   `hotel_getHotelDetail` evidence. Search-only results may be retained only as
   non-real-time or partial guidance.

The model must not invent hotel names, prices, room names, cancellation rules,
or availability. If only area-level fallback is available, the report should
name the area or lodging strategy rather than fabricate a specific hotel.

## Report Page UX

`PlanReportView` owns a local page state such as:

- `overview`
- `tickets`
- `hotels`
- `itinerary`
- `attractions`
- `budget`

The report panel renders a compact page navigation bar at the top of the report
area. The app-level tabs remain unchanged: Planning, History, and Settings still
control the whole app. The report page navigation controls only the generated
report content.

Page content:

- Overview: destination, date range, trip days, budget range, preference fit,
  weather summary, and a short practical reminder summary.
- Tickets: outbound and return ticket candidate cards.
- Hotels: accommodation cards with location, room summary, price summary,
  cancellation note, and recommendation reason.
- Itinerary: daily timeline.
- Attractions: attraction recommendation list.
- Budget: budget estimate and verification notice.

The default selected page is `overview` whenever a new report is rendered. If a
page has no data, it shows the existing empty-state wording for that section
instead of collapsing silently.

## Frontend Component Boundaries

Keep the change localized:

- `PlanReportView.vue` manages the active report page and decides which section
  component to render.
- `DecisionCards.vue` can be split into focused components if that keeps the
  code easier to read:
  - `TicketCards.vue`
  - `AccommodationCards.vue`
- `TripHero.vue`, `DailyTimeline.vue`, `RecommendationList.vue`,
  `BudgetSummary.vue`, and `VerificationNotice.vue` remain reusable page
  content components.
- `reportPresentation.ts` keeps cross-section presentation helpers such as
  `needsVerification`.

The right panel remains a single visual surface; it simply swaps the displayed
report page. No app-level route or Tauri navigation change is needed.

## Failure Handling

- Missing `MCP_HOTEL_URL`: keep current accommodation fallback and mark entries
  `realtime_verified=false`.
- Hotel MCP connection failure: continue plan generation with fallback lodging
  guidance.
- Hotel search empty: return area-level lodging advice rather than fake hotels.
- Hotel detail failure after successful search: retain the searched hotel only
  as non-real-time or partial guidance; it must not be marked
  `realtime_verified=true`.
- Partial room data: show available fields and leave unavailable summaries empty
  or explicitly described as unavailable. Do not convert missing details into
  invented prose.

## Test Plan

- Config tests: `MCP_HOTEL_URL` and `mcp_hotel_url` load into `ServiceConfig`;
  missing values remain `None`.
- Agent factory tests: mock the MCP adapter and verify hotel tools are attached
  when the URL is configured; connection failures leave the agent buildable.
- Tool menu tests: existing local tools remain available and 12306 fallback
  behavior is unchanged.
- Schema tests: `AccommodationOption` serializes and validates optional hotel
  fields; `PlanReport.accommodations` accepts the new type.
- Runtime tests: the agent prompt includes hotel search/detail instructions and
  the increased tool-call budget.
- Frontend type tests: TypeScript `AccommodationOption` matches the Python/Rust
  contract.
- Report UI tests: the default page is overview; clicking ticket, hotel,
  itinerary, attraction, and budget navigation buttons renders the matching
  section; empty states still appear.
- Hotel card tests: room, price, and cancellation fields render when present and
  are omitted cleanly when empty.
- Verification tests: non-real-time hotel fallback still triggers the unified
  verification notice.

## Non-goals

- Booking, payment, login, order management, and room reservation are out of
  scope.
- The desktop app does not start or manage the hotel MCP server lifecycle.
- The project does not call hotel provider APIs directly outside the MCP server.
- The report page navigation does not replace the app-level Planning, History,
  and Settings tabs.
