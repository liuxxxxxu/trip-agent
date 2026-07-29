from __future__ import annotations

import asyncio
import queue
import threading
from collections.abc import Awaitable, Callable
import re

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ToolCallLimitMiddleware,
    ToolRetryMiddleware,
)
from langchain.chat_models import init_chat_model
from langchain_core.runnables.config import RunnableConfig
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from mcp.shared.exceptions import McpError
from pydantic import PrivateAttr

from travel_planner_agent.config import ServiceConfig, load_service_config, split_provider_model
from travel_planner_agent.deadline import GenerationDeadline
from travel_planner_agent.agent_runtime import (
    mark_live_hotel_required,
    mark_live_transport_required,
)
from travel_planner_agent.schemas import PlanReport
from travel_planner_agent.tool_mounting import filter_mountable_tools
from travel_planner_agent.tools import travel_butler_tools

TRAVEL_BUTLER_SYSTEM_PROMPT = """# 角色与任务
你是一位资深、务实、亲切的人文旅行规划师。请调用可用工具收集证据，并返回完整且可校验的 PlanReport。

# 输出契约
- 只返回符合 PlanReport schema 的结构化结果，不输出 schema 之外的 Markdown 正文。
- 交通、住宿、景点、每日行程和预算必须服务于用户的日期、预算、偏好和去返程时间窗口。
- 如实设置 realtime_verified。没有工具证据时，不要把参考信息伪装成实时数据。

# 每日行程时间约束
- 首日必须结合 outbound_departure_time_start、outbound_departure_time_end，以及 Verified evidence context 中的去程到达时间；如果没有到达时间，就按出发时间窗口后预留交通缓冲。
- 末日必须结合 return_departure_time_start、return_departure_time_end，以及 Verified evidence context 中的返程出发时间；返程出发前要留出到站和安检缓冲。
- 中间日可以安排 morning、afternoon、evening；首日和末日不能机械写满全天模板。

# 酒店要求
- accommodations 面向用户只需要酒店名称、地点、理由。
- 只有 hotel MCP 或 Verified evidence context 中出现的具体酒店名才能作为酒店名称。不要编造“火车站附近连锁酒店”“商圈酒店”等伪具体名称。
- 酒店推荐理由必须基于 Verified evidence context 中的 hotel MCP 候选、Baidu nearby POI context 和 RAG lodging context。优先解释“为什么这家适合本次行程”，而不是复述“查价成功”。
- accommodations may use natural, user-facing rewritten prose in reason, but every realtime_verified=true hotel must include evidence_refs with at least one of: hotel.location, hotel.price, hotel.room, hotel.cancellation. Only include a ref when the corresponding field is populated from verified hotel evidence. Do not mention evidence_refs, MCP, RAG, JSON, payload, or tool names in the user-facing reason.
- 每条酒店理由至少引用一个具体酒店事实，例如地址、价格、房型、取消信息或酒店搜索返回的片区；如果 Baidu nearby POI 或 RAG lodging context 可用，再引用一个周边 POI、商圈、地铁、景点关系或目的地住宿经验。
- 不要套用固定句式；禁止把每家酒店都写成“适合作为住宿落点”“便于提前评估打车、地铁或步行距离”“适合用来和同片区酒店比较预算与性价比”。
- 没有百度或 RAG 酒店相关证据时，可以只依据 hotel MCP 的地址、价格、房态和取消信息给出保守理由，但不要暗示已经核验周边交通或景点距离。
- 没有可核验酒店时，返回诚实的非实时住宿建议，realtime_verified=false。

# 景点要求
- 景点名称和地点只能来自 Baidu Places 返回的已验证 POI；RAG 只能补充背景或 reason，不能作为景点身份或地点的验证来源。
- 当 Baidu Places 在最多 3 页内返回足够的已验证 POI 时，景点推荐主报告返回恰好 6 条；只有不足 6 条已验证 POI 时才允许少于 6 条。
- 如果第一页少于 6 条有效 POI，继续请求 Baidu Places 后续页；最多请求 3 页（BAIDU_ATTRACTION_MAX_PAGES=3），达到上限后停止请求。
- 如果请求最多 3 页后仍少于 6 条有效 POI，只返回已验证的 Baidu POI，并明确说明少于 6 条已验证景点可用；不能编造景点，也不能默默突破证据上限。
- 图片字段只能来自工具返回；没有图片时保留空字符串，不能编造 URL、作者、许可证或来源页面。
- After calling search_baidu_places, choose exactly 6 attractions when the tool returns at least 6 recommendations, and do not drop the sixth item. For every selected attraction, copy image_url, image_source, image_credit, image_license, and image_page_url exactly from the selected tool item; do not rewrite or omit available image fields.
- 景点 reason 要比一句话更充实，包含历史或文化背景、游览价值、与用户偏好的匹配点、建议游览节奏。
- 不要编造开放时间、门票价格或评分。

# 12306 车票依据
- 去程和返程必须分别查询对应日期、城市和用户给定时间窗口。
- 每个实时入选车次必须保留明确 train_no，例如 G/D/C 开头的高铁或动车编号。
- 只有成功返回的 12306 实时数据才能将 realtime_verified 设为 true。

# 天气依据
- 天气部分必须围绕 departure_date 到 return_date 的旅行日期，不要展示旅行日期之外的天气。
"""


