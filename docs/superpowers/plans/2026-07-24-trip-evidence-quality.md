# Trip Evidence Quality Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the travel report show trip-date weather, explicit verified train numbers, concrete hotel names/locations/reasons, time-window-aware daily plans, and richer Baidu POI attraction explanations.

**Architecture:** Keep the existing `PlanRequest` and `PlanReport` contract. Move high-risk facts into deterministic sidecar helpers and pass verified context into the Agent before generation; use post-processing to replace or downgrade any report fields that conflict with evidence.

**Tech Stack:** Python 3.12 sidecar, Pydantic schemas, LangChain tools/agents, pytest, Vue 3 + TypeScript report components, Vitest.

## Global Constraints

- Weather providers expose only 3-day, 7-day, and 15-day forecast endpoints.
- The final weather report must show only the weather for the actual travel dates.
- Train recommendations must show a concrete train number such as `G1234` or `D5678` when live 12306 data is available.
- Hotel recommendations shown to the user contain only three fields: hotel name, location, and reason.
- A displayed hotel name must be a concrete, evidence-backed hotel name, not an invented generic phrase such as "station area chain hotel".
- Daily itinerary planning must respect the outbound and return departure time windows from the user's request.
- Baidu Maps attraction recommendations should provide history, cultural context, visit value, and fit with the user's preferences.
- Visible fallback copy must be readable Chinese or clear English and must not contain mojibake.
- Do not add booking, payment, login, seat locking, hotel reservation, or external MCP lifecycle management.

---

## File Structure

- `sidecar/travel_planner_agent/tools/weather.py`: filter provider forecasts down to trip dates, emit partial-coverage summaries, clean weather fallback copy.
- `sidecar/travel_planner_agent/live_transport.py`: preserve live train numbers, clean transport copy, expose a formatter for passing selected train timing into the Agent.
- `sidecar/travel_planner_agent/tools/trains.py`: clean non-real-time fallback copy and avoid fake train numbers.
- `sidecar/travel_planner_agent/tools/accommodation.py`: add generic-hotel detection and concrete guidance downgrade helpers.
- `sidecar/travel_planner_agent/tools/maps.py`: enrich normalized Baidu POI recommendation reasons and clean fallback copy.
- `sidecar/travel_planner_agent/agent_runtime.py`: accept optional evidence context in `build_agent_user_message`.
- `sidecar/travel_planner_agent/agent_orchestrator.py`: fetch deterministic transport/weather before Agent generation, pass evidence context into the Agent, then still override report sections with deterministic evidence.
- `sidecar/travel_planner_agent/agent_factory.py`: restore the local travel tools in the Agent tool list and strengthen prompt rules for hotel, itinerary, and attractions.
- `apps/desktop/src/components/report/AccommodationCards.vue`: display only hotel name, location, and reason.
- `apps/desktop/src/components/report/TicketCards.vue`: display train number prominently.
- `sidecar/tests/test_tools.py`: weather, maps, accommodation, and fallback copy tests.
- `sidecar/tests/test_live_transport.py`: train-number and evidence-context formatting tests.
- `sidecar/tests/test_agent_runtime.py`: user-message evidence context tests.
- `sidecar/tests/test_orchestrator.py`: deterministic evidence is fetched before Agent generation and used for final overrides.
- `apps/desktop/src/components/PlanReportView.test.ts`: report display tests for hotel and train cards if existing component tests already mount these sections.

---

### Task 1: Trip-Date Weather Filtering

**Files:**
- Modify: `sidecar/travel_planner_agent/tools/weather.py`
- Test: `sidecar/tests/test_tools.py`

**Interfaces:**
- Consumes: existing `build_weather_section(destination_city: str, departure_date: date, return_date: date, forecast_days: list[dict[str, str]], today: date | None = None) -> WeatherSection`
- Produces: same signature, with summaries filtered to trip dates and partial coverage explicitly reported.

- [ ] **Step 1: Write failing tests for 4-day trip filtering and partial coverage**

Add these tests to `sidecar/tests/test_tools.py` near the existing weather tests:

```python
def test_weather_filters_seven_day_payload_to_trip_dates():
    weather = build_weather_section(
        destination_city="淮南",
        departure_date=date(2026, 7, 24),
        return_date=date(2026, 7, 27),
        forecast_days=[
            {"date": "2026-07-24", "text": "小雨", "temp_max": "30", "temp_min": "24"},
            {"date": "2026-07-25", "text": "多云", "temp_max": "31", "temp_min": "25"},
            {"date": "2026-07-26", "text": "晴", "temp_max": "33", "temp_min": "26"},
            {"date": "2026-07-27", "text": "阴", "temp_max": "32", "temp_min": "25"},
            {"date": "2026-07-28", "text": "阵雨", "temp_max": "30", "temp_min": "24"},
            {"date": "2026-07-29", "text": "晴", "temp_max": "34", "temp_min": "26"},
            {"date": "2026-07-30", "text": "晴", "temp_max": "35", "temp_min": "27"},
        ],
        today=date(2026, 7, 24),
    )

    assert weather.mode == "real_forecast"
    assert "2026-07-24: 小雨 24-30°C" in weather.summary
    assert "2026-07-27: 阴 25-32°C" in weather.summary
    assert "2026-07-28" not in weather.summary
    assert len([part for part in weather.summary.split("；") if "2026-07-" in part]) == 4


def test_weather_reports_missing_trip_dates_without_showing_out_of_trip_dates():
    weather = build_weather_section(
        destination_city="淮南",
        departure_date=date(2026, 7, 24),
        return_date=date(2026, 7, 27),
        forecast_days=[
            {"date": "2026-07-24", "text": "小雨", "temp_max": "30", "temp_min": "24"},
            {"date": "2026-07-25", "text": "多云", "temp_max": "31", "temp_min": "25"},
            {"date": "2026-07-28", "text": "阵雨", "temp_max": "30", "temp_min": "24"},
        ],
        today=date(2026, 7, 24),
    )

    assert weather.mode == "seasonal_guidance"
    assert "已取得旅行日期内部分天气" in weather.summary
    assert "缺少 2026-07-26、2026-07-27" in weather.summary
    assert "2026-07-28" not in weather.summary
```

- [ ] **Step 2: Run the weather tests to verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_weather_filters_seven_day_payload_to_trip_dates sidecar\tests\test_tools.py::test_weather_reports_missing_trip_dates_without_showing_out_of_trip_dates -v
```

Expected: FAIL because `build_weather_section` currently joins all returned forecast days or downgrades without partial trip-date reporting.

- [ ] **Step 3: Implement trip-date filtering and readable copy**

In `sidecar/travel_planner_agent/tools/weather.py`, add helper functions:

```python
def _trip_dates(departure_date: date, return_date: date) -> list[date]:
    return [
        departure_date + timedelta(days=offset)
        for offset in range((return_date - departure_date).days + 1)
    ]


def _forecast_date(item: dict[str, str]) -> date | None:
    value = item.get("date")
    if not value or not _is_iso_date(value):
        return None
    return date.fromisoformat(value)


def _format_forecast_item(item: dict[str, str]) -> str:
    date_text = item.get("date", "")
    weather_text = item.get("text", "")
    temp_min = item.get("temp_min")
    temp_max = item.get("temp_max")
    temperature = f" {temp_min}-{temp_max}°C" if temp_min and temp_max else ""
    return f"{date_text}: {weather_text}{temperature}".strip()
```

Then rewrite the body of `build_weather_section` so it uses those helpers:

```python
trip_dates = _trip_dates(departure_date, return_date)
trip_date_set = set(trip_dates)
forecast_by_date = {
    forecast_date: item
    for item in forecast_days
    if (forecast_date := _forecast_date(item)) is not None
}
covered_trip_dates = [trip_date for trip_date in trip_dates if trip_date in forecast_by_date]
missing_trip_dates = [trip_date for trip_date in trip_dates if trip_date not in forecast_by_date]
covered_summaries = [
    _format_forecast_item(forecast_by_date[trip_date])
    for trip_date in covered_trip_dates
]
```

Use these return branches:

```python
if forecast_days and return_date <= forecast_limit and not missing_trip_dates:
    return WeatherSection(
        mode="real_forecast",
        summary=f"{destination_city}旅行日期天气：" + "；".join(covered_summaries),
        packing_notes=["根据旅行日期天气调整衣物", "出发前再次确认实时天气预警"],
    )

if forecast_days and covered_trip_dates:
    missing = "、".join(day.isoformat() for day in missing_trip_dates)
    return WeatherSection(
        mode="seasonal_guidance",
        summary=(
            f"{destination_city}已取得旅行日期内部分天气："
            + "；".join(covered_summaries)
            + f"；缺少 {missing}，请出发前复核实时预报。"
        ),
        packing_notes=["准备轻便雨具", "按已覆盖日期天气调整衣物", "缺失日期出发前重新查询"],
    )
```

Replace the existing unavailable and beyond-window copy with readable Chinese:

```python
if not forecast_days:
    return WeatherSection(
        mode="unavailable",
        summary=f"{destination_city}实时天气数据当前不可用，请出发前重新查询。",
        packing_notes=["准备轻便雨具", "携带舒适步行鞋", "出发前重新查询实时预报"],
    )

