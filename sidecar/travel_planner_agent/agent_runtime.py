from __future__ import annotations

import asyncio
import json
import logging
import queue
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from uuid import uuid4

from pydantic import ValidationError

from travel_planner_agent.schemas import PlanReport, PlanRequest, WeatherSection
from travel_planner_agent.deadline import (
    GenerationDeadline,
    GenerationDeadlineExceededError,
)
from travel_planner_agent.tools.accommodation import (
    downgrade_to_accommodation_guidance,
    is_generic_accommodation_name,
)

logger = logging.getLogger(__name__)
_PROMPT_DEBUG_LINE_LIMIT = 280

REQUIRED_TOOL_NAMES = {
    "weather": {"get_weather_context"},
    "transport": {"12306_query-tickets", "get_transport_context"},
    "map_or_attraction": {"search_baidu_places"},
    "rag": {"retrieve_travel_guide_context"},
}

AGENT_INVOCATION_TIMEOUT_SECONDS = 600

_LIVE_TRANSPORT_AGENT_IDS: set[int] = set()
_LIVE_HOTEL_AGENT_IDS: set[int] = set()


class _AgentInvocationTimeoutError(TimeoutError):
    pass


def mark_live_transport_required(agent: object, required: bool) -> None:
    agent_id = id(agent)
    try:
        setattr(agent, "requires_live_transport_evidence", required)
    except AttributeError:
        if required:
            _LIVE_TRANSPORT_AGENT_IDS.add(agent_id)
        else:
            _LIVE_TRANSPORT_AGENT_IDS.discard(agent_id)
    else:
        _LIVE_TRANSPORT_AGENT_IDS.discard(agent_id)


def agent_requires_live_transport(agent: object) -> bool:
    return bool(
        getattr(agent, "requires_live_transport_evidence", False)
        or id(agent) in _LIVE_TRANSPORT_AGENT_IDS
    )


def mark_live_hotel_required(agent: object, required: bool) -> None:
    agent_id = id(agent)
    try:
        setattr(agent, "requires_live_hotel_evidence", required)
    except AttributeError:
        if required:
            _LIVE_HOTEL_AGENT_IDS.add(agent_id)
        else:
            _LIVE_HOTEL_AGENT_IDS.discard(agent_id)
    else:
        _LIVE_HOTEL_AGENT_IDS.discard(agent_id)


def agent_requires_live_hotel(agent: object) -> bool:
    return bool(
        getattr(agent, "requires_live_hotel_evidence", False)
        or id(agent) in _LIVE_HOTEL_AGENT_IDS
    )


@dataclass(frozen=True)
class ToolCallEvidence:
    name: str
    call_id: str
    args: dict[str, object]
    message_index: int


@dataclass(frozen=True)
class ToolResultEvidence:
    name: str | None
    call_id: str
    successful: bool
    payload: object
    message_index: int


@dataclass(frozen=True)
class EvidenceBundle:
    live_transport: list[object] | None = None
    weather: WeatherSection | None = None
    live_hotels: list[object] | None = None
    baidu_hotel_context: str = ""
    lodging_guide_context: str = ""


PrefetchedEvidence = EvidenceBundle


def build_agent_user_message(
    request: PlanRequest, evidence_context: str = ""
) -> str:
    preferences = ", ".join(request.preference_tags) if request.preference_tags else "none"
    freeform = request.freeform_requirements.strip() or "none"
    lines = [
        "Generate a one-shot structured travel plan for this PlanRequest.",
        f"departure_city: {request.departure_city}",
        f"destination_city: {request.destination_city}",
        f"departure_date: {request.departure_date}",
        f"return_date: {request.return_date}",
        f"outbound_departure_time_start: {request.outbound_departure_time_start}",
        f"outbound_departure_time_end: {request.outbound_departure_time_end}",
        f"return_departure_time_start: {request.return_departure_time_start}",
        f"return_departure_time_end: {request.return_departure_time_end}",
        f"budget_min: {request.budget_min}",
        f"budget_max: {request.budget_max}",
        f"preference_tags: {preferences}",
        f"freeform_requirements: {freeform}",
    ]
    if evidence_context.strip():
        lines.extend(["", "Verified evidence context:", evidence_context.strip()])
    return "\n".join(lines)


def _log_first_generation_prompt(
    thread_id: str,
    request: PlanRequest,
    message: str,
    evidence_context: str,
) -> None:
    logger.info(
        "first_generation prompt summary thread_id=%s chars=%d lines=%d request=%s evidence_chars=%d evidence_lines=%d",
        thread_id,
        len(message),
        message.count("\n") + 1,
        f"{request.departure_city}->{request.destination_city} {request.departure_date}~{request.return_date}",
        len(evidence_context),
        evidence_context.count("\n") + (1 if evidence_context.strip() else 0),
    )
    logger.info(
        "first_generation prompt redacted thread_id=%s\n%s",
        thread_id,
        _redact_prompt(message),
    )


def _redact_prompt(message: str) -> str:
    redacted_lines: list[str] = []
    for index, line in enumerate(message.splitlines(), start=1):
        redacted_lines.append(f"{index:02d} {_redact_prompt_line(line)}")
    return "\n".join(redacted_lines)


def _redact_prompt_line(line: str) -> str:
    text = line.rstrip()
    if not text:
        return ""
    text = re.sub(r"https?://\S+", "<URL>", text)
    text = re.sub(r"\b[A-Za-z0-9]{24,}\b", "<TOKEN>", text)
    text = re.sub(r"(?i)\b(authorization|api[_-]?key|bearer)\b[:=]\s*\S+", r"\1=<REDACTED>", text)
    if len(text) > _PROMPT_DEBUG_LINE_LIMIT:
        head = text[:160].rstrip()
        tail = text[-80:].lstrip()
        text = f"{head} ... {tail}"
    return text


def extract_plan_report(agent_output: object) -> PlanReport:
    if isinstance(agent_output, PlanReport):
        return agent_output
    if isinstance(agent_output, dict) and "structured_response" in agent_output:
        return PlanReport.model_validate(agent_output["structured_response"])
    if isinstance(agent_output, dict):
        for message in reversed(agent_output.get("messages", [])):
            content = _message_value(message, "content")
            if report := _plan_report_from_content(content):
                return report
    return PlanReport.model_validate(agent_output)


def _plan_report_from_content(content: object) -> PlanReport | None:
    for candidate in _content_candidates(content):
        if report := _try_validate_plan_report(candidate):
            return report
        if isinstance(candidate, str):
            try:
                parsed = json.loads(_extract_json_content(candidate))
            except (json.JSONDecodeError, ValueError):
                continue
            if report := _try_validate_plan_report(parsed):
                return report
    return None


def _content_candidates(content: object) -> list[object]:
    if isinstance(content, str):
        return [content] if content.strip() else []
    if isinstance(content, dict):
        candidates: list[object] = [content]
        text = content.get("text")
        if isinstance(text, str) and text.strip():
            candidates.append(text)
        return candidates
    if isinstance(content, list):
        candidates = []
        for item in content:
            candidates.extend(_content_candidates(item))
        return candidates
    return []


def _try_validate_plan_report(candidate: object) -> PlanReport | None:
    if isinstance(candidate, PlanReport):
        return candidate
    if isinstance(candidate, dict):
        for key in ("report", "plan", "plan_report", "structured_response"):
            nested = candidate.get(key)
            if nested is not None:
                if report := _try_validate_plan_report(nested):
                    return report
        try:
            return PlanReport.model_validate(candidate)
        except (ValidationError, ValueError):
            return None
    return None


