# Attraction Wikimedia Images Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the attraction section return up to six verified Baidu POIs through bounded pagination and enrich each attraction with optional Wikimedia Commons image attribution.

**Architecture:** Keep Baidu Places as the verified POI source and add Wikimedia/Wikidata as a separate image enrichment helper. Extend the shared `Recommendation` contract across Python, Rust, and TypeScript, then render image-aware attraction cards in Vue. Network failures degrade independently: Baidu failures keep existing attraction fallback behavior, and Wikimedia failures leave image fields empty.

**Tech Stack:** Python 3, Pydantic, `requests`, pytest, Rust serde, Vue 3, TypeScript, Vitest, Tauri.

## Global Constraints

- Target attraction count is exactly six recommendations for the main report view.
- Baidu Places remains the source for verified attraction names and location notes.
- If the first Baidu Places page contains fewer than six valid attraction POIs, the sidecar must request additional Baidu Places pages.
- The Baidu pagination loop must stop after `BAIDU_ATTRACTION_MAX_PAGES = 3`.
- The implementation must not fabricate attraction names, image URLs, authors, licenses, or source pages.
- Wikimedia/Wikidata image lookup does not require an API key.
- Wikimedia image fields are optional. A missing or failed Wikimedia lookup must not remove an otherwise valid Baidu attraction.
- The UI must render cleanly whether every attraction, some attractions, or no attractions have images.
- Image attribution must be available in the report data and visible in the attraction UI when present.
- Preserve unrelated working tree changes. Stage and commit only files touched by this plan.

---

## File Structure

- Modify `sidecar/travel_planner_agent/schemas.py`: add optional image metadata fields to `Recommendation`.
- Create `sidecar/travel_planner_agent/tools/wikimedia_images.py`: query Wikidata and Commons for image metadata.
- Modify `sidecar/travel_planner_agent/tools/maps.py`: add Baidu pagination, deduplication, and Wikimedia enrichment.
- Modify `sidecar/travel_planner_agent/agent_factory.py`: strengthen prompt constraints for six attractions and tool-only image fields.
- Modify `sidecar/tests/test_schemas.py`: verify `Recommendation` image metadata defaults and report parsing.
- Modify `sidecar/tests/test_tools.py`: verify Baidu pagination and Wikimedia enrichment integration.
- Create `sidecar/tests/test_wikimedia_images.py`: verify Wikidata/Commons parsing and failure behavior.
- Modify `apps/desktop/src/types.ts`: add image metadata fields to the frontend `Recommendation` interface.
- Modify `apps/desktop/src-tauri/src/schema.rs`: add image metadata fields to Rust `Recommendation`.
- Modify `apps/desktop/src/components/report/RecommendationList.vue`: render optional images and attribution.
- Modify `apps/desktop/src/styles.css`: style image-aware attraction cards.
- Modify `apps/desktop/src/components/PlanReportView.test.ts`: verify image and attribution rendering.

---

### Task 1: Extend Recommendation Contract

**Files:**
- Modify: `sidecar/travel_planner_agent/schemas.py`
- Modify: `sidecar/tests/test_schemas.py`
- Modify: `apps/desktop/src/types.ts`
- Modify: `apps/desktop/src-tauri/src/schema.rs`

**Interfaces:**
- Consumes: existing `Recommendation(name: str, reason: str, location_note: str = "", realtime_verified: bool = False)`.
- Produces: `Recommendation` with `image_url`, `image_source`, `image_credit`, `image_license`, and `image_page_url` string fields defaulting to empty strings in Python, Rust, and TypeScript.

- [ ] **Step 1: Write failing Python schema tests**

Append this test to `sidecar/tests/test_schemas.py` and update the import line to include `Recommendation`.

```python
from travel_planner_agent.schemas import AccommodationOption, PlanRequest, PlanReport, Recommendation, TransportOption
```

```python
def test_recommendation_defaults_image_metadata_fields():
    recommendation = Recommendation(name="West Lake", reason="Verified by Baidu POI")

    assert recommendation.image_url == ""
    assert recommendation.image_source == ""
    assert recommendation.image_credit == ""
    assert recommendation.image_license == ""
    assert recommendation.image_page_url == ""


def test_plan_report_accepts_attraction_image_metadata():
    report = PlanReport.model_validate(
        {
            "overview": {
                "destination": "Hangzhou",
                "date_range": "2026-08-10 to 2026-08-12",
                "trip_days": 3,
                "budget_range": "1500-3000 CNY",
                "preference_fit": "culture and scenery",
            },
            "transport": [],
            "weather": {
                "mode": "seasonal_guidance",
                "summary": "Seasonal guidance",
                "packing_notes": [],
            },
            "accommodations": [],
            "attractions": [
                {
                    "name": "West Lake",
                    "reason": "Verified by Baidu POI",
                    "location_note": "Xihu District",
                    "realtime_verified": True,
                    "image_url": "https://upload.wikimedia.org/wikipedia/commons/thumb/example.jpg",
                    "image_source": "Wikimedia Commons",
                    "image_credit": "Example Author",
                    "image_license": "CC BY-SA 4.0",
                    "image_page_url": "https://commons.wikimedia.org/wiki/File:Example.jpg",
                }
            ],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": [],
        }
    )

    attraction = report.attractions[0]
    assert attraction.image_url.startswith("https://upload.wikimedia.org/")
    assert attraction.image_source == "Wikimedia Commons"
    assert attraction.image_credit == "Example Author"
    assert attraction.image_license == "CC BY-SA 4.0"
    assert attraction.image_page_url.endswith("File:Example.jpg")
```

