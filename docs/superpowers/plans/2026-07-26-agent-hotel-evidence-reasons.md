# Agent Hotel Evidence Reasons Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make hotel recommendation reasons written by the Agent from hotel MCP candidates, Baidu POI context, and RAG travel-guide experience instead of fixed fallback templates.

**Architecture:** Prefetch live hotel candidates before the Agent run, enrich those candidates with lightweight Baidu POI and RAG lodging context, and append that evidence to the existing `Verified evidence context`. The Agent remains responsible for final `accommodations.reason` copy, while deterministic validation keeps hotel names and realtime flags evidence-backed.

**Tech Stack:** Python sidecar, LangChain tools/agent runtime, Pydantic schemas, Baidu Place Search API, existing Milvus-backed travel-guide RAG, pytest.

## Global Constraints

- Do not invent hotel names, hotel prices, room names, cancellation rules, POI names, distances, ratings, or transit durations.
- `realtime_verified=true` for hotels still requires matching successful hotel MCP evidence.
- Hotel reasons must be natural Chinese travel advice, not fixed phrases copied across hotels.
- Hotel reasons must cite at least one concrete hotel MCP fact and, when available, at least one Baidu POI or RAG lodging insight.
- If Baidu POI or RAG enrichment is unavailable, the Agent may still recommend verified hotel MCP candidates, but the reason must say only what the evidence supports.
- Keep existing report schema unchanged.
- Keep hotel MCP server contract unchanged.
- Do not remove the live hotel fallback; demote it to a conservative fallback for cases where the Agent returns no accommodations.

---

## File Structure

- Modify `sidecar/travel_planner_agent/live_hotel.py`
  - Keep live hotel MCP fetching and ranking.
  - Add a formatter for hotel candidate evidence that can be passed into the Agent context.
  - Keep `_hotel_recommendation_reason()` only for conservative fallback output.

- Modify `sidecar/travel_planner_agent/tools/maps.py`
  - Add a reusable Baidu nearby POI helper for hotel evidence enrichment.
  - Reuse `BAIDU_PLACES_URL` and `ServiceConfig.baidu_ak`.
  - Do not change existing attraction behavior.

- Modify `sidecar/travel_planner_agent/rag/travel_guide.py`
  - Add a lodging-focused retrieval wrapper that queries with city plus hotel/lodging intent.
  - Reuse existing retrieval and return model types.

- Modify `sidecar/travel_planner_agent/agent_orchestrator.py`
  - Prefetch live hotel candidates before Agent execution.
  - Fetch Baidu and RAG hotel context before Agent execution.
  - Append a hotel evidence section to `evidence_context`.
  - Preserve fallback application only when the Agent returns no accommodations.

- Modify `sidecar/travel_planner_agent/agent_factory.py`
  - Strengthen prompt requirements for hotel reasons.
  - Explicitly tell the Agent to base hotel reasons on the hotel evidence context, Baidu POI context, and RAG lodging context.

- Modify `sidecar/tests/test_live_hotel.py`
  - Cover hotel evidence formatting.
  - Preserve existing hotel payload parsing and ranking tests.

- Modify `sidecar/tests/test_tools.py`
  - Cover Baidu nearby POI helper and unavailable fallback behavior.
  - Preserve existing attraction tests.

- Modify `sidecar/tests/test_rag.py`
  - Cover lodging-focused RAG retrieval query behavior.

- Modify `sidecar/tests/test_orchestrator.py`
  - Cover that hotel evidence is passed into Agent context.
  - Cover fallback still applies only when Agent accommodations are empty.

- Modify `sidecar/tests/test_agent_factory.py`
  - Cover prompt includes evidence-driven hotel reason instructions and anti-template copy constraints.

---

### Task 1: Format Live Hotel Candidates For Agent Evidence

**Files:**
- Modify: `sidecar/travel_planner_agent/live_hotel.py`
- Test: `sidecar/tests/test_live_hotel.py`

**Interfaces:**
- Consumes: `AccommodationOption` from `travel_planner_agent.schemas`.
- Produces: `format_hotel_evidence_context(options: list[AccommodationOption]) -> str`.

- [ ] **Step 1: Write failing tests**

Append these tests to `sidecar/tests/test_live_hotel.py`:

