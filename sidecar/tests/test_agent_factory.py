import asyncio
import time

import httpx
import pytest
from langchain_core.tools import StructuredTool
from mcp.shared.exceptions import McpError
from mcp.types import ErrorData

from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.agent_factory import (
    TRAVEL_BUTLER_SYSTEM_PROMPT,
    _normalize_hotel_tool_payload,
    _with_mcp_invocation_timeout,
    build_chat_model,
    build_plan_report_checkpointer,
    create_travel_butler_agent,
    load_12306_mcp_tools,
    load_hotel_mcp_tools,
)
from travel_planner_agent.schemas import PlanReport


def test_system_prompt_requires_time_window_itinerary_and_rich_attractions():
    assert "首日" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "返程出发" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "历史" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "文化" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "酒店名称、地点、理由" in TRAVEL_BUTLER_SYSTEM_PROMPT


def test_system_prompt_requires_six_attractions_and_tool_only_images():
    assert "景点推荐主报告返回恰好 6 条" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "在最多 3 页内返回足够的已验证 POI" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "只有不足 6 条已验证 POI 时才允许少于 6 条" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "不能多于或少于 6 条" not in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "至少 6 条" not in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "Baidu Places" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "景点名称和地点只能来自 Baidu Places 返回的已验证 POI" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "RAG 只能补充背景或 reason" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "不能作为景点身份或地点的验证来源" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "第一页少于 6 条有效 POI" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "继续请求 Baidu Places 后续页" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "最多请求 3 页" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "BAIDU_ATTRACTION_MAX_PAGES=3" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "只返回已验证的 Baidu POI" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "明确说明少于 6 条已验证景点可用" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "不能编造景点，也不能默默突破证据上限" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "图片字段" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "不能编造 URL" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "作者" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "许可证" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "choose exactly 6 attractions" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "copy image_url, image_source, image_credit, image_license, and image_page_url" in TRAVEL_BUTLER_SYSTEM_PROMPT


def test_system_prompt_requires_evidence_driven_hotel_reasons():
    prompt = TRAVEL_BUTLER_SYSTEM_PROMPT

    assert "酒店推荐理由必须基于 Verified evidence context" in prompt
    assert "hotel MCP" in prompt
    assert "Baidu nearby POI" in prompt
    assert "RAG lodging context" in prompt
    assert "不要套用固定句式" in prompt
    assert "适合作为住宿落点" in prompt


def test_travel_butler_prompt_mentions_hotel_evidence_refs():
    assert "evidence_refs" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "hotel.location" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "hotel.price" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "hotel.room" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "hotel.cancellation" in TRAVEL_BUTLER_SYSTEM_PROMPT


def test_travel_butler_prompt_keeps_internal_terms_out_of_hotel_reasons():
    assert (
        "Do not mention evidence_refs, MCP, RAG, JSON, payload, or tool names "
        "in the user-facing reason."
    ) in TRAVEL_BUTLER_SYSTEM_PROMPT


@pytest.mark.asyncio
async def test_bounded_mcp_tool_times_out_while_preserving_mount_schema(monkeypatch):
    class HangingMcpTool:
        name = "12306_query-tickets"
        description = "Look up train tickets."
        args_schema = {"type": "object", "properties": {"from_station": {"type": "string"}}}

        async def ainvoke(self, payload, config=None, **kwargs):
            await asyncio.sleep(10)

    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.MCP_TOOL_TIMEOUT_SECONDS", 0.01
    )
    tool = _with_mcp_invocation_timeout(HangingMcpTool())

    started_at = time.perf_counter()
    with pytest.raises(TimeoutError):
        await tool.ainvoke({"from_station": "Shanghai"})

    assert time.perf_counter() - started_at < 0.5
    assert tool.name == "tool_12306_query-tickets"
    assert tool._original_name == "12306_query-tickets"
    assert tool.description == "Look up train tickets."
    assert tool.args_schema == {
        "type": "object",
        "properties": {"from_station": {"type": "string"}},
    }


def test_bounded_mcp_tool_sync_invoke_forwards_dict_payload():
    received = {}

    class AsyncMcpTool:
        name = "12306_query-tickets"
        description = "Look up train tickets."
        args_schema = {"type": "object", "properties": {"from_station": {"type": "string"}}}

        async def ainvoke(self, payload, config=None, **kwargs):
            received["payload"] = payload
            return {"ok": True}

    result = _with_mcp_invocation_timeout(AsyncMcpTool()).invoke(
        {"from_station": "上海"}
    )

    assert result == {"ok": True}
    assert received["payload"] == {"from_station": "上海"}