- [ ] **Step 2: Run Python schema tests to verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_schemas.py::test_recommendation_defaults_image_metadata_fields sidecar\tests\test_schemas.py::test_plan_report_accepts_attraction_image_metadata -v
```

Expected: FAIL with validation or attribute errors mentioning `image_url` or missing `Recommendation` fields.

- [ ] **Step 3: Implement Python schema fields**

In `sidecar/travel_planner_agent/schemas.py`, replace `Recommendation` with:

```python
class Recommendation(BaseModel):
    name: str
    reason: str
    location_note: str = ""
    realtime_verified: bool = False
    image_url: str = ""
    image_source: str = ""
    image_credit: str = ""
    image_license: str = ""
    image_page_url: str = ""
```

- [ ] **Step 4: Implement TypeScript interface fields**

In `apps/desktop/src/types.ts`, replace the `Recommendation` interface with:

```ts
export interface Recommendation {
  name: string;
  reason: string;
  location_note: string;
  realtime_verified: boolean;
  image_url: string;
  image_source: string;
  image_credit: string;
  image_license: string;
  image_page_url: string;
}
```

- [ ] **Step 5: Implement Rust schema fields**

In `apps/desktop/src-tauri/src/schema.rs`, replace the `Recommendation` struct with:

```rust
#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq, Eq)]
pub struct Recommendation {
    pub name: String,
    pub reason: String,
    pub location_note: String,
    pub realtime_verified: bool,
    #[serde(default)]
    pub image_url: String,
    #[serde(default)]
    pub image_source: String,
    #[serde(default)]
    pub image_credit: String,
    #[serde(default)]
    pub image_license: String,
    #[serde(default)]
    pub image_page_url: String,
}
```

- [ ] **Step 6: Run schema tests to verify pass**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_schemas.py::test_recommendation_defaults_image_metadata_fields sidecar\tests\test_schemas.py::test_plan_report_accepts_attraction_image_metadata -v
```

Expected: PASS.

- [ ] **Step 7: Run Rust schema tests**

Run:

```powershell
cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml schema
```

Expected: PASS.

- [ ] **Step 8: Commit**

```powershell
git add sidecar/travel_planner_agent/schemas.py sidecar/tests/test_schemas.py apps/desktop/src/types.ts apps/desktop/src-tauri/src/schema.rs
git commit -m "feat: add attraction image metadata contract"
```

---

### Task 2: Add Wikimedia Image Lookup Helper

**Files:**
- Create: `sidecar/travel_planner_agent/tools/wikimedia_images.py`
- Create: `sidecar/tests/test_wikimedia_images.py`

**Interfaces:**
- Consumes: `requests.get(url, params=dict, timeout=int)` and place/city strings.
- Produces: `AttractionImage` Pydantic model and `fetch_wikimedia_image(place_name: str, city: str) -> AttractionImage | None`.

- [ ] **Step 1: Write failing Wikimedia helper tests**

Create `sidecar/tests/test_wikimedia_images.py`:

```python
from travel_planner_agent.tools.wikimedia_images import fetch_wikimedia_image


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_fetch_wikimedia_image_resolves_wikidata_p18_and_commons_metadata(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append((url, params, timeout))
        if "wikidata.org" in url and params["action"] == "wbsearchentities":
            return _FakeResponse(
                {
                    "search": [
                        {"id": "Q123", "label": "West Lake", "description": "lake in Hangzhou"},
                    ]
                }
            )
        if "wikidata.org" in url and params["action"] == "wbgetentities":
            return _FakeResponse(
                {
                    "entities": {
                        "Q123": {
                            "claims": {
                                "P18": [
                                    {
                                        "mainsnak": {
                                            "datavalue": {
                                                "value": "West Lake Hangzhou.jpg"
                                            }
                                        }
                                    }
                                ]
                            }
                        }
                    }
                }
            )
        if "commons.wikimedia.org" in url:
            return _FakeResponse(
                {
                    "query": {
                        "pages": {
                            "42": {
                                "title": "File:West Lake Hangzhou.jpg",
                                "imageinfo": [
                                    {
                                        "thumburl": "https://upload.wikimedia.org/thumb/west-lake.jpg",
                                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:West_Lake_Hangzhou.jpg",
                                        "extmetadata": {
                                            "Artist": {"value": "Example Author"},
                                            "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                        },
                                    }
                                ],
                            }
                        }
                    }
                }
            )
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    image = fetch_wikimedia_image("West Lake", "Hangzhou")

    assert image is not None
    assert image.image_url == "https://upload.wikimedia.org/thumb/west-lake.jpg"
    assert image.image_source == "Wikimedia Commons"
    assert image.image_credit == "Example Author"
    assert image.image_license == "CC BY-SA 4.0"
    assert image.image_page_url == "https://commons.wikimedia.org/wiki/File:West_Lake_Hangzhou.jpg"
    assert calls[0][1]["search"] == "Hangzhou West Lake"
    assert all(call[2] == 10 for call in calls)


def test_fetch_wikimedia_image_returns_none_without_p18(monkeypatch):
    def fake_get(url, params=None, timeout=None):
        if params["action"] == "wbsearchentities":
            return _FakeResponse({"search": [{"id": "Q123", "label": "West Lake"}]})
        return _FakeResponse({"entities": {"Q123": {"claims": {}}}})

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    assert fetch_wikimedia_image("West Lake", "Hangzhou") is None


def test_fetch_wikimedia_image_returns_none_on_request_error(monkeypatch):
    def fake_get(url, params=None, timeout=None):
        raise RuntimeError("network down")

    monkeypatch.setattr("travel_planner_agent.tools.wikimedia_images.requests.get", fake_get)

    assert fetch_wikimedia_image("West Lake", "Hangzhou") is None
```

- [ ] **Step 2: Run Wikimedia tests to verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_wikimedia_images.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'travel_planner_agent.tools.wikimedia_images'`.

- [ ] **Step 3: Implement Wikimedia helper**

Create `sidecar/travel_planner_agent/tools/wikimedia_images.py`:

```python
from __future__ import annotations

import re

import requests
from pydantic import BaseModel


WIKIDATA_API_URL = "https://www.wikidata.org/w/api.php"
COMMONS_API_URL = "https://commons.wikimedia.org/w/api.php"
WIKIMEDIA_TIMEOUT_SECONDS = 10
COMMONS_THUMB_WIDTH = 640


class AttractionImage(BaseModel):
    image_url: str = ""
    image_source: str = "Wikimedia Commons"
    image_credit: str = ""
    image_license: str = ""
    image_page_url: str = ""


def _strip_html(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value).strip()


def _first_wikidata_entity_id(payload: dict[str, object]) -> str:
    raw_search = payload.get("search")
    if not isinstance(raw_search, list):
        return ""
    for item in raw_search:
        if not isinstance(item, dict):
            continue
        entity_id = item.get("id")
        if isinstance(entity_id, str) and entity_id.startswith("Q"):
            return entity_id
    return ""


def _p18_filename(payload: dict[str, object], entity_id: str) -> str:
    entities = payload.get("entities")
    if not isinstance(entities, dict):
        return ""
    entity = entities.get(entity_id)
    if not isinstance(entity, dict):
        return ""
    claims = entity.get("claims")
    if not isinstance(claims, dict):
        return ""
    p18_claims = claims.get("P18")
    if not isinstance(p18_claims, list):
        return ""
    for claim in p18_claims:
        if not isinstance(claim, dict):
            continue
        mainsnak = claim.get("mainsnak")
        if not isinstance(mainsnak, dict):
            continue
        datavalue = mainsnak.get("datavalue")
        if not isinstance(datavalue, dict):
            continue
        value = datavalue.get("value")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _commons_image_from_payload(payload: dict[str, object]) -> AttractionImage | None:
    query = payload.get("query")
    if not isinstance(query, dict):
        return None
    pages = query.get("pages")
    if not isinstance(pages, dict):
        return None
    for page in pages.values():
        if not isinstance(page, dict):
            continue
        imageinfo = page.get("imageinfo")
        if not isinstance(imageinfo, list) or not imageinfo:
            continue
        first_info = imageinfo[0]
        if not isinstance(first_info, dict):
            continue
        image_url = first_info.get("thumburl") or first_info.get("url")
        if not isinstance(image_url, str) or not image_url.strip():
            return None
        description_url = first_info.get("descriptionurl")
        extmetadata = first_info.get("extmetadata")
        credit = ""
        license_name = ""
        if isinstance(extmetadata, dict):
            artist = extmetadata.get("Artist")
            if isinstance(artist, dict) and isinstance(artist.get("value"), str):
                credit = _strip_html(artist["value"])
            license_info = extmetadata.get("LicenseShortName") or extmetadata.get("UsageTerms")
            if isinstance(license_info, dict) and isinstance(license_info.get("value"), str):
                license_name = _strip_html(license_info["value"])
        return AttractionImage(
            image_url=image_url.strip(),
            image_credit=credit,
            image_license=license_name,
            image_page_url=description_url.strip() if isinstance(description_url, str) else "",
        )
    return None