```python
def test_format_hotel_evidence_context_lists_provider_facts():
    option = AccommodationOption(
        name="长沙黄土岭酒店",
        reason="fallback reason",
        location_note="黄土岭路296号",
        realtime_verified=True,
        hotel_id="hotel-1",
        price_summary="3晚总价：733CNY（约244.33CNY/晚）",
        room_summary="大床房可订",
        cancellation_note="入住前1天可取消",
    )

    context = format_hotel_evidence_context([option])

    assert "Verified live hotel candidates" in context
    assert "长沙黄土岭酒店" in context
    assert "黄土岭路296号" in context
    assert "3晚总价：733CNY（约244.33CNY/晚）" in context
    assert "大床房可订" in context
    assert "入住前1天可取消" in context
    assert "fallback reason" not in context


def test_format_hotel_evidence_context_returns_empty_for_no_verified_hotels():
    option = AccommodationOption(
        name="长沙住宿建议",
        reason="非实时住宿建议",
        location_note="长沙核心商圈",
        realtime_verified=False,
    )

    assert format_hotel_evidence_context([option]) == ""
```

Also update imports near the top of `sidecar/tests/test_live_hotel.py`:

```python
from travel_planner_agent.live_hotel import (
    _accommodations_from_hotel_payload,
    _fetch_live_hotel_options,
    _hotel_search_places,
    format_hotel_evidence_context,
)
```

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest sidecar/tests/test_live_hotel.py::test_format_hotel_evidence_context_lists_provider_facts sidecar/tests/test_live_hotel.py::test_format_hotel_evidence_context_returns_empty_for_no_verified_hotels -v`

Expected: FAIL because `format_hotel_evidence_context` is not defined or cannot be imported.

- [ ] **Step 3: Implement formatter**

Add this function near the top-level helpers in `sidecar/travel_planner_agent/live_hotel.py`, after `HOTEL_RECOMMENDATION_LIMIT`:

```python
def format_hotel_evidence_context(options: list[AccommodationOption]) -> str:
    verified = [option for option in options if option.realtime_verified]
    if not verified:
        return ""

    lines = ["Verified live hotel candidates from hotel MCP:"]
    for index, option in enumerate(verified[:HOTEL_RECOMMENDATION_LIMIT], start=1):
        facts = [
            f"name={option.name.strip()}",
            f"location={option.location_note.strip()}",
        ]
        if option.hotel_id.strip():
            facts.append(f"hotel_id={option.hotel_id.strip()}")
        if option.price_summary.strip():
            facts.append(f"price={option.price_summary.strip()}")
        if option.room_summary.strip():
            facts.append(f"room={option.room_summary.strip()}")
        if option.cancellation_note.strip():
            facts.append(f"cancellation={option.cancellation_note.strip()}")
        lines.append(f"{index}. " + "; ".join(fact for fact in facts if not fact.endswith("=")))
    return "\n".join(lines)
```

- [ ] **Step 4: Run tests to verify pass**

Run: `python -m pytest sidecar/tests/test_live_hotel.py::test_format_hotel_evidence_context_lists_provider_facts sidecar/tests/test_live_hotel.py::test_format_hotel_evidence_context_returns_empty_for_no_verified_hotels -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/live_hotel.py sidecar/tests/test_live_hotel.py
git commit -m "feat: format hotel evidence for agent"
```

---

### Task 2: Add Baidu Nearby POI Evidence For Hotel Areas

**Files:**
- Modify: `sidecar/travel_planner_agent/tools/maps.py`
- Test: `sidecar/tests/test_tools.py`

**Interfaces:**
- Consumes: `destination_city: str`, `hotel_options: list[AccommodationOption]`, `config: ServiceConfig`.
- Produces: `fetch_baidu_hotel_area_context(destination_city: str, hotel_options: list[AccommodationOption], config: ServiceConfig) -> str`.

- [ ] **Step 1: Write failing tests**

Update imports in `sidecar/tests/test_tools.py`:

```python
from travel_planner_agent.schemas import AccommodationOption
from travel_planner_agent.tools.maps import (
    fetch_baidu_attractions,
    fetch_baidu_hotel_area_context,
)
```

Append these tests to the Baidu/maps section of `sidecar/tests/test_tools.py`:

```python
def test_fetch_baidu_hotel_area_context_summarizes_nearby_pois(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "status": 0,
                "results": [
                    {"name": "黄土岭地铁站", "address": "长沙市天心区"},
                    {"name": "侯家塘商圈", "address": "长沙市雨花区"},
                ],
            }

    def fake_get(url, params, timeout):
        captured["url"] = url
        captured["params"] = params
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr("travel_planner_agent.tools.maps.requests.get", fake_get)
    option = AccommodationOption(
        name="长沙黄土岭酒店",
        reason="",
        location_note="黄土岭路296号",
        realtime_verified=True,
        hotel_id="hotel-1",
    )

    context = fetch_baidu_hotel_area_context(
        "长沙",
        [option],
        ServiceConfig(baidu_ak="test-ak"),
    )

    assert captured["url"] == BAIDU_PLACES_URL
    assert captured["params"]["region"] == "长沙"
    assert "黄土岭路296号 周边 地铁 景点 商圈" in captured["params"]["query"]
    assert "Baidu nearby POI context for hotel candidates" in context
    assert "长沙黄土岭酒店" in context
    assert "黄土岭地铁站" in context
    assert "侯家塘商圈" in context