def _extract_json_content(content: str) -> str:
    stripped = content.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", stripped, flags=re.DOTALL | re.IGNORECASE)
    return fenced.group(1).strip() if fenced else stripped


def _canonical_tool_name(name: str, tool_name_aliases: dict[str, str] | None = None) -> str:
    if tool_name_aliases:
        return tool_name_aliases.get(name, name)
    return name


def _tool_call_names(
    tool_calls: object, tool_name_aliases: dict[str, str] | None = None
) -> set[str]:
    if not isinstance(tool_calls, list):
        return set()

    names = set()
    for call in tool_calls:
        if not isinstance(call, dict):
            continue
        name = call.get("name")
        if isinstance(name, str):
            names.add(_canonical_tool_name(name, tool_name_aliases))
            continue
        function = call.get("function")
        if isinstance(function, dict) and isinstance(function.get("name"), str):
            names.add(_canonical_tool_name(function["name"], tool_name_aliases))
    return names


def _message_value(message: object, key: str) -> object:
    if isinstance(message, dict):
        return message.get(key)
    return getattr(message, key, None)


def _tool_call_evidence(
    tool_calls: object, message_index: int, tool_name_aliases: dict[str, str] | None = None
) -> list[ToolCallEvidence]:
    if not isinstance(tool_calls, list):
        return []

    calls = []
    for call in tool_calls:
        if not isinstance(call, dict):
            continue
        name = call.get("name")
        args = call.get("args", call.get("arguments"))
        call_id = call.get("id")
        function = call.get("function")
        if isinstance(function, dict):
            name = function.get("name", name)
            args = function.get("arguments", args)
        if isinstance(args, str):
            try:
                parsed_args = json.loads(args)
            except json.JSONDecodeError:
                parsed_args = None
            if isinstance(parsed_args, dict):
                args = parsed_args
        if not isinstance(name, str) or not isinstance(call_id, str) or not isinstance(args, dict):
            continue
        calls.append(
            ToolCallEvidence(
                name=_canonical_tool_name(name, tool_name_aliases),
                call_id=call_id,
                args=args,
                message_index=message_index,
            )
        )
    return calls


def _structured_tool_calls_from_message(
    message: object,
    message_index: int,
    tool_name_aliases: dict[str, str] | None = None,
) -> list[ToolCallEvidence]:
    calls = _tool_call_evidence(
        _message_value(message, "tool_calls"),
        message_index,
        tool_name_aliases=tool_name_aliases,
    )
    additional_kwargs = _message_value(message, "additional_kwargs")
    if isinstance(additional_kwargs, dict):
        calls.extend(
            _tool_call_evidence(
                additional_kwargs.get("tool_calls"),
                message_index,
                tool_name_aliases=tool_name_aliases,
            )
        )
    return calls


def _has_nonempty_tool_result_payload(message: object) -> bool:
    for key in ("artifact", "content"):
        payload = _message_value(message, key)
        if isinstance(payload, str) and payload.strip():
            return True
        if isinstance(payload, (dict, list)) and payload:
            return True
    return False


def _decode_tool_result_payload(payload: object) -> object:
    if isinstance(payload, list):
        decoded_payloads = []
        for block in payload:
            if not (
                isinstance(block, dict)
                and block.get("type") == "text"
                and isinstance(block.get("text"), str)
            ):
                continue
            try:
                decoded_payloads.append(json.loads(block["text"]))
            except json.JSONDecodeError:
                continue
        if decoded_payloads:
            return (
                decoded_payloads[0]
                if len(decoded_payloads) == 1
                else decoded_payloads
            )
    return payload


def _tool_result_status_successful(
    message: object, *, allow_missing_status: bool = False
) -> bool:
    status = _message_value(message, "status")
    if status is None:
        return allow_missing_status
    if isinstance(status, str):
        normalized = status.strip().casefold()
        if normalized in {"error", "failed", "fail"}:
            return False
        return allow_missing_status or normalized == "success"
    return False


def _tool_result_evidence(
    message: object,
    message_index: int,
    *,
    allow_missing_status: bool = False,
) -> ToolResultEvidence | None:
    call_id = _message_value(message, "tool_call_id")
    if not isinstance(call_id, str):
        return None
    name = _message_value(message, "name")
    if not isinstance(name, str):
        name = None
    return ToolResultEvidence(
        name=name,
        call_id=call_id,
        successful=(
            _tool_result_status_successful(
                message, allow_missing_status=allow_missing_status
            )
            and _has_nonempty_tool_result_payload(message)
        ),
        payload=_decode_tool_result_payload(
            _message_value(message, "artifact")
            if _message_value(message, "artifact") is not None
            else _message_value(message, "content")
        ),
        message_index=message_index,
    )


def _successful_tool_call_results(
    agent_output: object,
    tool_name: str,
    *,
    require_result_after_call: bool = False,
    allow_missing_result_status: bool = False,
    tool_name_aliases: dict[str, str] | None = None,
) -> list[tuple[ToolCallEvidence, ToolResultEvidence]]:
    messages = agent_output.get("messages", []) if isinstance(agent_output, dict) else []
    calls = [
        call
        for message_index, message in enumerate(messages)
        for call in _structured_tool_calls_from_message(
            message, message_index, tool_name_aliases=tool_name_aliases
        )
        if call.name == _canonical_tool_name(tool_name, tool_name_aliases)
    ]
    results = {
        result.call_id: result
        for message_index, message in enumerate(messages)
        if (
            result := _tool_result_evidence(
                message,
                message_index,
                allow_missing_status=allow_missing_result_status,
            )
        )
        is not None
    }
    return [
        (call, result)
        for call in calls
        if (result := results.get(call.call_id)) is not None
        and result.successful
        and (
            result.name is None
            or _canonical_tool_name(result.name, tool_name_aliases) == call.name
        )
        and (
            not require_result_after_call
            or result.message_index > call.message_index
        )
    ]


def _successful_tool_calls(agent_output: object, tool_name: str) -> list[ToolCallEvidence]:
    return [call for call, _ in _successful_tool_call_results(agent_output, tool_name)]