return WeatherSection(
    mode="seasonal_guidance",
    summary=f"{destination_city}行程日期超出实时预报窗口，当前只能提供季节性天气建议。",
    packing_notes=["准备轻便雨具", "携带舒适步行鞋", "出发前重新核对实时预报"],
)
```

- [ ] **Step 4: Run the weather tests to verify pass**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_weather_filters_seven_day_payload_to_trip_dates sidecar\tests\test_tools.py::test_weather_reports_missing_trip_dates_without_showing_out_of_trip_dates sidecar\tests\test_tools.py::test_fetch_hefeng_forecast_selects_forecast_days_from_trip_dates -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add sidecar\travel_planner_agent\tools\weather.py sidecar\tests\test_tools.py
git commit -m "fix: filter weather to trip dates"
```

---

### Task 2: Explicit Train Numbers and Transport Copy

**Files:**
- Modify: `sidecar/travel_planner_agent/tools/trains.py`
- Modify: `sidecar/travel_planner_agent/live_transport.py`
- Modify: `apps/desktop/src/components/report/TicketCards.vue`
- Test: `sidecar/tests/test_tools.py`
- Test: `sidecar/tests/test_live_transport.py`

**Interfaces:**
- Consumes: existing `TransportOption.train_no: str`
- Produces: `format_transport_evidence_context(options: list[TransportOption]) -> str`

- [ ] **Step 1: Write failing tests for fallback train copy and context formatting**

Add this test to `sidecar/tests/test_tools.py`:

```python
def test_transport_fallback_does_not_invent_train_numbers():
    options = get_transport_context.invoke(
        {"departure_city": "上海", "destination_city": "淮南"}
    )

    assert len(options) == 2
    assert all(option.realtime_verified is False for option in options)
    assert all(option.train_no == "未取得实时车次" for option in options)
    assert all("G" not in option.train_no and "D" not in option.train_no for option in options)
```

Add this test to `sidecar/tests/test_live_transport.py`:

```python
from travel_planner_agent.live_transport import format_transport_evidence_context
from travel_planner_agent.schemas import TransportOption


def test_format_transport_evidence_context_includes_train_numbers_and_times():
    options = [
        TransportOption(
            direction="outbound",
            train_no="G1252",
            departure_station="上海虹桥",
            arrival_station="淮南南",
            departure_time="11:10",
            arrival_time="16:57",
            duration="05:47",
            seat_summary="二等座: 有",
            price_summary="二等座: 245元",
            reason="实时返回",
            realtime_verified=True,
        ),
        TransportOption(
            direction="return",
            train_no="D5561",
            departure_station="淮南南",
            arrival_station="上海虹桥",
            departure_time="14:20",
            arrival_time="19:10",
            duration="04:50",
            seat_summary="二等座: 有",
            price_summary="二等座: 230元",
            reason="实时返回",
            realtime_verified=True,
        ),
    ]

    context = format_transport_evidence_context(options)

    assert "outbound G1252 上海虹桥->淮南南 11:10-16:57" in context
    assert "return D5561 淮南南->上海虹桥 14:20-19:10" in context
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_transport_fallback_does_not_invent_train_numbers sidecar\tests\test_live_transport.py::test_format_transport_evidence_context_includes_train_numbers_and_times -v
```

Expected: FAIL because fallback copy is mojibake and `format_transport_evidence_context` does not exist.

- [ ] **Step 3: Clean train fallback copy**

Replace `build_unavailable_transport` in `sidecar/travel_planner_agent/tools/trains.py` with:

```python
def build_unavailable_transport(departure_city: str, destination_city: str) -> list[TransportOption]:
    return [
        TransportOption(
            direction="outbound",
            train_no="未取得实时车次",
            departure_station=f"{departure_city}主要火车站",
            arrival_station=f"{destination_city}主要火车站",
            departure_time="请以12306为准",
            arrival_time="请以12306为准",
            duration="请以12306为准",
            seat_summary="实时余票不可用",
            price_summary="实时票价不可用",
            reason="12306实时查询不可用，请在12306官方渠道按出发时间窗口筛选高铁或动车。",
            realtime_verified=False,
        ),
        TransportOption(
            direction="return",
            train_no="未取得实时车次",
            departure_station=f"{destination_city}主要火车站",
            arrival_station=f"{departure_city}主要火车站",
            departure_time="请以12306为准",
            arrival_time="请以12306为准",
            duration="请以12306为准",
            seat_summary="实时余票不可用",
            price_summary="实时票价不可用",
            reason="返程车次需要在12306官方渠道按返程时间窗口确认。",
            realtime_verified=False,
        ),
    ]
```

- [ ] **Step 4: Add transport evidence context formatter**

Append this function to `sidecar/travel_planner_agent/live_transport.py`:

```python
def format_transport_evidence_context(options: list[TransportOption]) -> str:
    verified = [option for option in options if option.realtime_verified]
    if not verified:
        return "No live 12306 train options were verified."
    return "\n".join(
        (
            f"{option.direction} {option.train_no} "
            f"{option.departure_station}->{option.arrival_station} "
            f"{option.departure_time}-{option.arrival_time} "
            f"duration {option.duration}; seats {option.seat_summary}; price {option.price_summary}"
        )
        for option in verified[:6]
    )
```

