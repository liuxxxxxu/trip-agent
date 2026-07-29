from datetime import date

import pytest

from travel_planner_agent.agent_orchestrator import (
    _rewrite_stock_hotel_reasons,
    fetch_weather_section,
    generate_plan,
)
from travel_planner_agent.deadline import GenerationDeadline
from travel_planner_agent.rag.travel_guide import GuideRetrievalResult, GuideSnippet
from travel_planner_agent.schemas import (
    AccommodationOption,
    PlanReport,
    PlanRequest,
)


def sample_request() -> PlanRequest:
    return PlanRequest(
        departure_city="Shanghai",
        destination_city="Hangzhou",
        departure_date=date(2026, 8, 10),
        return_date=date(2026, 8, 12),
        outbound_departure_time_start="08:00",
        outbound_departure_time_end="12:00",
        return_departure_time_start="14:00",
        return_departure_time_end="19:00",
        budget_min=1500,
        budget_max=3000,
        preference_tags=["food"],
    )


def sample_report() -> PlanReport:
    return PlanReport.model_validate(
        {
            "overview": {
                "destination": "Hangzhou",
                "date_range": "2026-08-10 to 2026-08-12",
                "trip_days": 3,
                "budget_range": "1500-3000 CNY",
                "preference_fit": "food",
            },
            "transport": [],
            "weather": {"mode": "unavailable", "summary": "unavailable", "packing_notes": []},
            "accommodations": [],
            "attractions": [],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": ["downgraded data labeled"],
        }
    )


@pytest.fixture(autouse=True)
def select_verified_hotels_without_model(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.select_hotel_recommendations",
        lambda candidates, *args, **kwargs: [
            candidate for candidate in candidates if candidate.realtime_verified
        ][:6],
    )


def test_generate_plan_creates_agent_and_runs_runtime_adapter(monkeypatch):
    created = {}
    fake_agent = object()
    report = sample_report()

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.create_travel_butler_agent",
        lambda config, progress=None, **_: created.update(agent_config=config) or fake_agent,
    )

    def fake_run(agent, request, progress, evidence_context="", **_):
        created["agent"] = agent
        created["request"] = request
        progress("validation", "validated")
        return report

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.run_agent_with_repair", fake_run)
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress, **_: None,
    )

    stages = []
    assert generate_plan(sample_request(), lambda stage, message: stages.append(stage)) == report
    assert created["agent_config"] == "config"
    assert created["agent"] is fake_agent
    assert created["request"] == sample_request()
    assert stages == ["validation"]


def test_generate_plan_passes_progress_to_agent_factory(monkeypatch):
    received = {}
    report = sample_report()

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config"
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress, **_: None,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress, evidence_context="", **_: report,
    )

    def fake_create(config, progress=None, **_):
        received["config"] = config
        progress("tool_validation", "fake tool available")
        return object()

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.create_travel_butler_agent", fake_create
    )
    events = []

    generate_plan(sample_request(), lambda stage, message: events.append((stage, message)))

    assert received["config"] == "config"
    assert ("tool_validation", "fake tool available") in events


def test_generate_plan_overrides_report_with_live_transport(monkeypatch):
    report = sample_report()
    report.practical_reminders.append("实时交通证据不足，交通方案已按未实时验证处理")
    live_transport = [
        {
            "direction": "outbound",
            "train_no": "G1252",
            "departure_station": "上海虹桥",
            "arrival_station": "天津西",
            "departure_time": "11:10",
            "arrival_time": "16:57",
            "duration": "05:47",
            "seat_summary": "second_class: 有",
            "price_summary": "二等座: 745.0元",
            "reason": "12306实时返回车次",
            "realtime_verified": True,
        }
    ]
    live_transport = [PlanReport.model_validate({**report.model_dump(), "transport": live_transport}).transport[0]]

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress, evidence_context="", **_: report,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: live_transport,
    )

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert generated.transport == live_transport
    assert not any("实时交通证据不足" in reminder for reminder in generated.practical_reminders)


def test_generate_plan_replaces_agent_transport_with_verified_live_transport(monkeypatch):
    report = sample_report()
    agent_transport = PlanReport.model_validate(
        {
            **report.model_dump(),
            "transport": [
                {
                    "direction": "outbound",
                    "train_no": "G1",
                    "departure_station": "Shanghai Hongqiao",
                    "arrival_station": "Hangzhou East",
                    "departure_time": "08:30",
                    "arrival_time": "09:30",
                    "duration": "01:00",
                    "seat_summary": "Agent selected seat",
                    "price_summary": "CNY 73",
                    "reason": "Agent phrased reason from verified evidence",
                    "realtime_verified": True,
                }
            ],
        }
    ).transport
    live_transport = PlanReport.model_validate(
        {
            **report.model_dump(),
            "transport": [
                {
                    "direction": "outbound",
                    "train_no": "G2",
                    "departure_station": "Shanghai Hongqiao",
                    "arrival_station": "Hangzhou East",
                    "departure_time": "09:00",
                    "arrival_time": "10:00",
                    "duration": "01:00",
                    "seat_summary": "Live fallback seat",
                    "price_summary": "CNY 88",
                    "reason": "Fallback transport option",
                    "realtime_verified": True,
                },
                {
                    "direction": "outbound",
                    "train_no": "G3",
                    "departure_station": "Shanghai Hongqiao",
                    "arrival_station": "Hangzhou East",
                    "departure_time": "10:00",
                    "arrival_time": "11:00",
                    "duration": "01:00",
                    "seat_summary": "Live fallback seat",
                    "price_summary": "CNY 90",
                    "reason": "Fallback transport option",
                    "realtime_verified": True,
                }
            ],
        }
    ).transport
    report.transport = agent_transport

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress, evidence_context="", **_: report,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: live_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress, **_: None,
    )

    generated = generate_plan(sample_request(), lambda *_: None)

    assert generated.transport == live_transport