def _argument_value(args: dict[str, object], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = args.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _normalize_station_or_city(value: str) -> str:
    return value.strip().removesuffix("市")


def _station_matches_requested_place(actual: str | None, requested: str) -> bool:
    if actual is None:
        return False
    normalized_actual = _normalize_station_or_city(actual)
    normalized_requested = _normalize_station_or_city(requested)
    return (
        normalized_actual == normalized_requested
        or normalized_actual.startswith(normalized_requested)
    )


def _ticket_call_matches_direction(
    call: ToolCallEvidence,
    departure_city: str,
    destination_city: str,
    travel_date: str,
) -> bool:
    return (
        _station_matches_requested_place(
            _argument_value(call.args, ("from_station", "from_city", "departure_city", "from")),
            departure_city,
        )
        and _station_matches_requested_place(
            _argument_value(call.args, ("to_station", "to_city", "destination_city", "to")),
            destination_city,
        )
        and _argument_value(call.args, ("date", "departure_date", "travel_date", "train_date"))
        == travel_date
    )


def validate_live_transport_evidence(
    agent_output: object,
    request: PlanRequest,
    report: PlanReport,
    *,
    require_live_transport: bool = False,
    prefetched_evidence: PrefetchedEvidence | None = None,
    tool_name_aliases: dict[str, str] | None = None,
) -> None:
    verified_options = [option for option in report.transport if option.realtime_verified]
    if not verified_options and not require_live_transport:
        return
    if _prefetched_transport_supports_report(
        prefetched_evidence,
        request,
        verified_options,
        require_live_transport=require_live_transport,
    ):
        return

    ticket_results = _successful_tool_call_results(
        agent_output,
        "12306_query-tickets",
        tool_name_aliases=tool_name_aliases,
    )
    has_outbound = any(
        _ticket_call_matches_direction(
            call,
            request.departure_city,
            request.destination_city,
            request.departure_date.isoformat(),
        )
        for call, _ in ticket_results
    )
    has_return = any(
        _ticket_call_matches_direction(
            call,
            request.destination_city,
            request.departure_city,
            request.return_date.isoformat(),
        )
        for call, _ in ticket_results
    )
    if not (has_outbound and has_return):
        if _prefetched_transport_supports_report(
            prefetched_evidence,
            request,
            verified_options,
            require_live_transport=require_live_transport,
        ):
            return
        raise RuntimeError(
            "realtime_verified transport requires successful 12306 ticket evidence "
            "for both outbound and return directions "
            f"(recognized outbound={has_outbound}, return={has_return}, "
            f"ticket_call_count={len(ticket_results)})"
        )

    if not verified_options:
        return

    missing_tickets = sorted(
        {
            option.train_no
            for option in verified_options
            if not _transport_option_has_ticket_result(option, request, ticket_results)
        }
    )
    if missing_tickets:
        raise RuntimeError(
            "realtime_verified transport requires returned 12306 ticket records for: "
            + ", ".join(missing_tickets)
        )

    price_results = _successful_tool_call_results(
        agent_output,
        "12306_query-ticket-price",
        tool_name_aliases=tool_name_aliases,
    )
    missing_prices = sorted(
        {
            option.train_no
            for option in verified_options
            if not _transport_option_has_price_result(option, price_results)
        }
    )
    if missing_prices:
        if _prefetched_transport_supports_report(
            prefetched_evidence,
            request,
            verified_options,
            require_live_transport=require_live_transport,
        ):
            return
        raise RuntimeError(
            "realtime_verified transport requires successful 12306 fare evidence for: "
            + ", ".join(missing_prices)
        )


def _prefetched_transport_supports_report(
    prefetched_evidence: PrefetchedEvidence | None,
    request: PlanRequest,
    verified_options: list[object],
    *,
    require_live_transport: bool = False,
) -> bool:
    prefetched_options = (
        prefetched_evidence.live_transport if prefetched_evidence is not None else None
    )
    if not prefetched_options:
        return False
    verified_prefetched = [
        option
        for option in prefetched_options
        if getattr(option, "realtime_verified", False) is True
    ]
    if not verified_prefetched:
        return False

    if require_live_transport or verified_options:
        if not _prefetched_transport_has_direction(
            verified_prefetched, "outbound", request
        ) or not _prefetched_transport_has_direction(
            verified_prefetched, "return", request
        ):
            return False

    return all(
        _prefetched_transport_has_matching_option(option, verified_prefetched)
        for option in verified_options
    )


def _prefetched_transport_has_direction(
    prefetched_options: list[object],
    direction: str,
    request: PlanRequest,
) -> bool:
    expected_departure = (
        request.departure_city if direction == "outbound" else request.destination_city
    )
    expected_arrival = (
        request.destination_city if direction == "outbound" else request.departure_city
    )
    return any(
        getattr(option, "direction", "") == direction
        and _station_matches_requested_place(
            getattr(option, "departure_station", None), expected_departure
        )
        and _station_matches_requested_place(
            getattr(option, "arrival_station", None), expected_arrival
        )
        for option in prefetched_options
    )


def _prefetched_transport_has_matching_option(
    report_option: object,
    prefetched_options: list[object],
) -> bool:
    train_no = getattr(report_option, "train_no", "")
    direction = getattr(report_option, "direction", "")
    return any(
        getattr(candidate, "direction", "") == direction
        and getattr(candidate, "train_no", "") == train_no
        for candidate in prefetched_options
    )


def _transport_option_has_ticket_result(
    option,
    request: PlanRequest,
    ticket_results: list[tuple[ToolCallEvidence, ToolResultEvidence]],
) -> bool:
    if option.direction == "outbound":
        departure_city = request.departure_city
        destination_city = request.destination_city
        travel_date = request.departure_date.isoformat()
    else:
        departure_city = request.destination_city
        destination_city = request.departure_city
        travel_date = request.return_date.isoformat()

    return any(
        _ticket_call_matches_direction(call, departure_city, destination_city, travel_date)
        and _provider_payload_successful(result.payload)
        and option.train_no in _ticket_payload_train_numbers(result.payload)
        for call, result in ticket_results
    )


def _transport_option_has_price_result(
    option,
    price_results: list[tuple[ToolCallEvidence, ToolResultEvidence]],
) -> bool:
    return any(
        _argument_value(call.args, ("train_no", "train_number", "train_code")) == option.train_no
        and _price_payload_supports_train(result.payload, option.train_no)
        for call, result in price_results
    )


def _price_payload_supports_train(payload: object, train_no: str) -> bool:
    train_numbers = _price_payload_train_numbers(payload)
    return (
        _provider_payload_successful(payload)
        and _price_payload_has_any_prices(payload)
        and train_no in train_numbers
    )


def _provider_payload_successful(payload: object) -> bool:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return True
    if isinstance(payload, list):
        return all(_provider_payload_successful(item) for item in payload)
    if not isinstance(payload, dict):
        return True

    success = payload.get("success")
    if isinstance(success, bool) and not success:
        return False
    if isinstance(success, str) and success.strip().casefold() in {"false", "0", "no"}:
        return False
    status = payload.get("status")
    if isinstance(status, str) and status.strip().casefold() in {"failed", "fail", "error"}:
        return False
    if isinstance(status, int) and not isinstance(status, bool) and status != 0:
        return False
    code = payload.get("code")
    if isinstance(code, str) and code.strip() not in {"", "0", "200"}:
        return False
    if isinstance(code, int) and not isinstance(code, bool) and code not in {0, 200}:
        return False
    return True


def _ticket_payload_train_numbers(payload: object) -> set[str]:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return set()
    if isinstance(payload, dict):
        train_numbers = {
            str(value)
            for key in ("train_no", "train_number", "train_code", "code")
            if (value := payload.get(key)) is not None
        }
        for key in ("trains", "data", "results"):
            train_numbers.update(_ticket_payload_train_numbers(payload.get(key)))
        return train_numbers
    if isinstance(payload, list):
        train_numbers: set[str] = set()
        for item in payload:
            train_numbers.update(_ticket_payload_train_numbers(item))
        return train_numbers
    return set()


def _price_payload_train_numbers(payload: object) -> set[str]:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return set()
    if isinstance(payload, dict):
        train_numbers = {
            str(value)
            for key in ("train_no", "train_number", "train_code", "code")
            if (value := payload.get(key)) is not None
            and _price_payload_has_prices(payload)
        }
        for key in ("prices", "data", "results", "fares"):
            train_numbers.update(_price_payload_train_numbers(payload.get(key)))
        return train_numbers
    if isinstance(payload, list):
        train_numbers: set[str] = set()
        for item in payload:
            train_numbers.update(_price_payload_train_numbers(item))
        return train_numbers
    return set()


def _price_payload_has_prices(payload: dict[str, object]) -> bool:
    prices = payload.get("prices")
    return _prices_value_has_actual_price(prices)


def _prices_value_has_actual_price(prices: object) -> bool:
    if isinstance(prices, dict):
        return any(_is_actual_price_value(value) for value in prices.values())
    if isinstance(prices, list):
        return any(_price_record_has_actual_price(item) for item in prices)
    return False


def _price_record_has_actual_price(record: object) -> bool:
    if isinstance(record, dict):
        for key in ("price", "amount", "value", "fare"):
            if _is_actual_price_value(record.get(key)):
                return True
        return any(
            _price_record_has_actual_price(value)
            for value in record.values()
            if isinstance(value, (dict, list))
        )
    if isinstance(record, list):
        return any(_price_record_has_actual_price(item) for item in record)
    return _is_actual_price_value(record)


def _is_actual_price_value(value: object) -> bool:
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, (int, float)):
        return value > 0
    if isinstance(value, str):
        stripped = value.strip()
        return bool(stripped) and bool(re.search(r"\d", stripped))
    return False


