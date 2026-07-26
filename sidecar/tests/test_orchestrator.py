from datetime import date

import pytest

from travel_planner_agent.agent_orchestrator import fetch_weather_section, generate_plan
from travel_planner_agent.deadline import GenerationDeadline
from travel_planner_agent.schemas import AccommodationOption, PlanReport, PlanRequest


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


def test_generate_plan_overrides_report_with_deterministic_weather(monkeypatch):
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
    assert generated.weather == live_weather
    assert "weather" in stages
    assert not any("天气为季节性参考" in reminder for reminder in generated.practical_reminders)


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


def test_generate_plan_overrides_agent_weather_when_deterministic_weather_is_unavailable(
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

    assert generated.weather == deterministic_weather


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