def test_generate_plan_fetches_weather_but_keeps_agent_weather(monkeypatch):
    report = sample_report()
    report.weather = PlanReport.model_validate(
        {
            **report.model_dump(),
            "weather": {
                "mode": "seasonal_guidance",
                "summary": "天气为季节性参考，出发前请重新查询实时天气预报以调整行程。",
                "packing_notes": ["带伞"],
            },
        }
    ).weather
    report.practical_reminders.append("天气为季节性参考，出发前请重新查询实时天气预报以调整行程。")
    live_weather = PlanReport.model_validate(
        {
            **report.model_dump(),
            "weather": {
                "mode": "real_forecast",
                "summary": "南京实时天气预报：2026-07-24: 小雨；2026-07-25: 阴；2026-07-26: 多云",
                "packing_notes": ["根据实时预报调整衣物"],
            },
        }
    ).weather
    captured = {}

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress, evidence_context="", **_: report,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: [],
    )

    def fake_weather(request, progress, **_):
        captured["request"] = request
        progress("weather", "weather queried")
        return live_weather

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.fetch_weather_section", fake_weather)

    stages = []
    generated = generate_plan(sample_request(), lambda stage, message: stages.append(stage))

    assert captured["request"] == sample_request()
    assert generated.weather == report.weather
    assert "weather" in stages


def test_generate_plan_keeps_agent_weather_when_present(monkeypatch):
    report = sample_report()
    agent_weather = report.weather.model_copy(
        update={
            "mode": "seasonal_guidance",
            "summary": "Agent used deterministic weather evidence in its own wording",
            "packing_notes": ["Agent packing note"],
        }
    )
    live_weather = report.weather.model_copy(
        update={
            "mode": "real_forecast",
            "summary": "Raw deterministic weather fallback",
            "packing_notes": ["Fallback packing note"],
        }
    )
    report.weather = agent_weather

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress, evidence_context="", **_: report,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress, **_: live_weather,
    )

    generated = generate_plan(sample_request(), lambda *_: None)

    assert generated.weather == agent_weather


def test_generate_plan_fills_missing_accommodations_from_live_hotel_fallback(monkeypatch):
    report = sample_report()
    live_hotels = [
        AccommodationOption(
            name="Eastern Wenlan Hotel",
            location_note="Shaoxing Road 95",
            reason="Live hotel search result",
            realtime_verified=True,
            hotel_id="2865632",
            price_summary="CNY 830 for 2 nights",
        )
    ]

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress, evidence_context="", **_: report,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress, **_: None,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_hotel_options",
        lambda request, config, progress, **_: live_hotels,
    )

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert generated.accommodations == live_hotels


def test_generate_plan_caps_live_hotel_fallback_at_recommendation_limit(monkeypatch):
    report = sample_report()
    live_hotels = [
        AccommodationOption(
            name=f"Eastern Wenlan Hotel {index}",
            location_note="Shaoxing Road 95",
            reason="Live hotel search result",
            realtime_verified=True,
            hotel_id=f"hotel-{index}",
            price_summary="CNY 830 for 2 nights",
        )
        for index in range(30)
    ]

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress, evidence_context="", **_: report,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress, **_: None,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_hotel_options",
        lambda request, config, progress, **_: live_hotels,
    )
    async def skip_hotel_reason_rewrite(*args, **kwargs):
        return False

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._rewrite_hotel_reasons_with_agent_async",
        skip_hotel_reason_rewrite,
    )

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert len(generated.accommodations) == 6
    assert generated.accommodations == live_hotels[:6]


def test_generate_plan_caps_agent_accommodations_at_recommendation_limit(monkeypatch):
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name=f"Eastern Wenlan Hotel {index}",
            location_note="Shaoxing Road 95",
            reason="Agent hotel recommendation",
            realtime_verified=False,
            hotel_id=f"hotel-{index}",
            price_summary="CNY 830 for 2 nights",
        )
        for index in range(30)
    ]
    expected_accommodations = report.accommodations[:6]

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress, evidence_context="", **_: report,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress, **_: None,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_hotel_options",
        lambda request, config, progress, **_: [],
    )

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert len(generated.accommodations) == 6
    assert generated.accommodations == expected_accommodations


def test_generate_plan_passes_hotel_baidu_and_rag_evidence_to_agent(monkeypatch):
    request = sample_request()
    captured = {}
    live_hotels = [
        AccommodationOption(
            name="\u957f\u6c99\u9ec4\u571f\u5cad\u9152\u5e97",
            reason="fallback",
            location_note="\u9ec4\u571f\u5cad\u8def296\u53f7",
            realtime_verified=True,
            hotel_id="hotel-1",
            price_summary="3\u665a\u603b\u4ef7\uff1a733CNY",
        )
    ]

    async def fake_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(
        config, progress, *, deadline=None, include_hotel_tools=True
    ):
        captured["include_hotel_tools"] = include_hotel_tools
        return object()

    async def fake_run_agent(
        agent, request, progress, *, evidence_context, prefetched_evidence=None, deadline=None
    ):
        captured["evidence_context"] = evidence_context
        report = sample_report()
        report.accommodations = live_hotels
        return report

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda destination_city, hotel_options, config: (
            "Baidu nearby POI context for hotel candidates:\n"
            "- \u957f\u6c99\u9ec4\u571f\u5cad\u9152\u5e97: \u9ec4\u571f\u5cad\u5730\u94c1\u7ad9"
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda destination_city, limit=3, config=None: GuideRetrievalResult(
            status="available",
            snippets=[
                GuideSnippet(
                    content="\u957f\u6c99\u4f4f\u5bbf\u5efa\u8bae\uff1a\u9ec4\u571f\u5cad\u9002\u5408\u9884\u7b97\u578b\u6362\u4e58\u3002",
                    metadata={"source": "fixture"},
                )
            ],
            message="ok",
        ),
    )

    generate_plan(request, lambda *_: None)

    context = captured["evidence_context"]
    assert "Verified live hotel candidates from hotel MCP" in context
    assert "\u957f\u6c99\u9ec4\u571f\u5cad\u9152\u5e97" in context
    assert "3\u665a\u603b\u4ef7\uff1a733CNY" in context
    assert "Baidu nearby POI context for hotel candidates" in context
    assert "\u9ec4\u571f\u5cad\u5730\u94c1\u7ad9" in context
    assert "RAG lodging context" in context
    assert "\u9ec4\u571f\u5cad\u9002\u5408\u9884\u7b97\u578b\u6362\u4e58" in context