While editing `live_transport.py`, replace visible mojibake fallbacks with readable Chinese:

```python
NO_SEAT_TEXT = {"", "无", "--"}
```

Use `NO_SEAT_TEXT` in `_has_available_seat` and `_seat_summary`. Keep support for the current mojibake value by including it temporarily if existing tests need it:

```python
NO_SEAT_TEXT = {"", "无", "--", "鏃?"}
```

- [ ] **Step 5: Show train number in ticket rows**

Modify `apps/desktop/src/components/report/TicketCards.vue` so each row displays `train_no`:

```vue
<div class="ticket-route">
  <strong>{{ item.train_no }} {{ item.departure_station }} -&gt; {{ item.arrival_station }}</strong>
</div>
```

Do not add extra explanatory UI text.

- [ ] **Step 6: Run transport tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_transport_fallback_does_not_invent_train_numbers sidecar\tests\test_live_transport.py -v
npm.cmd --prefix apps/desktop run test -- PlanReportView.test.ts
```

Expected: PASS. If the frontend test file name is not accepted by the project script, run `npm.cmd --prefix apps/desktop run test -- --run`.

- [ ] **Step 7: Commit**

```powershell
git add sidecar\travel_planner_agent\tools\trains.py sidecar\travel_planner_agent\live_transport.py sidecar\tests\test_tools.py sidecar\tests\test_live_transport.py apps\desktop\src\components\report\TicketCards.vue
git commit -m "fix: surface verified train numbers"
```

---

### Task 3: Concrete Hotel Output and Three-Field Hotel Cards

**Files:**
- Modify: `sidecar/travel_planner_agent/tools/accommodation.py`
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
- Modify: `apps/desktop/src/components/report/AccommodationCards.vue`
- Test: `sidecar/tests/test_tools.py`
- Test: `sidecar/tests/test_agent_runtime.py`

**Interfaces:**
- Produces: `is_generic_accommodation_name(name: str) -> bool`
- Produces: `downgrade_to_accommodation_guidance(accommodation: AccommodationOption, destination_city: str) -> None`

- [ ] **Step 1: Write failing tests for generic hotel filtering**

Add these tests to `sidecar/tests/test_tools.py`:

```python
from travel_planner_agent.tools.accommodation import (
    downgrade_to_accommodation_guidance,
    is_generic_accommodation_name,
)


def test_generic_accommodation_names_are_detected():
    assert is_generic_accommodation_name("淮南火车站附近连锁酒店")
    assert is_generic_accommodation_name("洞山商圈住宿策略")
    assert is_generic_accommodation_name("淮南 accommodation guidance")
    assert not is_generic_accommodation_name("全季酒店淮南火车站店")
    assert not is_generic_accommodation_name("淮南万达嘉华酒店")


def test_downgrade_to_accommodation_guidance_keeps_area_but_not_fake_hotel():
    option = AccommodationOption(
        name="淮南火车站附近连锁酒店",
        location_note="淮南火车站/洞山附近",
        reason="交通方便",
        realtime_verified=True,
        hotel_id="fake",
        price_summary="300元",
        room_summary="大床房",
        cancellation_note="免费取消",
    )

    downgrade_to_accommodation_guidance(option, "淮南")

    assert option.name == "未取得淮南可核验酒店"
    assert option.location_note == "淮南火车站/洞山附近"
    assert option.reason == "未取得具体酒店证据；建议优先在该区域筛选真实酒店名称、评分和交通距离后再预订。"
    assert option.realtime_verified is False
    assert option.hotel_id == ""
    assert option.price_summary == ""
    assert option.room_summary == ""
    assert option.cancellation_note == ""
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_generic_accommodation_names_are_detected sidecar\tests\test_tools.py::test_downgrade_to_accommodation_guidance_keeps_area_but_not_fake_hotel -v
```

Expected: FAIL because the helper functions do not exist.

- [ ] **Step 3: Implement hotel generic detection and downgrade**

Add this code to `sidecar/travel_planner_agent/tools/accommodation.py`:

```python
GENERIC_ACCOMMODATION_MARKERS = (
    "附近连锁酒店",
    "周边酒店",
    "商圈酒店",
    "住宿策略",
    "住宿建议",
    "accommodation guidance",
    "hotel guidance",
)


def is_generic_accommodation_name(name: str) -> bool:
    normalized = "".join(name.split()).casefold()
    return any(marker.casefold() in normalized for marker in GENERIC_ACCOMMODATION_MARKERS)