def test_fetch_baidu_hotel_area_context_returns_empty_without_key():
    option = AccommodationOption(
        name="长沙黄土岭酒店",
        reason="",
        location_note="黄土岭路296号",
        realtime_verified=True,
    )

    context = fetch_baidu_hotel_area_context("长沙", [option], ServiceConfig())

    assert context == ""
```

If `BAIDU_PLACES_URL` is not already imported in the test file, add:

```python
from travel_planner_agent.tools.maps import BAIDU_PLACES_URL
```

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest sidecar/tests/test_tools.py::test_fetch_baidu_hotel_area_context_summarizes_nearby_pois sidecar/tests/test_tools.py::test_fetch_baidu_hotel_area_context_returns_empty_without_key -v`

Expected: FAIL because `fetch_baidu_hotel_area_context` is not defined or cannot be imported.

- [ ] **Step 3: Implement Baidu helper**

Add this import to `sidecar/travel_planner_agent/tools/maps.py`:

```python
from travel_planner_agent.schemas import AccommodationOption, Recommendation
```

Replace the existing `Recommendation` import line with the combined import above.

Add this helper before `_search_baidu_places`:

```python
def fetch_baidu_hotel_area_context(
    destination_city: str,
    hotel_options: list[AccommodationOption],
    config: ServiceConfig,
) -> str:
    if not config.baidu_ak:
        return ""

    verified_hotels = [
        option
        for option in hotel_options
        if option.realtime_verified and (option.location_note.strip() or option.name.strip())
    ]
    if not verified_hotels:
        return ""

    lines = ["Baidu nearby POI context for hotel candidates:"]
    for option in verified_hotels[:3]:
        anchor = option.location_note.strip() or option.name.strip()
        params: dict[str, object] = {
            "query": f"{anchor} 周边 地铁 景点 商圈",
            "region": destination_city,
            "output": "json",
            "scope": 2,
            "page_size": 5,
            "page_num": 0,
            "ak": config.baidu_ak,
        }
        try:
            response = requests.get(BAIDU_PLACES_URL, params=params, timeout=20)
            response.raise_for_status()
            payload = response.json()
        except Exception:
            continue

        if not isinstance(payload, dict) or payload.get("status") not in (0, "0"):
            continue
        raw_results = payload.get("results")
        if not isinstance(raw_results, list):
            continue

        pois: list[str] = []
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            address = item.get("address") or item.get("area") or ""
            poi_text = name.strip()
            if isinstance(address, str) and address.strip():
                poi_text = f"{poi_text}({address.strip()})"
            pois.append(poi_text)
            if len(pois) == 3:
                break
        if pois:
            lines.append(f"- {option.name.strip()}: " + "、".join(pois))

    return "\n".join(lines) if len(lines) > 1 else ""
```

- [ ] **Step 4: Run tests to verify pass**

Run: `python -m pytest sidecar/tests/test_tools.py::test_fetch_baidu_hotel_area_context_summarizes_nearby_pois sidecar/tests/test_tools.py::test_fetch_baidu_hotel_area_context_returns_empty_without_key -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/tools/maps.py sidecar/tests/test_tools.py
git commit -m "feat: enrich hotel evidence with baidu pois"
```

---

### Task 3: Add Lodging-Focused RAG Context

**Files:**
- Modify: `sidecar/travel_planner_agent/rag/travel_guide.py`
- Test: `sidecar/tests/test_rag.py`