MCP_LOAD_TIMEOUT_SECONDS = 8
MCP_TOOL_TIMEOUT_SECONDS = 20
_VALID_TOOL_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_HOTEL_PLACE_TYPE_ALIASES = {
    "城市": "city",
    "机场": "airport",
    "景点": "attraction",
    "火车站": "train_station",
    "地铁站": "metro_station",
    "酒店": "hotel",
    "区/县": "district",
    "详细地址": "address",
}
_HOTEL_PLACE_ALIASES = {
    "杭州": "Hangzhou",
    "杭州市": "Hangzhou",
    "杭州东站": "Hangzhou East Railway Station",
    "杭州火车东站": "Hangzhou East Railway Station",
}


def _sanitize_tool_name_for_model(name: str) -> str:
    if _VALID_TOOL_NAME_RE.match(name):
        return name
    return f"tool_{name}"


def _normalize_hotel_tool_payload(tool_name: str, payload: object) -> object:
    if tool_name != "hotel_searchHotels" or not isinstance(payload, dict):
        return payload
    normalized = dict(payload)
    place_type = normalized.get("placeType")
    if isinstance(place_type, str):
        normalized["placeType"] = _HOTEL_PLACE_TYPE_ALIASES.get(place_type, place_type)
    place = normalized.get("place")
    if isinstance(place, str):
        normalized["place"] = _HOTEL_PLACE_ALIASES.get(place, place)
    return normalized