def test_generate_plan_passes_prefetched_evidence_to_agent_runtime(monkeypatch):
    request = sample_request()
    captured = {}
    live_transport = PlanReport.model_validate(
        {
            **sample_report().model_dump(),
            "transport": [
                {
                    "direction": "outbound",
                    "train_no": "G123",
                    "departure_station": "Shanghai Hongqiao",
                    "arrival_station": "Hangzhou East",
                    "departure_time": "09:00",
                    "arrival_time": "10:00",
                    "duration": "01:00",
                    "seat_summary": "Second class available",
                    "price_summary": "CNY 73",
                    "reason": "Live option",
                    "realtime_verified": True,
                }
            ],
        }
    ).transport
    live_hotels = [
        AccommodationOption(
            name="West Lake Hotel",
            reason="Live option",
            location_note="West Lake District",
            realtime_verified=True,
            hotel_id="hotel-1",
            price_summary="CNY 350 including tax",
        )
    ]

    async def fake_transport(request, config, progress, *, deadline=None):
        return live_transport

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(config, progress, *, deadline=None, include_hotel_tools=True):
        captured["include_hotel_tools"] = include_hotel_tools
        return object()

    async def fake_run_agent(
        agent, request, progress, *, evidence_context, prefetched_evidence=None, deadline=None
    ):
        captured["prefetched_evidence"] = prefetched_evidence
        return sample_report()

    async def fake_reason_agent(accommodations, request, config, **kwargs):
        captured["reason_agent_hotels"] = accommodations
        accommodations[0].reason = "LLM selected this hotel for its West Lake location and price fit."
        return True

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="no_context", snippets=[], message="none"
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._rewrite_hotel_reasons_with_agent_async",
        fake_reason_agent,
    )

    generate_plan(request, lambda *_: None)

    assert captured["prefetched_evidence"].live_transport == live_transport
    assert captured["prefetched_evidence"].live_hotels == live_hotels
    assert captured["reason_agent_hotels"] == live_hotels
    assert (
        captured["prefetched_evidence"].live_hotels[0].reason
        == "LLM selected this hotel for its West Lake location and price fit."
    )
    assert captured["include_hotel_tools"] is False


def test_generate_plan_passes_weather_evidence_to_agent(monkeypatch):
    request = sample_request()
    captured = {}
    live_weather = sample_report().weather.model_copy(
        update={
            "mode": "real_forecast",
            "summary": "Hangzhou verified forecast: 2026-08-10 sunny",
            "packing_notes": ["Bring sun protection"],
        }
    )

    async def fake_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return live_weather

    async def fake_hotels(request, config, progress, *, deadline=None):
        return []

    async def fake_create_agent(config, progress, *, deadline=None, include_hotel_tools=True):
        return object()

    async def fake_run_agent(
        agent, request, progress, *, evidence_context, prefetched_evidence=None, deadline=None
    ):
        captured["evidence_context"] = evidence_context
        report = sample_report()
        report.weather = live_weather
        return report

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="no_context", snippets=[], message="none"
        ),
    )

    generate_plan(request, lambda *_: None)

    assert "Verified deterministic weather" in captured["evidence_context"]
    assert "real_forecast" in captured["evidence_context"]
    assert "Hangzhou verified forecast" in captured["evidence_context"]
    assert "Bring sun protection" in captured["evidence_context"]


def test_generate_plan_uses_live_hotel_fallback_only_when_agent_has_no_accommodations(
    monkeypatch,
):
    request = sample_request()
    live_hotels = [
        AccommodationOption(
            name="\u957f\u6c99\u9ec4\u571f\u5cad\u9152\u5e97",
            reason="fallback",
            location_note="\u9ec4\u571f\u5cad\u8def296\u53f7",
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

    async def fake_create_agent(config, progress, *, deadline=None, include_hotel_tools=True):
        return object()

    async def fake_run_agent(
        agent, request, progress, *, evidence_context, prefetched_evidence=None, deadline=None
    ):
        return sample_report()

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="no_context", snippets=[], message="none"
        ),
    )

    generated = generate_plan(request, lambda *_: None)

    assert generated.accommodations == live_hotels


def test_generate_plan_rewrites_live_hotel_fallback_with_reason_agent(monkeypatch):
    request = sample_request().model_copy(update={"destination_city": "\u6e58\u6f6d"})
    live_hotels = [
        AccommodationOption(
            name="\u7ef4\u4e5f\u7eb3\u56fd\u9645\u9152\u5e97(\u6e58\u6f6d\u4e2d\u5fc3\u5e97)",
            reason="\u9760\u8fd1\u6e58\u6f6d\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9",
            location_note="\u5efa\u8bbe\u8def\u53e3\u5c9a\u56ed\u8def4\u53f7\u6e58\u6f6d\u4e2d\u5fc3B\u5ea7",
            realtime_verified=True,
            hotel_id="hotel-1",
            price_summary="3\u665a\u603b\u4ef7\uff1a598CNY",
        )
    ]

    async def fake_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(config, progress, *, deadline=None, include_hotel_tools=True):
        return object()

    async def fake_run_agent(
        agent, request, progress, *, evidence_context, prefetched_evidence=None, deadline=None
    ):
        return sample_report()

    async def fake_reason_agent(accommodations, request, config, **kwargs):
        accommodations[0].reason = (
            "LLM reason: 建设路口岚园路4号湘潭中心B座更适合衔接市中心餐饮，"
            "598CNY的三晚价格也便于控制预算。"
        )
        return True

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "Baidu nearby POI context for hotel candidates:\n- hotel: 湘潭中心",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="available",
            snippets=[
                GuideSnippet(
                    content="\u6e58\u6f6d\u4f4f\u5bbf\u5efa\u8bae\uff1a\u5e02\u4e2d\u5fc3\u9002\u5408\u8854\u63a5\u9910\u996e\u548c\u77ed\u9014\u6253\u8f66\u3002",
                    metadata={"source": "fixture"},
                )
            ],
            message="ok",
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._rewrite_hotel_reasons_with_agent_async",
        fake_reason_agent,
    )

    generated = generate_plan(request, lambda *_: None)
    reason = generated.accommodations[0].reason

    assert reason.startswith("LLM reason:")
    assert "\u5efa\u8bbe\u8def\u53e3\u5c9a\u56ed\u8def4\u53f7\u6e58\u6f6d\u4e2d\u5fc3B\u5ea7" in reason
    assert "598CNY" in reason
    assert "\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9" not in reason