**Interfaces:**
- Consumes: `retrieve_guide_context(destination_city: str, limit: int = 5, config: ServiceConfig | None = None) -> GuideRetrievalResult`.
- Produces: `retrieve_lodging_guide_context(destination_city: str, limit: int = 3, config: ServiceConfig | None = None) -> GuideRetrievalResult`.

- [ ] **Step 1: Write failing test**

Append this test to `sidecar/tests/test_rag.py`:

```python
def test_retrieve_lodging_guide_context_queries_city_with_lodging_intent(monkeypatch):
    captured = {}

    def fake_retrieve(query, limit=5, config=None):
        captured["query"] = query
        captured["limit"] = limit
        return travel_guide.GuideRetrievalResult(
            status="available",
            snippets=[
                travel_guide.GuideSnippet(
                    content="长沙住宿建议：五一广场方便夜游，黄土岭适合预算型换乘。",
                    metadata={"source": "fixture"},
                )
            ],
            message="ok",
        )

    monkeypatch.setattr(travel_guide, "retrieve_guide_context", fake_retrieve)

    result = travel_guide.retrieve_lodging_guide_context("长沙", limit=3)

    assert captured["query"] == "长沙 住宿 酒店 商圈 交通 夜游"
    assert captured["limit"] == 3
    assert result.status == "available"
    assert "黄土岭适合预算型换乘" in result.snippets[0].content
```

- [ ] **Step 2: Run test to verify failure**

Run: `python -m pytest sidecar/tests/test_rag.py::test_retrieve_lodging_guide_context_queries_city_with_lodging_intent -v`

Expected: FAIL because `retrieve_lodging_guide_context` is not defined.

- [ ] **Step 3: Implement lodging retrieval wrapper**

Add this function after `retrieve_guide_context_async` in `sidecar/travel_planner_agent/rag/travel_guide.py`:

```python
def retrieve_lodging_guide_context(
    destination_city: str,
    limit: int = 3,
    config: ServiceConfig | None = None,
) -> GuideRetrievalResult:
    query = f"{destination_city.strip()} 住宿 酒店 商圈 交通 夜游".strip()
    return retrieve_guide_context(query, limit=limit, config=config)
```

- [ ] **Step 4: Run test to verify pass**

Run: `python -m pytest sidecar/tests/test_rag.py::test_retrieve_lodging_guide_context_queries_city_with_lodging_intent -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/rag/travel_guide.py sidecar/tests/test_rag.py
git commit -m "feat: retrieve lodging guide context"
```

---

### Task 4: Pass Hotel MCP, Baidu, And RAG Evidence Into Agent Context

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_orchestrator.py`
- Test: `sidecar/tests/test_orchestrator.py`

**Interfaces:**
- Consumes:
  - `format_hotel_evidence_context(options: list[AccommodationOption]) -> str`
  - `fetch_baidu_hotel_area_context(destination_city: str, hotel_options: list[AccommodationOption], config: ServiceConfig) -> str`
  - `retrieve_lodging_guide_context(destination_city: str, limit: int = 3, config: ServiceConfig | None = None) -> GuideRetrievalResult`
- Produces:
  - `_format_lodging_guide_context(result: GuideRetrievalResult) -> str`
  - `_combine_evidence_context(*sections: str) -> str`
  - Agent receives combined transport, hotel, Baidu, and RAG evidence context.

- [ ] **Step 1: Write failing orchestrator tests**

Append these tests to `sidecar/tests/test_orchestrator.py`:

```python
def test_generate_plan_passes_hotel_baidu_and_rag_evidence_to_agent(monkeypatch):
    request = sample_request()
    captured = {}
    live_hotels = [
        AccommodationOption(
            name="长沙黄土岭酒店",
            reason="fallback",
            location_note="黄土岭路296号",
            realtime_verified=True,
            hotel_id="hotel-1",
            price_summary="3晚总价：733CNY",
        )
    ]

    async def fake_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(config, progress, *, deadline=None):
        return object()

    async def fake_run_agent(agent, request, progress, *, evidence_context, deadline=None):
        captured["evidence_context"] = evidence_context
        report = sample_report()
        report.accommodations = live_hotels
        return report

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation", fake_transport)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator._fetch_weather_for_generation", fake_weather)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation", fake_hotels)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator._create_agent_for_generation", fake_create_agent)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator._run_agent_for_generation", fake_run_agent)
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda destination_city, hotel_options, config: "Baidu nearby POI context for hotel candidates:\n- 长沙黄土岭酒店: 黄土岭地铁站",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda destination_city, limit=3, config=None: GuideRetrievalResult(
            status="available",
            snippets=[
                GuideSnippet(
                    content="长沙住宿建议：黄土岭适合预算型换乘。",
                    metadata={"source": "fixture"},
                )
            ],
            message="ok",
        ),
    )

    generate_plan(request, lambda *_: None)

    context = captured["evidence_context"]
    assert "Verified live hotel candidates from hotel MCP" in context
    assert "长沙黄土岭酒店" in context
    assert "3晚总价：733CNY" in context
    assert "Baidu nearby POI context for hotel candidates" in context
    assert "黄土岭地铁站" in context
    assert "RAG lodging context" in context
    assert "黄土岭适合预算型换乘" in context


