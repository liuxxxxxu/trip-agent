from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from typing import cast

from travel_planner_agent.agent_factory import create_travel_butler_agent
from travel_planner_agent.agent_runtime import run_agent_with_repair
from travel_planner_agent.config import load_service_config
from travel_planner_agent.deadline import (
    GenerationDeadline,
    GenerationDeadlineExceededError,
)
from travel_planner_agent.live_hotel import fetch_live_hotel_options
from travel_planner_agent.live_transport import (
    fetch_live_transport_options,
    format_transport_evidence_context,
)
from travel_planner_agent.schemas import PlanReport, PlanRequest, WeatherSection
from travel_planner_agent.tools.weather import get_weather_context


WEATHER_FETCH_TIMEOUT_SECONDS = 20


def _invoke_weather_tool(
    payload: dict[str, object], deadline: GenerationDeadline | None
) -> WeatherSection:
    result_queue: queue.Queue[tuple[bool, object]] = queue.Queue(maxsize=1)

    def invoke() -> None:
        try:
            result_queue.put((True, get_weather_context.invoke(payload)))
        except Exception as error:
            result_queue.put((False, error))

    threading.Thread(target=invoke, daemon=True).start()
    timeout = (
        deadline.capped_timeout(WEATHER_FETCH_TIMEOUT_SECONDS, "weather fetch")
        if deadline is not None
        else WEATHER_FETCH_TIMEOUT_SECONDS
    )
    try:
        succeeded, result = result_queue.get(timeout=timeout)
    except queue.Empty as error:
        if deadline is not None:
            deadline.require_remaining("weather fetch")
        raise TimeoutError("Weather forecast query timed out") from error
    if succeeded:
        return cast(WeatherSection, result)
    if isinstance(result, Exception):
        raise result
    raise RuntimeError("Weather forecast query failed without an exception")


def fetch_weather_section(
    request: PlanRequest,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
) -> WeatherSection | None:
    if progress is not None:
        progress("weather", "Querying deterministic weather forecast.")
    try:
        return _invoke_weather_tool(
            {
                "destination_city": request.destination_city,
                "departure_date": request.departure_date,
                "return_date": request.return_date,
            },
            deadline,
        )
    except GenerationDeadlineExceededError:
        raise
    except Exception as exc:
        if progress is not None:
            progress("weather", f"Weather forecast query unavailable: {exc}")
        return WeatherSection(
            mode="unavailable",
            summary=f"{request.destination_city}实时天气数据当前不可用，请出发前重新查询。",
            packing_notes=["准备轻便雨具", "携带舒适步行鞋", "出发前重新查询实时预报"],
        )


def generate_plan(
    request: PlanRequest,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None = None,
) -> PlanReport:
    deadline = deadline or GenerationDeadline()
    deadline.require_remaining("configuration loading")
    config = load_service_config()
    deadline.require_remaining("live transport prefetch")
    live_transport = fetch_live_transport_options(
        request, config, progress, deadline=deadline
    )
    evidence_context = format_transport_evidence_context(live_transport)
    deadline.require_remaining("agent factory")
    agent = create_travel_butler_agent(config, progress=progress, deadline=deadline)
    deadline.require_remaining("agent runtime")
    report = run_agent_with_repair(
        agent, request, progress, evidence_context=evidence_context, deadline=deadline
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
    deadline.require_remaining("weather fetch")
    weather = fetch_weather_section(request, progress, deadline=deadline)
    if weather is not None:
        report.weather = weather
        report.practical_reminders = [
            reminder
            for reminder in report.practical_reminders
            if "天气为季节性参考" not in reminder
            and "实时天气预报" not in reminder
            and "重新查询实时天气" not in reminder
        ]
    if not report.accommodations:
        deadline.require_remaining("hotel fetch")
        hotel_options = fetch_live_hotel_options(
            request, config, progress, deadline=deadline
        )
        if hotel_options:
            report.accommodations = hotel_options
    return report