def downgrade_to_accommodation_guidance(
    accommodation: AccommodationOption,
    destination_city: str,
) -> None:
    original_location = accommodation.location_note.strip()
    accommodation.name = f"未取得{destination_city}可核验酒店"
    accommodation.location_note = original_location or f"{destination_city}核心交通或商圈区域"
    accommodation.reason = (
        "未取得具体酒店证据；建议优先在该区域筛选真实酒店名称、评分和交通距离后再预订。"
    )
    accommodation.realtime_verified = False
    accommodation.hotel_id = ""
    accommodation.price_summary = ""
    accommodation.room_summary = ""
    accommodation.cancellation_note = ""
```

Update `rank_accommodations` fallback reason to readable copy:

```python
reason=f"{item.get('area', '推荐区域')}位置与预算较匹配；该条为非实时住宿建议，预订前请核对真实酒店。"
```

- [ ] **Step 4: Apply generic downgrade in agent runtime**

In `sidecar/travel_planner_agent/agent_runtime.py`, import the helpers:

```python
from travel_planner_agent.tools.accommodation import (
    downgrade_to_accommodation_guidance,
    is_generic_accommodation_name,
)
```

Then update `_downgrade_accommodations_to_non_realtime_guidance`:

```python
for accommodation in report.accommodations:
    if is_generic_accommodation_name(accommodation.name):
        downgrade_to_accommodation_guidance(accommodation, request.destination_city)
        continue
    if not accommodation.realtime_verified:
        _clear_accommodation_verified_details(accommodation)
        continue
```

Replace `_downgrade_accommodation_to_non_realtime_guidance` body with:

```python
def _downgrade_accommodation_to_non_realtime_guidance(
    accommodation, request: PlanRequest
) -> None:
    downgrade_to_accommodation_guidance(accommodation, request.destination_city)
```

- [ ] **Step 5: Simplify hotel card display to three fields**

Replace the metadata block in `apps/desktop/src/components/report/AccommodationCards.vue` with only name, location, and reason:

```vue
<p class="card-kicker">住宿推荐</p>
<h3>{{ item.name }}</h3>
<p v-if="item.location_note">{{ item.location_note }}</p>
<p class="card-reason">{{ item.reason }}</p>
```

Remove the `<dl class="hotel-meta">` block from this component.

- [ ] **Step 6: Run tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_generic_accommodation_names_are_detected sidecar\tests\test_tools.py::test_downgrade_to_accommodation_guidance_keeps_area_but_not_fake_hotel sidecar\tests\test_agent_runtime.py -v
npm.cmd --prefix apps/desktop run test -- PlanReportView.test.ts
```

Expected: PASS.

- [ ] **Step 7: Commit**

```powershell
git add sidecar\travel_planner_agent\tools\accommodation.py sidecar\travel_planner_agent\agent_runtime.py sidecar\tests\test_tools.py sidecar\tests\test_agent_runtime.py apps\desktop\src\components\report\AccommodationCards.vue
git commit -m "fix: require concrete hotel recommendations"
```

---

### Task 4: Pre-Fetch Evidence Before Agent Generation

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_runtime.py`
- Modify: `sidecar/travel_planner_agent/agent_orchestrator.py`
- Test: `sidecar/tests/test_agent_runtime.py`
- Test: `sidecar/tests/test_orchestrator.py`

**Interfaces:**
- Modifies: `build_agent_user_message(request: PlanRequest, evidence_context: str = "") -> str`
- Modifies: `run_agent_with_repair(agent, request: PlanRequest, progress: Callable[[str, str], None], evidence_context: str = "") -> PlanReport`

- [ ] **Step 1: Write failing user-message evidence context test**

Add this test to `sidecar/tests/test_agent_runtime.py`:

```python
from travel_planner_agent.agent_runtime import build_agent_user_message
from travel_planner_agent.schemas import PlanRequest
from datetime import date


def test_build_agent_user_message_includes_evidence_context():
    request = PlanRequest(
        departure_city="上海",
        destination_city="淮南",
        departure_date=date(2026, 7, 24),
        return_date=date(2026, 7, 27),
        outbound_departure_time_start="08:00",
        outbound_departure_time_end="10:00",
        return_departure_time_start="15:00",
        return_departure_time_end="17:00",
        budget_min=1000,
        budget_max=3000,
        preference_tags=["历史"],
    )

    message = build_agent_user_message(
        request,
        evidence_context="Verified transport:\noutbound G1252 上海虹桥->淮南南 08:30-12:20",
    )

    assert "outbound_departure_time_start: 08:00" in message
    assert "return_departure_time_end: 17:00" in message
    assert "Verified transport:" in message
    assert "outbound G1252 上海虹桥->淮南南 08:30-12:20" in message