def test_bounded_mcp_tool_sync_invoke_uses_coroutine_only_structured_tool():
    async def lookup_city(city: str) -> dict[str, str]:
        return {"city": city}

    tool = StructuredTool.from_function(
        coroutine=lookup_city,
        name="lookup_city",
        description="Look up a city.",
    )

    result = _with_mcp_invocation_timeout(tool).invoke({"city": "Shanghai"})

    assert result == {"city": "Shanghai"}


def test_bounded_mcp_tool_sync_invoke_times_out_for_coroutine_only_structured_tool(
    monkeypatch,
):
    async def hang() -> None:
        await asyncio.sleep(10)

    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.MCP_TOOL_TIMEOUT_SECONDS", 0.01
    )
    tool = StructuredTool.from_function(
        coroutine=hang,
        name="hang",
        description="Never returns.",
    )

    started_at = time.perf_counter()
    with pytest.raises(TimeoutError):
        _with_mcp_invocation_timeout(tool).invoke({})

    assert time.perf_counter() - started_at < 0.5


def test_bounded_mcp_tool_sync_invoke_times_out(monkeypatch):
    class HangingMcpTool:
        name = "12306_query-tickets"
        description = "Look up train tickets."
        args_schema = {"type": "object", "properties": {"from_station": {"type": "string"}}}

        async def ainvoke(self, payload, config=None, **kwargs):
            await asyncio.sleep(10)

    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.MCP_TOOL_TIMEOUT_SECONDS", 0.01
    )

    started_at = time.perf_counter()
    with pytest.raises(TimeoutError):
        _with_mcp_invocation_timeout(HangingMcpTool()).invoke({"from_station": "上海"})

    assert time.perf_counter() - started_at < 0.5


def test_create_agent_validates_and_mounts_wrapped_remote_mcp_tools(monkeypatch):
    captured = {}

    class FakeMcpTool:
        description = "Remote tool."
        args_schema = {"type": "object", "properties": {}}

        def __init__(self, name):
            self.name = name

        async def ainvoke(self, payload, config=None, **kwargs):
            return {"ok": True}

    transport_tool = FakeMcpTool("12306_query-tickets")
    hotel_tool = FakeMcpTool("hotel_searchHotels")
    fake_agent = type("Agent", (), {})()

    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.load_12306_mcp_tools",
        lambda url: [transport_tool],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.load_hotel_mcp_tools",
        lambda url, **kwargs: [hotel_tool],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.filter_mountable_tools",
        lambda model, tools, progress=None: (captured.setdefault("validated", tools), []),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.create_agent",
        lambda **kwargs: captured.update(final_tools=kwargs["tools"]) or fake_agent,
    )

    create_travel_butler_agent(
        ServiceConfig(
            llm_model="openai:gpt-4.1-mini",
            mcp_hotel_url="http://hotel.example/mcp",
        )
    )

    for tools in (captured["validated"], captured["final_tools"]):
        by_name = {tool.name: tool for tool in tools}
        assert by_name["tool_12306_query-tickets"] is not transport_tool
        assert by_name["hotel_searchHotels"] is not hotel_tool
        assert by_name["tool_12306_query-tickets"].args_schema is transport_tool.args_schema
        assert by_name["hotel_searchHotels"].args_schema is hotel_tool.args_schema


