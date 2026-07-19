from __future__ import annotations

from collections.abc import Callable

from travel_planner_agent.agent_factory import create_travel_butler_agent
from travel_planner_agent.agent_runtime import run_agent_with_repair
from travel_planner_agent.config import load_service_config
from travel_planner_agent.schemas import PlanReport, PlanRequest


def generate_plan(request: PlanRequest, progress: Callable[[str, str], None]) -> PlanReport:
    config = load_service_config()
    agent = create_travel_butler_agent(config)
    return run_agent_with_repair(agent, request, progress)