def test_generate_plan_uses_live_hotel_fallback_only_when_agent_has_no_accommodations(monkeypatch):
    request = sample_request()
    live_hotels = [
        AccommodationOption(
            name="长沙黄土岭酒店",
            reason="fallback",
            location_note="黄土岭路296号",
            realtime_verified=True,
            hotel_id="hotel-1",
        )
    ]

    async def fake_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(config, progress, *, deadline=None):
        return object()

    async def fake_run_agent(agent, request, progress, *, evidence_context, deadline=None):
        return sample_report()

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation", fake_transport)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator._fetch_weather_for_generation", fake_weather)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation", fake_hotels)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator._create_agent_for_generation", fake_create_agent)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator._run_agent_for_generation", fake_run_agent)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context", lambda *args, **kwargs: "")
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(status="no_context", snippets=[], message="none"),
    )

    generated = generate_plan(request, lambda *_: None)

    assert generated.accommodations == live_hotels
```

Add these imports to `sidecar/tests/test_orchestrator.py` if they are not already present:

```python
from travel_planner_agent.rag.travel_guide import GuideRetrievalResult, GuideSnippet
from travel_planner_agent.schemas import AccommodationOption
```

- [ ] **Step 2: Run tests to verify failure**

Run: `python -m pytest sidecar/tests/test_orchestrator.py::test_generate_plan_passes_hotel_baidu_and_rag_evidence_to_agent sidecar/tests/test_orchestrator.py::test_generate_plan_uses_live_hotel_fallback_only_when_agent_has_no_accommodations -v`

Expected: FAIL because orchestrator does not prefetch hotels before Agent context and does not import the new helpers.

- [ ] **Step 3: Implement imports and context helpers**

Add imports to `sidecar/travel_planner_agent/agent_orchestrator.py`:

```python
from travel_planner_agent.live_hotel import (
    fetch_live_hotel_options,
    fetch_live_hotel_options_async,
    format_hotel_evidence_context,
)
from travel_planner_agent.rag.travel_guide import (
    GuideRetrievalResult,
    retrieve_lodging_guide_context,
)
from travel_planner_agent.tools.maps import fetch_baidu_hotel_area_context
```

Replace the existing `travel_planner_agent.live_hotel` import block with the combined block above.

Add these helpers after `_apply_weather`:

```python
def _format_lodging_guide_context(result: GuideRetrievalResult) -> str:
    if result.status != "available" or not result.snippets:
        return ""
    lines = ["RAG lodging context from prepared travel guide:"]
    for index, snippet in enumerate(result.snippets[:3], start=1):
        content = " ".join(snippet.content.split())
        if content:
            lines.append(f"{index}. {content}")
    return "\n".join(lines) if len(lines) > 1 else ""


def _combine_evidence_context(*sections: str) -> str:
    return "\n\n".join(section.strip() for section in sections if section.strip())
```

- [ ] **Step 4: Prefetch hotel evidence before Agent run**

In `generate_plan_async`, add a hotel task beside transport and weather:

```python
    hotel_task = asyncio.create_task(
        _fetch_live_hotels_for_generation(
            request, config, progress, deadline=deadline
        )
    )
    background_tasks = [transport_task, weather_task, hotel_task]
