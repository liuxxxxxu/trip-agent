# Attraction Wikimedia Images Design

## Goal

The attraction section should return at least six useful attraction recommendations whenever Baidu Maps can provide enough valid POIs, and each attraction should attempt to include a real, license-aware Wikimedia Commons image.

## Scope

This design covers only the attraction recommendation pipeline:

- Fetching at least six Baidu attraction POIs by paging Baidu Places results.
- Enriching each returned attraction with optional Wikimedia/Wikidata image metadata.
- Extending the shared report contract so the desktop UI can render attraction images and attribution.
- Rendering attraction images in the report without breaking no-image cases.

It does not change accommodation, transport, weather, history storage behavior, or markdown export beyond schema compatibility that may be required by the new fields.

## Requirements

- The target attraction count is exactly six recommendations for the main report view.
- Baidu Places remains the source for verified attraction names and location notes.
- If the first Baidu Places page contains fewer than six valid attraction POIs, the sidecar must request additional Baidu Places pages.
- The Baidu pagination loop must stop after a fixed maximum number of pages to keep generation latency bounded.
- The implementation must not fabricate attraction names, image URLs, authors, licenses, or source pages.
- Wikimedia/Wikidata image lookup does not require an API key.
- Wikimedia image fields are optional. A missing or failed Wikimedia lookup must not remove an otherwise valid Baidu attraction.
- The UI must render cleanly whether every attraction, some attractions, or no attractions have images.
- Image attribution must be available in the report data and visible in the attraction UI when present.

## Recommended Constants

Use explicit constants in `sidecar/travel_planner_agent/tools/maps.py`:

```python
MIN_ATTRACTION_COUNT = 6
BAIDU_ATTRACTION_PAGE_SIZE = 10
BAIDU_ATTRACTION_MAX_PAGES = 3
```

These values allow up to 30 Baidu candidate POIs while keeping network use bounded.

## Architecture

The attraction flow remains deterministic before the LLM receives evidence. `fetch_baidu_attractions()` should gather valid POI recommendations from Baidu Places by paging through results until it has six valid attractions or reaches the page limit. This preserves the current pattern where the maps tool returns normalized `Recommendation` objects.

Wikimedia image enrichment should be implemented as a small independent module rather than mixed into Baidu response parsing. The Baidu tool owns POI discovery; the Wikimedia helper owns image discovery and attribution. This keeps the external API concerns separate and makes tests easier to stub.

The `Recommendation` schema should gain optional image metadata fields. The same fields must be added to the TypeScript and Rust report schemas so sidecar output, Tauri serialization, desktop rendering, history, and tests keep using one shared shape.

## Data Model

Extend `Recommendation` with these fields:

```python
image_url: str = ""
image_source: str = ""
image_credit: str = ""
image_license: str = ""
image_page_url: str = ""
```

Semantics:

- `image_url`: directly renderable thumbnail or image URL.
- `image_source`: expected value is `Wikimedia Commons` when enrichment succeeds.
- `image_credit`: author or attribution text returned by Commons metadata.
- `image_license`: license short name or usage terms returned by Commons metadata.
- `image_page_url`: Commons file description page URL for full attribution details.

Empty strings mean no image metadata is available.

## Baidu Pagination Behavior

`fetch_baidu_attractions(destination_city, preference_tags, config)` should:

1. Return fallback attraction guidance only when Baidu configuration is missing, Baidu requests all fail, or no valid Baidu POIs are found.
2. Request Baidu Places with `page_num=0`.
3. Normalize valid results into `Recommendation` objects.
4. Deduplicate by normalized attraction name.
5. If fewer than six valid recommendations exist, request `page_num=1`, then `page_num=2`.
6. Stop immediately once six valid recommendations are collected.
7. Return the first six valid recommendations.

If Baidu returns some valid POIs but fewer than six after all pages, the safer behavior is to return the verified POIs only and add no fabricated POIs. A later report-level reminder may explain that Baidu returned fewer than six verified attractions.

## Wikimedia Lookup Behavior

Create `sidecar/travel_planner_agent/tools/wikimedia_images.py`.

The module should expose:

```python
class AttractionImage(BaseModel):
    image_url: str = ""
    image_source: str = "Wikimedia Commons"
    image_credit: str = ""
    image_license: str = ""
    image_page_url: str = ""


def fetch_wikimedia_image(place_name: str, city: str) -> AttractionImage | None:
    """Return Wikimedia image metadata for a place, or None when unavailable."""
```

Lookup flow:

1. Search Wikidata for `"{city} {place_name}"`.
2. Inspect candidate entities for a Commons image property (`P18`).
3. Resolve the Commons file title through the Commons API.
4. Return a thumbnail URL plus available attribution metadata.
5. Return `None` on no match, no image, unsupported response shape, timeout, or HTTP error.

The helper should use short request timeouts and should not raise network exceptions into the attraction pipeline.

## Prompt Constraints

Update the attraction requirements in `sidecar/travel_planner_agent/agent_factory.py` with equivalent Chinese copy:

```text
- Attraction recommendations must contain at least 6 items.
- Prefer real POIs returned by paginated Baidu Places tool calls.
- Image fields may only come from tool output.
- When no image is available, keep image fields as empty strings.
- Do not fabricate image URLs, authors, licenses, or source pages.
```

The prompt supports the deterministic tool behavior but must not be the only enforcement mechanism.

## Frontend Rendering

`apps/desktop/src/components/report/RecommendationList.vue` should render image-aware attraction cards:

- Use a fixed image aspect ratio to prevent layout shift.
- Render the image only when `image_url` is present.
- Render attribution only when at least one attribution field is present.
- Link the attribution text to `image_page_url` when available.
- Keep the existing no-attractions empty state.

## Error Handling

- Baidu request failures should keep the current fallback behavior.
- Wikimedia request failures should be silent per attraction and leave image fields empty.
- A single Wikimedia failure must not prevent other attractions from being enriched.
- Invalid or incomplete image metadata should be ignored rather than partially fabricating fields.

## Testing

Backend tests should cover:

- Baidu first page has six or more valid POIs: returns exactly six.
- Baidu first page has fewer than six valid POIs: requests the next page.
- Baidu pages contain duplicate names: duplicates do not count toward six.
- Baidu returns fewer than six valid POIs after all pages: returns only verified POIs.
- Wikimedia lookup finds `P18` and Commons metadata: fills image fields.
- Wikimedia lookup fails or has no `P18`: returns `None` and attraction generation continues.

Frontend tests should cover:

- Attractions with `image_url` render an image.
- Attractions without `image_url` do not render a broken image.
- Attribution text renders when metadata exists.

## Success Criteria

- A destination with enough Baidu POI results shows six attraction recommendations.
- The sidecar performs additional Baidu Places requests when the first page has fewer than six valid POIs.
- Attraction images appear for Wikimedia matches and include visible attribution.
- Missing images do not degrade or remove attraction recommendations.
- Existing report generation and frontend tests continue to pass after schema updates.