```

- [ ] **Step 2: Write failing orchestrator ordering test**

Update `sidecar/tests/test_orchestrator.py` by adding:

```python
def test_generate_plan_fetches_transport_before_agent_and_passes_evidence(monkeypatch):
    call_order = []
    report = sample_report()
    live_transport = [
        PlanReport.model_validate(
            {
                **report.model_dump(),
                "transport": [
                    {
                        "direction": "outbound",
                        "train_no": "G1252",
                        "departure_station": "上海虹桥",
                        "arrival_station": "淮南南",
                        "departure_time": "08:30",
                        "arrival_time": "12:20",
                        "duration": "03:50",
                        "seat_summary": "二等座: 有",
                        "price_summary": "二等座: 245元",
                        "reason": "实时返回",
                        "realtime_verified": True,
                    }
                ],
            }
        ).transport[0]
    ]

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config: object())

    def fake_fetch_transport(request, config, progress):
        call_order.append("transport")
        return live_transport

    def fake_run(agent, request, progress, evidence_context=""):
        call_order.append("agent")
        assert "G1252" in evidence_context
        return report

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.fetch_live_transport_options", fake_fetch_transport)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.run_agent_with_repair", fake_run)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.fetch_weather_section", lambda request, progress: None)

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert call_order == ["transport", "agent"]
    assert generated.transport == live_transport
```

- [ ] **Step 3: Run tests to verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_runtime.py::test_build_agent_user_message_includes_evidence_context sidecar\tests\test_orchestrator.py::test_generate_plan_fetches_transport_before_agent_and_passes_evidence -v
```

Expected: FAIL because the signatures do not accept `evidence_context` and orchestrator currently fetches transport after Agent generation.

- [ ] **Step 4: Add evidence context parameters**

Update `sidecar/travel_planner_agent/agent_runtime.py`:

```python
def build_agent_user_message(request: PlanRequest, evidence_context: str = "") -> str:
    preferences = ", ".join(request.preference_tags) if request.preference_tags else "none"
    freeform = request.freeform_requirements.strip() or "none"
    lines = [
        "Generate a one-shot structured travel plan for this PlanRequest.",
        f"departure_city: {request.departure_city}",
        f"destination_city: {request.destination_city}",
        f"departure_date: {request.departure_date}",
        f"return_date: {request.return_date}",
        f"outbound_departure_time_start: {request.outbound_departure_time_start}",
        f"outbound_departure_time_end: {request.outbound_departure_time_end}",
        f"return_departure_time_start: {request.return_departure_time_start}",
        f"return_departure_time_end: {request.return_departure_time_end}",
        f"budget_min: {request.budget_min}",
        f"budget_max: {request.budget_max}",
        f"preference_tags: {preferences}",
        f"freeform_requirements: {freeform}",
    ]
    if evidence_context.strip():
        lines.extend(["", "Verified evidence context:", evidence_context.strip()])
    return "\n".join(lines)
```

Update `run_agent_with_repair`:

```python
def run_agent_with_repair(
    agent,
    request: PlanRequest,
    progress: Callable[[str, str], None],
    evidence_context: str = "",
) -> PlanReport:
    progress("agent_startup", "Creating travel butler agent runtime.")
    message = build_agent_user_message(request, evidence_context=evidence_context)
```

- [ ] **Step 5: Reorder orchestrator fetches**

Update `sidecar/travel_planner_agent/agent_orchestrator.py` imports:

```python
from travel_planner_agent.live_transport import (
    fetch_live_transport_options,
    format_transport_evidence_context,
)
```

Update `generate_plan` order:

```python
def generate_plan(request: PlanRequest, progress: Callable[[str, str], None]) -> PlanReport:
    config = load_service_config()
    live_transport = fetch_live_transport_options(request, config, progress)
    evidence_context = format_transport_evidence_context(live_transport)
    agent = create_travel_butler_agent(config)
    report = run_agent_with_repair(agent, request, progress, evidence_context=evidence_context)
    if live_transport:
        report.transport = live_transport
        report.practical_reminders = [
            reminder
            for reminder in report.practical_reminders
            if "实时交通证据不足" not in reminder
            and "12306实时查询" not in reminder
            and "12306实时余票" not in reminder
        ]
    weather = fetch_weather_section(request, progress)
    if weather and weather.mode != "unavailable":
        report.weather = weather
        report.practical_reminders = [
            reminder
            for reminder in report.practical_reminders
            if "天气为季节性参考" not in reminder
            and "实时天气预报" not in reminder
            and "重新查询实时天气" not in reminder
        ]
    return report
```

- [ ] **Step 6: Run orchestrator and runtime tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_runtime.py sidecar\tests\test_orchestrator.py -v
```

Expected: PASS.

- [ ] **Step 7: Commit**

```powershell
git add sidecar\travel_planner_agent\agent_runtime.py sidecar\travel_planner_agent\agent_orchestrator.py sidecar\tests\test_agent_runtime.py sidecar\tests\test_orchestrator.py
git commit -m "feat: pass verified transport context to planner"
```

---

### Task 5: Agent Prompt and Tool Menu Grounding

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_factory.py`
- Test: `sidecar/tests/test_agent_factory.py`

