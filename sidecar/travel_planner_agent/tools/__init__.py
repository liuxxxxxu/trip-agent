from __future__ import annotations

from langchain_core.tools import BaseTool

from travel_planner_agent.rag.travel_guide import retrieve_travel_guide_context
from travel_planner_agent.tools.accommodation import rank_accommodation_candidates
from travel_planner_agent.tools.hotels import search_hotel_candidates
from travel_planner_agent.tools.maps import search_baidu_places
from travel_planner_agent.tools.trains import get_transport_context
from travel_planner_agent.tools.weather import get_weather_context


def travel_butler_tools(*, include_transport_fallback: bool = True) -> list[BaseTool]:
    tools = [
        get_weather_context,
        search_baidu_places,
        retrieve_travel_guide_context,
        rank_accommodation_candidates,
        search_hotel_candidates,
    ]
    if include_transport_fallback:
        tools.insert(1, get_transport_context)
    return tools
