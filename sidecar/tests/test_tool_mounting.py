from travel_planner_agent.tool_mounting import filter_mountable_tools


class FakeTool:
    def __init__(self, name):
        self.name = name


def test_filter_mountable_tools_keeps_tools_that_langchain_accepts():
    calls = []

    def fake_create_agent(**kwargs):
        calls.append(kwargs["tools"][0].name)
        return object()

    kept, results = filter_mountable_tools(
        object(),
        [FakeTool("get_weather_context"), FakeTool("search_baidu_places")],
        create_agent_fn=fake_create_agent,
    )

    assert [tool.name for tool in kept] == ["get_weather_context", "search_baidu_places"]
    assert [(result.name, result.available) for result in results] == [
        ("get_weather_context", True),
        ("search_baidu_places", True),
    ]
    assert calls == ["get_weather_context", "search_baidu_places"]


def test_filter_mountable_tools_excludes_tools_that_cannot_mount_and_reports_progress():
    events = []

    def fake_create_agent(**kwargs):
        if kwargs["tools"][0].name == "broken_tool":
            raise ValueError("schema rejected")
        return object()

    kept, results = filter_mountable_tools(
        object(),
        [FakeTool("get_weather_context"), FakeTool("broken_tool")],
        create_agent_fn=fake_create_agent,
        progress=lambda stage, message: events.append((stage, message)),
    )

    assert [tool.name for tool in kept] == ["get_weather_context"]
    assert [(result.name, result.available) for result in results] == [
        ("get_weather_context", True),
        ("broken_tool", False),
    ]
    assert any(
        stage == "tool_validation" and "broken_tool unavailable" in message
        for stage, message in events
    )