def fetch_wikimedia_image(place_name: str, city: str) -> AttractionImage | None:
    """Return Wikimedia image metadata for a place, or None when unavailable."""
    search_text = " ".join(part.strip() for part in (city, place_name) if part.strip())
    if not search_text:
        return None
    try:
        search_response = requests.get(
            WIKIDATA_API_URL,
            params={
                "action": "wbsearchentities",
                "format": "json",
                "language": "en",
                "search": search_text,
                "limit": 3,
            },
            timeout=WIKIMEDIA_TIMEOUT_SECONDS,
        )
        search_response.raise_for_status()
        entity_id = _first_wikidata_entity_id(search_response.json())
        if not entity_id:
            return None

        entity_response = requests.get(
            WIKIDATA_API_URL,
            params={
                "action": "wbgetentities",
                "format": "json",
                "ids": entity_id,
                "props": "claims",
            },
            timeout=WIKIMEDIA_TIMEOUT_SECONDS,
        )
        entity_response.raise_for_status()
        filename = _p18_filename(entity_response.json(), entity_id)
        if not filename:
            return None

        commons_response = requests.get(
            COMMONS_API_URL,
            params={
                "action": "query",
                "format": "json",
                "prop": "imageinfo",
                "titles": f"File:{filename}",
                "iiprop": "url|extmetadata",
                "iiurlwidth": COMMONS_THUMB_WIDTH,
            },
            timeout=WIKIMEDIA_TIMEOUT_SECONDS,
        )
        commons_response.raise_for_status()
        return _commons_image_from_payload(commons_response.json())
    except Exception:
        return None
```

- [ ] **Step 4: Run Wikimedia tests to verify pass**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_wikimedia_images.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add sidecar/travel_planner_agent/tools/wikimedia_images.py sidecar/tests/test_wikimedia_images.py
git commit -m "feat: add wikimedia attraction image lookup"
```

---

### Task 3: Add Baidu Pagination and Image Enrichment

**Files:**
- Modify: `sidecar/travel_planner_agent/tools/maps.py`
- Modify: `sidecar/tests/test_tools.py`

**Interfaces:**
- Consumes: `fetch_wikimedia_image(place_name: str, city: str) -> AttractionImage | None`.
- Produces: `fetch_baidu_attractions()` that requests up to three Baidu pages, returns up to six unique verified POIs, and fills image metadata when Wikimedia matches.

- [ ] **Step 1: Update existing maps tool wrapper expectation**

In `sidecar/tests/test_tools.py`, update the expected JSON in `test_maps_tool_wrapper_delegates_and_returns_recommendations` to include the new image fields:

```python
    assert json.loads(recommendations) == [
        {
            "name": "West Lake",
            "reason": "normalized",
            "location_note": "",
            "realtime_verified": False,
            "image_url": "",
            "image_source": "",
            "image_credit": "",
            "image_license": "",
            "image_page_url": "",
        }
    ]
```

- [ ] **Step 2: Write failing Baidu pagination and enrichment tests**

Append these tests near the existing Baidu attraction tests in `sidecar/tests/test_tools.py`:

```python
def _baidu_result(index):
    return {
        "name": f"Attraction {index}",
        "address": f"Address {index}",
        "uid": f"poi-{index}",
        "overall_rating": 4.0 + index / 10,
    }


def test_fetch_baidu_attractions_returns_first_six_valid_pois(monkeypatch):
    captured_pages = []

    def fake_get(url, params=None, timeout=None):
        captured_pages.append(params["page_num"])
        return _FakeResponse({"status": 0, "results": [_baidu_result(index) for index in range(8)]})

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_wikimedia_image", lambda name, city: None)

    recommendations = fetch_baidu_attractions("Hangzhou", ["views"], ServiceConfig(baidu_ak="secret"))

    assert captured_pages == [0]
    assert [item.name for item in recommendations] == [f"Attraction {index}" for index in range(6)]
    assert all(item.realtime_verified for item in recommendations)


def test_fetch_baidu_attractions_requests_next_page_when_first_page_has_too_few(monkeypatch):
    captured_pages = []

    def fake_get(url, params=None, timeout=None):
        page_num = params["page_num"]
        captured_pages.append(page_num)
        if page_num == 0:
            return _FakeResponse({"status": 0, "results": [_baidu_result(index) for index in range(3)]})
        return _FakeResponse({"status": 0, "results": [_baidu_result(index) for index in range(3, 8)]})

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_wikimedia_image", lambda name, city: None)

    recommendations = fetch_baidu_attractions("Hangzhou", ["views"], ServiceConfig(baidu_ak="secret"))

    assert captured_pages == [0, 1]
    assert [item.name for item in recommendations] == [f"Attraction {index}" for index in range(6)]


def test_fetch_baidu_attractions_deduplicates_names_across_pages(monkeypatch):
    def fake_get(url, params=None, timeout=None):
        if params["page_num"] == 0:
            return _FakeResponse(
                {
                    "status": 0,
                    "results": [
                        _baidu_result(0),
                        _baidu_result(1),
                        {**_baidu_result(1), "uid": "duplicate-poi-1"},
                    ],
                }
            )
        return _FakeResponse({"status": 0, "results": [_baidu_result(index) for index in range(2, 8)]})

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_wikimedia_image", lambda name, city: None)

    recommendations = fetch_baidu_attractions("Hangzhou", ["views"], ServiceConfig(baidu_ak="secret"))

    assert [item.name for item in recommendations] == [f"Attraction {index}" for index in range(6)]


def test_fetch_baidu_attractions_returns_verified_pois_when_all_pages_still_under_target(monkeypatch):
    captured_pages = []

    def fake_get(url, params=None, timeout=None):
        captured_pages.append(params["page_num"])
        if params["page_num"] == 0:
            return _FakeResponse({"status": 0, "results": [_baidu_result(0)]})
        if params["page_num"] == 1:
            return _FakeResponse({"status": 0, "results": [_baidu_result(1)]})
        return _FakeResponse({"status": 0, "results": [_baidu_result(2)]})

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    monkeypatch.setattr("travel_planner_agent.tools.maps.fetch_wikimedia_image", lambda name, city: None)

    recommendations = fetch_baidu_attractions("Hangzhou", ["views"], ServiceConfig(baidu_ak="secret"))

    assert captured_pages == [0, 1, 2]
    assert [item.name for item in recommendations] == ["Attraction 0", "Attraction 1", "Attraction 2"]
    assert all(item.realtime_verified for item in recommendations)


def test_fetch_baidu_attractions_enriches_wikimedia_image_fields(monkeypatch):
    from travel_planner_agent.tools.wikimedia_images import AttractionImage

    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.requests.get",
        lambda *args, **kwargs: _FakeResponse({"status": 0, "results": [_baidu_result(index) for index in range(6)]}),
    )
    monkeypatch.setattr(
        "travel_planner_agent.tools.maps.fetch_wikimedia_image",
        lambda name, city: AttractionImage(
            image_url=f"https://upload.wikimedia.org/{name}.jpg",
            image_credit="Example Author",
            image_license="CC BY-SA 4.0",
            image_page_url=f"https://commons.wikimedia.org/wiki/File:{name}.jpg",
        )
        if name == "Attraction 0"
        else None,
    )

    recommendations = fetch_baidu_attractions("Hangzhou", ["views"], ServiceConfig(baidu_ak="secret"))

    assert recommendations[0].image_url == "https://upload.wikimedia.org/Attraction 0.jpg"
    assert recommendations[0].image_source == "Wikimedia Commons"
    assert recommendations[0].image_credit == "Example Author"
    assert recommendations[0].image_license == "CC BY-SA 4.0"
    assert recommendations[0].image_page_url == "https://commons.wikimedia.org/wiki/File:Attraction 0.jpg"
    assert recommendations[1].image_url == ""
```

- [ ] **Step 3: Run focused tests to verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_fetch_baidu_attractions_returns_first_six_valid_pois sidecar\tests\test_tools.py::test_fetch_baidu_attractions_requests_next_page_when_first_page_has_too_few sidecar\tests\test_tools.py::test_fetch_baidu_attractions_deduplicates_names_across_pages sidecar\tests\test_tools.py::test_fetch_baidu_attractions_returns_verified_pois_when_all_pages_still_under_target sidecar\tests\test_tools.py::test_fetch_baidu_attractions_enriches_wikimedia_image_fields -v
```

Expected: FAIL because `fetch_wikimedia_image` is not imported by `maps.py`, pagination constants do not exist, and the function still stops at five recommendations.

- [ ] **Step 4: Implement maps constants, paging helpers, and enrichment**

In `sidecar/travel_planner_agent/tools/maps.py`, add this import near the existing imports:

```python
from travel_planner_agent.tools.wikimedia_images import fetch_wikimedia_image
```

Add constants below `BAIDU_PLACES_URL`:

```python
MIN_ATTRACTION_COUNT = 6
BAIDU_ATTRACTION_PAGE_SIZE = 10
BAIDU_ATTRACTION_MAX_PAGES = 3
```

Add these helpers above `fetch_baidu_attractions()`:

```python
def _normalized_attraction_name(name: str) -> str:
    return "".join(name.split()).casefold()


def _build_recommendation_from_baidu_item(
    item: dict[str, object],
    destination_city: str,
    preference_tags: list[str],
) -> Recommendation | None:
    raw_name = item.get("name")
    if not isinstance(raw_name, str) or not raw_name.strip():
        return None
    name = raw_name.strip()
    location_note = str(item.get("address") or item.get("area") or "")
    rating = _extract_rating(item)
    history_culture_metadata = _extract_history_culture_metadata(item)
    return Recommendation(
        name=name,
        reason=_build_attraction_reason(
            destination_city,
            preference_tags,
            location_note,
            rating,
            history_culture_metadata,
        ),
        location_note=location_note,
        realtime_verified=True,
    )


