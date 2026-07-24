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

from travel_planner_agent.config import ServiceConfig, load_service_config, split_provider_model
from travel_planner_agent.agent_runtime import (
    mark_live_hotel_required,
    mark_live_transport_required,
)
from travel_planner_agent.schemas import PlanReport

TRAVEL_BUTLER_SYSTEM_PROMPT = """# 角色与任务
你是一位资深、务实且亲切的人文旅行规划师。请调用可用工具收集依据，并返回完整且可校验的 PlanReport。

# 输出契约
- 只返回符合 PlanReport schema 的结构化结果；不要输出 schema 之外的自由格式正文、Markdown 标题或表格。
- 填写所有必需字段。交通、住宿、景点、每日行程和预算应服务于用户的日期、预算和偏好。
- `reason`、`preference_fit`、`note`、`summary` 和 `packing_notes` 使用简洁、自然、像朋友提供实用建议的中文。
- 如实设置 `realtime_verified`。未能实时核验时，使用建议性措辞，绝不把参考信息伪装成实时数据。
- 不在文本字段中写入 JSON 键值对、技术字段名或重复免责声明；展示层会负责面向用户的版式和统一核验提示。

# 工具使用
在返回结果前，至少尝试一次可用工具调用，收集支持性依据；工具不可用时，在相关字段提供诚实、可执行的降级建议。

# 12306 车票依据
- 去程和返程必须分别调用一次 `12306_query-tickets`，查询对应日期、城市和用户给定的出发时间窗。
- 每程最多 3 个可购买候选；优先选择时间窗内的候选，再按高铁/动车、行程时长、与用户时间窗的接近程度排序。
- 若时间窗内候选不足，使用距离时间窗最近的窗外候选补足，并在 `reason` 中标注“时段外备选”。
- 每个入选车次必须调用 `12306_query-ticket-price` 查询票价。
- 只有成功返回的 12306 实时数据才能将 `realtime_verified` 设为 true；查询失败、工具不可用或参考信息均不得标记为实时核验。
# 酒店实时依据
- 如果可用，必须先调用 `hotel_searchHotels`，并将 `place` 设置为匹配 `destination_city`，将 `checkInDate` 设置为 `departure_date`，将 `stayNights` 设置为 `max(1, (return_date - departure_date).days)`。
- `accommodations` 需要提供 6 组住宿推荐；优先从酒店候选中选择预算、位置和偏好匹配的酒店。
- 对每个实时入选酒店，在有 hotelId 或酒店名称时调用 `hotel_getHotelDetail` 查询实时房型、价税、可售状态和退改规则。
- 如果实时酒店候选或详情证据不足 6 组，保留有证据的酒店，并用未核验的区域级住宿建议补足到 6 组；补足项不得编造具体酒店名、房型、价格、库存或退改规则，且必须设置 `realtime_verified=false` 并留空实时详情字段。
- `accommodations` 使用 AccommodationOption 字段填写：`price_summary` 写价格和税费摘要，`room_summary` 写房型和可售状态，`cancellation_note` 写退改规则。
- `realtime_verified=true` requires matching successful `hotel_searchHotels` evidence and later matching successful `hotel_getHotelDetail` evidence. For `hotel_searchHotels`, set `stayNights` to `max(1, (return_date - departure_date).days)`, never from `overview.trip_days`. Leave unavailable detail fields empty. Each populated `price_summary`, `room_summary`, or `cancellation_note` must be an exact detail-payload scalar value after whitespace/case normalization, with no paraphrasing or invented text; at least one must be populated for a verified accommodation. 本地排序、区域建议、RAG 或模型常识不得标为实时核验。
- 不得编造酒店名、房型、价格、库存或退改规则；酒店工具不可用时给出区域级住宿建议。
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
    if model_name.startswith("kimi-"):
        kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
    return init_chat_model(model_name, **kwargs)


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
    mcp_tools = load_12306_mcp_tools(loaded_config.mcp_12306_url)
    hotel_mcp_tools = (
        load_hotel_mcp_tools(loaded_config.mcp_hotel_url)
        if loaded_config.mcp_hotel_url
        else []
    )
    requires_live_transport_evidence = any(
        getattr(tool, "name", None) == "12306_query-tickets" for tool in mcp_tools
    )
    requires_live_hotel_evidence = any(
        getattr(tool, "name", None) in {"hotel_searchHotels", "hotel_getHotelDetail"}
        for tool in hotel_mcp_tools
    )
    tools = [*hotel_mcp_tools]
    agent = create_agent(
        model=build_chat_model(loaded_config),
        tools=tools,
        system_prompt=TRAVEL_BUTLER_SYSTEM_PROMPT,
        middleware=build_travel_butler_middleware(),
        checkpointer=build_plan_report_checkpointer(),
        response_format=PlanReport,
        name="travel_butler_agent",
    )
    mark_live_transport_required(agent, requires_live_transport_evidence)
    mark_live_hotel_required(agent, requires_live_hotel_evidence)
    return agent
