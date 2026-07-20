# Live 12306 Ticket Candidates via MCP — Design

## Goal

Replace the current placeholder train recommendations with live 12306 results
from the locally running `drfccv/mcp-server-12306` container.  For each
direction, the travel plan presents up to three comparable ticket candidates
with real train, timetable, seat availability, and price information.

The LangChain agent calls the remote MCP tools directly.  The application does
not implement a separate HTTP client or duplicate the container's 12306 logic.

## Confirmed product behaviour

- The user selects a departure date and a required departure-time range for
  each of the outbound and return journeys.
- A range is a pair of `HH:MM` values.  The start must be earlier than the
  end; no default range is supplied.
- The report shows up to three candidates for outbound and up to three for
  return, grouped by direction.
- Within the requested range, rank candidates by: purchasable seats first,
  then high-speed/EMU trains, then shorter duration, then fitness to the
  requested time range.
- If fewer than three in-range candidates are available, use the nearest
  purchasable out-of-range candidates to fill the list when possible.  Such
  rows are explicitly labelled as out-of-range alternatives.
- For every selected train, obtain real fare data through the MCP price tool.
- A service outage, empty result, or partial price failure must never be
  represented as real-time data.

## Architecture

```text
Planner form
  -> PlanRequest (cities, dates, four time boundaries)
  -> sidecar agent factory
  -> MultiServerMCPClient (Streamable HTTP)
  -> local 12306 MCP container
  -> LangChain agent
  -> validated PlanReport
  -> direction-grouped ticket cards
```

### MCP connection

The sidecar configures `MultiServerMCPClient` with a single Streamable HTTP
server, named `12306`, using `MCP_12306_URL`.  Its default is
`http://127.0.0.1:8000/mcp`, matching the documented Docker invocation.  The
agent's tool list combines the adapter-provided MCP tools with the existing
weather, map, RAG, and accommodation tools.

The dependency manifest explicitly includes `langchain-mcp-adapters` and
`mcp`; they are already available in the current development Python
environment.  The application can start when the container is stopped.  A
connection is only attempted during plan generation.

### Agent instructions and evidence checks

The system prompt names the 12306 MCP tools and requires the agent to:

1. call `query-tickets` for outbound (`departure_city`, `destination_city`,
   `departure_date`) and return (`destination_city`, `departure_city`,
   `return_date`);
2. choose no more than three candidates per direction using the confirmed
   ranking and fill policy;
3. call `query-ticket-price` for every chosen candidate before producing the
   structured report; and
4. record whether each candidate falls outside the requested time range.

The runtime evidence validator recognises an adapter-provided 12306 ticket
query as the transport evidence tool.  The tool-call limit is increased from
12 to at least 16 to allow two ticket searches, up to six fare lookups, and
the existing evidence tools.  This preserves the user's selected direct-MCP
approach while requiring concrete ticket evidence.

## Data contract

`PlanRequest` and the desktop TypeScript request type gain four required
string fields:

- `outbound_departure_time_start`
- `outbound_departure_time_end`
- `return_departure_time_start`
- `return_departure_time_end`

They validate the exact `HH:MM` form and each pair validates `start < end`.

`TransportOption` gains a boolean such as
`outside_requested_time_window`, defaulting to `false`.  It continues to use
the existing fields for train identity, stations, timetable, duration, seat
summary, price summary, reason, and `realtime_verified`.  The response may
contain zero to three items for either direction; it is not forced to invent
three records when the service has none.

## User experience

The planner form adds start/end time controls below each corresponding travel
date.  The user cannot submit until both ranges are complete and valid.

The report separates outbound and return candidate cards.  Each card displays
the real station pair, times, duration, available-seat summary, and fare
summary.  An out-of-range replacement carries an `时段外备选` label and its
reason explains its proximity to the requested range.  A direction with no
live matches has a clear, direction-specific unavailable or no-match state.

## Failure handling

- MCP connection or tool failure: return the current honest non-real-time
  transport fallback for the affected direction; do not block weather, RAG,
  or other planning results.
- Empty ticket result: return an explicit non-real-time no-match entry for
  the affected direction.
- Fare lookup failure after a successful ticket lookup: retain the verified
  train and seat data, mark price as unavailable, and make the reason clear.
- Invalid or incomplete agent output: preserve the existing one-repair pass.
  If it remains invalid, return the existing generation error rather than
  fabricating a report.

## Test plan

- Frontend tests: the four time inputs are required, malformed time values and
  reversed ranges prevent submission, and the request payload contains the
  selected values.
- Schema tests: validate `HH:MM` formatting and ordered outbound/return
  windows; confirm the new candidate flag is represented.
- Agent factory tests: mock the MCP adapter and confirm MCP tools are attached
  alongside local tools.
- Runtime tests: confirm time ranges are passed in the agent message and a
  12306 ticket-query call satisfies transport evidence validation.
- Transport presentation tests: candidates are grouped by direction and
  out-of-range labels render correctly.
- Failure tests: container connection failure, no trains, and price lookup
  failure all produce honest non-real-time or partial-data states.

## Non-goals

- Ticket purchase, login, payment, seat locking, and booking status are out
  of scope.
- The desktop app does not manage Docker lifecycle in this change.
- The sidecar does not call official 12306 endpoints directly or reproduce the
  MCP server's station resolution and scraping logic.
