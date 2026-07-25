from __future__ import annotations

from collections.abc import Callable

from travel_planner_agent.agent_factory import create_travel_butler_agent
from travel_planner_agent.agent_runtime import run_agent_with_repair
from travel_planner_agent.config import load_service_config
from travel_planner_agent.live_transport import (
    fetch_live_transport_options,
    format_transport_evidence_context,
)
from travel_planner_agent.schemas import PlanReport, PlanRequest, WeatherSection
from travel_planner_agent.tools.weather import get_weather_context


def fetch_weather_section(
    request: PlanRequest,
    progress: Callable[[str, str], None] | None = None,
) -> WeatherSection | None:
    if progress is not None:
        progress("weather", "Querying deterministic weather forecast.")
    try:
        return get_weather_context.invoke(
            {
                "destination_city": request.destination_city,
                "departure_date": request.departure_date,
                "return_date": request.return_date,
            }
        )
    except Exception as exc:
        if progress is not None:
            progress("weather", f"Weather forecast query unavailable: {exc}")
        return WeatherSection(
            mode="unavailable",
            summary=f"{request.destination_city}实时天气数据当前不可用，请出发前重新查询。",
            packing_notes=["准备轻便雨具", "携带舒适步行鞋", "出发前重新查询实时预报"],
        )


def generate_plan(request: PlanRequest, progress: Callable[[str, str], None]) -> PlanReport:
    config = load_service_config()
    live_transport = fetch_live_transport_options(request, config, progress)
    evidence_context = format_transport_evidence_context(live_transport)
    agent = create_travel_butler_agent(config, progress=progress)
    report = run_agent_with_repair(
        agent, request, progress, evidence_context=evidence_context
    )
    verified_live_transport = [
        option for option in live_transport if option.realtime_verified
    ]
    if verified_live_transport:
        report.transport = verified_live_transport
        report.practical_reminders = [
            reminder
            for reminder in report.practical_reminders
            if "实时交通证据不足" not in reminder
            and "12306实时查询" not in reminder
            and "12306实时余票" not in reminder
        ]
    weather = fetch_weather_section(request, progress)
    if weather is not None:
        report.weather = weather
        report.practical_reminders = [
            reminder
            for reminder in report.practical_reminders
            if "天气为季节性参考" not in reminder
            and "实时天气预报" not in reminder
            and "重新查询实时天气" not in reminder
        ]
    return report
