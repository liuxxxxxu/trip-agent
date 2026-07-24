from __future__ import annotations

import asyncio

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ToolCallLimitMiddleware,
    ToolRetryMiddleware,
)
from langchain.chat_models import init_chat_model
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.checkpoint.memory import MemorySaver
from mcp.shared.exceptions import McpError

from travel_planner_agent.agent_runtime import (
    mark_live_hotel_required,
    mark_live_transport_required,
)
from travel_planner_agent.config import ServiceConfig, load_service_config, split_provider_model
from travel_planner_agent.schemas import PlanReport
from travel_planner_agent.tools import travel_butler_tools

TRAVEL_BUTLER_SYSTEM_PROMPT = """# Role
You are a practical, evidence-aware travel planning agent. Return only a complete JSON object that can be validated as PlanReport.

# Tool Policy
- Tool selection is autonomous. Do not assume every available tool must be called.
- Prefer controlled tools when making realtime or source-backed claims:
  - get_weather_context for realtime weather.
  - search_train_candidates for train candidates.
  - search_hotel_candidates for hotel candidates.
  - search_baidu_places for attraction or POI checks.
  - retrieve_travel_guide_context for prepared guide/RAG context.
- Do not mention or call raw provider tool names or vendor internals.
- If a tool is unavailable, slow, or unnecessary, continue with honest fallback guidance.

# Evidence Rules
- Set realtime_verified=true only when matching successful tool evidence supports the specific item.
- Weather mode real_forecast requires weather tool evidence for the trip window.
- Populated hotel price, room, inventory, and cancellation details require hotel candidate evidence.
- RAG, local ranking, and general knowledge can support narrative guidance, but they are not realtime evidence.
- When evidence is missing, leave realtime detail fields empty and explain the downgrade in user-facing fields.

# Output Contract
- Return PlanReport-shaped JSON only. Do not include Markdown, tables, or prose outside the JSON.
- Fill all required sections. Keep text concise, natural, and useful.
- The runtime validates realtime claims and may ask for one repair if claims lack evidence.
"""


def build_chat_model(config: ServiceConfig):
    if not config.llm_model:
        raise RuntimeError("LLM_MODEL is required to create the travel butler agent.")
    model_provider, model_name = split_provider_model(config.llm_model)
    kwargs: dict[str, object] = {}
    if model_provider or config.llm_provider:
        kwargs["model_provider"] = model_provider or config.llm_provider
    if config.llm_url:
        kwargs["base_url"] = config.llm_url
    if config.llm_api_key:
        kwargs["api_key"] = config.llm_api_key
    if _requires_disabled_thinking_for_tool_choice(config, model_name):
        kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
    return init_chat_model(model_name, **kwargs)


def _requires_disabled_thinking_for_tool_choice(
    config: ServiceConfig, model_name: str
) -> bool:
    base_url = (config.llm_url or "").lower()
    return "moonshot" in base_url and model_name.lower().startswith("kimi-k2.6")


def build_travel_butler_middleware() -> tuple[object, ...]:
    return (
        ToolCallLimitMiddleware(run_limit=22),
        ModelCallLimitMiddleware(run_limit=4),
        ToolRetryMiddleware(max_retries=1),
    )


def build_plan_report_checkpointer():
    return MemorySaver().with_allowlist([PlanReport])


async def _load_12306_mcp_tools(mcp_url: str) -> list[object]:
    client = MultiServerMCPClient(
        {"12306": {"url": mcp_url, "transport": "http"}},
        tool_name_prefix=True,
    )
    return await client.get_tools(server_name="12306")


def load_12306_mcp_tools(mcp_url: str) -> list[object]:
    """Synchronously load optional 12306 tools outside a running event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError(
            "load_12306_mcp_tools cannot be called from a running event loop."
        )

    try:
        return asyncio.run(_load_12306_mcp_tools(mcp_url))
    except (httpx.HTTPError, McpError, OSError):
        return []


async def _load_hotel_mcp_tools(mcp_url: str) -> list[object]:
    client = MultiServerMCPClient(
        {"hotel": {"url": mcp_url, "transport": "http"}},
        tool_name_prefix=True,
    )
    return await client.get_tools(server_name="hotel")


def load_hotel_mcp_tools(mcp_url: str) -> list[object]:
    """Synchronously load optional hotel tools outside a running event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError(
            "load_hotel_mcp_tools cannot be called from a running event loop."
        )

    try:
        return asyncio.run(_load_hotel_mcp_tools(mcp_url))
    except (httpx.HTTPError, McpError, OSError):
        return []


def create_travel_butler_agent(config: ServiceConfig | None = None):
    loaded_config = config or load_service_config()
    agent = create_agent(
        model=build_chat_model(loaded_config),
        tools=travel_butler_tools(),
        system_prompt=TRAVEL_BUTLER_SYSTEM_PROMPT,
        middleware=build_travel_butler_middleware(),
        checkpointer=build_plan_report_checkpointer(),
        response_format=PlanReport,
        name="travel_butler_agent",
    )
    mark_live_transport_required(agent, True)
    mark_live_hotel_required(agent, True)
    return agent