def test_create_agent_includes_local_tools_when_building_tool_menu(monkeypatch):
    captured = {}

    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", lambda url: [])
    monkeypatch.setattr("travel_planner_agent.agent_factory.load_hotel_mcp_tools", lambda url: [])

    def fake_create_agent(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("travel_planner_agent.agent_factory.create_agent", fake_create_agent)

    create_travel_butler_agent(ServiceConfig(llm_model="openai:gpt-4.1-mini"))

    tool_names = {tool.name for tool in captured["tools"]}
    assert "get_weather_context" in tool_names
    assert "search_baidu_places" in tool_names
    assert "retrieve_travel_guide_context" in tool_names
    assert "get_transport_context" in tool_names


def test_create_travel_butler_agent_filters_unmountable_tools(monkeypatch):
    from travel_planner_agent.agent_factory import create_travel_butler_agent

    captured = {}
    fake_model = object()
    good_tool = type("Tool", (), {"name": "get_weather_context"})()
    bad_tool = type("Tool", (), {"name": "broken_tool"})()
    events = []

    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.build_chat_model", lambda config: fake_model
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.load_12306_mcp_tools", lambda url: []
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.load_hotel_mcp_tools", lambda url: []
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.travel_butler_tools",
        lambda include_transport_fallback=True: [good_tool, bad_tool],
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.filter_mountable_tools",
        lambda model, tools, progress=None: ([good_tool], []),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.create_agent",
        lambda **kwargs: captured.update(kwargs) or type("Agent", (), {})(),
    )

    create_travel_butler_agent(
        ServiceConfig(llm_model="openai:gpt-4.1-mini"),
        progress=lambda stage, message: events.append((stage, message)),
    )

    assert captured["model"] is fake_model
    assert captured["tools"] == [good_tool]


def test_middleware_allows_ticket_and_price_evidence_calls():
    from travel_planner_agent.agent_factory import build_travel_butler_middleware

    assert build_travel_butler_middleware()[0].run_limit == 22


def test_plan_report_checkpointer_allows_plan_report_msgpack_deserialization(monkeypatch):
    captured = {}

    class FakeMemorySaver:
        def __init__(self, *, serde=None):
            captured["serde"] = serde

    class FakeSerializer:
        def __init__(self, *, allowed_msgpack_modules):
            captured["allowlist"] = allowed_msgpack_modules

    monkeypatch.setattr("travel_planner_agent.agent_factory.MemorySaver", FakeMemorySaver)
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.JsonPlusSerializer",
        FakeSerializer,
    )

    checkpointer = build_plan_report_checkpointer()

    assert isinstance(checkpointer, FakeMemorySaver)
    assert isinstance(captured["serde"], FakeSerializer)
    assert captured["allowlist"] == [("travel_planner_agent.schemas", "PlanReport")]


def test_create_travel_butler_agent_wires_langchain_agent(monkeypatch):
    captured = {}
    fake_model = object()
    fake_agent = object()

    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: fake_model)
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_travel_butler_middleware", lambda: ("limits",))
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.build_plan_report_checkpointer",
        lambda: "memory",
    )
    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", lambda url: [])

    def fake_create_agent(**kwargs):
        captured.update(kwargs)
        return fake_agent

    monkeypatch.setattr("travel_planner_agent.agent_factory.create_agent", fake_create_agent)

    agent = create_travel_butler_agent(ServiceConfig(llm_model="gpt-4.1-mini"))

    assert agent is fake_agent
    assert captured["model"] is fake_model
    tool_names = {tool.name for tool in captured["tools"]}
    assert {"get_weather_context", "get_transport_context", "search_baidu_places", "retrieve_travel_guide_context", "rank_accommodation_candidates"}.issubset(tool_names)
    assert "资深、务实、亲切的人文旅行规划师" in captured["system_prompt"]
    assert captured["middleware"] == ("limits",)
    assert captured["checkpointer"] == "memory"
    assert captured["response_format"] is PlanReport
    assert captured["name"] == "travel_butler_agent"


def test_create_travel_butler_agent_includes_loaded_12306_mcp_tools(monkeypatch):
    captured = {}
    remote_tool = type("Tool", (), {"name": "12306_query-tickets"})()
    fake_agent = type("Agent", (), {})()

    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_travel_butler_middleware", lambda: ())
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.build_plan_report_checkpointer",
        lambda: object(),
    )
    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", lambda url: [remote_tool])
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.filter_mountable_tools",
        lambda model, tools, progress=None: (tools, []),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.create_agent",
        lambda **kwargs: captured.update(kwargs) or fake_agent,
    )

    agent = create_travel_butler_agent(ServiceConfig(llm_model="gpt-4.1-mini"))

    assert remote_tool not in captured["tools"]
    tool_names = {tool.name for tool in captured["tools"]}
    assert "get_transport_context" not in tool_names
    assert {"get_weather_context", "search_baidu_places", "retrieve_travel_guide_context", "rank_accommodation_candidates"}.issubset(tool_names)
    assert agent.requires_live_transport_evidence is True