def _price_payload_has_any_prices(payload: object) -> bool:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return False
    if isinstance(payload, dict):
        return _price_payload_has_prices(payload) or any(
            _price_payload_has_any_prices(child) for child in payload.values()
        )
    if isinstance(payload, list):
        return any(_price_payload_has_any_prices(item) for item in payload)
    return False


def validate_live_hotel_evidence(
    agent_output: object,
    request: PlanRequest,
    report: PlanReport,
    *,
    prefetched_evidence: PrefetchedEvidence | None = None,
    tool_name_aliases: dict[str, str] | None = None,
) -> None:
    verified_accommodations = [
        option for option in report.accommodations if option.realtime_verified
    ]
    if not verified_accommodations:
        return
    if _prefetched_hotels_support_report(prefetched_evidence, verified_accommodations):
        return

    search_results = [
        (call, result)
        for call, result in _successful_tool_call_results(
            agent_output,
            "hotel_searchHotels",
            require_result_after_call=True,
            tool_name_aliases=tool_name_aliases,
        )
        if _hotel_search_call_matches_request(call, request)
    ]
    detail_results = _successful_tool_call_results(
        agent_output,
        "hotel_getHotelDetail",
        require_result_after_call=True,
        tool_name_aliases=tool_name_aliases,
    )
    if (
        not search_results
        and not detail_results
        and _prefetched_hotels_support_report(
            prefetched_evidence, verified_accommodations
        )
    ):
        return
    missing_search = []
    missing_detail = []
    for accommodation in verified_accommodations:
        matching_searches = [
            (candidate, result)
            for _, result in search_results
            for candidate in _hotel_search_candidate_records(result.payload)
            if _hotel_search_candidate_matches(accommodation, candidate)
        ]
        if not matching_searches:
            missing_search.append(accommodation.name)
            continue

        has_ordered_detail = any(
            detail_call.message_index > search_result.message_index
            and _hotel_detail_matches_candidate(
                accommodation, candidate, detail_call.args, detail_result
            )
            for candidate, search_result in matching_searches
            for detail_call, detail_result in detail_results
        )
        if not has_ordered_detail:
            missing_detail.append(accommodation.name)
    if missing_search or missing_detail:
        if _prefetched_hotels_support_report(
            prefetched_evidence, verified_accommodations
        ):
            return
        missing_phases = []
        if missing_search:
            missing_phases.append(
                "hotel_searchHotels for: " + ", ".join(missing_search)
            )
        if missing_detail:
            missing_phases.append(
                "hotel_getHotelDetail for: " + ", ".join(missing_detail)
            )
        raise RuntimeError(
            "realtime_verified accommodations require matching successful hotel MCP "
            "evidence from both phases: " + "; ".join(missing_phases)
        )


def _prefetched_hotels_support_report(
    prefetched_evidence: PrefetchedEvidence | None,
    verified_accommodations: list[object],
) -> bool:
    prefetched_hotels = (
        prefetched_evidence.live_hotels if prefetched_evidence is not None else None
    )
    if not prefetched_hotels:
        return False
    verified_prefetched = [
        option
        for option in prefetched_hotels
        if getattr(option, "realtime_verified", False) is True
    ]
    if not verified_prefetched:
        return False
    return all(
        _prefetched_hotels_have_matching_option(accommodation, verified_prefetched)
        for accommodation in verified_accommodations
    )


def _prefetched_hotels_have_matching_option(
    accommodation: object,
    prefetched_hotels: list[object],
) -> bool:
    return any(
        _prefetched_hotel_matches_report(accommodation, candidate)
        for candidate in prefetched_hotels
    )


def _prefetched_hotel_matches_report(
    accommodation: object, candidate: object
) -> bool:
    candidate_record = _hotel_option_record(candidate)
    if not candidate_record:
        return False
    if not _hotel_search_candidate_matches(accommodation, candidate_record):
        return False
    return _hotel_detail_payloads_support_report(accommodation, candidate_record)


def _hotel_option_record(option: object) -> dict[str, object]:
    if hasattr(option, "model_dump"):
        payload = option.model_dump()
    elif hasattr(option, "dict"):
        payload = option.dict()
    elif isinstance(option, dict):
        payload = option
    else:
        payload = {
            "name": getattr(option, "name", ""),
            "hotel_id": getattr(option, "hotel_id", ""),
            "location_note": getattr(option, "location_note", ""),
            "price_summary": getattr(option, "price_summary", ""),
            "room_summary": getattr(option, "room_summary", ""),
            "cancellation_note": getattr(option, "cancellation_note", ""),
        }
    return payload if isinstance(payload, dict) else {}


def _normalized_hotel_value(value: object) -> str | None:
    if not isinstance(value, (str, int, float)):
        return None
    normalized = "".join(str(value).split()).casefold()
    return normalized or None


def _hotel_search_call_matches_request(
    call: ToolCallEvidence, request: PlanRequest
) -> bool:
    place = _argument_value(
        call.args,
        ("place", "city", "destination", "destination_city"),
    )
    if place is None or not _hotel_place_matches_request(place, request):
        return False

    check_in_date = _argument_value(
        call.args, ("checkInDate", "check_in_date", "checkIn", "check_in")
    )
    if check_in_date != request.departure_date.isoformat():
        return False

    stay_nights = _integer_argument_value(
        call.args, ("stayNights", "stay_nights")
    )
    return stay_nights == max(1, (request.return_date - request.departure_date).days)


def _hotel_place_matches_request(place: str, request: PlanRequest) -> bool:
    normalized_place = _normalize_station_or_city(place).casefold()
    normalized_destination = _normalize_station_or_city(
        request.destination_city
    ).casefold()
    return normalized_place == normalized_destination


def _integer_argument_value(
    args: dict[str, object], keys: tuple[str, ...]
) -> int | None:
    for key in keys:
        value = args.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().isdigit():
            return int(value.strip())
    return None


_HOTEL_IDENTITY_ID_KEYS = ("hotelId", "hotel_id", "id")
_HOTEL_IDENTITY_NAME_KEYS = ("name", "nameEn", "hotelName", "hotel_name")


