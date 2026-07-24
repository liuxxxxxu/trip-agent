from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from uuid import uuid4

from pydantic import ValidationError

from travel_planner_agent.schemas import PlanReport, PlanRequest

REQUIRED_TOOL_NAMES = {
    "weather": {"get_weather_context"},
    "transport": {"search_train_candidates"},
    "hotel": {"search_hotel_candidates"},
    "map_or_attraction": {"search_baidu_places"},
    "rag": {"retrieve_travel_guide_context"},
}

_LIVE_TRANSPORT_AGENT_IDS: set[int] = set()
_LIVE_HOTEL_AGENT_IDS: set[int] = set()
DEFAULT_EMPTY_PREFERENCE_FIT = "\u6309\u5e38\u89c4\u4f11\u95f2\u8282\u594f\u5b89\u6392\u884c\u7a0b\uff0c\u517c\u987e\u4ea4\u901a\u4fbf\u5229\u4e0e\u6e38\u89c8\u8212\u9002\u5ea6"
TARGET_ACCOMMODATION_COUNT = 6
PLACEHOLDER_PHRASES = (
    "No specific preferences; general leisure trip",
    "general leisure trip",
)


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


def build_agent_user_message(request: PlanRequest) -> str:
    preferences = (
        ", ".join(request.preference_tags)
        if request.preference_tags
        else "[]"
    )
    preference_instruction = (
        "preference_instruction: write a neutral Chinese summary; do not mention missing preferences"
        if not request.preference_tags
        else "preference_instruction: use the provided preference tags naturally"
    )
    freeform = request.freeform_requirements.strip() or "none"
    return "\n".join(
        [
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
            preference_instruction,
            f"freeform_requirements: {freeform}",
        ]
    )


def _normalize_display_text(value: str) -> str:
    text = value.strip()
    for phrase in PLACEHOLDER_PHRASES:
        text = text.replace(phrase, "")
    return " ".join(text.split())


def normalize_plan_report_for_display(
    report: PlanReport, request: PlanRequest
) -> PlanReport:
    if not request.preference_tags:
        report.overview.preference_fit = DEFAULT_EMPTY_PREFERENCE_FIT

    report.accommodations = report.accommodations[:TARGET_ACCOMMODATION_COUNT]

    for accommodation in report.accommodations:
        accommodation.location_note = _normalize_display_text(accommodation.location_note)
        accommodation.reason = _normalize_display_text(accommodation.reason)
        accommodation.price_summary = _normalize_display_text(accommodation.price_summary)
        accommodation.room_summary = _normalize_display_text(accommodation.room_summary)
        accommodation.cancellation_note = _normalize_display_text(
            accommodation.cancellation_note
        )

    for attraction in report.attractions:
        attraction.location_note = _normalize_display_text(attraction.location_note)
        attraction.reason = _normalize_display_text(attraction.reason)

    return report


def extract_plan_report(agent_output: object) -> PlanReport:
    if isinstance(agent_output, PlanReport):
        return agent_output
    if isinstance(agent_output, dict) and "structured_response" in agent_output:
        return PlanReport.model_validate(agent_output["structured_response"])
    last_plan_report_error: ValidationError | None = None
    if isinstance(agent_output, dict):
        messages = agent_output.get("messages")
        if isinstance(messages, list):
            for message in reversed(messages):
                if (report := _message_plan_report_tool_call(message)) is not None:
                    return report
                role = _message_value(message, "role")
                message_type = _message_value(message, "type")
                if role not in {"assistant", "ai"} and message_type not in {"assistant", "ai"}:
                    continue
                if (content := _message_content_text(message)) is None:
                    continue
                for candidate in _json_candidates_from_text(content):
                    try:
                        return PlanReport.model_validate_json(candidate)
                    except ValidationError as error:
                        last_plan_report_error = error
                        continue
    if last_plan_report_error is not None:
        raise last_plan_report_error
    return PlanReport.model_validate(agent_output)


def _message_plan_report_tool_call(message: object) -> PlanReport | None:
    for tool_calls in (
        _message_value(message, "tool_calls"),
        _message_value(message, "invalid_tool_calls"),
        _message_value(_message_value(message, "additional_kwargs"), "tool_calls"),
        _message_value(_message_value(message, "additional_kwargs"), "invalid_tool_calls"),
    ):
        if not isinstance(tool_calls, list):
            continue
        for call in tool_calls:
            name, args = _tool_call_name_and_args(call)
            if name not in {"PlanReport", "plan_report"}:
                continue
            if (report := _plan_report_from_tool_args(args)) is not None:
                return report
    return None