def test_create_travel_butler_agent_includes_local_fallback_tools_when_mcp_is_empty(monkeypatch):
    captured = {}

    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_travel_butler_middleware", lambda: ())
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.build_plan_report_checkpointer",
        lambda: object(),
    )
    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", lambda url: [])
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.create_agent",
        lambda **kwargs: captured.update(kwargs) or object(),
    )

    create_travel_butler_agent(ServiceConfig(llm_model="gpt-4.1-mini"))

    tool_names = {tool.name for tool in captured["tools"]}
    assert {"get_weather_context", "get_transport_context", "search_baidu_places", "retrieve_travel_guide_context", "rank_accommodation_candidates"}.issubset(tool_names)


class _FakeTool:
    def __init__(self, name):
        self.name = name


def test_create_agent_attaches_hotel_mcp_tools(monkeypatch):
    captured = {}
    fake_agent = type("Agent", (), {})()

    def fake_load_12306(url):
        return []

    def fake_load_hotel(url, *, mcp_key=None, deadline=None):
        captured["hotel_url"] = url
        captured["hotel_key"] = mcp_key
        captured["hotel_deadline"] = deadline
        return [_FakeTool("hotel_searchHotels"), _FakeTool("hotel_getHotelDetail")]

    def fake_create_agent(**kwargs):
        captured["tools"] = kwargs["tools"]
        captured["middleware"] = kwargs["middleware"]
        captured["system_prompt"] = kwargs["system_prompt"]
        return fake_agent

    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", fake_load_12306)
    monkeypatch.setattr("travel_planner_agent.agent_factory.load_hotel_mcp_tools", fake_load_hotel)
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.filter_mountable_tools",
        lambda model, tools, progress=None: (tools, []),
    )
    monkeypatch.setattr("travel_planner_agent.agent_factory.create_agent", fake_create_agent)
    monkeypatch.setattr("travel_planner_agent.agent_factory.mark_live_transport_required", lambda agent, required: None)

    create_travel_butler_agent(
        ServiceConfig(
            llm_model="openai:gpt-4.1-mini",
            mcp_hotel_url="http://127.0.0.1:9001/mcp",
            mcp_hotel_key="hotel-secret",
        )
    )

    tool_names = {tool.name for tool in captured["tools"]}
    assert captured["hotel_url"] == "http://127.0.0.1:9001/mcp"
    assert captured["hotel_key"] == "hotel-secret"
    assert captured["hotel_deadline"] is None
    assert {"hotel_searchHotels", "hotel_getHotelDetail"}.issubset(tool_names)
    assert "酒店名称、地点、理由" in captured["system_prompt"]
    assert fake_agent.requires_live_hotel_evidence is True


def test_create_agent_skips_hotel_loader_when_url_missing(monkeypatch):
    called = {"hotel": False}

    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", lambda url: [])
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.load_hotel_mcp_tools",
        lambda url, **kwargs: called.__setitem__("hotel", True) or [],
    )
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.create_agent", lambda **kwargs: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.mark_live_transport_required", lambda agent, required: None)

    create_travel_butler_agent(ServiceConfig(llm_model="openai:gpt-4.1-mini"))

    assert called["hotel"] is False


def test_load_12306_mcp_tools_uses_prefixed_http_12306_client(monkeypatch):
    captured = {}
    remote_tool = object()

    class FakeMCPClient:
        def __init__(self, connections, *, tool_name_prefix):
            captured["connections"] = connections
            captured["tool_name_prefix"] = tool_name_prefix

        async def get_tools(self, *, server_name):
            captured["server_name"] = server_name
            return [remote_tool]

    monkeypatch.setattr("travel_planner_agent.agent_factory.MultiServerMCPClient", FakeMCPClient)

    assert load_12306_mcp_tools("http://12306.example/mcp") == [remote_tool]
    assert captured == {
        "connections": {"12306": {"url": "http://12306.example/mcp", "transport": "http"}},
        "tool_name_prefix": True,
        "server_name": "12306",
    }


def test_load_12306_mcp_tools_returns_empty_for_remote_connection_failure(monkeypatch):
    class FailingMCPClient:
        def __init__(self, *args, **kwargs):
            pass

        async def get_tools(self, *, server_name):
            raise httpx.ConnectError("connection refused")

    monkeypatch.setattr("travel_planner_agent.agent_factory.MultiServerMCPClient", FailingMCPClient)

    assert load_12306_mcp_tools("http://12306.example/mcp") == []