def _hotel_identity_values(
    record: dict[str, object], keys: tuple[str, ...]
) -> set[str]:
    return {
        normalized
        for key in keys
        if (normalized := _normalized_hotel_value(record.get(key))) is not None
    }


def _hotel_identity_aliases_are_consistent(record: dict[str, object]) -> bool:
    return all(
        len(_hotel_identity_values(record, keys)) <= 1
        for keys in (_HOTEL_IDENTITY_ID_KEYS, _HOTEL_IDENTITY_NAME_KEYS)
    )


def _hotel_id_from_record(record: dict[str, object]) -> str | None:
    hotel_ids = _hotel_identity_values(record, _HOTEL_IDENTITY_ID_KEYS)
    return next(iter(hotel_ids)) if len(hotel_ids) == 1 else None


def _hotel_name_matches(name: object, evidence: dict[str, object]) -> bool:
    hotel_name = _normalized_hotel_value(name)
    evidence_names = _hotel_names_from_record(evidence)
    return (
        _hotel_identity_aliases_are_consistent(evidence)
        and hotel_name is not None
        and bool(evidence_names)
        and all(
            evidence_name == hotel_name for evidence_name in evidence_names
        )
    )


def _hotel_name_matches_or_is_missing(
    name: object, evidence: dict[str, object]
) -> bool:
    evidence_names = _hotel_names_from_record(evidence)
    return _hotel_identity_aliases_are_consistent(evidence) and (
        not evidence_names or _hotel_name_matches(name, evidence)
    )


def _hotel_names_from_record(record: dict[str, object]) -> list[str]:
    return [
        hotel_name
        for key in _HOTEL_IDENTITY_NAME_KEYS
        if (hotel_name := _normalized_hotel_value(record.get(key))) is not None
    ]


def _hotel_id_matches(hotel_id: str, evidence: dict[str, object]) -> bool:
    return _hotel_identity_aliases_are_consistent(evidence) and hotel_id in (
        _hotel_identity_values(evidence, _HOTEL_IDENTITY_ID_KEYS)
    )


def _hotel_search_candidate_matches(
    accommodation, candidate: dict[str, object]
) -> bool:
    report_hotel_id = _normalized_hotel_value(accommodation.hotel_id)
    if report_hotel_id is not None:
        return _hotel_id_matches(
            report_hotel_id, candidate
        ) and _hotel_name_matches_or_is_missing(accommodation.name, candidate)
    return _hotel_name_matches(accommodation.name, candidate)


def _hotel_search_candidate_records(payload: object) -> list[dict[str, object]]:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return []
    if isinstance(payload, list):
        records = []
        for item in payload:
            records.extend(_hotel_search_candidate_records(item))
        return records
    if isinstance(payload, dict):
        for key in ("hotels", "hotelInformationList", "results", "data"):
            records = payload.get(key)
            if isinstance(records, list):
                return _hotel_search_candidate_records(records)
            if isinstance(records, dict):
                nested_records = _hotel_search_candidate_records(records)
                if nested_records:
                    return nested_records
        if _hotel_identity_values(
            payload, (*_HOTEL_IDENTITY_ID_KEYS, *_HOTEL_IDENTITY_NAME_KEYS)
        ):
            return [payload]
    return []


def _hotel_detail_identity_records(payload: object) -> list[dict[str, object]]:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return []

    records: list[dict[str, object]] = []
    pending: list[tuple[object, tuple[str, ...]]] = [(payload, ())]
    while pending:
        value, path = pending.pop()
        if isinstance(value, dict):
            if _hotel_detail_record_has_identity(value, path):
                records.append(value)
            pending.extend(
                (child, (*path, key))
                for key, child in value.items()
            )
        elif isinstance(value, list):
            pending.extend((child, path) for child in value)
    return records


def _hotel_detail_record_has_identity(
    record: dict[str, object], path: tuple[str, ...]
) -> bool:
    return (
        not path
        or path == ("data",)
        or any(
            key in record
            for key in ("hotelId", "hotel_id", "hotelName", "hotel_name")
        )
    )


def _hotel_detail_matches_candidate(
    accommodation,
    candidate: dict[str, object],
    detail_args: dict[str, object],
    detail_result: ToolResultEvidence,
) -> bool:
    canonical_hotel_id = _hotel_id_from_record(candidate) or _normalized_hotel_value(
        accommodation.hotel_id
    )
    identity_records = [
        record
        for record in _hotel_detail_identity_records(detail_result.payload)
        if _hotel_identity_values(
            record, (*_HOTEL_IDENTITY_ID_KEYS, *_HOTEL_IDENTITY_NAME_KEYS)
        )
    ]
    if canonical_hotel_id is not None:
        return (
            _hotel_detail_payloads_support_report(
                accommodation, candidate, detail_result.payload
            )
            and _hotel_id_matches(canonical_hotel_id, detail_args)
            and _hotel_name_matches_or_is_missing(accommodation.name, detail_args)
            and bool(identity_records)
            and (
                all(
                    _hotel_identity_aliases_are_consistent(record)
                    and (
                        not _hotel_identity_values(record, _HOTEL_IDENTITY_ID_KEYS)
                        or _hotel_id_matches(canonical_hotel_id, record)
                    )
                    and _hotel_name_matches_or_is_missing(accommodation.name, record)
                    for record in identity_records
                )
                and any(
                    _hotel_id_matches(canonical_hotel_id, record)
                    for record in identity_records
                )
            )
        )

    if not _hotel_name_matches(accommodation.name, detail_args):
        return False
    return _hotel_detail_payloads_support_report(
        accommodation, candidate, detail_result.payload
    ) and (
        not identity_records
        or all(
            _hotel_identity_aliases_are_consistent(record)
            and _hotel_name_matches_or_is_missing(accommodation.name, record)
            for record in identity_records
        )
    )


_HOTEL_LOCATION_KEYS = (
    "address",
    "hotelAddress",
    "hotel_address",
    "location",
    "location_note",
    "area",
    "businessArea",
    "business_area",
)


def _hotel_detail_payloads_support_report(accommodation, *payloads: object) -> bool:
    payload_values = [
        value
        for payload in payloads
        for value in _hotel_detail_scalar_payload_values(payload)
    ]
    location_values = [
        value
        for payload in payloads
        for value in _hotel_location_payload_values(payload)
    ]
    location = _normalized_hotel_value(accommodation.location_note)
    populated_details = [
        normalized_summary
        for summary in (
            accommodation.price_summary,
            accommodation.room_summary,
            accommodation.cancellation_note,
        )
        if (normalized_summary := _normalized_hotel_value(summary)) is not None
    ]
    return (
        location is not None
        and location in location_values
        and bool(populated_details)
        and all(
            detail in payload_values for detail in populated_details
        )
    )


def _hotel_location_payload_values(payload: object) -> list[str]:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return []

    if isinstance(payload, dict):
        values = [
            normalized
            for key in _HOTEL_LOCATION_KEYS
            if (normalized := _normalized_hotel_value(payload.get(key))) is not None
        ]
        return values + [
            value
            for child in payload.values()
            for value in _hotel_location_payload_values(child)
        ]
    if isinstance(payload, list):
        return [
            value
            for child in payload
            for value in _hotel_location_payload_values(child)
        ]
    return []


