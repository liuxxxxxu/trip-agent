from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Callable
from typing import Any

from travel_planner_agent.agent_factory import _load_12306_mcp_tools
from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.deadline import (
    GenerationDeadline,
    GenerationDeadlineExceededError,
)
from travel_planner_agent.schemas import PlanRequest, TransportOption

logger = logging.getLogger(__name__)

MCP_LOAD_TIMEOUT_SECONDS = 8
MCP_TOOL_TIMEOUT_SECONDS = 20
TRANSPORT_QUERY_CANDIDATES_PER_DIRECTION = 10
TRANSPORT_RETURN_CANDIDATES_PER_DIRECTION = 3


async def _call_mcp_tool(
    tool: object,
    payload: dict[str, object],
    *,
    deadline: GenerationDeadline | None = None,
    phase: str = "live transport query",
) -> object:
    timeout = (
        deadline.capped_timeout(MCP_TOOL_TIMEOUT_SECONDS, phase)
        if deadline is not None
        else MCP_TOOL_TIMEOUT_SECONDS
    )
    try:
        return await asyncio.wait_for(tool.ainvoke(payload), timeout=timeout)
    except TimeoutError:
        if deadline is not None:
            deadline.require_remaining(phase)
        raise

NO_SEAT_TEXT = {"", "无", "--"}


def _mcp_text_payload(result: object) -> dict[str, Any] | None:
    if not isinstance(result, list) or not result:
        return None
    first = result[0]
    if not isinstance(first, dict):
        return None
    text = first.get("text")
    if not isinstance(text, str):
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _has_available_seat(train: dict[str, Any]) -> bool:
    seats = train.get("seats")
    if not isinstance(seats, dict):
        return False
    return any(str(value).strip() not in NO_SEAT_TEXT for value in seats.values())


def _duration_minutes(duration: str) -> int:
    hours, _, minutes = duration.partition(":")
    if hours.isdigit() and minutes.isdigit():
        return int(hours) * 60 + int(minutes)
    return 24 * 60


def _window_distance(start_time: str, start: str, end: str) -> int:
    if start <= start_time <= end:
        return 0
    hour, minute = (int(part) for part in start_time.split(":", 1))
    value = hour * 60 + minute
    start_hour, start_minute = (int(part) for part in start.split(":", 1))
    end_hour, end_minute = (int(part) for part in end.split(":", 1))
    return min(abs(value - (start_hour * 60 + start_minute)), abs(value - (end_hour * 60 + end_minute)))


def _select_trains(
    trains: list[dict[str, Any]],
    *,
    window_start: str,
    window_end: str,
) -> list[tuple[dict[str, Any], bool]]:
    valid_candidates = [
        train
        for train in trains
        if isinstance(train.get("train_no"), str)
        and isinstance(train.get("start_time"), str)
        and isinstance(train.get("arrive_time"), str)
        and isinstance(train.get("duration"), str)
    ]
    ranked = sorted(
        valid_candidates,
        key=lambda train: (
            _window_distance(str(train["start_time"]), window_start, window_end),
            0 if str(train["train_no"]).startswith(("G", "D", "C")) else 1,
            _duration_minutes(str(train["duration"])),
        ),
    )
    query_candidates = ranked[:TRANSPORT_QUERY_CANDIDATES_PER_DIRECTION]
    available = [train for train in query_candidates if _has_available_seat(train)]
    no_ticket = [train for train in query_candidates if not _has_available_seat(train)]
    selected = [
        *available[:TRANSPORT_RETURN_CANDIDATES_PER_DIRECTION],
        *no_ticket[
            : max(0, TRANSPORT_RETURN_CANDIDATES_PER_DIRECTION - len(available))
        ],
    ]
    return [
        (train, not (window_start <= str(train["start_time"]) <= window_end))
        for train in selected
    ]


def _seat_summary(seats: object) -> str:
    if not isinstance(seats, dict) or not seats:
        return "余票信息可用，席别详情请以12306为准"
    available = [
        f"{seat}: {count}"
        for seat, count in seats.items()
        if str(count).strip() not in NO_SEAT_TEXT
    ]
    return "；".join(available[:4]) or "当前席别暂无可售余票"


def _price_summary(price_payload: dict[str, Any] | None, train_code: str) -> str:
    rows = price_payload.get("data") if isinstance(price_payload, dict) else None
    if not isinstance(rows, list):
        return "实时票价未返回，请以12306为准"
    for row in rows:
        if not isinstance(row, dict) or row.get("train_code") != train_code:
            continue
        prices = row.get("prices")
        if isinstance(prices, dict) and prices:
            return "；".join(f"{seat}: {price}元" for seat, price in list(prices.items())[:3])
    return "实时票价未返回，请以12306为准"


def _has_price_for_train(price_payload: dict[str, Any] | None, train_code: str) -> bool:
    rows = price_payload.get("data") if isinstance(price_payload, dict) else None
    if not isinstance(rows, list):
        return False
    for row in rows:
        if not isinstance(row, dict) or row.get("train_code") != train_code:
            continue
        prices = row.get("prices")
        return isinstance(prices, dict) and any(
            _is_actual_price_value(value) for value in prices.values()
        )
    return False


def _is_actual_price_value(value: object) -> bool:
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, (int, float)):
        return value > 0
    if isinstance(value, str):
        return bool(re.search(r"\d", value.strip()))
    return False


