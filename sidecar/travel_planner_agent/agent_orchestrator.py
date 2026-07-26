from __future__ import annotations

import asyncio
import inspect
from collections.abc import Callable
from typing import Any, cast

from travel_planner_agent.agent_factory import (
    create_travel_butler_agent,
    create_travel_butler_agent_async,
)
from travel_planner_agent.agent_runtime import (
    run_agent_with_repair,
    run_agent_with_repair_async,
)
from travel_planner_agent.config import load_service_config
from travel_planner_agent.deadline import (
    GenerationDeadline,
    GenerationDeadlineExceededError,
)
from travel_planner_agent.live_hotel import (
    fetch_live_hotel_options,
    fetch_live_hotel_options_async,
)
from travel_planner_agent.live_transport import (
    fetch_live_transport_options,
    fetch_live_transport_options_async,
    format_transport_evidence_context,
)
from travel_planner_agent.schemas import PlanReport, PlanRequest, WeatherSection
from travel_planner_agent.tools.weather import get_weather_context


WEATHER_FETCH_TIMEOUT_SECONDS = 20

_DEFAULT_FETCH_LIVE_TRANSPORT_OPTIONS = fetch_live_transport_options
_DEFAULT_FETCH_LIVE_HOTEL_OPTIONS = fetch_live_hotel_options
_DEFAULT_RUN_AGENT_WITH_REPAIR = run_agent_with_repair
_DEFAULT_CREATE_TRAVEL_BUTLER_AGENT = create_travel_butler_agent


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


async def _invoke_weather_tool_async(
    payload: dict[str, object], deadline: GenerationDeadline | None
) -> WeatherSection:
    timeout = (
        deadline.capped_timeout(WEATHER_FETCH_TIMEOUT_SECONDS, "weather fetch")
        if deadline is not None
        else WEATHER_FETCH_TIMEOUT_SECONDS
    )
    try:
        if hasattr(get_weather_context, "ainvoke") and callable(get_weather_context.ainvoke):
            result = await asyncio.wait_for(
                get_weather_context.ainvoke(payload), timeout=timeout
            )
        else:
            result = await asyncio.wait_for(
                asyncio.to_thread(get_weather_context.invoke, payload),
                timeout=timeout,
            )
    except TimeoutError as error:
        if deadline is not None:
            deadline.require_remaining("weather fetch")
        raise TimeoutError("Weather forecast query timed out") from error
    return cast(WeatherSection, result)


async def fetch_weather_section_async(
    request: PlanRequest,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
) -> WeatherSection | None:
    if progress is not None:
        progress("weather", "Querying deterministic weather forecast.")
    try:
        return await _invoke_weather_tool_async(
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
            summary=(
                f"{request.destination_city}实时天气数据当前不可用，请出发前重新查询。"
            ),
            packing_notes=[
                "准备轻便雨具",
                "携带舒适步行鞋",
                "出发前重新查询实时预报",
            ],
        )


def fetch_weather_section(
    request: PlanRequest,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
) -> WeatherSection | None:
    return asyncio.run(
        fetch_weather_section_async(request, progress, deadline=deadline)
    )


_DEFAULT_FETCH_WEATHER_SECTION = fetch_weather_section


async def _fetch_live_transport_for_generation(
    request: PlanRequest,
    config: object,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None,
):
    if fetch_live_transport_options is _DEFAULT_FETCH_LIVE_TRANSPORT_OPTIONS:
        return await fetch_live_transport_options_async(
            request, config, progress, deadline=deadline
        )
    return await _maybe_await(
        fetch_live_transport_options(request, config, progress, deadline=deadline)
    )


async def _fetch_weather_for_generation(
    request: PlanRequest,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None,
) -> WeatherSection | None:
    if fetch_weather_section is _DEFAULT_FETCH_WEATHER_SECTION:
        return await fetch_weather_section_async(request, progress, deadline=deadline)
    return await _maybe_await(fetch_weather_section(request, progress, deadline=deadline))