**Interfaces:**
- Consumes: `travel_butler_tools(include_transport_fallback: bool = True) -> list[BaseTool]`
- Produces: Agent tool list includes hotel MCP tools plus local weather, maps, RAG, accommodation ranker, and transport fallback only when live 12306 tools are missing.

- [ ] **Step 1: Write failing tests for prompt content and local tool restoration**

Add or update tests in `sidecar/tests/test_agent_factory.py`:

```python
from travel_planner_agent.agent_factory import TRAVEL_BUTLER_SYSTEM_PROMPT


def test_system_prompt_requires_time_window_itinerary_and_rich_attractions():
    assert "首日" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "返程出发" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "历史" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "文化" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "酒店名称、地点、理由" in TRAVEL_BUTLER_SYSTEM_PROMPT


def test_create_agent_includes_local_tools_when_building_tool_menu(monkeypatch):
    captured = {}

    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", lambda url: [])
    monkeypatch.setattr("travel_planner_agent.agent_factory.load_hotel_mcp_tools", lambda url: [])

    def fake_create_agent(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("travel_planner_agent.agent_factory.create_agent", fake_create_agent)

    from travel_planner_agent.agent_factory import create_travel_butler_agent
    from travel_planner_agent.config import ServiceConfig

    create_travel_butler_agent(ServiceConfig(llm_model="openai:gpt-4.1-mini"))

    tool_names = {tool.name for tool in captured["tools"]}
    assert "get_weather_context" in tool_names
    assert "search_baidu_places" in tool_names
    assert "retrieve_travel_guide_context" in tool_names
    assert "get_transport_context" in tool_names
```

- [ ] **Step 2: Run tests to verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py::test_system_prompt_requires_time_window_itinerary_and_rich_attractions sidecar\tests\test_agent_factory.py::test_create_agent_includes_local_tools_when_building_tool_menu -v
```

Expected: FAIL because the prompt is mojibake and local tools are not currently added to `tools`.

- [ ] **Step 3: Restore local tools in agent factory**

Add import:

```python
from travel_planner_agent.tools import travel_butler_tools
```

Replace tool assembly in `create_travel_butler_agent`:

```python
local_tools = travel_butler_tools(
    include_transport_fallback=not requires_live_transport_evidence
)
tools = [*hotel_mcp_tools, *local_tools]
```

- [ ] **Step 4: Replace system prompt with readable Chinese constraints**

Replace `TRAVEL_BUTLER_SYSTEM_PROMPT` with a readable prompt containing these exact sections:

```python
TRAVEL_BUTLER_SYSTEM_PROMPT = """# 角色与任务
你是一位资深、务实、亲切的人文旅行规划师。请调用可用工具收集证据，并返回完整且可校验的 PlanReport。

# 输出契约
- 只返回符合 PlanReport schema 的结构化结果，不输出 schema 之外的 Markdown 正文。
- 交通、住宿、景点、每日行程和预算必须服务于用户的日期、预算、偏好和去返程时间窗口。
- 如实设置 realtime_verified。没有工具证据时，不要把参考信息伪装成实时数据。

# 每日行程时间约束
- 首日必须结合 outbound_departure_time_start、outbound_departure_time_end，以及 Verified evidence context 中的去程到达时间；如果没有到达时间，就按出发时间窗口后预留交通缓冲。
- 末日必须结合 return_departure_time_start、return_departure_time_end，以及 Verified evidence context 中的返程出发时间；返程出发前要留出到站和安检缓冲。
- 中间日可以安排 morning、afternoon、evening；首日和末日不能机械写满全天模板。

# 酒店要求
- accommodations 面向用户只需要酒店名称、地点、理由。
- 只有工具返回的具体酒店名才能作为酒店名称。不要编造“火车站附近连锁酒店”“商圈酒店”等伪具体名称。
- 没有可核验酒店时，返回诚实的非实时住宿建议，realtime_verified=false。

# 景点要求
- 使用 Baidu Places 或 RAG 证据给出真实景点名称和地点。
- 景点 reason 要比一句话更充实，包含历史或文化背景、游览价值、与用户偏好的匹配点、建议游览节奏。
- 不要编造开放时间、门票价格或评分。

# 12306 车票依据
- 去程和返程必须分别查询对应日期、城市和用户给定时间窗口。
- 每个实时入选车次必须保留明确 train_no，例如 G/D/C 开头的高铁或动车编号。
- 只有成功返回的 12306 实时数据才能将 realtime_verified 设为 true。

# 天气依据
- 天气部分必须围绕 departure_date 到 return_date 的旅行日期，不要展示旅行日期之外的天气。
"""
```

- [ ] **Step 5: Run agent factory tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_agent_factory.py -v
```

Expected: PASS.

- [ ] **Step 6: Commit**