def _tool_call_name_and_args(call: object) -> tuple[str | None, object]:
    name = _message_value(call, "name")
    args = _message_value(call, "args")
    if args is None:
        args = _message_value(call, "arguments")
    function = _message_value(call, "function")
    if function is not None:
        name = _message_value(function, "name") or name
        args = _message_value(function, "arguments") or args
    return name if isinstance(name, str) else None, args


def _plan_report_from_tool_args(args: object) -> PlanReport | None:
    try:
        if isinstance(args, str):
            return PlanReport.model_validate_json(args)
        return PlanReport.model_validate(args)
    except (TypeError, ValueError, ValidationError):
        return None


def _message_content_text(message: object) -> str | None:
    content = _message_value(message, "content")
    if isinstance(content, str) and content.strip():
        return content.strip()
    if isinstance(content, list):
        parts = [
            block["text"]
            for block in content
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ]
        text = "\n".join(parts).strip()
        return text or None
    return None


def _json_candidates_from_text(text: str) -> list[str]:
    stripped = text.strip()
    candidates = [stripped]
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3 and lines[0].startswith("```") and lines[-1].strip() == "```":
            candidates.append("\n".join(lines[1:-1]).strip())
    if (start := stripped.find("{")) != -1 and (end := stripped.rfind("}")) != -1 and start < end:
        candidates.append(stripped[start : end + 1])
    return [candidate for candidate in dict.fromkeys(candidates) if candidate]


def validate_report_display_completeness(report: PlanReport) -> None:
    if len(report.accommodations) < TARGET_ACCOMMODATION_COUNT:
        raise RuntimeError(
            "accommodations must include 6 recommendations before display "
            f"normalization; got {len(report.accommodations)}"
        )

    if not report.attractions:
        raise RuntimeError("attractions must include at least one recommendation")

    missing_attraction_fields = []
    for index, attraction in enumerate(report.attractions, start=1):
        location_note = _normalize_display_text(attraction.location_note)
        reason = _normalize_display_text(attraction.reason)
        if not location_note or not reason:
            missing_attraction_fields.append(f"{index}:{attraction.name}")

    if missing_attraction_fields:
        raise RuntimeError(
            "attractions must include location_note and reason for: "
            + ", ".join(missing_attraction_fields)
        )


def _tool_call_names(tool_calls: object) -> set[str]:
    if not isinstance(tool_calls, list):
        return set()

    names = set()
    for call in tool_calls:
        if not isinstance(call, dict):
            continue
        name = call.get("name")
        if isinstance(name, str):
            names.add(name)
            continue
        function = call.get("function")
        if isinstance(function, dict) and isinstance(function.get("name"), str):
            names.add(function["name"])
    return names


def _message_value(message: object, key: str) -> object:
    if isinstance(message, dict):
        return message.get(key)
    return getattr(message, key, None)


def _tool_call_evidence(
    tool_calls: object, message_index: int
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
                name=name,
                call_id=call_id,
                args=args,
                message_index=message_index,
            )
        )
    return calls


def _structured_tool_calls_from_message(
    message: object, message_index: int
) -> list[ToolCallEvidence]:
    calls = _tool_call_evidence(_message_value(message, "tool_calls"), message_index)
    additional_kwargs = _message_value(message, "additional_kwargs")
    if isinstance(additional_kwargs, dict):
        calls.extend(
            _tool_call_evidence(additional_kwargs.get("tool_calls"), message_index)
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


def _tool_result_evidence(
    message: object, message_index: int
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
            _message_value(message, "status") == "success"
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
    agent_output: object, tool_name: str, *, require_result_after_call: bool = False
) -> list[tuple[ToolCallEvidence, ToolResultEvidence]]:
    messages = agent_output.get("messages", []) if isinstance(agent_output, dict) else []
    calls = [
        call
        for message_index, message in enumerate(messages)
        for call in _structured_tool_calls_from_message(message, message_index)
        if call.name == tool_name
    ]
    results = {
        result.call_id: result
        for message_index, message in enumerate(messages)
        if (result := _tool_result_evidence(message, message_index)) is not None
    }
    return [
        (call, result)
        for call in calls
        if (result := results.get(call.call_id)) is not None
        and result.successful
        and (result.name is None or result.name == call.name)
        and (
            not require_result_after_call
            or result.message_index > call.message_index
        )
    ]


def _successful_tool_calls(agent_output: object, tool_name: str) -> list[ToolCallEvidence]:
    return [call for call, _ in _successful_tool_call_results(agent_output, tool_name)]


def _payload_as_dict(payload: object) -> dict[str, object]:
    if hasattr(payload, "model_dump"):
        dumped = payload.model_dump(by_alias=True)
        return dumped if isinstance(dumped, dict) else {}
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, str):
        try:
            decoded = json.loads(payload)
        except json.JSONDecodeError:
            return {}
        return decoded if isinstance(decoded, dict) else {}
    return {}


