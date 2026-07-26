# City-Wide Hotel Search Design

## Goal

Hotel recommendations should represent a destination city, not a single fixed
area. When a traveler asks for a city trip and does not specify a lodging area,
the hotel fallback should search several useful city areas, merge the results,
deduplicate hotels, rank them once, and return the best options.

## Current Problem

`live_hotel.py` currently builds a short ordered list of hotel search places.
For Chinese destination names, it searches a fixed station-like area first, then
the city. `_fetch_live_hotel_options()` returns as soon as the first search
produces any hotel options.

That behavior is too narrow. If the first area has results, other city areas are
never searched, so the report can look like a station-area hotel list even when
the user asked for a city trip.

## Product Behavior

- If the user explicitly names a lodging area, prioritize that area.
- If the user does not name a lodging area, search multiple city-level lodging
  anchors before choosing hotels.
- The returned list should contain concrete, provider-backed hotels, not generic
  area guidance, whenever live hotel evidence is available.
- Final hotel recommendations should be deduplicated and ranked across all
  searched areas.
- The top results should avoid unnecessary concentration in one area when
  comparable hotels are available elsewhere in the city.
- The fallback remains honest: if all hotel searches fail or return no concrete
  hotels, return no live hotel options and let the existing non-real-time
  accommodation guidance path handle the report.

## Search Anchors

Change `_hotel_search_places()` to receive the full `PlanRequest` instead of
only `destination_city`. The function can then inspect
`freeform_requirements`, destination, and future request fields without changing
the call site again.

Default anchors for a city trip:

- destination city as a city search;
- city center or downtown;
- primary scenic area;
- main railway or high-speed railway station;
- business district or metro-accessible area.

For Chinese city names, use Chinese anchor text. For non-Chinese city names,
prefer the destination city as a city search and conservative English anchors
such as `city center`, `main station`, and `business district`.

When the user specifies an area, put that area first and still search the city
unless the wording is clearly restrictive, such as "只住", "必须靠近", or
"only near".

## Data Flow

```text
PlanRequest
  -> build hotel search anchors
  -> call hotel_searchHotels for each anchor within the existing deadline
  -> parse each payload into AccommodationOption values
  -> attach lightweight search context for ranking
  -> deduplicate by hotel_id first, then normalized hotel name
  -> score and diversify results
  -> return top live hotel options
```

The implementation should keep the current timeout behavior. If the shared
generation deadline is nearly exhausted, stop searching additional anchors and
return the best options collected so far.

## Ranking

Add a helper such as `_rank_live_hotel_options(options, request)` or keep the
logic private in `live_hotel.py`.

Suggested ranking signals:

- concrete `hotel_id` is present;
- concrete hotel name is present and not generic;
- address or location note is present;
- price summary is present;
- area matches explicit user lodging preference;
- area matches common city-trip anchors such as center, scenic area, transit,
  business district, or metro;
- diversify the final shortlist so equally strong hotels are not all from the
  same anchor.

Deduplication should prefer the richest record when the same hotel appears in
multiple searches. A richer record has more evidence fields, such as hotel ID,
address, price summary, room summary, or cancellation note.

## Error Handling

- Missing hotel MCP URL: keep the current empty live result behavior.
- A single anchor search fails: skip that anchor and continue with the next one
  while the deadline allows.
- All anchors fail or return no hotels: return an empty list.
- Duplicate hotel records disagree on name or ID: treat exact hotel ID matches
  as the stronger identity; otherwise deduplicate only by normalized concrete
  name.
- Generic hotel names should still be filtered or downgraded by the existing
  accommodation validation path.

## Testing

- Unit test that multiple anchors are invoked even when the first anchor returns
  hotels.
- Unit test that duplicate hotels from different anchors are returned once.
- Unit test that a user-specified lodging area is searched first and ranked
  higher.
- Unit test that city-wide default search can return hotels from more than one
  anchor.
- Unit test that an anchor failure does not abort the whole hotel fallback.
- Regression test that missing hotel MCP configuration still returns an empty
  live hotel list.

## Non-Goals

- Do not add booking, payment, login, or reservation flows.
- Do not change the hotel MCP server contract.
- Do not require frontend schema changes for this iteration.
- Do not invent city-specific landmark databases. Anchor generation can remain
  heuristic unless a future provider supplies structured area tags.