def test_load_12306_mcp_tools_returns_promptly_when_loading_times_out(monkeypatch):
    async def slow_load_tools(url):
        await asyncio.sleep(10)
        return []

    monkeypatch.setattr(
        "travel_planner_agent.agent_factory._load_12306_mcp_tools", slow_load_tools
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.MCP_LOAD_TIMEOUT_SECONDS", 0.01
    )

    started_at = time.perf_counter()
    assert load_12306_mcp_tools("http://12306.example/mcp") == []
    assert time.perf_counter() - started_at < 0.5


def test_load_12306_mcp_tools_surfaces_programming_errors(monkeypatch):
    class BrokenMCPClient:
        def __init__(self, *args, **kwargs):
            pass

        async def get_tools(self, *, server_name):
            raise TypeError("unexpected library contract")

    monkeypatch.setattr("travel_planner_agent.agent_factory.MultiServerMCPClient", BrokenMCPClient)

    with pytest.raises(TypeError, match="unexpected library contract"):
        load_12306_mcp_tools("http://12306.example/mcp")


@pytest.mark.asyncio
async def test_load_12306_mcp_tools_rejects_running_event_loop_before_creating_coroutine():
    with pytest.raises(RuntimeError, match="running event loop"):
        load_12306_mcp_tools("http://12306.example/mcp")


def test_load_hotel_mcp_tools_uses_prefixed_http_hotel_client(monkeypatch):
    captured = {}
    remote_tool = object()

    class FakeMCPClient:
        def __init__(self, connections, *, tool_name_prefix):
            captured["connections"] = connections
            captured["tool_name_prefix"] = tool_name_prefix

        async def get_tools(self, *, server_name):
            captured["server_name"] = server_name
            return [remote_tool]

    monkeypatch.setattr("travel_planner_agent.agent_factory.MultiServerMCPClient", FakeMCPClient)

    assert load_hotel_mcp_tools("http://hotel.example/mcp") == [remote_tool]
    assert captured == {
        "connections": {"hotel": {"url": "http://hotel.example/mcp", "transport": "http"}},
        "tool_name_prefix": True,
        "server_name": "hotel",
    }


def test_load_hotel_mcp_tools_passes_bearer_key_header(monkeypatch):
    captured = {}
    remote_tool = object()

    class FakeMCPClient:
        def __init__(self, connections, *, tool_name_prefix):
            captured["connections"] = connections
            captured["tool_name_prefix"] = tool_name_prefix

        async def get_tools(self, *, server_name):
            captured["server_name"] = server_name
            return [remote_tool]

    monkeypatch.setattr("travel_planner_agent.agent_factory.MultiServerMCPClient", FakeMCPClient)

    assert load_hotel_mcp_tools("http://hotel.example/mcp", mcp_key="hotel-secret") == [remote_tool]
    assert captured == {
        "connections": {
            "hotel": {
                "url": "http://hotel.example/mcp",
                "transport": "http",
                "headers": {"Authorization": "Bearer hotel-secret"},
            }
        },
        "tool_name_prefix": True,
        "server_name": "hotel",
    }


def test_normalize_hotel_search_payload_uses_stable_rollinggo_place_values():
    payload = _normalize_hotel_tool_payload(
        "hotel_searchHotels",
        {
            "place": "杭州东站",
            "placeType": "火车站",
            "countryCode": "CN",
        },
    )

    assert payload == {
        "place": "Hangzhou East Railway Station",
        "placeType": "train_station",
        "countryCode": "CN",
    }


@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError("connection refused"),
        McpError(ErrorData(code=-32000, message="unavailable")),
        OSError("unavailable"),
    ],
)
def test_load_hotel_mcp_tools_returns_empty_for_connection_failure(monkeypatch, error):
    class FailingMCPClient:
        def __init__(self, *args, **kwargs):
            pass

        async def get_tools(self, *, server_name):
            raise error

    monkeypatch.setattr("travel_planner_agent.agent_factory.MultiServerMCPClient", FailingMCPClient)

    assert load_hotel_mcp_tools("http://hotel.example/mcp") == []