def _hotel_detail_scalar_payload_values(payload: object) -> list[str]:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            normalized = _normalized_hotel_value(payload)
            return [normalized] if normalized is not None else []

    if isinstance(payload, dict):
        return [
            value
            for child in payload.values()
            for value in _hotel_detail_scalar_payload_values(child)
        ]
    if isinstance(payload, list):
        return [
            value
            for child in payload
            for value in _hotel_detail_scalar_payload_values(child)
        ]

    normalized = _normalized_hotel_value(payload)
    return [normalized] if normalized is not None else []


def _message_tool_names(
    message: object, tool_name_aliases: dict[str, str] | None = None
) -> set[str]:
    names = set()
    if isinstance(message, dict):
        name = message.get("name")
        if isinstance(name, str):
            names.add(_canonical_tool_name(name, tool_name_aliases))
        names.update(_tool_call_names(message.get("tool_calls"), tool_name_aliases))
        additional_kwargs = message.get("additional_kwargs")
        if isinstance(additional_kwargs, dict):
            names.update(
                _tool_call_names(additional_kwargs.get("tool_calls"), tool_name_aliases)
            )
    name = getattr(message, "name", None)
    if isinstance(name, str):
        names.add(_canonical_tool_name(name, tool_name_aliases))
    names.update(_tool_call_names(getattr(message, "tool_calls", None), tool_name_aliases))
    additional_kwargs = getattr(message, "additional_kwargs", None)
    if isinstance(additional_kwargs, dict):
        names.update(
            _tool_call_names(additional_kwargs.get("tool_calls"), tool_name_aliases)
        )
    return names


def tool_attempts_from_output(
    agent_output: object, tool_name_aliases: dict[str, str] | None = None
) -> set[str]:
    messages = agent_output.get("messages", []) if isinstance(agent_output, dict) else []
    attempts: set[str] = set()
    for message in messages:
        attempts.update(_message_tool_names(message, tool_name_aliases))
    return attempts


def validate_required_evidence(
    agent_output: object, tool_name_aliases: dict[str, str] | None = None
) -> None:
    attempted = tool_attempts_from_output(agent_output, tool_name_aliases)
    missing_groups = [
        group for group, names in REQUIRED_TOOL_NAMES.items() if attempted.isdisjoint(names)
    ]
    if missing_groups:
        raise RuntimeError(
            "required evidence tools were not attempted: " + ", ".join(missing_groups)
        )


async def _invoke_agent_async(
    agent,
    message: str,
    thread_id: str,
    phase: str,
    deadline: GenerationDeadline | None = None,
) -> object:
    try:
        timeout = (
            deadline.capped_timeout(AGENT_INVOCATION_TIMEOUT_SECONDS, f"agent {phase}")
            if deadline is not None
            else AGENT_INVOCATION_TIMEOUT_SECONDS
        )
        logger.info(
            "agent invocation started phase=%s timeout_seconds=%s thread_id=%s",
            phase,
            timeout,
            thread_id,
        )
        if hasattr(agent, "ainvoke") and callable(agent.ainvoke):
            try:
                result = await asyncio.wait_for(
                    agent.ainvoke(
                        {"messages": [{"role": "user", "content": message}]},
                        config={"configurable": {"thread_id": thread_id}},
                    ),
                    timeout=timeout,
                )
                logger.info(
                    "agent invocation completed phase=%s thread_id=%s",
                    phase,
                    thread_id,
                )
                return result
            except TimeoutError as error:
                raise _AgentInvocationTimeoutError from error
        result = _invoke_sync_agent_with_timeout(
            agent,
            {"messages": [{"role": "user", "content": message}]},
            thread_id=thread_id,
            timeout=timeout,
        )
        logger.info(
            "agent invocation completed phase=%s thread_id=%s",
            phase,
            thread_id,
        )
        return result
    except _AgentInvocationTimeoutError as error:
        logger.warning(
            "agent invocation timed out phase=%s timeout_seconds=%s thread_id=%s",
            phase,
            timeout,
            thread_id,
        )
        raise RuntimeError(
            f"Agent invocation timed out during {phase} after "
            f"{timeout:g} seconds"
        ) from error
    except GenerationDeadlineExceededError as error:
        logger.warning(
            "agent invocation blocked by deadline phase=%s thread_id=%s",
            phase,
            thread_id,
        )
        raise RuntimeError(
            f"Agent invocation timed out during {phase} after 0 seconds"
        ) from error
    except Exception as error:
        logger.exception(
            "agent invocation failed phase=%s thread_id=%s error=%s",
            phase,
            thread_id,
            error,
        )
        raise RuntimeError(f"Agent invocation failed during {phase}: {error}") from error


def _invoke_sync_agent_with_timeout(
    agent,
    payload: dict[str, object],
    *,
    thread_id: str,
    timeout: float,
) -> object:
    result_queue: queue.Queue[tuple[bool, object]] = queue.Queue(maxsize=1)

    def invoke() -> None:
        try:
            result_queue.put(
                (
                    True,
                    agent.invoke(
                        payload,
                        config={"configurable": {"thread_id": thread_id}},
                    ),
                )
            )
        except BaseException as error:
            result_queue.put((False, error))

    threading.Thread(target=invoke, daemon=True).start()
    try:
        succeeded, result = result_queue.get(timeout=timeout)
    except queue.Empty as error:
        raise _AgentInvocationTimeoutError from error
    if succeeded:
        return result
    if isinstance(result, BaseException):
        raise result
    raise RuntimeError("Agent invocation failed without an exception")


def _invoke_agent(
    agent,
    message: str,
    thread_id: str,
    phase: str,
    deadline: GenerationDeadline | None = None,
) -> object:
    return asyncio.run(_invoke_agent_async(agent, message, thread_id, phase, deadline))


def _downgrade_accommodations_to_non_realtime_guidance(
    agent_output: object,
    report: PlanReport,
    request: PlanRequest,
    tool_name_aliases: dict[str, str] | None = None,
    prefetched_evidence: PrefetchedEvidence | None = None,
) -> None:
    for accommodation in report.accommodations:
        if is_generic_accommodation_name(accommodation.name):
            downgrade_to_accommodation_guidance(accommodation, request.destination_city)
            continue
        if not accommodation.realtime_verified:
            _clear_accommodation_verified_details(accommodation)
            continue
        accommodation_report = report.model_copy(
            update={"accommodations": [accommodation]}
        )
        try:
            validate_live_hotel_evidence(
                agent_output,
                request,
                accommodation_report,
                prefetched_evidence=prefetched_evidence,
                tool_name_aliases=tool_name_aliases,
            )
        except RuntimeError:
            _downgrade_accommodation_to_non_realtime_guidance(accommodation, request)
    report.accommodations[:] = [
        accommodation
        for accommodation in report.accommodations
        if accommodation.realtime_verified
    ]


_STOCK_HOTEL_REASON_PHRASES = (
    "适合作为住宿落点",
    "便于提前评估打车、地铁或步行距离",
    "适合用来和同片区酒店比较预算与性价比",
)

_HOTEL_REASON_INTERNAL_TERMS = (
    "MCP",
    "RAG",
    "JSON",
    "hotel MCP",
    "酒店 MCP",
    "查价成功",
)