def test_generate_plan_does_not_regenerate_specific_agent_hotel_reasons(monkeypatch):
    request = sample_request()
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="\u5a04\u5e95\u57ce\u533a\u9152\u5e97",
            reason=(
                "\u8fd9\u5bb6\u4f4d\u4e8e\u6c10\u661f\u8def1393\u53f7\uff0c"
                "3\u665a\u603b\u4ef7\uff1a555CNY\uff0c"
                "\u66f4\u9002\u5408\u628a\u665a\u95f4\u7528\u9910\u548c\u8f66\u7ad9\u8854\u63a5\u7559\u5f97\u4ece\u5bb9\u4e00\u70b9\u3002"
            ),
            location_note="\u6c10\u661f\u8def1393\u53f7",
            realtime_verified=True,
            price_summary="3\u665a\u603b\u4ef7\uff1a555CNY",
        )
    ]

    async def fake_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return []

    async def fake_create_agent(config, progress, *, deadline=None, include_hotel_tools=True):
        return object()

    async def fake_run_agent(
        agent, request, progress, *, evidence_context, prefetched_evidence=None, deadline=None
    ):
        return report

    async def fail_if_called(*args, **kwargs):
        raise AssertionError("hotel reason agent should not run after generation")

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="no_context", snippets=[], message="none"
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._rewrite_hotel_reasons_with_agent_async",
        fail_if_called,
    )

    generated = generate_plan(request, lambda *_: None)

    assert generated.accommodations == report.accommodations


def test_generate_plan_passes_selected_hotel_candidates_to_agent(monkeypatch):
    hotel_pool = [
        AccommodationOption(
            name=f"Hotel {index}",
            reason="provider reason",
            location_note=f"Address {index}",
            realtime_verified=True,
            hotel_id=f"hotel-{index}",
            price_summary=f"CNY {300 + index}",
        )
        for index in range(1, 9)
    ]
    selected = [hotel_pool[2], hotel_pool[0]]
    evidence_contexts = []

    async def fake_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return hotel_pool

    async def fake_create_agent(config, progress, *, deadline=None, include_hotel_tools=True):
        return object()

    async def fake_run_agent(
        agent, request, progress, *, evidence_context, prefetched_evidence=None, deadline=None
    ):
        evidence_contexts.append(evidence_context)
        return sample_report()

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="unavailable", snippets=[], message="unavailable"
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.select_hotel_recommendations",
        lambda *args, **kwargs: selected,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )

    report = generate_plan(sample_request(), lambda *_: None)

    assert "hotel-3" in evidence_contexts[0]
    assert "hotel-1" in evidence_contexts[0]
    assert "hotel-8" not in evidence_contexts[0]
    assert [option.hotel_id for option in report.accommodations] == ["hotel-3", "hotel-1"]


def test_generate_plan_restores_selected_hotel_provider_facts(monkeypatch):
    selected_hotel = AccommodationOption(
        name="Verified provider hotel",
        reason="Selected because it is near the station.",
        location_note="Provider address",
        realtime_verified=True,
        hotel_id="provider-hotel-1",
        price_summary="CNY 888",
        room_summary="Deluxe king room",
        cancellation_note="Free cancellation before noon",
    )
    agent_hotel = AccommodationOption(
        name="Altered hotel name",
        reason="Planner-authored reason",
        location_note="Altered address",
        realtime_verified=False,
        hotel_id="provider-hotel-1",
        price_summary="CNY 1",
        room_summary="Altered room",
        cancellation_note="No cancellation",
    )

    async def fake_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return [selected_hotel]

    async def fake_create_agent(config, progress, *, deadline=None, include_hotel_tools=True):
        return object()

    async def fake_run_agent(
        agent, request, progress, *, evidence_context, prefetched_evidence=None, deadline=None
    ):
        report = sample_report()
        report.accommodations = [agent_hotel]
        return report

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="unavailable", snippets=[], message="unavailable"
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )

    generated = generate_plan(sample_request(), lambda *_: None)

    assert generated.accommodations == [selected_hotel]


def test_generate_plan_rewrites_stock_verified_hotel_reasons_with_agent(monkeypatch):
    request = sample_request()
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="\u5a04\u5e95\u57ce\u533a\u9152\u5e97",
            reason="\u9760\u8fd1\u5a04\u5e95\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9",
            location_note="\u6c10\u661f\u8def1393\u53f7",
            realtime_verified=True,
            hotel_id="hotel-1",
            price_summary="3\u665a\u603b\u4ef7\uff1a555CNY",
        )
    ]
    called = {}

    async def fake_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return []

    async def fake_create_agent(config, progress, *, deadline=None, include_hotel_tools=True):
        return object()

    async def fake_run_agent(
        agent, request, progress, *, evidence_context, prefetched_evidence=None, deadline=None
    ):
        return report

    async def fake_rewrite(
        accommodations,
        request,
        config,
        *,
        baidu_hotel_context,
        lodging_guide_context,
        deadline=None,
    ):
        called["request"] = request
        accommodations[0].reason = (
            f"{accommodations[0].location_note}\u9644\u8fd1\u665a\u95f4\u8865\u7ed9\u66f4\u4ece\u5bb9\uff0c"
            "\u9002\u5408\u628a\u5e02\u5185\u884c\u7a0b\u548c\u8f66\u7ad9\u8854\u63a5\u7559\u51fa\u4f59\u91cf\u3002"
        )
        return True

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="no_context", snippets=[], message="none"
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._rewrite_hotel_reasons_with_agent_async",
        fake_rewrite,
    )

    generated = generate_plan(request, lambda *_: None)

    assert called["request"] == request
    assert "\u6c10\u661f\u8def1393\u53f7" in generated.accommodations[0].reason
    assert "\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9" not in generated.accommodations[0].reason