def _enrich_recommendation_image(recommendation: Recommendation, destination_city: str) -> None:
    image = fetch_wikimedia_image(recommendation.name, destination_city)
    if image is None:
        return
    recommendation.image_url = image.image_url
    recommendation.image_source = image.image_source
    recommendation.image_credit = image.image_credit
    recommendation.image_license = image.image_license
    recommendation.image_page_url = image.image_page_url
```

Replace `fetch_baidu_attractions()` with:

```python
def fetch_baidu_attractions(
    destination_city: str,
    preference_tags: list[str],
    config: ServiceConfig,
) -> list[Recommendation]:
    if not config.baidu_ak:
        return build_area_level_attractions(destination_city, preference_tags)

    query = " ".join(part for part in [destination_city, *preference_tags] if part).strip() or destination_city
    recommendations: list[Recommendation] = []
    seen_names: set[str] = set()
    any_successful_response = False

    for page_num in range(BAIDU_ATTRACTION_MAX_PAGES):
        params: dict[str, object] = {
            "query": query,
            "region": destination_city,
            "output": "json",
            "scope": 2,
            "page_size": BAIDU_ATTRACTION_PAGE_SIZE,
            "page_num": page_num,
            "ak": config.baidu_ak,
        }
        if preference_tags:
            params["tag"] = "、".join(preference_tags)

        try:
            response = requests.get(BAIDU_PLACES_URL, params=params, timeout=20)
            response.raise_for_status()
            payload = response.json()
        except Exception:
            continue

        if not isinstance(payload, dict) or payload.get("status") not in (0, "0"):
            continue

        any_successful_response = True
        raw_results = payload.get("results")
        if not isinstance(raw_results, list):
            continue

        for item in raw_results:
            if not isinstance(item, dict):
                continue
            recommendation = _build_recommendation_from_baidu_item(
                item,
                destination_city,
                preference_tags,
            )
            if recommendation is None:
                continue
            normalized_name = _normalized_attraction_name(recommendation.name)
            if not normalized_name or normalized_name in seen_names:
                continue
            seen_names.add(normalized_name)
            _enrich_recommendation_image(recommendation, destination_city)
            recommendations.append(recommendation)
            if len(recommendations) >= MIN_ATTRACTION_COUNT:
                return recommendations[:MIN_ATTRACTION_COUNT]

    if recommendations:
        return recommendations
    if any_successful_response:
        return build_area_level_attractions(destination_city, preference_tags)
    return build_area_level_attractions(destination_city, preference_tags)
```

- [ ] **Step 5: Run focused tests to verify pass**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_fetch_baidu_attractions_returns_first_six_valid_pois sidecar\tests\test_tools.py::test_fetch_baidu_attractions_requests_next_page_when_first_page_has_too_few sidecar\tests\test_tools.py::test_fetch_baidu_attractions_deduplicates_names_across_pages sidecar\tests\test_tools.py::test_fetch_baidu_attractions_returns_verified_pois_when_all_pages_still_under_target sidecar\tests\test_tools.py::test_fetch_baidu_attractions_enriches_wikimedia_image_fields sidecar\tests\test_tools.py::test_maps_tool_wrapper_delegates_and_returns_recommendations -v
```

Expected: PASS.

- [ ] **Step 6: Run all sidecar tool tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py sidecar\tests\test_wikimedia_images.py -q
```

Expected: PASS.

- [ ] **Step 7: Commit**

```powershell
git add sidecar/travel_planner_agent/tools/maps.py sidecar/tests/test_tools.py
git commit -m "feat: page baidu attractions and enrich images"
```

---

### Task 4: Strengthen Agent Prompt Constraints

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_factory.py`
- Modify: `sidecar/tests/test_agent_factory.py`

**Interfaces:**
- Consumes: existing `TRAVEL_BUTLER_SYSTEM_PROMPT`.
- Produces: prompt text that requires at least six attractions and forbids fabricated image metadata.

- [ ] **Step 1: Write failing prompt test**

In `sidecar/tests/test_agent_factory.py`, find the existing system prompt test for attraction requirements. Add these assertions inside that test, or create this test if no focused prompt test exists:

```python
def test_system_prompt_requires_six_attractions_and_tool_only_images():
    from travel_planner_agent.agent_factory import TRAVEL_BUTLER_SYSTEM_PROMPT

    assert "至少 6 条" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "Baidu Places" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "图片字段" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "不能编造 URL" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "作者" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "许可证" in TRAVEL_BUTLER_SYSTEM_PROMPT
```

- [ ] **Step 2: Run prompt test to verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py::test_system_prompt_requires_six_attractions_and_tool_only_images -v
```

Expected: FAIL until the prompt contains the new constraints.

- [ ] **Step 3: Update prompt**

In `sidecar/travel_planner_agent/agent_factory.py`, in the `# 景点要求` section, add these bullets:

```python
- 景点推荐至少 6 条；优先使用 Baidu Places 工具分页返回的真实 POI。
- 图片字段只能来自工具返回；没有图片时保留空字符串，不能编造 URL、作者、许可证或来源页面。
```