def validate_hotel_reasons(
    agent_output: object,
    request: PlanRequest,
    report: PlanReport,
    *,
    tool_name_aliases: dict[str, str] | None = None,
) -> None:
    del agent_output, request, tool_name_aliases
    errors: list[str] = []
    for accommodation in report.accommodations:
        name = accommodation.name or "unnamed accommodation"
        reason = accommodation.reason.strip()
        if not reason:
            errors.append(f"{name}: empty hotel reason")
            continue
        if any(phrase in reason for phrase in _STOCK_HOTEL_REASON_PHRASES):
            errors.append(f"{name}: stock hotel reason")
        if any(term in reason for term in _HOTEL_REASON_INTERNAL_TERMS):
            errors.append(f"{name}: internal tooling language")
        if accommodation.realtime_verified and not (
            _hotel_reason_has_valid_evidence_ref(accommodation)
            or _hotel_reason_mentions_any_fact(accommodation)
        ):
            errors.append(f"{name}: reason does not cite hotel evidence")
    errors.extend(_invalid_hotel_evidence_ref_errors(report))
    if errors:
        raise RuntimeError("invalid hotel reasons: " + "; ".join(errors))


def _validate_hotel_evidence_refs(report: PlanReport) -> None:
    errors = _invalid_hotel_evidence_ref_errors(report)
    if errors:
        raise RuntimeError("invalid hotel reasons: " + "; ".join(errors))


def _invalid_hotel_evidence_ref_errors(report: PlanReport) -> list[str]:
    errors = []
    for accommodation in report.accommodations:
        invalid_refs = [
            ref
            for ref in getattr(accommodation, "evidence_refs", [])
            if ref not in _hotel_evidence_ref_values(accommodation)
        ]
        if invalid_refs:
            name = accommodation.name or "unnamed accommodation"
            errors.append(
                f"{name}: invalid hotel evidence refs: " + ", ".join(invalid_refs)
            )
    return errors


def _hotel_evidence_ref_values(accommodation) -> dict[str, str]:
    refs = {
        "hotel.location": accommodation.location_note,
        "hotel.price": accommodation.price_summary,
        "hotel.room": accommodation.room_summary,
        "hotel.cancellation": accommodation.cancellation_note,
    }
    return {
        key: value.strip()
        for key, value in refs.items()
        if isinstance(value, str) and value.strip()
    }


def _hotel_reason_has_valid_evidence_ref(accommodation) -> bool:
    refs = getattr(accommodation, "evidence_refs", [])
    if not refs:
        return False
    valid_refs = set(_hotel_evidence_ref_values(accommodation))
    return bool(valid_refs) and all(ref in valid_refs for ref in refs)


def _hotel_reason_mentions_any_fact(accommodation) -> bool:
    reason = accommodation.reason
    facts = (
        accommodation.location_note,
        accommodation.price_summary,
        accommodation.room_summary,
        accommodation.cancellation_note,
    )
    return any(fact and str(fact).strip() in reason for fact in facts)


def _downgrade_accommodation_to_non_realtime_guidance(
    accommodation, request: PlanRequest
) -> None:
    downgrade_to_accommodation_guidance(accommodation, request.destination_city)


def _clear_accommodation_verified_details(accommodation) -> None:
    accommodation.hotel_id = ""
    accommodation.price_summary = ""
    accommodation.room_summary = ""
    accommodation.cancellation_note = ""


_CONCRETE_TRAIN_NUMBER_RE = re.compile(
    r"(?i)(?:^|[^a-z0-9])(?:[gdczykts]?\d{1,5})(?:$|[^a-z0-9])"
)


def _remove_unsupported_transport(
    agent_output: object,
    report: PlanReport,
    request: PlanRequest,
    tool_name_aliases: dict[str, str] | None = None,
    prefetched_evidence: PrefetchedEvidence | None = None,
) -> None:
    try:
        validate_live_transport_evidence(
            agent_output,
            request,
            report,
            prefetched_evidence=prefetched_evidence,
            tool_name_aliases=tool_name_aliases,
        )
    except RuntimeError:
        report.transport[:] = [
            option for option in report.transport if not option.realtime_verified
        ]
    report.transport[:] = [
        option
        for option in report.transport
        if option.realtime_verified
        or not _looks_like_concrete_train_number(option.train_no)
    ]


def _looks_like_concrete_train_number(train_no: str) -> bool:
    return bool(_CONCRETE_TRAIN_NUMBER_RE.match(train_no.strip()))


def _remove_unsupported_verified_attractions(
    agent_output: object,
    report: PlanReport,
    tool_name_aliases: dict[str, str] | None = None,
) -> None:
    tool_attractions = _verified_baidu_attractions(agent_output, tool_name_aliases)
    add_shortfall_reminder = True
    if not tool_attractions:
        tool_attractions = _non_realtime_baidu_attractions(
            agent_output, tool_name_aliases
        )
        add_shortfall_reminder = False
    model_attractions = {}
    for attraction in report.attractions:
        normalized_name = _normalized_attraction_name(attraction.name)
        if normalized_name:
            model_attractions.setdefault(normalized_name, attraction)
    reconciled = []
    for tool_attraction in tool_attractions[:6]:
        model_attraction = model_attractions.get(
            _normalized_attraction_name(tool_attraction.name)
        )
        reason = tool_attraction.reason
        if model_attraction is not None and model_attraction.reason.strip():
            reason = model_attraction.reason
        reconciled.append(tool_attraction.model_copy(update={"reason": reason}))

    report.attractions[:] = reconciled
    shortfall_reminder = (
        "Baidu Places returned fewer than six verified Baidu attractions within "
        "the bounded three-page search; only verified results are included."
    )
    report.practical_reminders[:] = [
        reminder
        for reminder in report.practical_reminders
        if reminder != shortfall_reminder
    ]
    if add_shortfall_reminder and len(reconciled) < 6:
        report.practical_reminders.append(shortfall_reminder)


def _verified_baidu_attractions(
    agent_output: object, tool_name_aliases: dict[str, str] | None = None
) -> list[object]:
    return _baidu_attractions_by_verification(
        agent_output,
        realtime_verified=True,
        max_count=6,
        tool_name_aliases=tool_name_aliases,
    )


def _non_realtime_baidu_attractions(
    agent_output: object, tool_name_aliases: dict[str, str] | None = None
) -> list[object]:
    return _baidu_attractions_by_verification(
        agent_output,
        realtime_verified=False,
        tool_name_aliases=tool_name_aliases,
    )


def _baidu_attractions_by_verification(
    agent_output: object,
    *,
    realtime_verified: bool,
    max_count: int | None = None,
    tool_name_aliases: dict[str, str] | None = None,
) -> list[object]:
    from travel_planner_agent.schemas import Recommendation
    from travel_planner_agent.tools.maps import is_lodging_poi

    attractions = []
    seen_names: set[str] = set()
    for _, result in _successful_tool_call_results(
        agent_output,
        "search_baidu_places",
        allow_missing_result_status=True,
        tool_name_aliases=tool_name_aliases,
    ):
        if not _provider_payload_successful(result.payload):
            continue
        for item in _recommendation_payload_items(result.payload):
            raw_name = item.get("name", item.get("title"))
            if not isinstance(raw_name, str) or not raw_name.strip():
                continue
            if is_lodging_poi(item, raw_name):
                continue
            normalized_name = _normalized_attraction_name(raw_name)
            if not normalized_name or normalized_name in seen_names:
                continue
            if item.get("realtime_verified", True) is not realtime_verified:
                continue
            seen_names.add(normalized_name)
            attractions.append(
                Recommendation(
                    name=raw_name.strip(),
                    reason=_string_payload_value(item, "reason"),
                    location_note=_string_payload_value(item, "location_note"),
                    realtime_verified=realtime_verified,
                    image_url=_string_payload_value(item, "image_url"),
                    image_source=_string_payload_value(item, "image_source"),
                    image_credit=_string_payload_value(item, "image_credit"),
                    image_license=_string_payload_value(item, "image_license"),
                    image_page_url=_string_payload_value(item, "image_page_url"),
                )
            )
            if max_count is not None and len(attractions) == max_count:
                return attractions
    return attractions


