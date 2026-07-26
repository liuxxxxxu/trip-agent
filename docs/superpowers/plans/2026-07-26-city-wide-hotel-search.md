# City-Wide Hotel Search Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Change live hotel fallback from first-area-wins behavior to city-wide multi-anchor search with deduplication, ranking, and per-anchor error tolerance.

**Architecture:** Keep the behavior localized to `sidecar/travel_planner_agent/live_hotel.py`. Add private helpers for request-aware anchor generation, option identity, richness scoring, and city-wide result ranking. Cover the behavior with focused unit tests in `sidecar/tests/test_live_hotel.py`.

**Tech Stack:** Python 3.11+, Pydantic models, pytest.

## Global Constraints

- Do not add booking, payment, login, or reservation flows.
- Do not change the hotel MCP server contract.
- Do not require frontend schema changes for this iteration.
- Do not invent city-specific landmark databases. Anchor generation can remain heuristic unless a future provider supplies structured area tags.
- Use TDD: write each behavior test, watch it fail, then implement the minimal production code.
- Keep unrelated existing working-tree changes untouched.

---

## File Structure

- Modify `sidecar/travel_planner_agent/live_hotel.py`: request-aware hotel search anchors, collection across all anchors, per-anchor error handling, deduplication, and ranking.
- Modify `sidecar/tests/test_live_hotel.py`: unit tests for multi-anchor invocation, dedupe, explicit area preference, anchor failure tolerance, and missing MCP configuration.

### Task 1: City-Wide Search Invocation and Anchor Generation

**Files:**
- Modify: `sidecar/tests/test_live_hotel.py`
- Modify: `sidecar/travel_planner_agent/live_hotel.py`

**Interfaces:**
- Consumes: `PlanRequest`, `ServiceConfig`, `fetch_live_hotel_options()`, `_fetch_live_hotel_options()`.
- Produces: `_hotel_search_places(request: PlanRequest) -> list[tuple[str, str]]`.

- [ ] **Step 1: Write failing tests for default city-wide anchors and no first-result short circuit**

Add these imports and helpers to `sidecar/tests/test_live_hotel.py`:

```python
from datetime import date

from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.live_hotel import (
    _accommodations_from_hotel_payload,
    _fetch_live_hotel_options,
    _hotel_search_places,
)
from travel_planner_agent.schemas import PlanRequest


class FakeHotelSearchTool:
    name = "hotel_searchHotels"

    def __init__(self):
        self.calls = []

    def invoke(self, args):
        self.calls.append(args)
        hotel_index = len(self.calls)
        return {
            "success": True,
            "hotelInformationList": [
                {
                    "hotelId": f"hotel-{hotel_index}",
                    "name": f"杭州酒店{hotel_index}",
                    "address": str(args["place"]),
                    "price": {"message": f"{300 + hotel_index} CNY"},
                }
            ],
        }


def sample_request(**overrides):
    data = {
        "departure_city": "上海",
        "destination_city": "杭州",
        "departure_date": date(2026, 8, 10),
        "return_date": date(2026, 8, 12),
        "outbound_departure_time_start": "08:00",
        "outbound_departure_time_end": "12:00",
        "return_departure_time_start": "14:00",
        "return_departure_time_end": "18:00",
        "budget_min": 1500,
        "budget_max": 3000,
        "preference_tags": ["轻松"],
        "freeform_requirements": "",
    }
    data.update(overrides)
    return PlanRequest(**data)
```

Add tests:

```python
def test_hotel_search_places_include_city_wide_chinese_anchors():
    places = _hotel_search_places(sample_request())

    assert places[0] == ("杭州", "城市")
    assert ("杭州市中心", "商业区") in places
    assert ("杭州核心景区", "景区") in places
    assert ("杭州高铁站", "火车站") in places
    assert ("杭州商圈", "商业区") in places


def test_fetch_live_hotel_options_searches_multiple_anchors_when_first_has_results(monkeypatch):
    fake_search = FakeHotelSearchTool()
    monkeypatch.setattr(
        "travel_planner_agent.live_hotel.load_hotel_mcp_tools",
        lambda *args, **kwargs: [fake_search],
    )

    options = _fetch_live_hotel_options(
        sample_request(),
        ServiceConfig(mcp_hotel_url="http://hotel.test/mcp"),
        deadline=None,
    )

    searched_places = [call["place"] for call in fake_search.calls]
    assert len(searched_places) >= 5
    assert searched_places[:5] == ["杭州", "杭州市中心", "杭州核心景区", "杭州高铁站", "杭州商圈"]
    assert [option.name for option in options] == ["杭州酒店1", "杭州酒店2", "杭州酒店3"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest sidecar/tests/test_live_hotel.py::test_hotel_search_places_include_city_wide_chinese_anchors sidecar/tests/test_live_hotel.py::test_fetch_live_hotel_options_searches_multiple_anchors_when_first_has_results -v`

Expected: FAIL because `_hotel_search_places()` still accepts `destination_city: str`, returns fixed station-first mojibake values, and `_fetch_live_hotel_options()` returns after the first result.

- [ ] **Step 3: Implement request-aware anchors and collect all anchor results**

In `sidecar/travel_planner_agent/live_hotel.py`, change the call site:

```python
    collected_options: list[AccommodationOption] = []
    search_places = _hotel_search_places(request)
    for place, place_type in search_places:
        try:
            payload = search_tool.invoke(
                {
                    **common_payload,
                    "place": place,
                    "placeType": place_type,
                }
            )
        except Exception:
            continue
        collected_options.extend(_accommodations_from_hotel_payload(payload))
    return collected_options[:3]
```

Replace `_hotel_search_places()` with:

```python
def _hotel_search_places(request: PlanRequest) -> list[tuple[str, str]]:
    destination_city = request.destination_city.strip()
    if any("\u4e00" <= char <= "\u9fff" for char in destination_city):
        return _dedupe_search_places(
            [
                (destination_city, "城市"),
                (f"{destination_city}市中心", "商业区"),
                (f"{destination_city}核心景区", "景区"),
                (f"{destination_city}高铁站", "火车站"),
                (f"{destination_city}商圈", "商业区"),
            ]
        )
    return _dedupe_search_places(
        [
            (destination_city, "城市"),
            (f"{destination_city} city center", "commercial_area"),
            (f"{destination_city} main station", "train_station"),
            (f"{destination_city} business district", "commercial_area"),
        ]
    )


def _dedupe_search_places(places: list[tuple[str, str]]) -> list[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    deduped: list[tuple[str, str]] = []
    for place, place_type in places:
        key = (place.strip(), place_type.strip())
        if not key[0] or key in seen:
            continue
        seen.add(key)
        deduped.append(key)
    return deduped
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest sidecar/tests/test_live_hotel.py::test_hotel_search_places_include_city_wide_chinese_anchors sidecar/tests/test_live_hotel.py::test_fetch_live_hotel_options_searches_multiple_anchors_when_first_has_results -v`

Expected: PASS.

### Task 2: Deduplication, Ranking, Explicit Area Preference, and Error Tolerance

**Files:**
- Modify: `sidecar/tests/test_live_hotel.py`
- Modify: `sidecar/travel_planner_agent/live_hotel.py`

**Interfaces:**
- Consumes: `_hotel_search_places(request: PlanRequest) -> list[tuple[str, str]]`.
- Produces: `_rank_live_hotel_options(options: list[AccommodationOption], request: PlanRequest) -> list[AccommodationOption]`.

- [ ] **Step 1: Write failing tests for explicit area preference, dedupe, and anchor failure tolerance**

Add tests to `sidecar/tests/test_live_hotel.py`:

```python
def test_hotel_search_places_puts_user_requested_area_first():
    request = sample_request(freeform_requirements="想住西湖附近，方便散步")

    places = _hotel_search_places(request)

    assert places[0] == ("杭州西湖", "景区")
    assert ("杭州", "城市") in places


def test_fetch_live_hotel_options_dedupes_and_prefers_richer_records(monkeypatch):
    class DuplicateHotelSearchTool:
        name = "hotel_searchHotels"

        def __init__(self):
            self.calls = []

        def invoke(self, args):
            self.calls.append(args)
            if len(self.calls) == 1:
                return {
                    "success": True,
                    "hotelInformationList": [
                        {"hotelId": "same-1", "name": "杭州中心酒店", "address": ""}
                    ],
                }
            return {
                "success": True,
                "hotelInformationList": [
                    {
                        "hotelId": "same-1",
                        "name": "杭州中心酒店",
                        "address": "延安路1号",
                        "price": {"message": "420 CNY"},
                    },
                    {
                        "hotelId": "unique-2",
                        "name": "杭州景区酒店",
                        "address": "景区路2号",
                        "price": {"message": "520 CNY"},
                    },
                ],
            }

    fake_search = DuplicateHotelSearchTool()
    monkeypatch.setattr(
        "travel_planner_agent.live_hotel.load_hotel_mcp_tools",
        lambda *args, **kwargs: [fake_search],
    )

    options = _fetch_live_hotel_options(
        sample_request(),
        ServiceConfig(mcp_hotel_url="http://hotel.test/mcp"),
        deadline=None,
    )

    assert [option.hotel_id for option in options] == ["same-1", "unique-2"]
    assert options[0].location_note == "延安路1号"
    assert options[0].price_summary == "420 CNY"


def test_fetch_live_hotel_options_continues_after_anchor_failure(monkeypatch):
    class FlakyHotelSearchTool:
        name = "hotel_searchHotels"

        def __init__(self):
            self.calls = []

        def invoke(self, args):
            self.calls.append(args)
            if len(self.calls) == 1:
                raise RuntimeError("provider unavailable for anchor")
            return {
                "success": True,
                "hotelInformationList": [
                    {
                        "hotelId": "after-failure",
                        "name": "杭州可用酒店",
                        "address": "湖滨路",
                        "price": {"message": "380 CNY"},
                    }
                ],
            }

    fake_search = FlakyHotelSearchTool()
    monkeypatch.setattr(
        "travel_planner_agent.live_hotel.load_hotel_mcp_tools",
        lambda *args, **kwargs: [fake_search],
    )

    options = _fetch_live_hotel_options(
        sample_request(),
        ServiceConfig(mcp_hotel_url="http://hotel.test/mcp"),
        deadline=None,
    )

    assert len(fake_search.calls) >= 2
    assert options[0].hotel_id == "after-failure"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest sidecar/tests/test_live_hotel.py::test_hotel_search_places_puts_user_requested_area_first sidecar/tests/test_live_hotel.py::test_fetch_live_hotel_options_dedupes_and_prefers_richer_records sidecar/tests/test_live_hotel.py::test_fetch_live_hotel_options_continues_after_anchor_failure -v`

Expected: FAIL because explicit area extraction and dedupe ranking do not exist yet.

- [ ] **Step 3: Implement explicit area anchors, dedupe, and ranking**

In `sidecar/travel_planner_agent/live_hotel.py`, add private helpers:

```python
def _rank_live_hotel_options(
    options: list[AccommodationOption],
    request: PlanRequest,
) -> list[AccommodationOption]:
    deduped = _dedupe_live_hotel_options(options)
    preference_text = f"{request.destination_city} {request.freeform_requirements}".casefold()
    ranked = sorted(
        deduped,
        key=lambda option: _live_hotel_score(option, preference_text),
        reverse=True,
    )
    return ranked[:3]


def _dedupe_live_hotel_options(
    options: list[AccommodationOption],
) -> list[AccommodationOption]:
    by_identity: dict[tuple[str, str], AccommodationOption] = {}
    for option in options:
        identity = _hotel_option_identity(option)
        if identity is None:
            identity = ("name", option.name.strip().casefold())
        existing = by_identity.get(identity)
        if existing is None or _hotel_option_richness(option) > _hotel_option_richness(existing):
            by_identity[identity] = option
    return list(by_identity.values())


def _hotel_option_identity(option: AccommodationOption) -> tuple[str, str] | None:
    hotel_id = option.hotel_id.strip()
    if hotel_id:
        return ("id", hotel_id.casefold())
    name = option.name.strip()
    if name:
        return ("name", name.casefold())
    return None


def _hotel_option_richness(option: AccommodationOption) -> int:
    return sum(
        1
        for value in (
            option.hotel_id,
            option.name,
            option.location_note,
            option.price_summary,
            option.room_summary,
            option.cancellation_note,
        )
        if value.strip()
    )


def _live_hotel_score(option: AccommodationOption, preference_text: str) -> float:
    score = float(_hotel_option_richness(option))
    searchable = f"{option.name} {option.location_note}".casefold()
    if option.realtime_verified:
        score += 4.0
    if option.price_summary.strip():
        score += 1.0
    if any(keyword in searchable for keyword in ("市中心", "中心", "景区", "湖滨", "西湖", "商圈", "地铁", "高铁", "火车站")):
        score += 1.0
    if any(keyword in preference_text and keyword in searchable for keyword in ("西湖", "湖滨", "市中心", "中心", "景区", "高铁", "火车站", "商圈", "地铁")):
        score += 3.0
    return score
```

Update `_fetch_live_hotel_options()` to return ranked results:

```python
    return _rank_live_hotel_options(collected_options, request)
```

Update `_hotel_search_places()` to include explicit area hints before defaults:

```python
    explicit_places = _explicit_hotel_search_places(request)
    default_places = [...]
    return _dedupe_search_places(explicit_places + default_places)
```

Add:

```python
def _explicit_hotel_search_places(request: PlanRequest) -> list[tuple[str, str]]:
    text = request.freeform_requirements.strip()
    city = request.destination_city.strip()
    if not text:
        return []
    hints = [
        ("西湖", "景区"),
        ("湖滨", "商业区"),
        ("市中心", "商业区"),
        ("中心", "商业区"),
        ("景区", "景区"),
        ("高铁站", "火车站"),
        ("火车站", "火车站"),
        ("商圈", "商业区"),
        ("地铁", "商业区"),
    ]
    places: list[tuple[str, str]] = []
    for keyword, place_type in hints:
        if keyword in text:
            place = keyword if keyword.startswith(city) else f"{city}{keyword}"
            places.append((place, place_type))
    return places
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest sidecar/tests/test_live_hotel.py -v`

Expected: PASS.

### Task 3: Regression Verification

**Files:**
- Test: `sidecar/tests/test_live_hotel.py`
- Test: `sidecar/tests/test_orchestrator.py`

**Interfaces:**
- Consumes: completed Task 1 and Task 2 behavior.
- Produces: verified implementation on the current branch.

- [ ] **Step 1: Run focused hotel and orchestrator tests**

Run: `python -m pytest sidecar/tests/test_live_hotel.py sidecar/tests/test_orchestrator.py -v`

Expected: PASS.

- [ ] **Step 2: Run broader sidecar tests that touch hotel contracts**

Run: `python -m pytest sidecar/tests/test_tools.py sidecar/tests/test_agent_runtime.py sidecar/tests/test_schemas.py -v`

Expected: PASS.

- [ ] **Step 3: Inspect final diff**

Run: `git diff -- sidecar/travel_planner_agent/live_hotel.py sidecar/tests/test_live_hotel.py docs/superpowers/plans/2026-07-26-city-wide-hotel-search.md`

Expected: Diff only contains the plan, live hotel implementation, and live hotel tests.

- [ ] **Step 4: Commit implementation**

```bash
git add docs/superpowers/plans/2026-07-26-city-wide-hotel-search.md sidecar/travel_planner_agent/live_hotel.py sidecar/tests/test_live_hotel.py
git commit -m "feat: search hotels across city areas"
```