def test_generate_plan_rewrites_live_hotel_fallback_reason_with_llm_agent(
    monkeypatch,
):
    request = sample_request().model_copy(update={"destination_city": "\u5a04\u5e95"})
    stock_reason = (
        "\u9760\u8fd1\u5a04\u5e95\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9\uff0c"
        "\u53bb\u4e3b\u8981\u6e38\u73a9\u533a\u3001\u8f66\u7ad9\u6216\u5546\u5708\u65f6\u66f4\u5bb9\u6613\u5b89\u6392\u51fa\u884c\u8282\u594f"
    )
    live_hotels = [
        AccommodationOption(
            name="\u5a04\u5e95\u57ce\u533a\u9152\u5e97",
            reason=stock_reason,
            location_note="\u6c10\u661f\u8def1393\u53f7",
            realtime_verified=True,
            hotel_id="hotel-1",
            price_summary="3\u665a\u603b\u4ef7\uff1a555CNY\uff08\u7ea6185CNY/\u665a\uff09",
        )
    ]

    async def fake_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(config, progress, *, deadline=None, include_hotel_tools=True):
        return object()

    async def fake_run_agent(
        agent, request, progress, *, evidence_context, prefetched_evidence=None, deadline=None
    ):
        return sample_report()

    async def fake_reason_agent(accommodations, request, config, **kwargs):
        accommodations[0].reason = (
            "LLM reason: 氐星路1393号适合衔接车站和市内餐饮，"
            "555CNY的三晚价格也贴合本次预算。"
        )
        return True

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: (
            "Baidu nearby POI context for hotel candidates:\n"
            "- \u5a04\u5e95\u57ce\u533a\u9152\u5e97: \u5a04\u5e95\u7ad9"
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="available",
            snippets=[
                GuideSnippet(
                    content="\u5a04\u5e95\u4f4f\u5bbf\u5efa\u8bae\uff1a\u57ce\u533a\u4f4f\u5bbf\u66f4\u9002\u5408\u8854\u63a5\u8f66\u7ad9\u548c\u5e02\u5185\u9910\u996e\u3002",
                    metadata={"source": "fixture"},
                )
            ],
            message="ok",
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._rewrite_hotel_reasons_with_agent_async",
        fake_reason_agent,
    )

    generated = generate_plan(request, lambda *_: None)
    reason = generated.accommodations[0].reason

    assert reason.startswith("LLM reason:")
    assert "\u6c10\u661f\u8def1393\u53f7" in reason
    assert "555CNY" in reason
    assert "\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9" not in reason
    assert "\u4fbf\u4e8e\u63d0\u524d\u8bc4\u4f30\u6253\u8f66\u3001\u5730\u94c1\u6216\u6b65\u884c\u8ddd\u79bb" not in reason
    assert "\u9002\u5408\u7528\u6765\u548c\u540c\u7247\u533a\u9152\u5e97\u6bd4\u8f83\u9884\u7b97\u4e0e\u6027\u4ef7\u6bd4" not in reason


def test_generate_plan_does_not_use_unrelated_rag_lodging_context(monkeypatch):
    request = sample_request().model_copy(update={"destination_city": "\u5a04\u5e95"})
    live_hotels = [
        AccommodationOption(
            name="\u5a04\u5e95\u57ce\u533a\u9152\u5e97",
            reason="\u9760\u8fd1\u5a04\u5e95\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9",
            location_note="\u6c10\u661f\u8def1393\u53f7",
            realtime_verified=True,
            hotel_id="hotel-1",
            price_summary="3\u665a\u603b\u4ef7\uff1a555CNY",
        )
    ]

    async def fake_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(config, progress, *, deadline=None, include_hotel_tools=True):
        return object()

    async def fake_run_agent(
        agent, request, progress, *, evidence_context, prefetched_evidence=None, deadline=None
    ):
        return sample_report()

    async def fake_reason_agent(accommodations, request, config, **kwargs):
        accommodations[0].reason = (
            "LLM reason: 氐星路1393号适合放在娄底市内动线里，"
            "555CNY的三晚价格方便控制住宿预算。"
        )
        return True

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="available",
            snippets=[
                GuideSnippet(
                    content="\u76ee\u7684\u5730: \u6c5f\u897f\u7701\u4e0a\u9976\u5e02\u5a7a\u6e90\u53bf\u7bc1\u5cad\u6751 \u4f4f\u5bbf\u63a8\u8350: \u63a8\u8350\u4f4f\u5728\u6751\u5b50\u91cc\u7684\u7279\u8272\u6c11\u5bbf\u3002",
                    metadata={"source": "fixture"},
                )
            ],
            message="ok",
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._rewrite_hotel_reasons_with_agent_async",
        fake_reason_agent,
    )

    generated = generate_plan(request, lambda *_: None)
    reason = generated.accommodations[0].reason

    assert reason.startswith("LLM reason:")
    assert "\u6c10\u661f\u8def1393\u53f7" in reason
    assert "555CNY" in reason
    assert "\u5a7a\u6e90" not in reason
    assert "\u7bc1\u5cad" not in reason
    assert "\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9" not in reason


def test_rewrite_stock_hotel_reasons_varies_by_hotel_evidence():
    hotels = [
        AccommodationOption(
            name="\u83f2\u4f26\u9152\u5e97(\u5a04\u5e95\u9ad8\u94c1\u5357\u7ad9\u5e02\u653f\u5e9c\u5e97)",
            reason="\u9760\u8fd1\u5a04\u5e95\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9",
            location_note="\u6e58\u4e2d\u5927\u9053249\u53f7",
            realtime_verified=True,
            price_summary="3\u665a\u603b\u4ef7\uff1a414CNY\uff08\u7ea6138CNY/\u665a\uff09",
        ),
        AccommodationOption(
            name="\u83ab\u6797\u98ce\u5c1a\u9152\u5e97(\u5a04\u5e95\u6b65\u6b65\u9ad8\u5e7f\u573a\u4e2d\u5fc3\u533b\u9662\u5e97)",
            reason="\u9760\u8fd1\u5a04\u5e95\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9",
            location_note="\u957f\u9752\u8857372\u53f7\u534e\u878d\u5927\u53a6",
            realtime_verified=True,
            price_summary="3\u665a\u603b\u4ef7\uff1a417CNY\uff08\u7ea6139CNY/\u665a\uff09",
        ),
    ]

    _rewrite_stock_hotel_reasons(
        hotels,
        destination_city="\u5a04\u5e95",
        baidu_hotel_context="",
        lodging_guide_context="",
    )

    assert "\u5230\u79bb\u7ad9" in hotels[0].reason
    assert "\u751f\u6d3b\u914d\u5957" in hotels[1].reason
    assert hotels[0].reason != hotels[1].reason
    for hotel in hotels:
        assert "\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9" not in hotel.reason


def test_rewrite_stock_hotel_reason_hides_tooling_language():
    hotels = [
        AccommodationOption(
            name="\u7ef4\u4e5f\u7eb3\u56fd\u9645\u9152\u5e97(\u6e58\u6f6d\u4e2d\u5fc3\u5e97)",
            reason="\u9760\u8fd1\u6e58\u6f6d\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9",
            location_note="\u5efa\u8bbe\u8def\u53e3\u5c9a\u56ed\u8def4\u53f7\u6e58\u6f6d\u4e2d\u5fc3B\u5ea7",
            realtime_verified=True,
            price_summary="\u67e5\u4ef7\u6210\u529f\u30023\u665a\u603b\u4ef7\uff1a598CNY\uff08\u7ea6199.33CNY/\u665a\uff09",
        )
    ]

    _rewrite_stock_hotel_reasons(
        hotels,
        destination_city="\u6e58\u6f6d",
        baidu_hotel_context="",
        lodging_guide_context="",
    )

    reason = hotels[0].reason
    assert "\u5efa\u8bbe\u8def\u53e3\u5c9a\u56ed\u8def4\u53f7\u6e58\u6f6d\u4e2d\u5fc3B\u5ea7" in reason
    assert "598CNY" in reason
    assert "\u9152\u5e97 MCP" not in reason
    assert "\u67e5\u4ef7\u6210\u529f" not in reason
    assert "\u9884\u7b97\u578b\u5019\u9009" not in reason