def _normalized_attraction_name(name: str) -> str:
    return "".join(name.split()).casefold()


def _string_payload_value(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    return value.strip() if isinstance(value, str) else ""


def _recommendation_payload_items(payload: object) -> list[dict[str, object]]:
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump()
    elif hasattr(payload, "dict"):
        payload = payload.dict()
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return []
    if isinstance(payload, dict):
        items = [payload] if any(key in payload for key in ("name", "title")) else []
        for key in ("results", "recommendations", "data", "attractions"):
            items.extend(_recommendation_payload_items(payload.get(key)))
        return items
    if isinstance(payload, list):
        return [
            value
            for item in payload
            for value in _recommendation_payload_items(item)
        ]
    return []


def _apply_prefetched_hotels_to_report(
    report: PlanReport,
    prefetched_evidence: PrefetchedEvidence | None,
) -> bool:
    live_hotels = prefetched_evidence.live_hotels if prefetched_evidence is not None else None
    if not live_hotels:
        return False
    report.accommodations = list(live_hotels)
    return True


async def run_agent_with_repair_async(
    agent,
    request: PlanRequest,
    progress: Callable[[str, str], None],
    evidence_context: str = "",
    deadline: GenerationDeadline | None = None,
    prefetched_evidence: PrefetchedEvidence | None = None,
) -> PlanReport:
    tool_name_aliases = getattr(agent, "_tool_name_aliases", {})
    if not isinstance(tool_name_aliases, dict):
        tool_name_aliases = {}
    logger.info(
        "agent report generation started destination_city=%s departure_city=%s departure_date=%s return_date=%s",
        request.destination_city,
        request.departure_city,
        request.departure_date,
        request.return_date,
    )
    progress("agent_startup", "Creating travel butler agent runtime.")
    message = build_agent_user_message(request, evidence_context=evidence_context)
    thread_id = uuid4().hex
    _log_first_generation_prompt(thread_id, request, message, evidence_context)
    progress("agent_generation", "Gathering evidence and generating structured report.")
    first_output = await _invoke_agent_async(
        agent, message, thread_id, "first_generation", deadline=deadline
    )

    try:
        progress("validation", "Validating structured PlanReport output.")
        logger.info("validating first generation report thread_id=%s", thread_id)
        report = extract_plan_report(first_output)
        uses_prefetched_hotels = _apply_prefetched_hotels_to_report(
            report, prefetched_evidence
        )
        validate_live_transport_evidence(
            first_output,
            request,
            report,
            prefetched_evidence=prefetched_evidence,
            tool_name_aliases=tool_name_aliases,
        )
        validate_live_hotel_evidence(
            first_output,
            request,
            report,
            prefetched_evidence=prefetched_evidence,
            tool_name_aliases=tool_name_aliases,
        )
        if not uses_prefetched_hotels:
            validate_hotel_reasons(
                first_output,
                request,
                report,
                tool_name_aliases=tool_name_aliases,
            )
        _remove_unsupported_transport(
            first_output,
            report,
            request,
            tool_name_aliases=tool_name_aliases,
            prefetched_evidence=prefetched_evidence,
        )
        _downgrade_accommodations_to_non_realtime_guidance(
            first_output,
            report,
            request,
            tool_name_aliases=tool_name_aliases,
            prefetched_evidence=prefetched_evidence,
        )
        logger.info(
            "agent report generation completed without repair thread_id=%s",
            thread_id,
        )
        return report
    except (ValidationError, ValueError, RuntimeError) as first_error:
        logger.warning(
            "first generation report invalid thread_id=%s error=%s",
            thread_id,
            first_error,
        )
        progress("repair", "Repairing invalid structured report once.")
        repair_message = (
            f"{message}\n\nThe previous output was invalid: {first_error}. "
            "Return only one valid JSON object for PlanReport. Do not include markdown, "
            "tool calls, commentary, or extra wrapper fields. The JSON object must include "
            "these top-level keys exactly: overview, transport, weather, accommodations, "
            "attractions, daily_itinerary, budget_estimate, practical_reminders."
        )
        repaired_output = await _invoke_agent_async(
            agent,
            repair_message,
            thread_id,
            "repair_generation",
            deadline=deadline,
        )
        try:
            progress("validation", "Validating repaired PlanReport output.")
            logger.info("validating repaired report thread_id=%s", thread_id)
            report = extract_plan_report(repaired_output)
            uses_prefetched_hotels = _apply_prefetched_hotels_to_report(
                report, prefetched_evidence
            )
        except (ValidationError, ValueError) as repair_error:
            logger.error(
                "repair generation still invalid thread_id=%s error=%s",
                thread_id,
                repair_error,
            )
            raise RuntimeError(
                "Agent did not return a valid PlanReport after one repair attempt: "
                f"{repair_error}"
            ) from repair_error

        try:
            validate_live_transport_evidence(
                repaired_output,
                request,
                report,
                prefetched_evidence=prefetched_evidence,
                tool_name_aliases=tool_name_aliases,
            )
            validate_live_hotel_evidence(
                repaired_output,
                request,
                report,
                prefetched_evidence=prefetched_evidence,
                tool_name_aliases=tool_name_aliases,
            )
            if not uses_prefetched_hotels:
                validate_hotel_reasons(
                    repaired_output,
                    request,
                    report,
                    tool_name_aliases=tool_name_aliases,
                )
        except RuntimeError:
            logger.warning(
                "repaired report failed evidence validation thread_id=%s; applying downgrades",
                thread_id,
            )
            _remove_unsupported_transport(
                repaired_output,
                report,
                request,
                tool_name_aliases=tool_name_aliases,
                prefetched_evidence=prefetched_evidence,
            )
            _downgrade_accommodations_to_non_realtime_guidance(
                repaired_output,
                report,
                request,
                tool_name_aliases=tool_name_aliases,
                prefetched_evidence=prefetched_evidence,
            )
            if not uses_prefetched_hotels:
                _validate_hotel_evidence_refs(report)
            logger.info(
                "agent report generation completed after repair with downgrades thread_id=%s",
                thread_id,
            )
            return report

        _remove_unsupported_transport(
            repaired_output,
            report,
            request,
            tool_name_aliases=tool_name_aliases,
            prefetched_evidence=prefetched_evidence,
        )
        _downgrade_accommodations_to_non_realtime_guidance(
            repaired_output,
            report,
            request,
            tool_name_aliases=tool_name_aliases,
            prefetched_evidence=prefetched_evidence,
        )
        logger.info(
            "agent report generation completed after repair thread_id=%s",
            thread_id,
        )
        return report


def run_agent_with_repair(
    agent,
    request: PlanRequest,
    progress: Callable[[str, str], None],
    evidence_context: str = "",
    deadline: GenerationDeadline | None = None,
    prefetched_evidence: PrefetchedEvidence | None = None,
) -> PlanReport:
    return asyncio.run(
        run_agent_with_repair_async(
            agent,
            request,
            progress,
            evidence_context=evidence_context,
            deadline=deadline,
            prefetched_evidence=prefetched_evidence,
        )
    )