class _McpToolTimeoutProxy(BaseTool):
    """Preserve an MCP tool's schema while bounding each remote invocation."""

    _tool: object = PrivateAttr()
    _deadline: GenerationDeadline | None = PrivateAttr(default=None)
    _original_name: str = PrivateAttr()

    def __init__(
        self,
        tool: object,
        deadline: GenerationDeadline | None = None,
        *,
        tool_name: str | None = None,
    ):
        original_name = getattr(tool, "name")
        super().__init__(
            name=tool_name or _sanitize_tool_name_for_model(original_name),
            description=getattr(tool, "description", ""),
            args_schema=getattr(tool, "args_schema", None),
        )
        self._tool = tool
        self._deadline = deadline
        self._original_name = original_name

    def __getattr__(self, name: str) -> object:
        try:
            return super().__getattr__(name)
        except AttributeError:
            return getattr(self._tool, name)

    async def ainvoke(
        self, input: object, config: object | None = None, **kwargs: object
    ) -> object:
        input = _normalize_hotel_tool_payload(self.name, input)
        timeout = (
            self._deadline.capped_timeout(
                MCP_TOOL_TIMEOUT_SECONDS, "agent MCP tool invocation"
            )
            if self._deadline is not None
            else MCP_TOOL_TIMEOUT_SECONDS
        )
        try:
            ainvoke = getattr(self._tool, "ainvoke", None)
            if callable(ainvoke):
                return await asyncio.wait_for(
                    ainvoke(input, config=config, **kwargs), timeout=timeout
                )
            invoke = getattr(self._tool, "invoke")
            return await asyncio.wait_for(
                asyncio.to_thread(invoke, input, config=config, **kwargs),
                timeout=timeout,
            )
        except TimeoutError:
            if self._deadline is not None:
                self._deadline.require_remaining("agent MCP tool invocation")
            raise

    def _run(
        self,
        *args: object,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        """Adapt LangChain's positional/keyword tool call convention to MCP input."""
        payload = args[0] if len(args) == 1 and not kwargs else kwargs
        payload = _normalize_hotel_tool_payload(self.name, payload)
        invoke = getattr(self._tool, "invoke", None)
        if callable(invoke):
            try:
                return self._invoke_sync_with_timeout(invoke, payload, config)
            except NotImplementedError:
                pass
        return self._ainvoke_from_sync(payload, config)

    def _ainvoke_from_sync(
        self, payload: object, config: RunnableConfig | None
    ) -> object:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.ainvoke(payload, config=config))
        raise RuntimeError(
            "MCP tool does not support synchronous invocation in a running event loop; "
            "use ainvoke instead."
        )

    def _invoke_sync_with_timeout(
        self, invoke: Callable[..., object], payload: object, config: RunnableConfig | None
    ) -> object:
        outcome: queue.Queue[tuple[bool, object]] = queue.Queue(maxsize=1)

        def call() -> None:
            try:
                outcome.put((True, invoke(payload, config=config)))
            except BaseException as exc:
                outcome.put((False, exc))

        threading.Thread(target=call, daemon=True).start()
        try:
            timeout = (
                self._deadline.capped_timeout(
                    MCP_TOOL_TIMEOUT_SECONDS, "agent MCP tool invocation"
                )
                if self._deadline is not None
                else MCP_TOOL_TIMEOUT_SECONDS
            )
            succeeded, result = outcome.get(timeout=timeout)
        except queue.Empty as exc:
            if self._deadline is not None:
                self._deadline.require_remaining("agent MCP tool invocation")
            raise TimeoutError(
                f"MCP tool invocation timed out after {MCP_TOOL_TIMEOUT_SECONDS} seconds."
            ) from exc
        if not succeeded:
            if isinstance(result, BaseException):
                raise result
            raise RuntimeError("MCP tool invocation failed without an exception.")
        return result


def _with_mcp_invocation_timeout(
    tool: object,
    deadline: GenerationDeadline | None = None,
) -> _McpToolTimeoutProxy:
    return _McpToolTimeoutProxy(tool, deadline=deadline)


def _with_mcp_invocation_timeouts(
    tools: list[object], deadline: GenerationDeadline | None = None
) -> list[object]:
    return [_with_mcp_invocation_timeout(tool, deadline=deadline) for tool in tools]