def test_rewrite_stock_hotel_reason_turns_evidence_labels_into_user_copy():
    hotels = [
        AccommodationOption(
            name="\u676d\u5dde\u4e2d\u7ef4\u9999\u6ea2\u5927\u9152\u5e97",
            reason="\u9760\u8fd1\u676d\u5dde\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9",
            location_note="\u897f\u6e56\u5927\u9053333\u53f7",
            realtime_verified=True,
            price_summary="3\u665a\u603b\u4ef7\uff1a2,208CNY\uff08\u7ea6736CNY/\u665a\uff09",
        )
    ]

    _rewrite_stock_hotel_reasons(
        hotels,
        destination_city="\u676d\u5dde",
        baidu_hotel_context=(
            "Baidu nearby POI context for hotel candidates:\n"
            "- \u676d\u5dde\u4e2d\u7ef4\u9999\u6ea2\u5927\u9152\u5e97: "
            "\u798f\u661f\u7389\u697c(\u5c0f\u4e95\u5df718\u53f7\uff08\u8ddd\u5434\u5c71\u5e7f\u573a\u5730\u94c1\u7ad9D\u53e3370\u7c73\uff09), "
            "\u6d77\u9e25\u8868(\u534e\u5149\u8def\u4e13\u5356\u5e97)(\u534e\u5149\u8def38-3\u53f7), "
            "\u68c9\u9ebb\u6298\u6263\u5e97(\u6d8c\u91d1\u95e8\u793e\u533a\u5e97)(\u5b9a\u5b89\u8def\u5730\u94c1\u7ad9B\u53e3\u6b65\u884c310\u7c73)"
        ),
        lodging_guide_context=(
            "RAG lodging context from prepared travel guide:\n"
            "1. \u76ee\u7684\u5730: \u676d\u5dde \u4f4f\u5bbf\u63a8\u8350: "
            "\u63a8\u8350\u4f4f\u5728\u897f\u6e56\u9644\u8fd1\u7684\u6c11\u5bbf\uff0c"
            "\u73af\u5883\u4f18\u96c5\uff0c\u4ea4\u901a\u4fbf\u5229\u3002"
        ),
    )

    reason = hotels[0].reason
    assert "\u897f\u6e56\u5927\u9053333\u53f7" in reason
    assert "2,208CNY" in reason
    assert "\u5434\u5c71\u5e7f\u573a" in reason
    assert "\u897f\u6e56\u9644\u8fd1" in reason
    assert "\u767e\u5ea6\u5468\u8fb9 POI" not in reason
    assert "\u76ee\u7684\u5730\u4f4f\u5bbf\u7ecf\u9a8c" not in reason
    assert "\u53ef\u53c2\u8003" not in reason
    assert "\u6d77\u9e25\u8868" not in reason
    assert "\u68c9\u9ebb\u6298\u6263\u5e97" not in reason
    assert reason.count("\uff08") <= 2


def test_rewrite_stock_hotel_reason_skips_area_guide_when_hotel_address_does_not_match():
    hotels = [
        AccommodationOption(
            name="\u4e0a\u6d77\u822a\u5934\u9152\u5e97",
            reason="\u9760\u8fd1\u4e0a\u6d77\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9",
            location_note="\u822a\u5934\u9547\u822a\u5934\u8def129\u53f7",
            realtime_verified=True,
            price_summary="3\u665a\u603b\u4ef7\uff1a582CNY\uff08\u7ea6194CNY/\u665a\uff09",
        ),
        AccommodationOption(
            name="\u4e0a\u6d77\u957f\u4e50\u8def\u9152\u5e97",
            reason="\u9760\u8fd1\u4e0a\u6d77\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9",
            location_note="\u957f\u4e50\u8def161\u53f7",
            realtime_verified=True,
            price_summary="3\u665a\u603b\u4ef7\uff1a1,975CNY\uff08\u7ea6658.33CNY/\u665a\uff09",
        ),
    ]

    _rewrite_stock_hotel_reasons(
        hotels,
        destination_city="\u4e0a\u6d77",
        baidu_hotel_context="",
        lodging_guide_context=(
            "RAG lodging context from prepared travel guide:\n"
            "1. \u76ee\u7684\u5730: \u4e0a\u6d77 \u4f4f\u5bbf\u63a8\u8350: "
            "\u63a8\u8350\u4f4f\u5728\u5916\u6ee9\u9644\u8fd1\uff0c"
            "\u9002\u5408\u665a\u4e0a\u6b65\u884c\u548c\u770b\u591c\u666f\u3002"
        ),
    )

    for hotel in hotels:
        reason = hotel.reason
        assert hotel.location_note in reason
        assert "\u5916\u6ee9\u9644\u8fd1" not in reason
        assert "\u4f4f\u5bbf\u7ecf\u9a8c" not in reason


def test_rewrite_stock_hotel_reason_ignores_rag_for_other_destination_that_mentions_origin():
    hotels = [
        AccommodationOption(
            name="\u851a\u5f95\u9152\u5e97(\u957f\u6c99\u8d3a\u9f99\u4f53\u80b2\u9986\u9ec4\u571f\u5cad\u5730\u94c1\u7ad9\u5e97)",
            reason="\u9760\u8fd1\u957f\u6c99\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9",
            location_note="\u9ec4\u571f\u5cad\u8def296\u53f7",
            realtime_verified=True,
            price_summary="3\u665a\u603b\u4ef7\uff1a733CNY\uff08\u7ea6244.33CNY/\u665a\uff09",
        )
    ]

    _rewrite_stock_hotel_reasons(
        hotels,
        destination_city="\u957f\u6c99",
        baidu_hotel_context="",
        lodging_guide_context=(
            "RAG lodging context from prepared travel guide:\n"
            "1. \u76ee\u7684\u5730: \u6e56\u5357\u6e58\u897f\u51e4\u51f0\u53e4\u57ce "
            "\u4ea4\u901a\u5b89\u6392: \u4ece\u957f\u6c99\u51fa\u53d1\uff0c"
            "\u53ef\u4ee5\u9009\u62e9\u9ad8\u94c1\u5230\u6000\u5316\u5357\u7ad9\u3002 "
            "\u4f4f\u5bbf\u63a8\u8350: \u63a8\u8350\u4f4f\u5728\u53e4\u57ce\u5185\u7684\u540a\u811a\u697c\u5ba2\u6808\u3002"
        ),
    )

    reason = hotels[0].reason
    assert "\u9ec4\u571f\u5cad\u8def296\u53f7" in reason
    assert "733CNY" in reason
    assert "RAG" not in reason
    assert "\u51e4\u51f0\u53e4\u57ce" not in reason
    assert "\u6e58\u897f" not in reason
    assert "\u540a\u811a\u697c" not in reason


