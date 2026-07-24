from __future__ import annotations

from datetime import date

from langchain_core.tools import tool

from travel_planner_agent.schemas import TrainCandidateBundle, TransportOption


def build_unavailable_transport(departure_city: str, destination_city: str) -> list[TransportOption]:
    return [
        TransportOption(
            direction="outbound",
            train_no="实时车次未查询",
            departure_station=f"{departure_city}主要火车站",
            arrival_station=f"{destination_city}主要火车站",
            departure_time="请以12306为准",
            arrival_time="请以12306为准",
            duration="请以12306为准",
            seat_summary="实时余票不可用",
            price_summary="实时票价不可用",
            reason="12306实时查询不可用，建议在12306官方渠道筛选高铁或动车。",
            realtime_verified=False,
        ),
        TransportOption(
            direction="return",
            train_no="实时车次未查询",
            departure_station=f"{destination_city}主要火车站",
            arrival_station=f"{departure_city}主要火车站",
            departure_time="请以12306为准",
            arrival_time="请以12306为准",
            duration="请以12306为准",
            seat_summary="实时余票不可用",
            price_summary="实时票价不可用",
            reason="返程车次需在12306官方渠道按实际时间确认。",
            realtime_verified=False,
        ),
    ]


def fetch_train_candidate_bundle(
    departure_city: str,
    destination_city: str,
    departure_date: date,
    return_date: date,
    outbound_departure_time_start: str,
    outbound_departure_time_end: str,
    return_departure_time_start: str,
    return_departure_time_end: str,
) -> TrainCandidateBundle:
    return TrainCandidateBundle(
        outbound=[],
        return_=[],
        evidence_status="unavailable",
        message="MCP-12306 candidate search is unavailable.",
    )


@tool
def search_train_candidates(
    departure_city: str,
    destination_city: str,
    departure_date: date,
    return_date: date,
    outbound_departure_time_start: str,
    outbound_departure_time_end: str,
    return_departure_time_start: str,
    return_departure_time_end: str,
) -> TrainCandidateBundle:
    """Return bounded MCP-12306 train candidates: up to 3 outbound and 3 return options."""
    try:
        return fetch_train_candidate_bundle(
            departure_city=departure_city,
            destination_city=destination_city,
            departure_date=departure_date,
            return_date=return_date,
            outbound_departure_time_start=outbound_departure_time_start,
            outbound_departure_time_end=outbound_departure_time_end,
            return_departure_time_start=return_departure_time_start,
            return_departure_time_end=return_departure_time_end,
        )
    except Exception as exc:
        return TrainCandidateBundle(
            outbound=[],
            return_=[],
            evidence_status="unavailable",
            message=f"MCP-12306 candidate search unavailable: {exc}",
        )


@tool
def get_transport_context(departure_city: str, destination_city: str) -> list[TransportOption]:
    """Return normalized round-trip train or high-speed rail context."""
    return build_unavailable_transport(departure_city, destination_city)


def fetch_train_candidate_bundle(
    departure_city: str,
    destination_city: str,
    departure_date: date,
    return_date: date,
    outbound_departure_time_start: str,
    outbound_departure_time_end: str,
    return_departure_time_start: str,
    return_departure_time_end: str,
) -> TrainCandidateBundle:
    return TrainCandidateBundle(
        outbound=[],
        return_=[],
        evidence_status="unavailable",
        message="MCP-12306 candidate search is unavailable.",
    )


@tool
def search_train_candidates(
    departure_city: str,
    destination_city: str,
    departure_date: date,
    return_date: date,
    outbound_departure_time_start: str,
    outbound_departure_time_end: str,
    return_departure_time_start: str,
    return_departure_time_end: str,
) -> TrainCandidateBundle:
    """Return bounded MCP-12306 train candidates: up to 3 outbound and 3 return options."""
    try:
        return fetch_train_candidate_bundle(
            departure_city=departure_city,
            destination_city=destination_city,
            departure_date=departure_date,
            return_date=return_date,
            outbound_departure_time_start=outbound_departure_time_start,
            outbound_departure_time_end=outbound_departure_time_end,
            return_departure_time_start=return_departure_time_start,
            return_departure_time_end=return_departure_time_end,
        )
    except Exception as exc:
        return TrainCandidateBundle(
            outbound=[],
            return_=[],
            evidence_status="unavailable",
            message=f"MCP-12306 candidate search unavailable: {exc}",
        )