async def _fetch_direction(
    tools: dict[str, object],
    *,
    direction: str,
    from_city: str,
    to_city: str,
    travel_date: str,
    window_start: str,
    window_end: str,
    deadline: GenerationDeadline | None = None,
) -> list[TransportOption]:
    ticket_tool = tools.get("12306_query-tickets")
    price_tool = tools.get("12306_query-ticket-price")
    if ticket_tool is None or price_tool is None:
        return []
    ticket_result = await _call_mcp_tool(
        ticket_tool,
        {"from_station": from_city, "to_station": to_city, "train_date": travel_date},
        deadline=deadline,
        phase=f"{direction} live transport ticket query",
    )
    ticket_payload = _mcp_text_payload(ticket_result)
    trains = ticket_payload.get("trains") if isinstance(ticket_payload, dict) else None
    if not isinstance(trains, list):
        return []

    options = []
    for train, outside_window in _select_trains(
        trains,
        window_start=window_start,
        window_end=window_end,
    ):
        train_code = str(train["train_no"])
        ticket_from_station = str(train.get("from_station") or from_city)
        ticket_to_station = str(train.get("to_station") or to_city)
        price_payload = _mcp_text_payload(
            await _call_mcp_tool(
                price_tool,
                {
                    "from_station": ticket_from_station,
                    "to_station": ticket_to_station,
                    "train_date": travel_date,
                    "train_code": train_code,
                },
                deadline=deadline,
                phase=f"{direction} live transport price query",
            )
        )
        has_price = _has_price_for_train(price_payload, train_code)
        options.append(
            TransportOption(
                direction=direction,
                train_no=train_code,
                departure_station=ticket_from_station,
                arrival_station=ticket_to_station,
                departure_time=str(train["start_time"]),
                arrival_time=str(train["arrive_time"]),
                duration=str(train["duration"]),
                seat_summary=_seat_summary(train.get("seats")),
                price_summary=_price_summary(price_payload, train_code),
                reason=(
                    f"12306实时返回车次，出发时间{train['start_time']}"
                    f"{'为时段外备选，' if outside_window else '在请求窗口内，'}"
                    "按可售席别、车次类型和耗时排序。"
                ),
                realtime_verified=has_price,
                outside_requested_time_window=outside_window,
            )
        )
    return options


async def _fetch_live_transport_options_async(
    request: PlanRequest,
    config: ServiceConfig,
    deadline: GenerationDeadline | None = None,
) -> list[TransportOption]:
    load_timeout = (
        deadline.capped_timeout(MCP_LOAD_TIMEOUT_SECONDS, "live transport tool loading")
        if deadline is not None
        else MCP_LOAD_TIMEOUT_SECONDS
    )
    tools = {
        tool.name: tool
        for tool in await asyncio.wait_for(
            _load_12306_mcp_tools(config.mcp_12306_url),
            timeout=load_timeout,
        )
        if isinstance(getattr(tool, "name", None), str)
    }
    outbound_task = asyncio.create_task(
        _fetch_direction(
            tools,
            direction="outbound",
            from_city=request.departure_city,
            to_city=request.destination_city,
            travel_date=request.departure_date.isoformat(),
            window_start=request.outbound_departure_time_start,
            window_end=request.outbound_departure_time_end,
            deadline=deadline,
        )
    )
    returning_task = asyncio.create_task(
        _fetch_direction(
            tools,
            direction="return",
            from_city=request.destination_city,
            to_city=request.departure_city,
            travel_date=request.return_date.isoformat(),
            window_start=request.return_departure_time_start,
            window_end=request.return_departure_time_end,
            deadline=deadline,
        )
    )
    outbound, returning = await asyncio.gather(outbound_task, returning_task)
    return outbound + returning


async def fetch_live_transport_options_async(
    request: PlanRequest,
    config: ServiceConfig,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
) -> list[TransportOption]:
    if progress is not None:
        progress("transport", "Querying live 12306 ticket and fare candidates.")
    logger.info(
        "live transport prefetch started departure_city=%s destination_city=%s departure_date=%s return_date=%s",
        request.departure_city,
        request.destination_city,
        request.departure_date,
        request.return_date,
    )
    try:
        options = await _fetch_live_transport_options_async(
            request,
            config,
            deadline=deadline,
        )
        logger.info(
            "live transport prefetch completed departure_city=%s destination_city=%s verified_count=%d",
            request.departure_city,
            request.destination_city,
            sum(1 for option in options if option.realtime_verified),
        )
        return options
    except GenerationDeadlineExceededError:
        raise
    except TimeoutError:
        if deadline is not None:
            deadline.require_remaining("live transport prefetch")
        logger.warning(
            "live transport prefetch timed out departure_city=%s destination_city=%s",
            request.departure_city,
            request.destination_city,
        )
        if progress is not None:
            progress("transport", "Live 12306 transport query unavailable: timed out")
        return []
    except Exception as exc:
        logger.warning(
            "live transport prefetch failed departure_city=%s destination_city=%s error=%s",
            request.departure_city,
            request.destination_city,
            exc,
        )
        if progress is not None:
            progress("transport", f"Live 12306 transport query unavailable: {exc}")
        return []


def fetch_live_transport_options(
    request: PlanRequest,
    config: ServiceConfig,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
) -> list[TransportOption]:
    return asyncio.run(
        fetch_live_transport_options_async(
            request,
            config,
            progress=progress,
            deadline=deadline,
        )
    )


def format_transport_evidence_context(options: list[TransportOption]) -> str:
    verified = [option for option in options if option.realtime_verified]
    if not verified:
        return "No live 12306 train options were verified."
    return "\n".join(
        (
            f"{option.direction} {option.train_no} "
            f"{option.departure_station}->{option.arrival_station} "
            f"{option.departure_time}-{option.arrival_time} "
            f"duration {option.duration}; seats {option.seat_summary}; price {option.price_summary}"
        )
        for option in verified[:6]
    )