def test_load_hotel_mcp_tools_returns_empty_for_grouped_connection_failure(
    monkeypatch,
):
    class FailingMCPClient:
        def __init__(self, *args, **kwargs):
            pass

        async def get_tools(self, *, server_name):
            raise ExceptionGroup(
                "unhandled errors in a TaskGroup",
                [httpx.ConnectError("connection refused")],
            )

    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.MultiServerMCPClient",
        FailingMCPClient,
    )

    assert load_hotel_mcp_tools("http://hotel.example/mcp") == []


def test_load_hotel_mcp_tools_returns_promptly_when_loading_times_out(monkeypatch):
    async def slow_load_tools(url):
        await asyncio.sleep(10)
        return []

    monkeypatch.setattr(
        "travel_planner_agent.agent_factory._load_hotel_mcp_tools", slow_load_tools
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.MCP_LOAD_TIMEOUT_SECONDS", 0.01
    )

    started_at = time.perf_counter()
    assert load_hotel_mcp_tools("http://hotel.example/mcp") == []
    assert time.perf_counter() - started_at < 0.5


@pytest.mark.asyncio
async def test_load_hotel_mcp_tools_rejects_running_event_loop_before_creating_coroutine():
    with pytest.raises(RuntimeError, match="running event loop"):
        load_hotel_mcp_tools("http://hotel.example/mcp")


def test_build_chat_model_uses_configured_langchain_model(monkeypatch):
    captured = {}

    def fake_init_chat_model(model=None, **kwargs):
        captured["model"] = model
        captured["kwargs"] = kwargs
        return "model"

    monkeypatch.setattr("travel_planner_agent.agent_factory.init_chat_model", fake_init_chat_model)

    model = build_chat_model(
        ServiceConfig(
            llm_provider="openai",
            llm_model="gpt-4.1-mini",
            llm_url="https://llm.example/v1",
            llm_api_key="secret",
        )
    )

    assert model == "model"
    assert captured["model"] == "gpt-4.1-mini"
    assert captured["kwargs"]["model_provider"] == "openai"
    assert captured["kwargs"]["base_url"] == "https://llm.example/v1"
    assert captured["kwargs"]["api_key"] == "secret"


def test_build_chat_model_passes_request_timeout(monkeypatch):
    captured = {}

    def fake_init_chat_model(model=None, **kwargs):
        captured["model"] = model
        captured["kwargs"] = kwargs
        return "model"

    monkeypatch.setattr("travel_planner_agent.agent_factory.init_chat_model", fake_init_chat_model)

    model = build_chat_model(
        ServiceConfig(
            llm_provider="openai",
            llm_model="gpt-4.1-mini",
            llm_url="https://llm.example/v1",
            llm_api_key="secret",
        ),
        timeout=25,
    )

    assert model == "model"
    assert captured["kwargs"]["timeout"] == 25


def test_build_chat_model_splits_provider_prefixed_model(monkeypatch):
    captured = {}

    def fake_init_chat_model(model=None, **kwargs):
        captured["model"] = model
        captured["kwargs"] = kwargs
        return "model"

    monkeypatch.setattr("travel_planner_agent.agent_factory.init_chat_model", fake_init_chat_model)

    model = build_chat_model(
        ServiceConfig(
            llm_model="openai:zai-org/GLM-5.2",
            llm_url="https://api.siliconflow.cn/v1",
            llm_api_key="secret",
        )
    )

    assert model == "model"
    assert captured["model"] == "zai-org/GLM-5.2"
    assert captured["kwargs"]["model_provider"] == "openai"
    assert captured["kwargs"]["base_url"] == "https://api.siliconflow.cn/v1"
    assert captured["kwargs"]["api_key"] == "secret"


def test_build_chat_model_disables_kimi_thinking_for_tool_choice_compatibility(monkeypatch):
    captured = {}

    def fake_init_chat_model(model=None, **kwargs):
        captured["model"] = model
        captured["kwargs"] = kwargs
        return "model"

    monkeypatch.setattr("travel_planner_agent.agent_factory.init_chat_model", fake_init_chat_model)

    model = build_chat_model(
        ServiceConfig(
            llm_model="openai:kimi-k2.6",
            llm_url="https://api.moonshot.cn/v1",
            llm_api_key="secret",
        )
    )

    assert model == "model"
    assert captured["model"] == "kimi-k2.6"
    assert captured["kwargs"]["extra_body"] == {"thinking": {"type": "disabled"}}