- [ ] **Step 4: Run prompt test to verify pass**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py::test_system_prompt_requires_six_attractions_and_tool_only_images -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add sidecar/travel_planner_agent/agent_factory.py sidecar/tests/test_agent_factory.py
git commit -m "docs: constrain attraction image prompt"
```

---

### Task 5: Render Attraction Images and Attribution

**Files:**
- Modify: `apps/desktop/src/components/report/RecommendationList.vue`
- Modify: `apps/desktop/src/styles.css`
- Modify: `apps/desktop/src/components/PlanReportView.test.ts`

**Interfaces:**
- Consumes: frontend `Recommendation` fields `image_url`, `image_source`, `image_credit`, `image_license`, `image_page_url`.
- Produces: image-aware attraction cards with stable layout and visible attribution.

- [ ] **Step 1: Update test fixture with image metadata defaults**

In `apps/desktop/src/components/PlanReportView.test.ts`, update the single attraction in `completeReport.attractions`:

```ts
  attractions: [
    {
      name: "\u897f\u6e56\u73af\u6e56\u6f2b\u6b65",
      reason: "\u9002\u5408\u4ece\u5bb9\u6e38\u89c8",
      location_note: "\u65ad\u6865",
      realtime_verified: true,
      image_url: "",
      image_source: "",
      image_credit: "",
      image_license: "",
      image_page_url: "",
    },
  ],