async def _fetch_live_hotels_for_generation(
    request: PlanRequest,
    config: object,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None,
):
    if fetch_live_hotel_options is _DEFAULT_FETCH_LIVE_HOTEL_OPTIONS:
        return await fetch_live_hotel_options_async(
            request, config, progress, deadline=deadline
        )
    return await _maybe_await(
        fetch_live_hotel_options(request, config, progress, deadline=deadline)
    )


async def _run_agent_for_generation(
    agent: object,
    request: PlanRequest,
    progress: Callable[[str, str], None],
    *,
    evidence_context: str,
    deadline: GenerationDeadline | None,
) -> PlanReport:
    if run_agent_with_repair is _DEFAULT_RUN_AGENT_WITH_REPAIR:
        return await run_agent_with_repair_async(
            agent,
            request,
            progress,
            evidence_context=evidence_context,
            deadline=deadline,
        )
    return await _maybe_await(
        run_agent_with_repair(
            agent,
            request,
            progress,
            evidence_context=evidence_context,
            deadline=deadline,
        )
    )


async def _create_agent_for_generation(
    config: object,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None,
):
    if create_travel_butler_agent is _DEFAULT_CREATE_TRAVEL_BUTLER_AGENT:
        return await create_travel_butler_agent_async(
            config,
            progress=progress,
            deadline=deadline,
        )
    return await _maybe_await(
        create_travel_butler_agent(config, progress=progress, deadline=deadline)
    )


def _apply_live_transport(report: PlanReport, live_transport: list[Any]) -> None:
    verified_live_transport = [
        option for option in live_transport if option.realtime_verified
    ]
    if not verified_live_transport:
        return

    report.transport = verified_live_transport
    report.practical_reminders = [
        reminder
        for reminder in report.practical_reminders
        if "实时交通证据不足" not in reminder
        and "12306实时查询" not in reminder
        and "12306实时余票" not in reminder
    ]


def _apply_weather(report: PlanReport, weather: WeatherSection | None) -> None:
    if weather is None:
        return

    report.weather = weather
    report.practical_reminders = [
        reminder
        for reminder in report.practical_reminders
        if "天气为季节性参考" not in reminder
        and "实时天气预报" not in reminder
        and "重新查询实时天气" not in reminder
    ]


async def generate_plan_async(
    request: PlanRequest,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None = None,
) -> PlanReport:
    deadline = deadline or GenerationDeadline()
    deadline.require_remaining("configuration loading")
    config = load_service_config()

    deadline.require_remaining("live transport prefetch")
    transport_task = asyncio.create_task(
        _fetch_live_transport_for_generation(
            request, config, progress, deadline=deadline
        )
    )
    weather_task = asyncio.create_task(
        _fetch_weather_for_generation(request, progress, deadline=deadline)
    )
    background_tasks = [transport_task, weather_task]

    try:
        live_transport = await transport_task
        evidence_context = format_transport_evidence_context(live_transport)

        deadline.require_remaining("agent factory")
        agent = await _create_agent_for_generation(
            config,
            progress,
            deadline=deadline,
        )
        deadline.require_remaining("agent runtime")
        report = await _run_agent_for_generation(
            agent,
            request,
            progress,
            evidence_context=evidence_context,
            deadline=deadline,
        )

        _apply_live_transport(report, live_transport)

        deadline.require_remaining("weather fetch")
        _apply_weather(report, await weather_task)

        if not report.accommodations:
            deadline.require_remaining("hotel fetch")
            hotel_options = await _fetch_live_hotels_for_generation(
                request, config, progress, deadline=deadline
            )
            if hotel_options:
                report.accommodations = hotel_options
        return report
    finally:
        pending_tasks = [task for task in background_tasks if not task.done()]
        for task in pending_tasks:
            task.cancel()
        if background_tasks:
            await asyncio.gather(*background_tasks, return_exceptions=True)


def generate_plan(
    request: PlanRequest,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None = None,
) -> PlanReport:
    return asyncio.run(generate_plan_async(request, progress, deadline=deadline))
