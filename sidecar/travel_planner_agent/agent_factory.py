from __future__ import annotations

from langchain.agents import create_agent
from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ToolCallLimitMiddleware,
    ToolRetryMiddleware,
)
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import MemorySaver

from travel_planner_agent.config import ServiceConfig, load_service_config
from travel_planner_agent.schemas import PlanReport

TRAVEL_BUTLER_SYSTEM_PROMPT = """You are a professional, cautious, practical travel butler.

Generate one concrete executable travel plan from the submitted PlanRequest.
Treat tool results as evidence and prefer them over prior knowledge.
Before finalizing a report, attempt weather context, transport context, Baidu map or attraction context, and prepared travel-guide RAG context.
Use accommodation ranking when candidate data is available.
Never fabricate train availability, ticket prices, weather, opening hours, hotel names, ratings, or POI verification.
Clearly mark unavailable or failed real-time data as unavailable or downgraded in the final report.
Respect the user's dates, budget, destination, departure city, preference tags, and free-form requirements.
Do not ask follow-up questions. Produce only data that conforms to the PlanReport schema.
"""


def travel_butler_tools():
    """Resolve the consolidated Task 2 tool surface when the agent is created."""
    from travel_planner_agent.tools import travel_butler_tools as build_tools

    return build_tools()


def build_chat_model(config: ServiceConfig):
    if not config.llm_model:
        raise RuntimeError("LLM_MODEL is required to create the travel butler agent.")
    kwargs: dict[str, object] = {}
    if config.llm_provider:
        kwargs["model_provider"] = config.llm_provider
    if config.llm_url:
        kwargs["base_url"] = config.llm_url
    if config.llm_api_key:
        kwargs["api_key"] = config.llm_api_key
    return init_chat_model(config.llm_model, **kwargs)


def build_travel_butler_middleware() -> tuple[object, ...]:
    return (
        ToolCallLimitMiddleware(run_limit=12),
        ModelCallLimitMiddleware(run_limit=4),
        ToolRetryMiddleware(max_retries=1),
    )


def create_travel_butler_agent(config: ServiceConfig | None = None):
    loaded_config = config or load_service_config()
    return create_agent(
        model=build_chat_model(loaded_config),
        tools=travel_butler_tools(),
        system_prompt=TRAVEL_BUTLER_SYSTEM_PROMPT,
        middleware=build_travel_butler_middleware(),
        checkpointer=MemorySaver(),
        response_format=PlanReport,
        name="travel_butler_agent",
    )