```

- [ ] **Step 2: Write failing frontend rendering test**

Append this test inside the existing `describe("PlanReportView", () => {` block:

```ts
  test("attractions page renders optional wikimedia image attribution", async () => {
    const report: PlanReport = Object.assign({}, completeReport, {
      attractions: [
        Object.assign({}, completeReport.attractions[0], {
          name: "West Lake",
          image_url: "https://upload.wikimedia.org/thumb/west-lake.jpg",
          image_source: "Wikimedia Commons",
          image_credit: "Example Author",
          image_license: "CC BY-SA 4.0",
          image_page_url: "https://commons.wikimedia.org/wiki/File:West_Lake.jpg",
        }),
        Object.assign({}, completeReport.attractions[0], {
          name: "Lingyin Temple",
          image_url: "",
          image_source: "",
          image_credit: "",
          image_license: "",
          image_page_url: "",
        }),
      ],
    });
    const wrapper = mount(PlanReportView, { props: { report } });

    await wrapper.get('[data-testid="report-nav-attractions"]').trigger("click");

    const images = wrapper.findAll('[data-testid="attraction-image"]');
    expect(images.length).toBe(1);
    expect(images[0].attributes("src")).toBe("https://upload.wikimedia.org/thumb/west-lake.jpg");
    expect(images[0].attributes("alt")).toBe("West Lake");
    expect(wrapper.get('[data-testid="attraction-attribution"]').text()).toContain("Wikimedia Commons");
    expect(wrapper.get('[data-testid="attraction-attribution"]').text()).toContain("Example Author");
    expect(wrapper.get('[data-testid="attraction-attribution"]').text()).toContain("CC BY-SA 4.0");
    expect(wrapper.get('[data-testid="attraction-attribution-link"]').attributes("href")).toBe(
      "https://commons.wikimedia.org/wiki/File:West_Lake.jpg",
    );
  });
```

- [ ] **Step 3: Run frontend test to verify failure**

Run:

```powershell
npm --workspace @travel-planner-agent/desktop run test -- PlanReportView.test.ts -t "attractions page renders optional wikimedia image attribution"
```

Expected: FAIL because `RecommendationList.vue` does not render image or attribution test IDs yet.

- [ ] **Step 4: Implement image-aware Vue template**

Replace `apps/desktop/src/components/report/RecommendationList.vue` with:

```vue
<script setup lang="ts">
import type { Recommendation } from "../../types";

defineProps<{ attractions: Recommendation[] }>();

function attributionParts(item: Recommendation): string[] {
  return [item.image_source, item.image_credit, item.image_license].filter((part) => part.trim().length > 0);
}
</script>

<template>
  <section class="recommendation-list" aria-labelledby="attractions-title">
    <h2 id="attractions-title">景点推荐</h2>
    <article v-for="(item, index) in attractions" :key="`attraction-${item.name || 'unnamed'}-${index}`" class="recommendation-list__item">
      <img v-if="item.image_url" data-testid="attraction-image" class="recommendation-list__image" :src="item.image_url" :alt="item.name" loading="lazy" />
      <div class="recommendation-list__content">
        <h3>{{ item.name }}</h3>
        <p>{{ item.reason }}</p>
        <p v-if="item.location_note">位置提示：{{ item.location_note }}</p>
        <p v-if="attributionParts(item).length > 0" data-testid="attraction-attribution" class="recommendation-list__attribution">
          <a v-if="item.image_page_url" data-testid="attraction-attribution-link" :href="item.image_page_url" target="_blank" rel="noreferrer">
            {{ attributionParts(item).join(" · ") }}
          </a>
          <span v-else>{{ attributionParts(item).join(" · ") }}</span>
        </p>
      </div>
    </article>
    <p v-if="attractions.length === 0">暂未获得景点推荐</p>
  </section>
</template>
```

- [ ] **Step 5: Add CSS for stable image layout**

In `apps/desktop/src/styles.css`, append these rules near the existing `.recommendation-list` styles:

```css
.recommendation-list {
  display: grid;
  gap: 12px;
}

.recommendation-list__item {
  border-top: 1px solid #dce7e5;
  display: grid;
  gap: 10px;
  padding-top: 12px;
}

.recommendation-list__item:first-of-type {
  border-top: 0;
  padding-top: 0;
}

.recommendation-list__image {
  aspect-ratio: 16 / 9;
  background: #e7eeec;
  border-radius: 8px;
  display: block;
  height: auto;
  object-fit: cover;
  width: 100%;
}

.recommendation-list__content {
  min-width: 0;
}

.recommendation-list__attribution {
  color: #687783;
  font-size: 12px;
  margin-bottom: 0;
  overflow-wrap: anywhere;
}

.recommendation-list__attribution a {
  color: inherit;
}
```

- [ ] **Step 6: Run focused frontend test to verify pass**

Run:

```powershell
npm --workspace @travel-planner-agent/desktop run test -- PlanReportView.test.ts -t "attractions page renders optional wikimedia image attribution"
```

Expected: PASS.

- [ ] **Step 7: Run frontend suite**

Run:

```powershell
npm --workspace @travel-planner-agent/desktop run test
```

Expected: PASS.

- [ ] **Step 8: Commit**

```powershell
git add apps/desktop/src/components/report/RecommendationList.vue apps/desktop/src/styles.css apps/desktop/src/components/PlanReportView.test.ts
git commit -m "feat: render attraction images"
```

---

### Task 6: End-to-End Verification

**Files:**
- Verify only, unless tests reveal defects in files changed by Tasks 1-5.

**Interfaces:**
- Consumes: all changes from Tasks 1-5.
- Produces: verified implementation ready for user review.

- [ ] **Step 1: Run Python tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests -q --basetemp sidecar\.pytest-tmp
```

Expected: PASS.

- [ ] **Step 2: Run Rust tests**

Run:

```powershell
cargo test --manifest-path apps/desktop/src-tauri/Cargo.toml
```

Expected: PASS.

- [ ] **Step 3: Run frontend tests**

Run:

```powershell
npm --workspace @travel-planner-agent/desktop run test
```

Expected: PASS.

- [ ] **Step 4: Run frontend build**

Run:

```powershell
npm --workspace @travel-planner-agent/desktop run build
```

Expected: PASS.

- [ ] **Step 5: Run protocol smoke test**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe sidecar\tests\protocol_smoke.py
```

Expected: PASS.

- [ ] **Step 6: Inspect final diff**

Run:

```powershell
git diff --stat HEAD
git diff -- sidecar/travel_planner_agent/schemas.py sidecar/travel_planner_agent/tools/maps.py sidecar/travel_planner_agent/tools/wikimedia_images.py sidecar/travel_planner_agent/agent_factory.py sidecar/tests/test_schemas.py sidecar/tests/test_tools.py sidecar/tests/test_wikimedia_images.py apps/desktop/src/types.ts apps/desktop/src-tauri/src/schema.rs apps/desktop/src/components/report/RecommendationList.vue apps/desktop/src/styles.css apps/desktop/src/components/PlanReportView.test.ts
```

Expected: only intended files from this plan show changes relative to the task branch.

- [ ] **Step 7: Final commit if verification fixes were needed**

If Step 6 shows uncommitted fixes made during verification, commit only those files:

```powershell
git add sidecar/travel_planner_agent/schemas.py sidecar/travel_planner_agent/tools/maps.py sidecar/travel_planner_agent/tools/wikimedia_images.py sidecar/travel_planner_agent/agent_factory.py sidecar/tests/test_schemas.py sidecar/tests/test_tools.py sidecar/tests/test_wikimedia_images.py apps/desktop/src/types.ts apps/desktop/src-tauri/src/schema.rs apps/desktop/src/components/report/RecommendationList.vue apps/desktop/src/styles.css apps/desktop/src/components/PlanReportView.test.ts
git commit -m "fix: verify attraction image flow"
```

Expected: commit succeeds if there were verification fixes. If there were no uncommitted fixes, skip this step.

---

## Self-Review

- Spec coverage: covered six-attraction target, Baidu pagination, fixed page limit, no fabrication, Wikimedia no-key lookup, optional image metadata, frontend no-image behavior, attribution visibility, and verification.
- Placeholder scan: no deferred requirements are left in the plan; each task has concrete files, commands, expected results, and code snippets.
- Type consistency: image metadata field names are identical across Python, Rust, TypeScript, tests, and Vue rendering.
