from pathlib import Path

import httpx
import pytest
from mcp.shared.exceptions import McpError
from mcp.types import ErrorData

from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.agent_factory import (
    TRAVEL_BUTLER_SYSTEM_PROMPT,
    build_chat_model,
    build_plan_report_checkpointer,
    create_travel_butler_agent,
    load_12306_mcp_tools,
    load_hotel_mcp_tools,
)
from travel_planner_agent.schemas import PlanReport


def test_system_prompt_prioritizes_structured_plan_report_over_markdown_layout():
    assert "完整且可校验的 PlanReport" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "如实设置 `realtime_verified`" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "至少尝试一次可用工具调用" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "收集支持性依据" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "天气、交通、地图或景点以及旅行指南" not in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "工具不可用时" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "诚实、可执行的降级建议" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "Markdown 语法" not in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "强制使用表格" not in TRAVEL_BUTLER_SYSTEM_PROMPT


def test_system_prompt_requires_controlled_train_candidate_evidence():
    assert "search_train_candidates" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "12306_query-tickets" not in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "12306_query-ticket-price" not in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "时段外备选" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "每程最多 3 个" in TRAVEL_BUTLER_SYSTEM_PROMPT


def test_system_prompt_requires_controlled_hotel_candidate_evidence():
    assert "search_hotel_candidates" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "hotel_searchHotels" not in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "hotel_getHotelDetail" not in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "搜索或详情数据才能支持 `realtime_verified=true`" not in TRAVEL_BUTLER_SYSTEM_PROMPT


def test_system_prompt_requests_six_hotel_recommendations():
    assert "6 组" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "补足到 6 组" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "最多 3 个预算" not in TRAVEL_BUTLER_SYSTEM_PROMPT


def test_system_prompt_source_names_controlled_tools_directly():
    source = Path(__file__).parents[1] / "travel_planner_agent" / "agent_factory.py"
    text = source.read_text(encoding="utf-8")

    assert ".replace(" not in text
    assert "12306_query-tickets" not in text
    assert "12306_query-ticket-price" not in text
    assert "hotel_searchHotels" not in text
    assert "hotel_getHotelDetail" not in text


def test_system_prompt_derives_hotel_stay_nights_from_request_dates():
    assert "`search_hotel_candidates`" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "`destination_city`" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "`check_in_date`" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "`stay_nights`" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "`max(1, (return_date - departure_date).days)`" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "目的地或用户指定住宿区域" not in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "行程天数减一且至少为 1 晚" not in TRAVEL_BUTLER_SYSTEM_PROMPT


def test_middleware_allows_ticket_and_price_evidence_calls():
    from travel_planner_agent.agent_factory import build_travel_butler_middleware

    assert build_travel_butler_middleware()[0].run_limit == 22


def test_plan_report_checkpointer_allows_plan_report_msgpack_deserialization(monkeypatch):
    captured = {}

    class FakeMemorySaver:
        def with_allowlist(self, allowlist):
            captured["allowlist"] = allowlist
            return "checkpointer"

    monkeypatch.setattr("travel_planner_agent.agent_factory.MemorySaver", FakeMemorySaver)

    assert build_plan_report_checkpointer() == "checkpointer"
    assert captured["allowlist"] == [PlanReport]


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
    assert {
        "get_weather_context",
        "search_train_candidates",
        "search_hotel_candidates",
        "search_baidu_places",
        "retrieve_travel_guide_context",
    } == tool_names
    assert "资深、务实且亲切的人文旅行规划师" in captured["system_prompt"]
    assert captured["middleware"] == ("limits",)
    assert captured["checkpointer"] == "memory"
    assert captured["response_format"] is None
    assert captured["name"] == "travel_butler_agent"


def test_create_travel_butler_agent_does_not_load_12306_mcp_tools_for_model(monkeypatch):
    captured = {}
    fake_agent = type("Agent", (), {})()

    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_travel_butler_middleware", lambda: ())
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.build_plan_report_checkpointer",
        lambda: object(),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.load_12306_mcp_tools",
        lambda url: pytest.fail("raw 12306 MCP tools must not be model-facing"),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.create_agent",
        lambda **kwargs: captured.update(kwargs) or fake_agent,
    )

    agent = create_travel_butler_agent(ServiceConfig(llm_model="gpt-4.1-mini"))

    assert "12306_query-tickets" not in {tool.name for tool in captured["tools"]}
    assert agent.requires_live_transport_evidence is True


def test_create_travel_butler_agent_owns_controlled_tools(monkeypatch):
    captured = {}

    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_travel_butler_middleware", lambda: ())
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.build_plan_report_checkpointer",
        lambda: object(),
    )
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.create_agent",
        lambda **kwargs: captured.update(kwargs) or object(),
    )

    create_travel_butler_agent(ServiceConfig(llm_model="openai:gpt-4.1-mini"))

    tool_names = {tool.name for tool in captured["tools"]}
    assert {"get_weather_context", "search_train_candidates", "search_hotel_candidates", "search_baidu_places", "retrieve_travel_guide_context"} <= tool_names
    assert "12306_query-tickets" not in tool_names
    assert "hotel_searchHotels" not in tool_names
    assert captured["response_format"] is None


class _FakeTool:
    def __init__(self, name):
        self.name = name


def test_create_agent_does_not_load_hotel_mcp_tools_for_model(monkeypatch):
    captured = {}
    fake_agent = type("Agent", (), {})()

    def fake_load_hotel(url):
        pytest.fail("raw hotel MCP tools must not be model-facing")

    def fake_create_agent(**kwargs):
        captured["tools"] = kwargs["tools"]
        captured["middleware"] = kwargs["middleware"]
        captured["system_prompt"] = kwargs["system_prompt"]
        return fake_agent

    monkeypatch.setattr("travel_planner_agent.agent_factory.load_hotel_mcp_tools", fake_load_hotel)
    monkeypatch.setattr("travel_planner_agent.agent_factory.build_chat_model", lambda config: object())
    monkeypatch.setattr("travel_planner_agent.agent_factory.create_agent", fake_create_agent)
    monkeypatch.setattr("travel_planner_agent.agent_factory.mark_live_transport_required", lambda agent, required: None)

    create_travel_butler_agent(
        ServiceConfig(
            llm_model="openai:gpt-4.1-mini",
            mcp_hotel_url="http://127.0.0.1:9001/mcp",
        )
    )

    tool_names = {tool.name for tool in captured["tools"]}
    assert "search_hotel_candidates" in tool_names
    assert "hotel_searchHotels" not in tool_names
    assert "search_hotel_candidates" in captured["system_prompt"]
    assert fake_agent.requires_live_hotel_evidence is True


def test_create_agent_skips_hotel_loader_when_url_missing(monkeypatch):
    called = {"hotel": False}

    monkeypatch.setattr("travel_planner_agent.agent_factory.load_12306_mcp_tools", lambda url: [])
    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.load_hotel_mcp_tools",
        lambda url: called.__setitem__("hotel", True) or [],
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


def test_build_chat_model_leaves_other_openai_compatible_models_unchanged(monkeypatch):
    captured = {}

    def fake_init_chat_model(model=None, **kwargs):
        captured["kwargs"] = kwargs
        return "model"

    monkeypatch.setattr("travel_planner_agent.agent_factory.init_chat_model", fake_init_chat_model)

    build_chat_model(
        ServiceConfig(
            llm_model="openai:zai-org/GLM-5.2",
            llm_url="https://api.siliconflow.cn/v1",
            llm_api_key="secret",
        )
    )

    assert "extra_body" not in captured["kwargs"]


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