def test_generate_plan_keeps_agent_weather_when_deterministic_weather_is_unavailable(
    monkeypatch,
):
    report = sample_report()
    report.weather.summary = "Agent-generated weather"
    deterministic_weather = PlanReport.model_validate(
        {
            **report.model_dump(),
            "weather": {
                "mode": "unavailable",
                "summary": "Provider weather is unavailable",
                "packing_notes": ["Check again before departure"],
            },
        }
    ).weather

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress, evidence_context="", **_: report,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress, **_: deterministic_weather,
    )

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert generated.weather.summary == "Agent-generated weather"


def test_fetch_weather_section_returns_unavailable_when_provider_raises(monkeypatch):
    class FakeWeatherTool:
        def invoke(self, args):
            raise RuntimeError("provider down")

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.get_weather_context",
        FakeWeatherTool(),
    )
    stages = []

    weather = fetch_weather_section(
        sample_request(), lambda stage, message: stages.append((stage, message))
    )

    assert weather is not None
    assert weather.mode == "unavailable"
    assert "Hangzhou" in weather.summary
    assert stages[0][0] == "weather"
    assert stages[1][0] == "weather"


def test_generate_plan_removes_fabricated_verified_train_when_prefetch_is_empty(
    monkeypatch,
):
    report = sample_report()
    report.transport = [
        PlanReport.model_validate(
            {
                **report.model_dump(),
                "transport": [
                    {
                        "direction": "outbound",
                        "train_no": "G9999",
                        "departure_station": "Shanghai Hongqiao",
                        "arrival_station": "Hangzhou East",
                        "departure_time": "09:00",
                        "arrival_time": "10:00",
                        "duration": "01:00",
                        "seat_summary": "Available",
                        "price_summary": "CNY 1",
                        "reason": "Fabricated verified train",
                        "realtime_verified": True,
                    }
                ],
            }
        ).transport[0]
    ]
    invocations = []

    class FakeAgent:
        def invoke(self, payload, config=None):
            invocations.append(payload)
            return {"structured_response": report, "messages": []}

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: FakeAgent())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: [],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress, **_: None,
    )

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert generated.transport == []
    assert len(invocations) == 2


def test_generate_plan_does_not_override_with_unverified_live_transport(monkeypatch):
    report = sample_report()
    unverified_transport = PlanReport.model_validate(
        {
            **report.model_dump(),
            "transport": [
                {
                    "direction": "outbound",
                    "train_no": "G1252",
                    "departure_station": "Shanghai Hongqiao",
                    "arrival_station": "Hangzhou East",
                    "departure_time": "08:30",
                    "arrival_time": "09:30",
                    "duration": "01:00",
                    "seat_summary": "second class available",
                    "price_summary": "Fare unavailable",
                    "reason": "ticket result without fare",
                    "realtime_verified": False,
                }
            ],
        }
    ).transport

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress, evidence_context="", **_: report,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        lambda request, config, progress, **_: unverified_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_weather_section",
        lambda request, progress, **_: None,
    )

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert generated.transport == []


def test_generate_plan_surfaces_clear_agent_runtime_error(monkeypatch):
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.run_agent_with_repair",
        lambda agent, request, progress, evidence_context="", **_: (_ for _ in ()).throw(RuntimeError("Agent did not return a valid PlanReport")),
    )

    with pytest.raises(RuntimeError, match="Agent did not return a valid PlanReport"):
        generate_plan(sample_request(), lambda stage, message: None)


def test_generate_plan_returns_prefetched_report_when_agent_generation_times_out(
    monkeypatch,
):
    request = sample_request()
    live_hotels = [
        AccommodationOption(
            name=f"Verified Hotel {index}",
            location_note=f"Address {index}",
            reason=f"Reason {index}",
            realtime_verified=True,
            hotel_id=f"hotel-{index}",
            price_summary=f"{300 + index} CNY",
        )
        for index in range(1, 8)
    ]
    live_transport = [
        PlanReport.model_validate(
            {
                **sample_report().model_dump(),
                "transport": [
                    {
                        "direction": "outbound",
                        "train_no": "G1",
                        "departure_station": "Shanghai Hongqiao",
                        "arrival_station": "Hangzhou East",
                        "departure_time": "09:00",
                        "arrival_time": "10:00",
                        "duration": "01:00",
                        "seat_summary": "second class available",
                        "price_summary": "CNY 73",
                        "reason": "Verified train option",
                        "realtime_verified": True,
                    }
                ],
            }
        ).transport[0]
    ]
    weather = sample_report().weather.model_copy(
        update={
            "mode": "real_forecast",
            "summary": "Verified weather forecast",
            "packing_notes": ["Bring an umbrella"],
        }
    )

    async def fake_transport(request, config, progress, *, deadline=None):
        return live_transport

    async def fake_weather(request, progress, *, deadline=None):
        return weather

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(
        config, progress, *, deadline=None, include_hotel_tools=True
    ):
        return object()

    async def fake_run_agent(*args, **kwargs):
        raise RuntimeError(
            "Agent invocation timed out during first_generation after 1 seconds"
        )

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="unavailable",
            snippets=[],
            message="unavailable",
        ),
    )

    generated = generate_plan(request, lambda *_: None)

    assert generated.overview.destination == "Hangzhou"
    assert generated.transport == live_transport
    assert generated.weather == weather
    assert len(generated.accommodations) == 6
    assert [hotel.hotel_id for hotel in generated.accommodations] == [
        "hotel-1",
        "hotel-2",
        "hotel-3",
        "hotel-4",
        "hotel-5",
        "hotel-6",
    ]
    assert any("基础版" in reminder for reminder in generated.practical_reminders)