def _candidate_records_from_key(payload: object, key: str) -> list[dict[str, object]]:
    payload_dict = _payload_as_dict(payload)
    records = payload_dict.get(key)
    if not isinstance(records, list):
        return []
    return [_payload_as_dict(record) for record in records]


def _argument_value(args: dict[str, object], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = args.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _argument_text_matches(
    args: dict[str, object], keys: tuple[str, ...], expected: str
) -> bool:
    for key in keys:
        value = args.get(key)
        if value is not None and str(value).strip() == expected:
            return True
    return False


def _argument_int_matches(
    args: dict[str, object], keys: tuple[str, ...], expected: int
) -> bool:
    return _integer_argument_value(args, keys) == expected


def _argument_string_list_matches(
    args: dict[str, object], keys: tuple[str, ...], expected: list[str]
) -> bool:
    for key in keys:
        value = args.get(key)
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return value == expected
    return False


def _normalize_station_or_city(value: str) -> str:
    return value.strip().removesuffix("\u5e02")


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


def _train_candidate_call_matches_request(
    call: ToolCallEvidence, request: PlanRequest
) -> bool:
    return (
        _station_matches_requested_place(
            _argument_value(call.args, ("departure_city", "from_city", "from")),
            request.departure_city,
        )
        and _station_matches_requested_place(
            _argument_value(call.args, ("destination_city", "to_city", "to")),
            request.destination_city,
        )
        and _argument_text_matches(
            call.args,
            ("departure_date", "date", "travel_date", "train_date"),
            request.departure_date.isoformat(),
        )
        and _argument_text_matches(
            call.args,
            ("return_date",),
            request.return_date.isoformat(),
        )
        and _argument_text_matches(
            call.args,
            ("outbound_departure_time_start", "outbound_time_start"),
            request.outbound_departure_time_start,
        )
        and _argument_text_matches(
            call.args,
            ("outbound_departure_time_end", "outbound_time_end"),
            request.outbound_departure_time_end,
        )
        and _argument_text_matches(
            call.args,
            ("return_departure_time_start", "return_time_start"),
            request.return_departure_time_start,
        )
        and _argument_text_matches(
            call.args,
            ("return_departure_time_end", "return_time_end"),
            request.return_departure_time_end,
        )
    )


def validate_live_transport_evidence(
    agent_output: object,
    request: PlanRequest,
    report: PlanReport,
    *,
    require_live_transport: bool = False,
) -> None:
    verified_options = [option for option in report.transport if option.realtime_verified]
    if not verified_options and not require_live_transport:
        return

    bundle_results = _successful_tool_call_results(
        agent_output, "search_train_candidates", require_result_after_call=True
    )
    if not bundle_results:
        raise RuntimeError(
            "realtime_verified transport requires successful "
            "search_train_candidates evidence"
        )

    matching_bundle_results = [
        (call, result)
        for call, result in bundle_results
        if _train_candidate_call_matches_request(call, request)
    ]
    if not matching_bundle_results:
        raise RuntimeError(
            "realtime_verified transport requires successful "
            "search_train_candidates evidence matching the current PlanRequest"
        )

    if not verified_options:
        return

    candidate_records = [
        candidate
        for _, result in matching_bundle_results
        for key in ("outbound", "return", "return_")
        for candidate in _candidate_records_from_key(result.payload, key)
    ]
    verified_train_numbers = {
        _normalized_hotel_value(candidate.get("train_no"))
        for candidate in candidate_records
        if candidate.get("realtime_verified") is True
    }
    missing_prices = sorted(
        {
            option.train_no
            for option in verified_options
            if _normalized_hotel_value(option.train_no) not in verified_train_numbers
        }
    )
    if missing_prices:
        raise RuntimeError(
            "realtime_verified transport requires matching successful "
            "search_train_candidates bundle evidence for: "
            + ", ".join(missing_prices)
        )


def validate_live_hotel_evidence(
    agent_output: object,
    request: PlanRequest,
    report: PlanReport,
) -> None:
    verified_accommodations = [
        option for option in report.accommodations if option.realtime_verified
    ]
    if not verified_accommodations:
        return

    bundle_results = _successful_tool_call_results(
        agent_output, "search_hotel_candidates", require_result_after_call=True
    )
    if not bundle_results:
        raise RuntimeError(
            "realtime_verified accommodations require successful "
            "search_hotel_candidates evidence"
        )

    matching_bundle_results = [
        (call, result)
        for call, result in bundle_results
        if _hotel_search_call_matches_request(call, request)
    ]
    if not matching_bundle_results:
        raise RuntimeError(
            "realtime_verified accommodations require successful "
            "search_hotel_candidates evidence matching the current PlanRequest"
        )

    candidates = [
        candidate
        for _, result in matching_bundle_results
        for candidate in _candidate_records_from_key(result.payload, "candidates")
    ]
    missing_candidates = []
    missing_detail = []
    for accommodation in verified_accommodations:
        matching_candidates = [
            candidate
            for candidate in candidates
            if _hotel_search_candidate_matches(accommodation, candidate)
        ]
        if not matching_candidates:
            missing_candidates.append(accommodation.name)
            continue

        has_detailed_candidate = any(
            candidate.get("evidence_level") == "search_and_detail"
            and _hotel_detail_payload_supports_report(
                accommodation, candidate
            )
            for candidate in matching_candidates
        )
        if not has_detailed_candidate:
            missing_detail.append(accommodation.name)
    if missing_candidates or missing_detail:
        missing_phases = []
        if missing_candidates:
            missing_phases.append(
                "search_hotel_candidates for: " + ", ".join(missing_candidates)
            )
        if missing_detail:
            missing_phases.append(
                "search_and_detail candidates for: " + ", ".join(missing_detail)
            )
        raise RuntimeError(
            "realtime_verified accommodations require matching successful "
            "search_hotel_candidates bundle evidence: " + "; ".join(missing_phases)
        )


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
    return (
        stay_nights == max(1, (request.return_date - request.departure_date).days)
        and _argument_int_matches(
            call.args, ("budget_min", "budgetMin"), request.budget_min
        )
        and _argument_int_matches(
            call.args, ("budget_max", "budgetMax"), request.budget_max
        )
        and _argument_string_list_matches(
            call.args, ("preference_tags", "preferenceTags"), request.preference_tags
        )
        and _argument_text_matches(
            call.args,
            ("freeform_requirements", "freeform", "preference_freeform"),
            request.freeform_requirements,
        )
    )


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
_HOTEL_IDENTITY_NAME_KEYS = ("name", "hotelName", "hotel_name")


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
        for key in ("hotels", "results", "data"):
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
            _hotel_detail_payload_supports_report(
                accommodation, detail_result.payload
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
    return _hotel_detail_payload_supports_report(
        accommodation, detail_result.payload
    ) and (
        not identity_records
        or all(
            _hotel_identity_aliases_are_consistent(record)
            and _hotel_name_matches_or_is_missing(accommodation.name, record)
            for record in identity_records
        )
    )


def _hotel_detail_payload_supports_report(
    accommodation, payload: object
) -> bool:
    payload_values = _hotel_detail_scalar_payload_values(payload)
    populated_summaries = [
        normalized_summary
        for summary in (
            accommodation.price_summary,
            accommodation.room_summary,
            accommodation.cancellation_note,
        )
        if (normalized_summary := _normalized_hotel_value(summary)) is not None
    ]
    return bool(populated_summaries) and all(
        summary in payload_values for summary in populated_summaries
    )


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


def _message_tool_names(message: object) -> set[str]:
    names = set()
    if isinstance(message, dict):
        name = message.get("name")
        if isinstance(name, str):
            names.add(name)
        names.update(_tool_call_names(message.get("tool_calls")))
        additional_kwargs = message.get("additional_kwargs")
        if isinstance(additional_kwargs, dict):
            names.update(_tool_call_names(additional_kwargs.get("tool_calls")))
    name = getattr(message, "name", None)
    if isinstance(name, str):
        names.add(name)
    names.update(_tool_call_names(getattr(message, "tool_calls", None)))
    additional_kwargs = getattr(message, "additional_kwargs", None)
    if isinstance(additional_kwargs, dict):
        names.update(_tool_call_names(additional_kwargs.get("tool_calls")))
    return names


def tool_attempts_from_output(agent_output: object) -> set[str]:
    messages = agent_output.get("messages", []) if isinstance(agent_output, dict) else []
    attempts: set[str] = set()
    for message in messages:
        attempts.update(_message_tool_names(message))
    return attempts


def validate_required_evidence(agent_output: object) -> None:
    attempted = tool_attempts_from_output(agent_output)
    missing_groups = [
        group for group, names in REQUIRED_TOOL_NAMES.items() if attempted.isdisjoint(names)
    ]
    if missing_groups:
        raise RuntimeError(
            "required evidence tools were not attempted: " + ", ".join(missing_groups)
        )


def _invoke_agent(agent, message: str, thread_id: str) -> object:
    return agent.invoke(
        {"messages": [{"role": "user", "content": message}]},
        config={"configurable": {"thread_id": thread_id}},
    )


def _downgrade_accommodations_to_non_realtime_guidance(
    agent_output: object, report: PlanReport, request: PlanRequest
) -> None:
    for accommodation in report.accommodations:
        if not accommodation.realtime_verified:
            _clear_accommodation_verified_details(accommodation)
            continue
        accommodation_report = report.model_copy(
            update={"accommodations": [accommodation]}
        )
        try:
            validate_live_hotel_evidence(agent_output, request, accommodation_report)
        except RuntimeError:
            _downgrade_accommodation_to_non_realtime_guidance(accommodation, request)


def _downgrade_accommodation_to_non_realtime_guidance(
    accommodation, request: PlanRequest
) -> None:
    accommodation.name = f"{request.destination_city} accommodation guidance"
    accommodation.reason = (
        "Hotel availability, room types, prices, and cancellation terms were "
        "not verified in real time; compare current options before booking."
    )
    accommodation.location_note = f"{request.destination_city}交通便利或主要商圈周边"
    accommodation.realtime_verified = False
    _clear_accommodation_verified_details(accommodation)


def _clear_accommodation_verified_details(accommodation) -> None:
    accommodation.hotel_id = ""
    accommodation.price_summary = ""
    accommodation.room_summary = ""
    accommodation.cancellation_note = ""


def _runtime_error_allows_hotel_downgrade(error: RuntimeError) -> bool:
    return str(error).startswith("realtime_verified accommodations")


def _validate_agent_output(
    agent: object,
    agent_output: object,
    request: PlanRequest,
) -> PlanReport:
    report = extract_plan_report(agent_output)
    validate_required_evidence(agent_output)
    validate_live_transport_evidence(
        agent_output,
        request,
        report,
        require_live_transport=agent_requires_live_transport(agent),
    )
    validate_live_hotel_evidence(agent_output, request, report)
    _downgrade_accommodations_to_non_realtime_guidance(
        agent_output, report, request
    )
    validate_report_display_completeness(report)
    return normalize_plan_report_for_display(report, request)


def run_agent_with_repair(
    agent,
    request: PlanRequest,
    progress: Callable[[str, str], None],
) -> PlanReport:
    progress("agent_startup", "Creating travel butler agent runtime.")
    message = build_agent_user_message(request)
    thread_id = uuid4().hex
    progress("agent_generation", "Gathering evidence and generating structured report.")
    first_output = _invoke_agent(agent, message, thread_id)

    try:
        progress("validation", "Validating structured PlanReport output.")
        return _validate_agent_output(agent, first_output, request)
    except (ValidationError, ValueError, RuntimeError) as first_error:
        progress("repair", "Repairing invalid structured report once.")
        repair_message = (
            f"{message}\n\nThe previous output was invalid: {first_error}. "
            "Return a complete PlanReport."
        )
        repaired_output = _invoke_agent(agent, repair_message, thread_id)
        try:
            progress("validation", "Validating repaired PlanReport output.")
            return _validate_agent_output(agent, repaired_output, request)
        except (ValidationError, ValueError) as repair_error:
            raise RuntimeError(
                "Agent did not return a valid PlanReport after one repair attempt: "
                f"{repair_error}"
            ) from repair_error
        except RuntimeError as repair_error:
            if not _runtime_error_allows_hotel_downgrade(repair_error):
                raise RuntimeError(
                    "Agent did not return a valid PlanReport after one repair attempt: "
                    f"{repair_error}"
                ) from repair_error
            report = extract_plan_report(repaired_output)
            _downgrade_accommodations_to_non_realtime_guidance(
                repaired_output, report, request
            )
            validate_report_display_completeness(report)
            return normalize_plan_report_for_display(report, request)