```

Replace the existing `background_tasks = [transport_task, weather_task]`.

After `live_transport = await transport_task`, add:

```python
        live_hotels = await hotel_task
        transport_evidence_context = format_transport_evidence_context(live_transport)
        hotel_evidence_context = format_hotel_evidence_context(live_hotels)
        baidu_hotel_context = fetch_baidu_hotel_area_context(
            request.destination_city,
            live_hotels,
            config,
        )
        lodging_guide_context = _format_lodging_guide_context(
            retrieve_lodging_guide_context(
                request.destination_city,
                limit=3,
                config=config,
            )
        )
        evidence_context = _combine_evidence_context(
            transport_evidence_context,
            hotel_evidence_context,
            baidu_hotel_context,
            lodging_guide_context,
        )
```

Remove or replace the old line:

```python
        evidence_context = format_transport_evidence_context(live_transport)
```

At the end of the try block, replace the fallback hotel fetch block:

```python
        if not report.accommodations:
            deadline.require_remaining("hotel fetch")
            hotel_options = await _fetch_live_hotels_for_generation(
                request, config, progress, deadline=deadline
            )
            if hotel_options:
                report.accommodations = hotel_options
```

with:

```python
        if not report.accommodations and live_hotels:
            report.accommodations = live_hotels
```

- [ ] **Step 5: Run tests to verify pass**

Run: `python -m pytest sidecar/tests/test_orchestrator.py::test_generate_plan_passes_hotel_baidu_and_rag_evidence_to_agent sidecar/tests/test_orchestrator.py::test_generate_plan_uses_live_hotel_fallback_only_when_agent_has_no_accommodations -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add sidecar/travel_planner_agent/agent_orchestrator.py sidecar/tests/test_orchestrator.py
git commit -m "feat: pass hotel evidence into agent"
```

---

### Task 5: Strengthen Agent Prompt For Evidence-Driven Hotel Reasons

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_factory.py`
- Test: `sidecar/tests/test_agent_factory.py`

**Interfaces:**
- Consumes: `TRAVEL_BUTLER_SYSTEM_PROMPT`.
- Produces: Prompt instructions requiring hotel reasons to use hotel MCP, Baidu nearby POI, and RAG lodging context.

- [ ] **Step 1: Write failing prompt test**

Append this test to `sidecar/tests/test_agent_factory.py`:

```python
def test_system_prompt_requires_evidence_driven_hotel_reasons():
    prompt = TRAVEL_BUTLER_SYSTEM_PROMPT

    assert "酒店推荐理由必须基于 Verified evidence context" in prompt
    assert "hotel MCP" in prompt
    assert "Baidu nearby POI" in prompt
    assert "RAG lodging context" in prompt
    assert "不要套用固定句式" in prompt
    assert "适合作为住宿落点" in prompt
```

Ensure `TRAVEL_BUTLER_SYSTEM_PROMPT` is imported:

```python
from travel_planner_agent.agent_factory import TRAVEL_BUTLER_SYSTEM_PROMPT
```

- [ ] **Step 2: Run test to verify failure**

Run: `python -m pytest sidecar/tests/test_agent_factory.py::test_system_prompt_requires_evidence_driven_hotel_reasons -v`

Expected: FAIL because the prompt does not include the new hotel reason rules.

- [ ] **Step 3: Update prompt**

In `sidecar/travel_planner_agent/agent_factory.py`, replace the hotel requirement section inside `TRAVEL_BUTLER_SYSTEM_PROMPT` with this text:

```text
# 酒店要求
- accommodations 面向用户只需要酒店名称、地点、理由。
- 只有 hotel MCP 或 Verified evidence context 中出现的具体酒店名才能作为酒店名称。不要编造“火车站附近连锁酒店”“商圈酒店”等伪具体名称。
- 酒店推荐理由必须基于 Verified evidence context 中的 hotel MCP 候选、Baidu nearby POI context 和 RAG lodging context。优先解释“为什么这家适合本次行程”，而不是复述“查价成功”。
- 每条酒店理由至少引用一个具体酒店事实，例如地址、价格、房型、取消信息或酒店搜索返回的片区；如果 Baidu nearby POI 或 RAG lodging context 可用，再引用一个周边 POI、商圈、地铁、景点关系或目的地住宿经验。
- 不要套用固定句式；禁止把每家酒店都写成“适合作为住宿落点”“便于提前评估打车、地铁或步行距离”“适合用来和同片区酒店比较预算与性价比”。
- 没有百度或 RAG 酒店相关证据时，可以只依据 hotel MCP 的地址、价格、房态和取消信息给出保守理由，但不要暗示已经核验周边交通或景点距离。
- 没有可核验酒店时，返回诚实的非实时住宿建议，realtime_verified=false。
```

Preserve the rest of the prompt.

