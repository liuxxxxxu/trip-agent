from __future__ import annotations

from langchain_core.tools import tool

from travel_planner_agent.schemas import TransportOption


def build_unavailable_transport(departure_city: str, destination_city: str) -> list[TransportOption]:
    return [
        TransportOption(
            direction="outbound",
            train_no="未取得实时车次",
            departure_station=f"{departure_city}主要火车站",
            arrival_station=f"{destination_city}主要火车站",
            departure_time="请以12306为准",
            arrival_time="请以12306为准",
            duration="请以12306为准",
            seat_summary="实时余票不可用",
            price_summary="实时票价不可用",
            reason="12306实时查询不可用，请在12306官方渠道按出发时间窗口筛选高铁或动车。",
            realtime_verified=False,
        ),
        TransportOption(
            direction="return",
            train_no="未取得实时车次",
            departure_station=f"{destination_city}主要火车站",
            arrival_station=f"{departure_city}主要火车站",
            departure_time="请以12306为准",
            arrival_time="请以12306为准",
            duration="请以12306为准",
            seat_summary="实时余票不可用",
            price_summary="实时票价不可用",
            reason="返程车次需要在12306官方渠道按返程时间窗口确认。",
            realtime_verified=False,
        ),
    ]


@tool
def get_transport_context(departure_city: str, destination_city: str) -> list[TransportOption]:
    """Return normalized round-trip train or high-speed rail context."""
    return build_unavailable_transport(departure_city, destination_city)