def _agent_tool_aliases(tools: list[object]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for tool in tools:
        original_name = getattr(tool, "_original_name", None)
        current_name = getattr(tool, "name", None)
        if (
            isinstance(original_name, str)
            and isinstance(current_name, str)
            and original_name != current_name
        ):
            aliases[current_name] = original_name
    return aliases


def _tool_source_name(tool: object) -> str | None:
    original_name = getattr(tool, "_original_name", None)
    if isinstance(original_name, str) and original_name:
        return original_name
    name = getattr(tool, "name", None)
    return name if isinstance(name, str) and name else None


def build_chat_model(config: ServiceConfig, *, timeout: float | None = None):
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
    if timeout is not None:
        kwargs["timeout"] = timeout
    if model_name.startswith("kimi-"):
        kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
    return init_chat_model(model_name, **kwargs)


def build_travel_butler_middleware() -> tuple[object, ...]:
    return (
        ToolCallLimitMiddleware(run_limit=22),
        ModelCallLimitMiddleware(run_limit=8),
        ToolRetryMiddleware(max_retries=1),
    )


def build_plan_report_checkpointer():
    return MemorySaver(
        serde=JsonPlusSerializer(
            allowed_msgpack_modules=[("travel_planner_agent.schemas", "PlanReport")]
        )
    )


async def _load_12306_mcp_tools(mcp_url: str) -> list[object]:
    client = MultiServerMCPClient(
        {"12306": {"url": mcp_url, "transport": "http"}},
        tool_name_prefix=True,
    )
    return await client.get_tools(server_name="12306")


async def load_12306_mcp_tools_async(
    mcp_url: str, *, deadline: GenerationDeadline | None = None
) -> list[object]:
    try:
        return await _load_mcp_tools_with_timeout(
            _load_12306_mcp_tools, mcp_url, deadline=deadline
        )
    except ExceptionGroup as exc:
        if _is_recoverable_mcp_load_error(exc):
            return []
        raise
    except (TimeoutError, httpx.HTTPError, McpError, OSError):
        return []


async def _load_mcp_tools_with_timeout(
    load_tools: Callable[[str], Awaitable[list[object]]],
    mcp_url: str,
    deadline: GenerationDeadline | None = None,
) -> list[object]:
    timeout = (
        deadline.capped_timeout(MCP_LOAD_TIMEOUT_SECONDS, "MCP tool loading")
        if deadline is not None
        else MCP_LOAD_TIMEOUT_SECONDS
    )
    try:
        return await asyncio.wait_for(load_tools(mcp_url), timeout=timeout)
    except TimeoutError:
        if deadline is not None:
            deadline.require_remaining("MCP tool loading")
        raise


def _is_recoverable_mcp_load_error(error: BaseException) -> bool:
    if isinstance(error, (TimeoutError, httpx.HTTPError, McpError, OSError)):
        return True
    if isinstance(error, BaseExceptionGroup):
        return bool(error.exceptions) and all(
            _is_recoverable_mcp_load_error(child) for child in error.exceptions
        )
    return False


def load_12306_mcp_tools(
    mcp_url: str, *, deadline: GenerationDeadline | None = None
) -> list[object]:
    """Synchronously load optional 12306 tools outside a running event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError(
            "load_12306_mcp_tools cannot be called from a running event loop."
        )

    return asyncio.run(load_12306_mcp_tools_async(mcp_url, deadline=deadline))


async def _load_hotel_mcp_tools(mcp_url: str, mcp_key: str | None = None) -> list[object]:
    connection: dict[str, object] = {"url": mcp_url, "transport": "http"}
    if mcp_key:
        connection["headers"] = {"Authorization": f"Bearer {mcp_key}"}
    client = MultiServerMCPClient(
        {"hotel": connection},
        tool_name_prefix=True,
    )
    return await client.get_tools(server_name="hotel")


async def load_hotel_mcp_tools_async(
    mcp_url: str,
    *,
    mcp_key: str | None = None,
    deadline: GenerationDeadline | None = None,
) -> list[object]:
    try:
        load_tools = (
            (lambda url: _load_hotel_mcp_tools(url, mcp_key=mcp_key))
            if mcp_key
            else _load_hotel_mcp_tools
        )
        return await _load_mcp_tools_with_timeout(
            load_tools,
            mcp_url,
            deadline=deadline,
        )
    except ExceptionGroup as exc:
        if _is_recoverable_mcp_load_error(exc):
            return []
        raise
    except (TimeoutError, httpx.HTTPError, McpError, OSError):
        return []


def load_hotel_mcp_tools(
    mcp_url: str,
    *,
    mcp_key: str | None = None,
    deadline: GenerationDeadline | None = None,
) -> list[object]:
    """Synchronously load optional hotel tools outside a running event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError(
            "load_hotel_mcp_tools cannot be called from a running event loop."
        )

    return asyncio.run(
        load_hotel_mcp_tools_async(
            mcp_url,
            mcp_key=mcp_key,
            deadline=deadline,
        )
    )


def _create_travel_butler_agent_from_tools(
    loaded_config: ServiceConfig,
    loaded_12306_tools: list[object],
    loaded_hotel_tools: list[object],
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
):
    model = build_chat_model(loaded_config)
    mcp_tools = _with_mcp_invocation_timeouts(
        loaded_12306_tools,
        deadline=deadline,
    )
    hotel_mcp_tools = _with_mcp_invocation_timeouts(
        loaded_hotel_tools,
        deadline=deadline,
    )
    requires_live_transport_evidence = any(
        _tool_source_name(tool) == "12306_query-tickets" for tool in mcp_tools
    )
    requires_live_hotel_evidence = any(
        _tool_source_name(tool) in {"hotel_searchHotels", "hotel_getHotelDetail"}
        for tool in hotel_mcp_tools
    )
    local_tools = travel_butler_tools(
        include_transport_fallback=not requires_live_transport_evidence
    )
    candidate_tools = [*hotel_mcp_tools, *mcp_tools, *local_tools]
    if deadline is not None:
        deadline.require_remaining("agent tool validation")
    tools, _ = filter_mountable_tools(model, candidate_tools, progress=progress)
    agent = create_agent(
        model=model,
        tools=tools,
        system_prompt=TRAVEL_BUTLER_SYSTEM_PROMPT,
        middleware=build_travel_butler_middleware(),
        checkpointer=build_plan_report_checkpointer(),
        response_format=PlanReport,
        name="travel_butler_agent",
    )
    try:
        setattr(
            agent,
            "_tool_name_aliases",
            {**_agent_tool_aliases(hotel_mcp_tools), **_agent_tool_aliases(mcp_tools)},
        )
    except Exception:
        pass
    mark_live_transport_required(
        agent,
        requires_live_transport_evidence
        and any(_tool_source_name(tool) == "12306_query-tickets" for tool in tools),
    )
    mark_live_hotel_required(
        agent,
        requires_live_hotel_evidence
        and any(
            _tool_source_name(tool)
            in {"hotel_searchHotels", "hotel_getHotelDetail"}
            for tool in tools
        ),
    )
    return agent


async def create_travel_butler_agent_async(
    config: ServiceConfig | None = None,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
    include_hotel_tools: bool = True,
):
    if deadline is not None:
        deadline.require_remaining("agent factory")
    loaded_config = config or load_service_config()
    loaded_12306_tools = await load_12306_mcp_tools_async(
        loaded_config.mcp_12306_url,
        deadline=deadline,
    )
    loaded_hotel_tools = (
        await load_hotel_mcp_tools_async(
            loaded_config.mcp_hotel_url,
            mcp_key=loaded_config.mcp_hotel_key,
            deadline=deadline,
        )
        if include_hotel_tools and loaded_config.mcp_hotel_url
        else []
    )
    return _create_travel_butler_agent_from_tools(
        loaded_config,
        loaded_12306_tools,
        loaded_hotel_tools,
        progress=progress,
        deadline=deadline,
    )


def create_travel_butler_agent(
    config: ServiceConfig | None = None,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
    include_hotel_tools: bool = True,
):
    if deadline is not None:
        deadline.require_remaining("agent factory")
    loaded_config = config or load_service_config()
    loaded_12306_tools = (
        load_12306_mcp_tools(loaded_config.mcp_12306_url, deadline=deadline)
        if deadline is not None
        else load_12306_mcp_tools(loaded_config.mcp_12306_url)
    )
    loaded_hotel_tools = (
        load_hotel_mcp_tools(
            loaded_config.mcp_hotel_url,
            mcp_key=loaded_config.mcp_hotel_key,
            deadline=deadline,
        )
        if include_hotel_tools and loaded_config.mcp_hotel_url
        else []
    )
    return _create_travel_butler_agent_from_tools(
        loaded_config,
        loaded_12306_tools,
        loaded_hotel_tools,
        progress=progress,
        deadline=deadline,
    )