def test_generate_plan_returns_prefetched_report_when_agent_is_rate_limited(
    monkeypatch,
):
    live_hotels = [
        AccommodationOption(
            name=f"Verified Hotel {index}",
            location_note=f"Address {index}",
            reason=f"Reason {index}",
            realtime_verified=True,
            hotel_id=f"hotel-{index}",
            price_summary=f"{300 + index} CNY",
        )
        for index in range(1, 7)
    ]

    async def fake_empty_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(*args, **kwargs):
        return object()

    async def fake_run_agent(*args, **kwargs):
        raise RuntimeError(
            "Agent invocation failed during first_generation: Error code: 429"
        )

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_empty_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="unavailable",
            snippets=[],
            message="unavailable",
        ),
    )

    generated = generate_plan(sample_request(), lambda *_: None)

    assert len(generated.accommodations) == 6
    assert [hotel.hotel_id for hotel in generated.accommodations] == [
        f"hotel-{index}" for index in range(1, 7)
    ]


def test_generate_plan_returns_prefetched_report_when_agent_provider_has_5xx(
    monkeypatch,
):
    live_hotels = [
        AccommodationOption(
            name=f"Verified Hotel {index}",
            location_note=f"Address {index}",
            reason=f"Reason {index}",
            realtime_verified=True,
            hotel_id=f"hotel-{index}",
            price_summary=f"{300 + index} CNY",
        )
        for index in range(1, 7)
    ]

    async def fake_empty_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(*args, **kwargs):
        return object()

    async def fake_run_agent(*args, **kwargs):
        raise RuntimeError(
            "Agent invocation failed during first_generation: Error code: 500"
        )

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_empty_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="unavailable",
            snippets=[],
            message="unavailable",
        ),
    )

    generated = generate_plan(sample_request(), lambda *_: None)

    assert len(generated.accommodations) == 6


def test_generate_plan_returns_prefetched_report_when_agent_never_returns_plan_report(
    monkeypatch,
):
    live_hotels = [
        AccommodationOption(
            name=f"Verified Hotel {index}",
            location_note=f"Address {index}",
            reason=f"Reason {index}",
            realtime_verified=True,
            hotel_id=f"hotel-{index}",
            price_summary=f"{300 + index} CNY",
        )
        for index in range(1, 7)
    ]

    async def fake_empty_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(*args, **kwargs):
        return object()

    async def fake_run_agent(*args, **kwargs):
        raise RuntimeError(
            "Agent did not return a valid PlanReport after one repair attempt: "
            "8 validation errors for PlanReport"
        )

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_empty_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="unavailable",
            snippets=[],
            message="unavailable",
        ),
    )

    generated = generate_plan(sample_request(), lambda *_: None)

    assert len(generated.accommodations) == 6
    assert [hotel.hotel_id for hotel in generated.accommodations] == [
        f"hotel-{index}" for index in range(1, 7)
    ]


def test_generate_plan_keeps_prefetched_fallback_when_deadline_is_exhausted_after_agent(
    monkeypatch,
):
    class FakeClock:
        now = 0.0

        def __call__(self) -> float:
            return self.now

    clock = FakeClock()
    deadline = GenerationDeadline(10, clock=clock)
    live_hotels = [
        AccommodationOption(
            name=f"Verified Hotel {index}",
            location_note=f"Address {index}",
            reason=f"Reason {index}",
            realtime_verified=True,
            hotel_id=f"hotel-{index}",
            price_summary=f"{300 + index} CNY",
        )
        for index in range(1, 7)
    ]

    async def fake_empty_transport(request, config, progress, *, deadline=None):
        return []

    async def fake_weather(request, progress, *, deadline=None):
        return None

    async def fake_hotels(request, config, progress, *, deadline=None):
        return live_hotels

    async def fake_create_agent(*args, **kwargs):
        return object()

    async def fake_run_agent(*args, **kwargs):
        clock.now = 10.0
        raise RuntimeError(
            "Agent invocation failed during first_generation: Error code: 500"
        )

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_transport_for_generation",
        fake_empty_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_weather_for_generation",
        fake_weather,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._fetch_live_hotels_for_generation",
        fake_hotels,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._create_agent_for_generation",
        fake_create_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator._run_agent_for_generation",
        fake_run_agent,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_baidu_hotel_area_context",
        lambda *args, **kwargs: "",
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.retrieve_lodging_guide_context",
        lambda *args, **kwargs: GuideRetrievalResult(
            status="unavailable",
            snippets=[],
            message="unavailable",
        ),
    )

    generated = generate_plan(sample_request(), lambda *_: None, deadline=deadline)

    assert len(generated.accommodations) == 6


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
                        "departure_station": "Shanghai Hongqiao",
                        "arrival_station": "Jinan West",
                        "departure_time": "08:30",
                        "arrival_time": "12:20",
                        "duration": "03:50",
                        "seat_summary": "second class available",
                        "price_summary": "second class 245 CNY",
                        "reason": "live result",
                        "realtime_verified": True,
                    }
                ],
            }
        ).transport[0]
    ]

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config")
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.create_travel_butler_agent", lambda config, progress=None, **_: object())

    def fake_fetch_transport(request, config, progress, **_):
        call_order.append("transport")
        return live_transport

    def fake_run(agent, request, progress, evidence_context="", **_):
        call_order.append("agent")
        assert "G1252" in evidence_context
        return report

    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.fetch_live_transport_options", fake_fetch_transport)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.run_agent_with_repair", fake_run)
    monkeypatch.setattr("travel_planner_agent.agent_orchestrator.fetch_weather_section", lambda request, progress, **_: None)

    generated = generate_plan(sample_request(), lambda stage, message: None)

    assert call_order == ["transport", "agent"]
    assert generated.transport == live_transport


def test_generate_plan_stops_before_agent_factory_when_transport_exhausts_deadline(
    monkeypatch,
):
    class FakeClock:
        now = 0.0

        def __call__(self) -> float:
            return self.now

    clock = FakeClock()
    deadline = GenerationDeadline(10, clock=clock)
    created = False

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.load_service_config", lambda: "config"
    )

    def fake_fetch_transport(request, config, progress, *, deadline):
        clock.now = 10.0
        return []

    def fake_create_agent(config, progress=None, *, deadline):
        nonlocal created
        created = True
        return object()

    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.fetch_live_transport_options",
        fake_fetch_transport,
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_orchestrator.create_travel_butler_agent",
        fake_create_agent,
    )

    with pytest.raises(
        RuntimeError,
        match="Sidecar generation deadline exceeded before agent factory",
    ):
        generate_plan(sample_request(), lambda stage, message: None, deadline=deadline)

    assert created is False
