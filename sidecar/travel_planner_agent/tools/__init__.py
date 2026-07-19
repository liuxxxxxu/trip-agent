from __future__ import annotations

from langchain_core.tools import BaseTool

from travel_planner_agent.rag.travel_guide import retrieve_travel_guide_context
from travel_planner_agent.tools.accommodation import rank_accommodation_candidates
from travel_planner_agent.tools.maps import search_baidu_places
from travel_planner_agent.tools.trains import get_transport_context
from travel_planner_agent.tools.weather import get_weather_context


def travel_butler_tools() -> list[BaseTool]:
    return [
        get_weather_context,
        get_transport_context,
        search_baidu_places,
        retrieve_travel_guide_context,
        rank_accommodation_candidates,
    ]