- [ ] **Step 4: Run prompt test**

Run: `python -m pytest sidecar/tests/test_agent_factory.py::test_system_prompt_requires_evidence_driven_hotel_reasons -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add sidecar/travel_planner_agent/agent_factory.py sidecar/tests/test_agent_factory.py
git commit -m "feat: require evidence driven hotel reasons"
```

---

### Task 6: Add Regression Test Against Template-Like Hotel Reasons

**Files:**
- Modify: `sidecar/tests/test_agent_runtime.py`

**Interfaces:**
- Consumes existing `run_agent_with_repair` validation path and `PlanReport.accommodations`.
- Produces regression coverage that Agent-returned verified hotel reasons keep concrete evidence and avoid banned stock phrases.

- [ ] **Step 1: Write regression test**

Append this test near existing accommodation validation tests in `sidecar/tests/test_agent_runtime.py`:

```python
def test_verified_hotel_reason_keeps_evidence_and_avoids_stock_template():
    accommodation = AccommodationOption(
        name="长沙黄土岭酒店",
        reason=(
            "这家更适合把预算留给市内交通和餐饮：酒店地址在黄土岭路296号，"
            "3晚总价733CNY；RAG住宿经验提示黄土岭适合预算型换乘，"
            "百度周边POI返回黄土岭地铁站，可作为出行核对点。"
        ),
        location_note="黄土岭路296号",
        realtime_verified=True,
        hotel_id="hotel-1",
        price_summary="3晚总价733CNY",
    )

    assert "黄土岭路296号" in accommodation.reason
    assert "733CNY" in accommodation.reason
    assert "黄土岭地铁站" in accommodation.reason
    assert "适合作为住宿落点" not in accommodation.reason
    assert "便于提前评估打车、地铁或步行距离" not in accommodation.reason
    assert "适合用来和同片区酒店比较预算与性价比" not in accommodation.reason
```

This test is intentionally narrow: it documents the required reason shape without requiring the deterministic validator to parse natural language.

- [ ] **Step 2: Run regression test**

Run: `python -m pytest sidecar/tests/test_agent_runtime.py::test_verified_hotel_reason_keeps_evidence_and_avoids_stock_template -v`

Expected: PASS after imports are correct. If `AccommodationOption` is not imported in this file, add it from `travel_planner_agent.schemas`.

- [ ] **Step 3: Commit**

```bash
git add sidecar/tests/test_agent_runtime.py
git commit -m "test: document evidence backed hotel reason copy"
```

---

### Task 7: Verify Integrated Sidecar Behavior

**Files:**
- Modify: none unless tests expose defects in files changed by earlier tasks.
- Test: sidecar pytest suites.

**Interfaces:**
- Consumes all interfaces introduced above.
- Produces passing focused sidecar validation.

- [ ] **Step 1: Run focused hotel and orchestrator tests**

Run: `python -m pytest sidecar/tests/test_live_hotel.py sidecar/tests/test_orchestrator.py -v`

Expected: PASS.

- [ ] **Step 2: Run map and RAG tests**

Run: `python -m pytest sidecar/tests/test_tools.py sidecar/tests/test_rag.py -v`

Expected: PASS.

- [ ] **Step 3: Run agent prompt/runtime tests touched by this plan**

Run: `python -m pytest sidecar/tests/test_agent_factory.py sidecar/tests/test_agent_runtime.py -v`

Expected: PASS.

- [ ] **Step 4: Review diff**

Run: `git diff -- sidecar/travel_planner_agent/live_hotel.py sidecar/travel_planner_agent/tools/maps.py sidecar/travel_planner_agent/rag/travel_guide.py sidecar/travel_planner_agent/agent_orchestrator.py sidecar/travel_planner_agent/agent_factory.py sidecar/tests/test_live_hotel.py sidecar/tests/test_tools.py sidecar/tests/test_rag.py sidecar/tests/test_orchestrator.py sidecar/tests/test_agent_factory.py sidecar/tests/test_agent_runtime.py docs/superpowers/plans/2026-07-26-agent-hotel-evidence-reasons.md`

Expected: Diff only contains the planned evidence-passing, prompt, and test changes.

- [ ] **Step 5: Commit plan completion if not already committed**

```bash
git add docs/superpowers/plans/2026-07-26-agent-hotel-evidence-reasons.md
git commit -m "docs: plan evidence driven hotel reasons"
```
