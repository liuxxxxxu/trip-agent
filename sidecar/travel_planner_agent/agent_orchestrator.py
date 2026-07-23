from __future__ import annotations

from collections.abc import Callable

from travel_planner_agent.agent_factory import create_travel_butler_agent
from travel_planner_agent.agent_runtime import run_agent_with_repair
from travel_planner_agent.config import load_service_config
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
        return None


def generate_plan(request: PlanRequest, progress: Callable[[str, str], None]) -> PlanReport:
    config = load_service_config()
    agent = create_travel_butler_agent(config)
    return run_agent_with_repair(agent, request, progress)