```powershell
git add sidecar\travel_planner_agent\agent_factory.py sidecar\tests\test_agent_factory.py
git commit -m "fix: ground planner prompt and tools"
```

---

### Task 6: Richer Baidu Attraction Recommendations

**Files:**
- Modify: `sidecar/travel_planner_agent/tools/maps.py`
- Test: `sidecar/tests/test_tools.py`

**Interfaces:**
- Consumes: `fetch_baidu_attractions(destination_city: str, preference_tags: list[str], config: ServiceConfig) -> list[Recommendation]`
- Produces: richer `Recommendation.reason` strings grounded in Baidu POI fields.

- [ ] **Step 1: Write failing attraction reason test**

Update `test_fetch_baidu_attractions_uses_requests_and_returns_recommendations` in `sidecar/tests/test_tools.py` with these additional assertions:

```python
assert "百度地图实时POI" in recommendations[0].reason
assert "历史文化" in recommendations[0].reason
assert "游览价值" in recommendations[0].reason
assert "偏好匹配" in recommendations[0].reason
assert "评分 4.8" in recommendations[0].reason
```

- [ ] **Step 2: Run test to verify failure**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_fetch_baidu_attractions_uses_requests_and_returns_recommendations -v
```

Expected: FAIL because current reason is terse English and lacks the requested sections.

- [ ] **Step 3: Add readable fallback copy and richer POI reason builder**

In `sidecar/travel_planner_agent/tools/maps.py`, add:

```python
def _preference_text(preference_tags: list[str]) -> str:
    return "、".join(preference_tags) if preference_tags else "首次到访"


def _build_attraction_reason(
    destination_city: str,
    preference_tags: list[str],
    location_note: str,
    rating: str | None,
) -> str:
    parts = [
        f"百度地图实时POI显示这是{destination_city}的可核验景点。",
        "历史文化：适合作为了解当地城市记忆、人文脉络或代表性景观的停留点。",
        "游览价值：适合安排为半日内的核心参观点，并与周边餐饮或步行街区组合。",
        f"偏好匹配：与{_preference_text(preference_tags)}偏好相关。",
    ]
    if location_note:
        parts.append(f"地点：{location_note}。")
    if rating:
        parts.append(f"评分 {rating}。")
    return "".join(parts)
```

Replace the current `reason_parts` assembly with:

```python
recommendations.append(
    Recommendation(
        name=name,
        reason=_build_attraction_reason(destination_city, preference_tags, location_note, rating),
        location_note=location_note,
        realtime_verified=True,
    )
)
```

Replace fallback builder copy with readable Chinese:

```python
def build_area_level_attractions(destination_city: str, preference_tags: list[str]) -> list[Recommendation]:
    tags = "、".join(preference_tags) if preference_tags else "首次到访"
    return [
        Recommendation(
            name=f"{destination_city}核心景区",
            reason=(
                f"未取得实时POI验证，按{tags}偏好提供区域级建议；"
                "出行前请用地图核对开放时间和位置。"
            ),
            location_note="核心城区或主要景区片区",
            realtime_verified=False,
        )
    ]
```

- [ ] **Step 4: Run attraction tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests\test_tools.py::test_fetch_baidu_attractions_uses_requests_and_returns_recommendations sidecar\tests\test_tools.py::test_fetch_baidu_attractions_returns_area_fallback_when_config_missing -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add sidecar\travel_planner_agent\tools\maps.py sidecar\tests\test_tools.py
git commit -m "fix: enrich attraction recommendations"
```

---

### Task 7: End-to-End Verification

**Files:**
- Modify only files touched by earlier tasks if verification reveals failures.
- Test: project-level Python, frontend, Rust, and smoke tests.

**Interfaces:**
- Consumes all completed tasks.
- Produces a working repo with tests passing.

- [ ] **Step 1: Run Python sidecar tests**

Run:

```powershell
D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar\tests -v
```

Expected: PASS.

- [ ] **Step 2: Run frontend tests**

Run:

```powershell
npm.cmd --prefix apps/desktop run test -- --run
```

Expected: PASS.

- [ ] **Step 3: Run full repo test command**

Run:

```powershell
npm.cmd run test
```

Expected: PASS. If this command fails because an external MCP, Milvus, or local service is unavailable, capture the exact failing test names and confirm whether the same tests pass in isolated mode.

- [ ] **Step 4: Inspect visible-copy encoding**

Run:

```powershell
rg "鏃|瀹|鍔|绋|閰|澶|婀|涓|锛|銆" sidecar apps/desktop/src
```

Expected: no matches in files touched by this plan. Existing mojibake outside the touched files can be left for a separate cleanup only if it is not visible in the affected report sections.

- [ ] **Step 5: Commit verification fixes if needed**

If verification required fixes, commit them:

```powershell
git add sidecar apps\desktop\src
git commit -m "test: verify trip evidence quality"
```

If no fixes were needed, do not create an empty commit.

