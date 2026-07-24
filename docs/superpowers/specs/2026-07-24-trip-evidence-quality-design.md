# Trip Evidence Quality Design

## Goal

Improve the generated travel report so that real-world facts are specific,
date-bounded, and honest about evidence. The current application can run, but
some sections are too broad or too vague: weather may include dates outside the
trip, trains may lack an explicit train number, hotels may be area-level rather
than concrete, daily plans may ignore the user's time windows, and Baidu Maps
attraction recommendations are too brief.

## Confirmed Product Behavior

- Weather providers expose only 3-day, 7-day, and 15-day forecast endpoints.
  The sidecar may request the smallest endpoint that covers the return date,
  but the final report must show only the weather for the actual travel dates.
- Train recommendations must show a concrete train number such as `G1234` or
  `D5678` when live 12306 data is available. If live train data is unavailable,
  the report must say that no verified train number was obtained.
- Hotel recommendations shown to the user contain only three fields: hotel
  name, location, and reason. A displayed hotel name must be a concrete,
  evidence-backed hotel name, not an invented generic phrase such as "station
  area chain hotel".
- Daily itinerary planning must respect the outbound and return departure time
  windows from the user's request. The first day starts after the likely
  outbound arrival window, and the last day ends before the requested return
  departure window.
- Baidu Maps attraction recommendations should keep the factual POI evidence
  but provide richer explanations, including history, cultural context, visit
  value, and fit with the user's preferences.

## Architecture

```text
Planner form
  -> PlanRequest dates and time windows
  -> Python sidecar tools
  -> LangChain agent
  -> deterministic report post-processing
  -> validated PlanReport
  -> desktop report components
```

The main change stays in the Python sidecar. The agent remains responsible for
integrating evidence into a readable plan, but deterministic post-processing
owns facts that should not depend on model compliance.

## Weather Design

`fetch_hefeng_forecast` continues to choose the smallest supported endpoint
that can cover the return date:

- trips returning within 3 days use `3d`;
- trips returning within 7 days use `7d`;
- trips returning within 15 days use `15d`;
- trips beyond 15 days do not call the real-time provider.

`build_weather_section` then performs a second validation pass. It constructs
the complete trip date set from `departure_date` through `return_date` and
filters the provider response to that range. The report summary includes only
those trip dates. If the provider response does not cover every trip date, the
weather section still reports the covered trip dates and explicitly names the
missing trip dates. Dates outside the trip never appear in the user-facing
summary.

## Transport Design

The live 12306 path remains the source of verified train options. Selected
`TransportOption` entries preserve the provider train code in `train_no`; the
UI can keep rendering the existing train number field.

When live 12306 data is unavailable, fallback transport entries must not invent
train numbers or EMU numbers. They use clear unavailable text, set
`realtime_verified=false`, and explain that the user should verify train
numbers and tickets through 12306.

The transport selector continues to rank by time-window fit, train type, and
duration. Out-of-window candidates remain allowed only as explicit alternatives.

## Hotel Design

The user-facing hotel section displays:

- hotel name;
- location;
- reason.

The source schema can keep `hotel_id`, `price_summary`, `room_summary`, and
`cancellation_note` for evidence validation and future use, but the report UI
does not need to emphasize them in this change.

Verified hotels require concrete evidence from hotel search and, when
available, hotel detail tools. A hotel name is considered displayable only when
it comes from a provider result or matching detail payload. Generic lodging
phrases, area strategies, and model-invented hotel names are filtered or
downgraded.

If no concrete hotel evidence is available, the application should return an
honest accommodation guidance item rather than a fake hotel. That guidance may
use the same schema, but its `name` should clearly state that verified hotels
were not obtained, its `location_note` should describe the recommended area,
and `realtime_verified` must be `false`.

## Daily Itinerary Design

The agent user message and system prompt should make the time boundaries
explicit:

- outbound date, outbound departure time window, and selected outbound train
  arrival time if available;
- return date, return departure time window, and selected return train departure
  time if available.

The first day should not be planned as a full sightseeing day when the outbound
window is late. The last day should not schedule activities that conflict with
the return departure window. Middle days may use morning, afternoon, and evening
normally.

If selected train arrival times are available, the sidecar should prefer those
times for itinerary constraints. If they are not available, the prompt should
fall back to the user-provided departure windows and ask the model to leave
buffer time for station transfer.

## Attraction Design

Baidu Maps remains the source for concrete POI names, address/location notes,
and ratings when available. The normalized recommendation should expose enough
provider facts for the agent to write a richer reason.

The final attraction reason should be a concise but meaningful paragraph. It
should explain the attraction's historical or cultural background, why it is
worth visiting, how it fits the user's preferences, and any practical visit
note such as typical pacing or nearby pairing. The model must not invent
opening hours, ticket prices, or ratings unless those values are present in
tool evidence.

## Chinese Copy Cleanup

Several fallback strings in the Python sidecar are currently mojibake. This
change should replace affected fallback copy in weather, trains,
accommodation, maps, and orchestrator reminder filtering with readable Chinese
or clear English. Clean copy is part of the reliability work because fallback
paths are visible to users when live data is unavailable.

## Error Handling

- Weather endpoint unavailable: return `mode="unavailable"` with a clear
  message and practical packing notes.
- Trip dates outside the real-time forecast window: return seasonal guidance
  and state that the dates are beyond the provider window.
- 12306 unavailable: return non-real-time transport guidance without train
  numbers.
- Hotel search unavailable or empty: return honest area guidance without fake
  hotel names.
- Baidu Maps unavailable: return area-level attraction guidance and mark it
  non-real-time.
- Agent output that conflicts with evidence should be repaired once or
  downgraded by deterministic post-processing.

## Test Plan

- Weather tests: a four-day trip may fetch the 7-day endpoint but the final
  summary includes only the four trip dates; partial coverage lists missing
  trip dates.
- Transport tests: live transport preserves `G`/`D` train numbers; fallback
  transport does not invent train numbers.
- Hotel tests: generic hotel names are downgraded or filtered; concrete
  provider-backed hotels keep name, location, and reason.
- Itinerary tests: the agent message includes all outbound and return time
  windows and selected train times when available.
- Attraction tests: Baidu POI recommendations include richer reason context
  while keeping facts grounded in provider data.
- Copy tests: fallback strings used by visible report sections are readable and
  not mojibake.

## Non-goals

- Booking, payment, login, seat locking, and hotel reservation are out of
  scope.
- The desktop app does not manage external MCP server lifecycle.
- The report does not need to display hotel price, room type, or cancellation
  details for this change.
- The project does not scrape additional web pages for attraction history in
  this change; richer attraction text comes from the agent using POI evidence
  and existing travel knowledge.
