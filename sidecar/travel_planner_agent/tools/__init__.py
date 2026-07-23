from __future__ import annotations

from langchain_core.tools import BaseTool

from travel_planner_agent.rag.travel_guide import retrieve_travel_guide_context
from travel_planner_agent.tools.accommodation import rank_accommodation_candidates
from travel_planner_agent.tools.hotels import search_hotel_candidates
from travel_planner_agent.tools.maps import search_baidu_places
from travel_planner_agent.tools.trains import search_train_candidates
from travel_planner_agent.tools.weather import get_weather_context


def travel_butler_tools() -> list[BaseTool]:
    return [
        get_weather_context,
        search_train_candidates,
        search_hotel_candidates,
        retrieve_travel_guide_context,
        search_baidu_places,
        rank_accommodation_candidates,
    ]
