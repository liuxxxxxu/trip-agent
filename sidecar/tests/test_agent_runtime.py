from datetime import date
import threading
import time

import pytest

import travel_planner_agent.agent_runtime as agent_runtime
from travel_planner_agent.agent_runtime import (
    PrefetchedEvidence,
    agent_requires_live_hotel,
    build_agent_user_message,
    extract_plan_report,
    mark_live_hotel_required,
    run_agent_with_repair,
    run_agent_with_repair_async,
    tool_attempts_from_output,
    validate_hotel_reasons,
    validate_live_hotel_evidence,
    validate_live_transport_evidence,
    validate_required_evidence,
)
from travel_planner_agent.deadline import GenerationDeadline
from travel_planner_agent.schemas import (
    AccommodationOption,
    PlanReport,
    PlanRequest,
    Recommendation,
    TransportOption,
)


def sample_request() -> PlanRequest:
    return PlanRequest(
        departure_city="Shanghai",
        destination_city="Hangzhou",
        departure_date=date(2026, 8, 10),
        return_date=date(2026, 8, 12),
        outbound_departure_time_start="08:00",
        outbound_departure_time_end="12:00",
        return_departure_time_start="14:00",
        return_departure_time_end="19:00",
        budget_min=1500,
        budget_max=3000,
        preference_tags=["food", "relaxed"],
        freeform_requirements="near subway",
    )


def test_verified_hotel_reason_keeps_evidence_and_avoids_stock_template():
    accommodation = AccommodationOption(
        name="\u957f\u6c99\u9ec4\u571f\u5cad\u9152\u5e97",
        reason=(
            "\u8fd9\u5bb6\u66f4\u9002\u5408\u628a\u9884\u7b97\u7559\u7ed9\u5e02\u5185\u4ea4\u901a\u548c\u9910\u996e\uff1a"
            "\u9152\u5e97\u5730\u5740\u5728\u9ec4\u571f\u5cad\u8def296\u53f7\uff0c"
            "3\u665a\u603b\u4ef7733CNY\uff1bRAG\u4f4f\u5bbf\u7ecf\u9a8c\u63d0\u793a\u9ec4\u571f\u5cad\u9002\u5408\u9884\u7b97\u578b\u6362\u4e58\uff0c"
            "\u767e\u5ea6\u5468\u8fb9POI\u8fd4\u56de\u9ec4\u571f\u5cad\u5730\u94c1\u7ad9\uff0c\u53ef\u4f5c\u4e3a\u51fa\u884c\u6838\u5bf9\u70b9\u3002"
        ),
        location_note="\u9ec4\u571f\u5cad\u8def296\u53f7",
        realtime_verified=True,
        hotel_id="hotel-1",
        price_summary="3\u665a\u603b\u4ef7733CNY",
    )

    assert "\u9ec4\u571f\u5cad\u8def296\u53f7" in accommodation.reason
    assert "733CNY" in accommodation.reason
    assert "\u9ec4\u571f\u5cad\u5730\u94c1\u7ad9" in accommodation.reason
    assert "\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9" not in accommodation.reason
    assert "\u4fbf\u4e8e\u63d0\u524d\u8bc4\u4f30\u6253\u8f66\u3001\u5730\u94c1\u6216\u6b65\u884c\u8ddd\u79bb" not in accommodation.reason
    assert "\u9002\u5408\u7528\u6765\u548c\u540c\u7247\u533a\u9152\u5e97\u6bd4\u8f83\u9884\u7b97\u4e0e\u6027\u4ef7\u6bd4" not in accommodation.reason


def test_validate_hotel_reasons_rejects_stock_template():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="No. 1 Lake Road",
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            reason="\u9760\u8fd1\u676d\u5dde\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9\uff0c\u4fbf\u4e8e\u63d0\u524d\u8bc4\u4f30\u6253\u8f66\u3001\u5730\u94c1\u6216\u6b65\u884c\u8ddd\u79bb",
            realtime_verified=True,
            hotel_id="hotel-1",
        )
    ]

    with pytest.raises(RuntimeError, match="stock hotel reason"):
        validate_hotel_reasons({}, sample_request(), report)


def test_validate_hotel_reasons_rejects_internal_tooling_language():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="No. 1 Lake Road",
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            reason="\u9152\u5e97 MCP \u67e5\u4ef7\u6210\u529f\uff0cRAG \u663e\u793a\u8fd9\u91cc\u9002\u5408\u4f4f\u5bbf\u3002",
            realtime_verified=True,
            hotel_id="hotel-1",
        )
    ]

    with pytest.raises(RuntimeError, match="internal tooling language"):
        validate_hotel_reasons({}, sample_request(), report)


def test_validate_hotel_reasons_accepts_specific_evidence_backed_reason():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="No. 1 Lake Road",
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            reason=(
                "\u8fd9\u5bb6\u4f4d\u4e8e No. 1 Lake Road\uff0c"
                "\u5f53\u524d\u53ef\u53c2\u8003\u4ef7\u683c\u4e3a CNY 350 including tax\uff0c"
                "\u623f\u578b\u663e\u793a Deluxe room available\uff0c"
                "\u9002\u5408\u63a7\u5236\u4f4f\u5bbf\u9884\u7b97\u5e76\u8854\u63a5\u897f\u6e56\u884c\u7a0b\u3002"
            ),
            realtime_verified=True,
        )
    ]

    validate_hotel_reasons({}, sample_request(), report)


def test_validate_hotel_reasons_rejects_generic_fact_free_reason():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="No. 1 Lake Road",
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            reason=(
                "This hotel works well as a city base, and the route can stay flexible."
            ),
            realtime_verified=True,
        )
    ]

    with pytest.raises(RuntimeError, match="reason does not cite hotel evidence"):
        validate_hotel_reasons({}, sample_request(), report)


def test_validate_hotel_reasons_accepts_rewritten_reason_with_valid_evidence_ref():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="Hotel A",
            reason="This works well for arrival day because it keeps the stay close to the rail hub while leaving budget room for meals.",
            realtime_verified=True,
            location_note="Hangzhou East Railway Station west square",
            price_summary="CNY 420 per night",
            room_summary="Deluxe king room",
            cancellation_note="Free cancellation before 18:00",
            evidence_refs=["hotel.location"],
        )
    ]

    validate_hotel_reasons({}, sample_request(), report)


def test_validate_hotel_reasons_rejects_invented_evidence_ref():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="Hotel A",
            reason="This works well for arrival day because it keeps the stay close to the rail hub.",
            realtime_verified=True,
            location_note="Hangzhou East Railway Station west square",
            price_summary="CNY 420 per night",
            evidence_refs=["hotel.pool"],
        )
    ]

    with pytest.raises(RuntimeError, match="invalid hotel evidence refs"):
        validate_hotel_reasons({}, sample_request(), report)


def sample_report() -> PlanReport:
    return PlanReport.model_validate(
        {
            "overview": {
                "destination": "Hangzhou",
                "date_range": "2026-08-10 to 2026-08-12",
                "trip_days": 3,
                "budget_range": "1500-3000 CNY",
                "preference_fit": "food and relaxed pace",
            },
            "transport": [],
            "weather": {
                "mode": "unavailable",
                "summary": "unavailable",
                "packing_notes": [],
            },
            "accommodations": [],
            "attractions": [],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": ["weather unavailable", "RAG unavailable"],
        }
    )


def test_build_agent_user_message_contains_structured_request_fields():
    message = build_agent_user_message(sample_request())

    assert "departure_city: Shanghai" in message
    assert "destination_city: Hangzhou" in message
    assert "departure_date: 2026-08-10" in message
    assert "return_date: 2026-08-12" in message
    assert "budget_min: 1500" in message
    assert "preference_tags: food, relaxed" in message
    assert "near subway" in message
    assert "outbound_departure_time_start: 08:00" in message
    assert "outbound_departure_time_end: 12:00" in message
    assert "return_departure_time_start: 14:00" in message
    assert "return_departure_time_end: 19:00" in message


def test_build_agent_user_message_includes_evidence_context():
    request = PlanRequest(
        departure_city="Shanghai",
        destination_city="Jinan",
        departure_date=date(2026, 7, 24),
        return_date=date(2026, 7, 27),
        outbound_departure_time_start="08:00",
        outbound_departure_time_end="10:00",
        return_departure_time_start="15:00",
        return_departure_time_end="17:00",
        budget_min=1000,
        budget_max=3000,
        preference_tags=["history"],
    )

    message = build_agent_user_message(
        request,
        evidence_context="Verified transport:\noutbound G1252 Shanghai->Jinan 08:30-12:20",
    )

    assert "outbound_departure_time_start: 08:00" in message
    assert "return_departure_time_end: 17:00" in message
    assert "Verified transport:" in message
    assert "outbound G1252 Shanghai->Jinan 08:30-12:20" in message


def test_redact_prompt_masks_urls_and_tokens():
    message = "\n".join(
        [
            "Generate a one-shot structured travel plan for this PlanRequest.",
            "departure_city: Shanghai",
            "Verified evidence context:",
            "Baidu nearby POI context for hotel candidates:",
            "- Hotel A: https://example.com/path?token=abcdefghijklmnopqrstuvwxyz",
            "- hotel_id=1234567890abcdef1234567890abcdef",
        ]
    )

    redacted = agent_runtime._redact_prompt(message)

    assert "https://example.com" not in redacted
    assert "abcdefghijklmnopqrstuvwxyz" not in redacted
    assert "<URL>" in redacted
    assert "<TOKEN>" in redacted
    assert "01 Generate a one-shot structured travel plan for this PlanRequest." in redacted
    assert "02 departure_city: Shanghai" in redacted
    assert "03 Verified evidence context:" in redacted


def test_log_first_generation_prompt_emits_redacted_output(caplog):
    request = sample_request()
    message = build_agent_user_message(
        request,
        evidence_context=(
            "Verified transport:\n"
            "outbound G1252 Shanghai->Jinan 08:30-12:20\n"
            "Verified evidence context url: https://example.com/secret"
        ),
    )

    caplog.set_level("INFO", logger="travel_planner_agent.agent_runtime")
    agent_runtime._log_first_generation_prompt("thread-1", request, message, "abc")

    logged = "\n".join(record.message for record in caplog.records)
    assert "first_generation prompt summary thread_id=thread-1" in logged
    assert "first_generation prompt redacted thread_id=thread-1" in logged
    assert "https://example.com/secret" not in logged
    assert "<URL>" in logged
    assert "outbound G1252 Shanghai->Jinan 08:30-12:20" in logged


def test_extract_plan_report_accepts_langchain_structured_response():
    report = sample_report()

    assert extract_plan_report({"structured_response": report}) is report
    assert extract_plan_report({"structured_response": report.model_dump()}) == report


def test_extract_plan_report_accepts_fenced_json_ai_message_content():
    report = sample_report()

    class FakeAIMessage:
        content = f"```json\n{report.model_dump_json()}\n```"

    assert extract_plan_report({"messages": [FakeAIMessage()]}) == report


def test_extract_plan_report_accepts_text_block_message_content():
    report = sample_report()
    output = {
        "messages": [
            {
                "content": [
                    {"type": "text", "text": f"```json\n{report.model_dump_json()}\n```"}
                ]
            }
        ]
    }

    assert extract_plan_report(output) == report


def test_extract_plan_report_accepts_wrapped_report_json_message_content():
    report = sample_report()
    output = {
        "messages": [
            {
                "content": {
                    "report": report.model_dump(mode="json"),
                }
            }
        ]
    }

    assert extract_plan_report(output) == report


def test_validate_required_evidence_accepts_required_tool_calls():
    output = {
        "messages": [
            {"type": "tool_call", "name": "get_weather_context"},
            {"type": "tool_call", "name": "get_transport_context"},
            {"type": "tool_call", "name": "search_baidu_places"},
            {"type": "tool_call", "name": "retrieve_travel_guide_context"},
        ]
    }

    validate_required_evidence(output)


def test_validate_required_evidence_accepts_direct_12306_ticket_call_for_transport():
    output = {
        "messages": [
            {"type": "tool_call", "name": "get_weather_context"},
            {"type": "tool_call", "name": "12306_query-tickets"},
            {"type": "tool_call", "name": "search_baidu_places"},
            {"type": "tool_call", "name": "retrieve_travel_guide_context"},
        ]
    }

    validate_required_evidence(output)


def test_validate_required_evidence_rejects_missing_tool_calls():
    output = {"messages": [{"type": "tool_call", "name": "get_weather_context"}]}

    with pytest.raises(RuntimeError, match="required evidence tools were not attempted"):
        validate_required_evidence(output)


class FakeMessage:
    def __init__(self, name):
        self.name = name


def test_validate_required_evidence_accepts_message_objects():
    validate_required_evidence(
        {
            "messages": [
                FakeMessage("get_weather_context"),
                FakeMessage("get_transport_context"),
                FakeMessage("search_baidu_places"),
                FakeMessage("retrieve_travel_guide_context"),
            ]
        }
    )


def test_validate_required_evidence_accepts_openai_style_tool_calls():
    validate_required_evidence(
        {
            "messages": [
                {
                    "additional_kwargs": {
                        "tool_calls": [
                            {"function": {"name": "get_weather_context"}},
                            {"function": {"name": "get_transport_context"}},
                            {"function": {"name": "search_baidu_places"}},
                            {"function": {"name": "retrieve_travel_guide_context"}},
                        ]
                    }
                }
            ]
        }
    )


def test_tool_attempts_from_output_collects_all_message_tool_names():
    assert tool_attempts_from_output(
        {
            "messages": [
                {"name": "get_weather_context"},
                {"tool_calls": [{"name": "get_transport_context"}]},
                {
                    "additional_kwargs": {
                        "tool_calls": [
                            {"function": {"name": "search_baidu_places"}},
                            {"function": {"name": "retrieve_travel_guide_context"}},
                        ]
                    }
                },
            ]
        }
    ) == {
        "get_weather_context",
        "get_transport_context",
        "search_baidu_places",
        "retrieve_travel_guide_context",
    }


def test_validate_required_evidence_extracts_every_langchain_tool_call_shape():
    class FakeAIMessage:
        tool_calls = [{"name": "retrieve_travel_guide_context"}]

    output = {
        "messages": [
            {
                "tool_calls": [
                    {"name": "get_weather_context"},
                    {"name": "get_transport_context"},
                ]
            },
            {
                "additional_kwargs": {
                    "tool_calls": [
                        {"function": {"name": "search_baidu_places"}},
                    ]
                }
            },
            FakeAIMessage(),
        ]
    }

    validate_required_evidence(output)


def verified_transport_option(direction: str, train_no: str) -> TransportOption:
    return TransportOption(
        direction=direction,
        train_no=train_no,
        departure_station="Shanghai Hongqiao" if direction == "outbound" else "Hangzhou East",
        arrival_station="Hangzhou East" if direction == "outbound" else "Shanghai Hongqiao",
        departure_time="09:00",
        arrival_time="10:00",
        duration="01:00",
        seat_summary="Second class available",
        price_summary="CNY 73",
        reason="Live option",
        realtime_verified=True,
    )


def live_ticket_messages(*, include_return: bool = True, ticket_status: str = "success", ticket_content=None):
    request = sample_request()
    ticket_content = {"trains": [{"train_no": "G123"}, {"train_no": "G456"}]} if ticket_content is None else ticket_content
    messages = [
        {
            "tool_calls": [
                {
                    "id": "outbound-ticket",
                    "name": "12306_query-tickets",
                    "args": {
                        "from_station": request.departure_city,
                        "to_station": request.destination_city,
                        "date": request.departure_date.isoformat(),
                    },
                }
            ]
        },
        {
            "type": "tool",
            "name": "12306_query-tickets",
            "tool_call_id": "outbound-ticket",
            "status": ticket_status,
            "content": ticket_content,
        },
    ]
    if include_return:
        messages.extend(
            [
                {
                    "tool_calls": [
                        {
                            "id": "return-ticket",
                            "name": "12306_query-tickets",
                            "args": {
                                "from_station": request.destination_city,
                                "to_station": request.departure_city,
                                "date": request.return_date.isoformat(),
                            },
                        }
                    ]
                },
                {
                    "type": "tool",
                    "name": "12306_query-tickets",
                    "tool_call_id": "return-ticket",
                    "status": ticket_status,
                    "content": ticket_content,
                },
            ]
        )
    return messages


def successful_price_messages(*train_numbers: str):
    messages = []
    for index, train_no in enumerate(train_numbers):
        call_id = f"price-{index}"
        messages.extend(
            [
                {
                    "tool_calls": [
                        {
                            "id": call_id,
                            "name": "12306_query-ticket-price",
                            "args": {"train_no": train_no},
                        }
                    ]
                },
                {
                    "type": "tool",
                    "name": "12306_query-ticket-price",
                    "tool_call_id": call_id,
                    "status": "success",
                    "content": {
                        "data": [
                            {
                                "train_code": train_no,
                                "prices": [{"seat": "second", "price": 73}],
                            }
                        ]
                    },
                },
            ]
        )
    return messages


def verified_accommodation() -> AccommodationOption:
    return AccommodationOption(
        name="West Lake Hotel",
        location_note="West Lake District",
        reason="Live option",
        realtime_verified=True,
        price_summary="CNY 350 including tax",
        room_summary="Deluxe room available",
        cancellation_note="Free cancellation before 18:00",
    )


def successful_hotel_messages(
    tool_name: str,
    *,
    args: dict[str, object],
    payload: object,
    call_id: str = "hotel-evidence",
    bind_search_to_request: bool = True,
):
    message_args = dict(args)
    if tool_name == "hotel_searchHotels" and bind_search_to_request:
        message_args.setdefault("city", "Hangzhou")
        message_args.setdefault("checkInDate", "2026-08-10")
        message_args.setdefault("stayNights", 2)
    return [
        {
            "tool_calls": [
                {
                    "id": call_id,
                    "name": tool_name,
                    "args": message_args,
                }
            ]
        },
        {
            "type": "tool",
            "name": tool_name,
            "tool_call_id": call_id,
            "status": "success",
            "content": payload,
        },
    ]


def matching_hotel_search_args(**overrides: object) -> dict[str, object]:
    args: dict[str, object] = {
        "city": "Hangzhou",
        "checkInDate": "2026-08-10",
        "stayNights": 2,
    }
    args.update(overrides)
    return args


def matching_hotel_evidence_messages() -> list[dict[str, object]]:
    return [
        *successful_hotel_messages(
            "hotel_searchHotels",
            args=matching_hotel_search_args(),
            payload={
                "results": [
                    {
                        "hotelName": "West Lake Hotel",
                        "address": "West Lake District",
                    }
                ]
            },
            call_id="hotel-search",
        ),
        *successful_hotel_messages(
            "hotel_getHotelDetail",
            args={"hotelName": "West Lake Hotel"},
            payload={
                "price": "CNY 350 including tax",
                "rooms": ["Deluxe room available"],
                "cancellationPolicy": "Free cancellation before 18:00",
            },
            call_id="hotel-detail",
        ),
    ]


def test_live_hotel_evidence_accepts_verified_accommodation_with_matching_search_and_detail():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    validate_live_hotel_evidence(
        {"messages": matching_hotel_evidence_messages()},
        sample_request(),
        report,
    )


def test_live_hotel_accepts_prefetched_verified_options_without_agent_tool_messages():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    validate_live_hotel_evidence(
        {"messages": []},
        sample_request(),
        report,
        prefetched_evidence=PrefetchedEvidence(live_hotels=report.accommodations),
    )


def test_local_accommodation_fallback_does_not_satisfy_realtime_evidence():
    report = sample_report()
    verified = verified_accommodation()
    fallback = verified.model_copy(update={"realtime_verified": False})
    report.accommodations = [verified]

    with pytest.raises(RuntimeError, match="realtime_verified accommodations"):
        validate_live_hotel_evidence(
            {"messages": []},
            sample_request(),
            report,
            prefetched_evidence=PrefetchedEvidence(live_hotels=[fallback]),
        )


def test_live_hotel_evidence_rejects_fabricated_location_note():
    report = sample_report()
    accommodation = verified_accommodation()
    accommodation.location_note = "Fabricated station area"
    report.accommodations = [accommodation]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {"messages": matching_hotel_evidence_messages()},
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_empty_location_note():
    report = sample_report()
    accommodation = verified_accommodation()
    accommodation.location_note = ""
    report.accommodations = [accommodation]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {"messages": matching_hotel_evidence_messages()},
            sample_request(),
            report,
        )


@pytest.mark.parametrize(
    "search_payload",
    [
        {"data": {"hotels": [{"hotelName": "West Lake Hotel"}]}},
        {"data": {"results": [{"hotelName": "West Lake Hotel"}]}},
    ],
)
def test_live_hotel_evidence_accepts_nested_search_envelope_records(search_payload):
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    validate_live_hotel_evidence(
        {
            "messages": [
                *successful_hotel_messages(
                    "hotel_searchHotels",
                    args=matching_hotel_search_args(),
                    payload=search_payload,
                    call_id="hotel-search",
                ),
                *successful_hotel_messages(
                    "hotel_getHotelDetail",
                    args={"hotelName": "West Lake Hotel"},
                    payload={
                        "address": "West Lake District",
                        "price": "CNY 350 including tax",
                        "rooms": ["Deluxe room available"],
                        "cancellationPolicy": "Free cancellation before 18:00",
                    },
                    call_id="hotel-detail",
                ),
            ]
        },
        sample_request(),
        report,
    )


def test_live_hotel_evidence_rejects_search_result_that_precedes_its_call():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="hotel_searchHotels"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    {
                        "type": "tool",
                        "name": "hotel_searchHotels",
                        "tool_call_id": "hotel-search",
                        "status": "success",
                        "content": {"hotels": [{"name": "West Lake Hotel"}]},
                    },
                    {
                        "tool_calls": [
                            {
                                "id": "hotel-search",
                                "name": "hotel_searchHotels",
                                "args": matching_hotel_search_args(),
                            }
                        ]
                    },
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={
                            "price": "CNY 350 including tax",
                            "rooms": ["Deluxe room available"],
                            "cancellationPolicy": "Free cancellation before 18:00",
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_accepts_detail_rooms_under_hotel_payload():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    validate_live_hotel_evidence(
        {
            "messages": [
                *successful_hotel_messages(
                    "hotel_searchHotels",
                    args=matching_hotel_search_args(),
                    payload={"hotels": [{"name": "West Lake Hotel"}]},
                    call_id="hotel-search",
                ),
                *successful_hotel_messages(
                    "hotel_getHotelDetail",
                    args={"hotelName": "West Lake Hotel"},
                    payload={
                        "data": {
                            "hotel": {
                                "hotelName": "West Lake Hotel",
                                "address": "West Lake District",
                                "price": "CNY 350 including tax",
                                "rooms": ["Deluxe room available"],
                                "cancellationPolicy": "Free cancellation before 18:00",
                            }
                        }
                    },
                    call_id="hotel-detail",
                ),
            ]
        },
        sample_request(),
        report,
    )


def test_live_hotel_evidence_accepts_json_text_content_blocks():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    validate_live_hotel_evidence(
        {
            "messages": [
                *successful_hotel_messages(
                    "hotel_searchHotels",
                    args=matching_hotel_search_args(),
                    payload=[
                        {
                            "type": "text",
                            "text": '{"results": [{"hotelName": "West Lake Hotel"}]}',
                        }
                    ],
                    call_id="hotel-search",
                ),
                *successful_hotel_messages(
                    "hotel_getHotelDetail",
                    args={"hotelName": "West Lake Hotel"},
                    payload=[
                        {
                            "type": "text",
                            "text": '{"address": "West Lake District", "price": "CNY 350 including tax", "rooms": ["Deluxe room available"], "cancellationPolicy": "Free cancellation before 18:00"}',
                        }
                    ],
                    call_id="hotel-detail",
                ),
            ]
        },
        sample_request(),
        report,
    )


def test_live_hotel_evidence_rejects_identity_only_detail_for_claimed_room_and_price():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            reason="Live option",
            realtime_verified=True,
            price_summary="CNY 900 per night",
            room_summary="Deluxe room available",
        )
    ]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={"place": "Hangzhou"},
                        payload={"hotels": [{"name": "West Lake Hotel"}]},
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={"hotelName": "West Lake Hotel"},
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_derives_stay_nights_from_request_dates():
    request = sample_request()
    report = sample_report()
    report.overview.trip_days = 99
    report.accommodations = [verified_accommodation()]

    validate_live_hotel_evidence(
        {
            "messages": [
                *successful_hotel_messages(
                    "hotel_searchHotels",
                    args=matching_hotel_search_args(stayNights=2),
                    payload={"hotels": [{"name": "West Lake Hotel"}]},
                    call_id="hotel-search",
                ),
                *successful_hotel_messages(
                    "hotel_getHotelDetail",
                    args={"hotelName": "West Lake Hotel"},
                    payload={
                        "address": "West Lake District",
                        "price": "CNY 350 including tax",
                        "rooms": ["Deluxe room available"],
                        "cancellationPolicy": "Free cancellation before 18:00",
                    },
                    call_id="hotel-detail",
                ),
            ]
        },
        request,
        report,
    )


def test_live_hotel_evidence_rejects_verified_accommodation_with_all_detail_summaries_empty():
    report = sample_report()
    summaries = {
        "price_summary": "",
        "room_summary": "",
        "cancellation_note": "",
    }
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="West Lake District",
            reason="Live option",
            realtime_verified=True,
            **summaries,
        )
    ]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args=matching_hotel_search_args(),
                        payload={"hotels": [{"name": "West Lake Hotel"}]},
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={
                            "price": "CNY 350 including tax",
                            "rooms": ["Deluxe room available"],
                            "cancellationPolicy": "Free cancellation before 18:00",
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


@pytest.mark.parametrize(
    ("summary_field", "fabricated_summary", "detail_payload"),
    [
        ("price_summary", "CNY 999 fabricated", {"price": "CNY 350"}),
        ("room_summary", "Penthouse fabricated", {"rooms": ["Deluxe room"]}),
        (
            "cancellation_note",
            "Free cancellation until arrival",
            {"cancellationPolicy": "Non-refundable"},
        ),
    ],
)
def test_live_hotel_evidence_rejects_fabricated_detail_summaries(
    summary_field, fabricated_summary, detail_payload
):
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            reason="Live option",
            realtime_verified=True,
            **{summary_field: fabricated_summary},
        )
    ]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args=matching_hotel_search_args(),
                        payload={"hotels": [{"name": "West Lake Hotel"}]},
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload=detail_payload,
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


@pytest.mark.parametrize(
    ("summary_field", "summary", "detail_payload"),
    [
        ("price_summary", "price", {"price": "CNY 350"}),
        ("room_summary", "room", {"room": "Deluxe"}),
        ("cancellation_note", "policy", {"cancellationPolicy": "Non-refundable"}),
    ],
)
def test_live_hotel_evidence_rejects_detail_summaries_found_only_in_property_names(
    summary_field, summary, detail_payload
):
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            reason="Live option",
            realtime_verified=True,
            **{summary_field: summary},
        )
    ]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args=matching_hotel_search_args(),
                        payload={"hotels": [{"name": "West Lake Hotel"}]},
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload=detail_payload,
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


@pytest.mark.parametrize(
    ("summary_field", "summary", "detail_payload"),
    [
        ("price_summary", "CNY 350", {"price": "CNY 3500"}),
        (
            "cancellation_note",
            "Refundable",
            {"cancellationPolicy": "Non-refundable"},
        ),
    ],
)
def test_live_hotel_evidence_rejects_detail_summary_substring_matches(
    summary_field, summary, detail_payload
):
    report = sample_report()
    summaries = {
        "price_summary": "CNY 350 including tax",
        "room_summary": "Deluxe room available",
        "cancellation_note": "Free cancellation before 18:00",
    }
    summaries[summary_field] = summary
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            reason="Live option",
            realtime_verified=True,
            **summaries,
        )
    ]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args=matching_hotel_search_args(),
                        payload={"hotels": [{"name": "West Lake Hotel"}]},
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={
                            "price": "CNY 350 including tax",
                            "rooms": ["Deluxe room available"],
                            "cancellationPolicy": "Free cancellation before 18:00",
                            **detail_payload,
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_accepts_detail_summaries_copied_from_payload():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="West Lake District",
            reason="Live option",
            realtime_verified=True,
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            cancellation_note="Free cancellation before 18:00",
        )
    ]

    validate_live_hotel_evidence(
        {
            "messages": [
                *successful_hotel_messages(
                    "hotel_searchHotels",
                    args=matching_hotel_search_args(),
                    payload={"hotels": [{"name": "West Lake Hotel"}]},
                    call_id="hotel-search",
                ),
                *successful_hotel_messages(
                    "hotel_getHotelDetail",
                    args={"hotelName": "West Lake Hotel"},
                    payload={
                        "address": "West Lake District",
                        "price": "CNY 350 including tax",
                        "rooms": ["Deluxe room available"],
                        "cancellationPolicy": "Free cancellation before 18:00",
                    },
                    call_id="hotel-detail",
                ),
            ]
        },
        sample_request(),
        report,
    )


def test_live_hotel_evidence_accepts_populated_partial_detail_summaries_from_payload():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="West Lake District",
            reason="Live option",
            realtime_verified=True,
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            cancellation_note="",
        )
    ]

    validate_live_hotel_evidence(
        {
            "messages": [
                *successful_hotel_messages(
                    "hotel_searchHotels",
                    args=matching_hotel_search_args(),
                    payload={"hotels": [{"name": "West Lake Hotel"}]},
                    call_id="hotel-search",
                ),
                *successful_hotel_messages(
                    "hotel_getHotelDetail",
                    args={"hotelName": "West Lake Hotel"},
                    payload={
                        "address": "West Lake District",
                        "price": "CNY 350 including tax",
                        "rooms": ["Deluxe room available"],
                    },
                    call_id="hotel-detail",
                ),
            ]
        },
        sample_request(),
        report,
    )


def test_live_hotel_evidence_rejects_populated_cancellation_note_absent_from_payload():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="West Lake District",
            reason="Live option",
            realtime_verified=True,
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            cancellation_note="Free cancellation before 18:00",
        )
    ]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args=matching_hotel_search_args(),
                        payload={"hotels": [{"name": "West Lake Hotel"}]},
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={
                            "price": "CNY 350 including tax",
                            "rooms": ["Deluxe room available"],
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


@pytest.mark.parametrize(
    "search_args",
    [
        {"place": "Nanjing"},
        {"place": "Hangzhou", "checkInDate": "2026-08-11"},
        {"place": "Hangzhou", "stayNights": 1},
    ],
)
def test_live_hotel_evidence_rejects_search_evidence_for_a_different_request(search_args):
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="hotel_searchHotels"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args=search_args,
                        payload={"hotels": [{"name": "West Lake Hotel"}]},
                        call_id="hotel-search",
                        bind_search_to_request=False,
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={"rooms": [{"name": "Deluxe room"}]},
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_place_mentioned_only_in_freeform_requirement():
    request = sample_request()
    request.freeform_requirements = "avoid Nanjing"
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="hotel_searchHotels"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={
                            "place": "Nanjing",
                            "checkInDate": "2026-08-10",
                            "stayNights": 2,
                        },
                        payload={"hotels": [{"name": "West Lake Hotel"}]},
                        call_id="hotel-search",
                        bind_search_to_request=False,
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={
                            "price": "CNY 350 including tax",
                            "rooms": ["Deluxe room available"],
                            "cancellationPolicy": "Free cancellation before 18:00",
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            request,
            report,
        )


def test_live_hotel_evidence_rejects_destination_prefix_match():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="hotel_searchHotels"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={
                            "city": "Hangzhou-not-the-requested-city",
                            "checkInDate": "2026-08-10",
                            "stayNights": 2,
                        },
                        payload={"hotels": [{"name": "West Lake Hotel"}]},
                        call_id="hotel-search",
                        bind_search_to_request=False,
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={
                            "price": "CNY 350 including tax",
                            "rooms": ["Deluxe room available"],
                            "cancellationPolicy": "Free cancellation before 18:00",
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


@pytest.mark.parametrize(
    "search_args",
    [
        {"checkInDate": "2026-08-10", "stayNights": 2},
        {"city": "Hangzhou", "stayNights": 2},
        {"city": "Hangzhou", "checkInDate": "2026-08-10"},
        {},
    ],
    ids=("omitted-place", "omitted-check-in", "omitted-stay-nights", "empty-args"),
)
def test_live_hotel_evidence_rejects_search_evidence_with_required_request_args_omitted(
    search_args,
):
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="hotel_searchHotels"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args=search_args,
                        payload={"hotels": [{"name": "West Lake Hotel"}]},
                        call_id="hotel-search",
                        bind_search_to_request=False,
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={
                            "price": "CNY 350 including tax",
                            "rooms": ["Deluxe room available"],
                            "cancellationPolicy": "Free cancellation before 18:00",
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_decodes_json_from_multiple_text_content_blocks():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="West Lake District",
            reason="Live option",
            realtime_verified=True,
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room",
            cancellation_note="Free cancellation before 18:00",
        )
    ]

    validate_live_hotel_evidence(
        {
            "messages": [
                *successful_hotel_messages(
                    "hotel_searchHotels",
                    args={"place": "Hangzhou"},
                    payload=[
                        {"type": "text", "text": "search metadata"},
                        {
                            "type": "text",
                            "text": '{"results": [{"hotelName": "West Lake Hotel"}]}',
                        },
                    ],
                    call_id="hotel-search",
                ),
                *successful_hotel_messages(
                    "hotel_getHotelDetail",
                    args={"hotelName": "West Lake Hotel"},
                    payload=[
                        {"type": "text", "text": "detail metadata"},
                        {
                            "type": "text",
                            "text": (
                                '{"address": "West Lake District", '
                                '"price": "CNY 350 including tax", '
                                '"rooms": ["Deluxe room"], '
                                '"cancellationPolicy": "Free cancellation before 18:00"}'
                            ),
                        },
                    ],
                    call_id="hotel-detail",
                ),
            ]
        },
        sample_request(),
        report,
    )


def test_live_hotel_evidence_rejects_search_only_evidence():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": successful_hotel_messages(
                    "hotel_searchHotels",
                    args={"city": "Hangzhou"},
                    payload={"hotels": [{"name": "West Lake Hotel"}]},
                )
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_detail_only_evidence():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="hotel_searchHotels"):
        validate_live_hotel_evidence(
            {
                "messages": successful_hotel_messages(
                "hotel_getHotelDetail",
                args={"hotelName": "West Lake Hotel"},
                payload={"rooms": [{"name": "Deluxe room"}]},
                )
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_unrelated_search_with_matching_detail():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="hotel_searchHotels"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={"city": "Hangzhou"},
                        payload={"data": [{"name": "Unrelated Hotel"}]},
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={"rooms": [{"name": "Deluxe room"}]},
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_search_substring_match_in_description():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="hotel_searchHotels"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={"city": "Hangzhou"},
                        payload={
                            "hotels": [
                                {
                                    "name": "Lakeside Hotel",
                                    "description": "Near West Lake Hotel",
                                    "address": "West Lake Hotel Road",
                                }
                            ]
                        },
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={"rooms": [{"name": "Deluxe room"}]},
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_accepts_matching_hotel_id_in_search_and_detail():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            hotel_id="hotel-123",
            location_note="West Lake District",
            reason="Live option",
            realtime_verified=True,
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            cancellation_note="Free cancellation before 18:00",
        )
    ]

    validate_live_hotel_evidence(
        {
            "messages": [
                *successful_hotel_messages(
                    "hotel_searchHotels",
                    args={"city": "Hangzhou"},
                    payload=[{"hotelId": "hotel-123", "name": "West Lake Hotel"}],
                    call_id="hotel-search",
                ),
                *successful_hotel_messages(
                    "hotel_getHotelDetail",
                    args={"hotelId": "hotel-123"},
                    payload={
                        "hotelId": "hotel-123",
                        "address": "West Lake District",
                        "price": "CNY 350 including tax",
                        "rooms": ["Deluxe room available"],
                        "cancellationPolicy": "Free cancellation before 18:00",
                    },
                    call_id="hotel-detail",
                ),
            ]
        },
        sample_request(),
        report,
    )


def test_live_hotel_evidence_rejects_matching_hotel_id_with_wrong_reported_name():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="Invented Hotel Name",
            hotel_id="hotel-123",
            reason="Live option",
            realtime_verified=True,
        )
    ]

    with pytest.raises(RuntimeError, match="hotel_searchHotels"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={"city": "Hangzhou"},
                        payload=[
                            {"hotelId": "hotel-123", "name": "West Lake Hotel"}
                        ],
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelId": "hotel-123"},
                        payload={
                            "hotelId": "hotel-123",
                            "hotelName": "West Lake Hotel",
                            "rooms": [{"name": "Deluxe room"}],
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_same_name_detail_for_different_hotel_id():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            hotel_id="selected-1",
            reason="Live option",
            realtime_verified=True,
        )
    ]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={"city": "Hangzhou"},
                        payload={
                            "hotels": [
                                {
                                    "hotelId": "selected-1",
                                    "name": "West Lake Hotel",
                                }
                            ]
                        },
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelId": "different-2", "hotelName": "West Lake Hotel"},
                        payload={
                            "hotelId": "different-2",
                            "hotelName": "West Lake Hotel",
                            "rooms": [{"name": "Deluxe room"}],
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_same_name_detail_for_search_candidate_id_when_report_id_is_omitted():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={"city": "Hangzhou"},
                        payload={
                            "hotels": [
                                {
                                    "hotelId": "selected-1",
                                    "name": "West Lake Hotel",
                                }
                            ]
                        },
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelId": "different-2", "hotelName": "West Lake Hotel"},
                        payload={
                            "hotelId": "different-2",
                            "hotelName": "West Lake Hotel",
                            "rooms": [{"name": "Deluxe room"}],
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_detail_that_precedes_matching_search():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelName": "West Lake Hotel"},
                        payload={"rooms": [{"name": "Deluxe room"}]},
                        call_id="hotel-detail",
                    ),
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={"city": "Hangzhou"},
                        payload={"hotels": [{"name": "West Lake Hotel"}]},
                        call_id="hotel-search",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_mismatched_hotel_id_in_detail_payload():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            hotel_id="selected-1",
            reason="Live option",
            realtime_verified=True,
        )
    ]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={"city": "Hangzhou"},
                        payload={
                            "hotels": [
                                {
                                    "hotelId": "selected-1",
                                    "name": "West Lake Hotel",
                                }
                            ]
                        },
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelId": "selected-1"},
                        payload={
                            "hotelId": "different-2",
                            "hotelName": "West Lake Hotel",
                            "rooms": [{"name": "Deluxe room"}],
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


@pytest.mark.parametrize(
    ("search_candidate", "detail_args", "detail_payload", "missing_phase"),
    [
        (
            {
                "hotelId": "selected-1",
                "id": "different-2",
                "name": "West Lake Hotel",
            },
            {"hotelId": "selected-1"},
            {"hotelId": "selected-1"},
            "hotel_searchHotels",
        ),
        (
            {
                "hotelId": "selected-1",
                "name": "West Lake Hotel",
                "hotelName": "Other Hotel",
            },
            {"hotelId": "selected-1"},
            {"hotelId": "selected-1"},
            "hotel_searchHotels",
        ),
        (
            {"hotelId": "selected-1", "name": "West Lake Hotel"},
            {"hotelId": "selected-1", "id": "different-2"},
            {"hotelId": "selected-1"},
            "hotel_getHotelDetail",
        ),
        (
            {"hotelId": "selected-1", "name": "West Lake Hotel"},
            {"hotelId": "selected-1"},
            {
                "hotelId": "selected-1",
                "hotel_name": "West Lake Hotel",
                "name": "Other Hotel",
            },
            "hotel_getHotelDetail",
        ),
    ],
)
def test_live_hotel_evidence_rejects_conflicting_identity_aliases(
    search_candidate, detail_args, detail_payload, missing_phase
):
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            hotel_id="selected-1",
            reason="Live option",
            realtime_verified=True,
        )
    ]

    with pytest.raises(RuntimeError, match=missing_phase):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={"city": "Hangzhou"},
                        payload={"hotels": [search_candidate]},
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args=detail_args,
                        payload=detail_payload,
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_nested_wrong_detail_name_for_canonical_hotel():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            hotel_id="selected-1",
            reason="Live option",
            realtime_verified=True,
        )
    ]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={"city": "Hangzhou"},
                        payload={
                            "hotels": [
                                {
                                    "hotelId": "selected-1",
                                    "name": "West Lake Hotel",
                                }
                            ]
                        },
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelId": "selected-1"},
                        payload={
                            "hotelId": "selected-1",
                            "data": {"hotelName": "Other Hotel"},
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_deeply_nested_wrong_detail_name():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            hotel_id="selected-1",
            reason="Live option",
            realtime_verified=True,
        )
    ]

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(
            {
                "messages": [
                    *successful_hotel_messages(
                        "hotel_searchHotels",
                        args={"city": "Hangzhou"},
                        payload={
                            "hotels": [
                                {
                                    "hotelId": "selected-1",
                                    "name": "West Lake Hotel",
                                }
                            ]
                        },
                        call_id="hotel-search",
                    ),
                    *successful_hotel_messages(
                        "hotel_getHotelDetail",
                        args={"hotelId": "selected-1"},
                        payload={
                            "hotelId": "selected-1",
                            "data": {"hotel": {"hotelName": "Other Hotel"}},
                        },
                        call_id="hotel-detail",
                    ),
                ]
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_verified_accommodation_without_successful_hotel_evidence():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="successful hotel MCP evidence"):
        validate_live_hotel_evidence({"messages": []}, sample_request(), report)


def test_live_hotel_evidence_accepts_non_verified_accommodation_without_hotel_evidence():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(name="West Lake Hotel", reason="Fallback option")
    ]

    validate_live_hotel_evidence({"messages": []}, sample_request(), report)


@pytest.mark.asyncio
async def test_run_agent_with_repair_repairs_stock_hotel_reason():
    first_report = sample_report()
    first_report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="West Lake District",
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            cancellation_note="Free cancellation before 18:00",
            reason=(
                "\u9760\u8fd1\u676d\u5dde\uff0c\u9002\u5408\u4f5c\u4e3a\u4f4f\u5bbf\u843d\u70b9\uff0c"
                "\u4fbf\u4e8e\u63d0\u524d\u8bc4\u4f30\u6253\u8f66\u3001\u5730\u94c1\u6216\u6b65\u884c\u8ddd\u79bb"
            ),
            realtime_verified=True,
        )
    ]
    repaired_report = sample_report()
    repaired_report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="West Lake District",
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            cancellation_note="Free cancellation before 18:00",
            reason=(
                "\u8fd9\u5bb6\u4f4d\u4e8e West Lake District\uff0c"
                "\u5f53\u524d\u53ef\u53c2\u8003\u4ef7\u683c\u4e3a CNY 350 including tax\uff0c"
                "\u623f\u578b\u663e\u793a Deluxe room available\uff0c"
                "\u9002\u5408\u63a7\u5236\u4f4f\u5bbf\u9884\u7b97\u5e76\u8854\u63a5\u897f\u6e56\u884c\u7a0b\u3002"
            ),
            realtime_verified=True,
        )
    ]
    calls = []

    class FakeAgent:
        async def ainvoke(self, payload, config=None):
            calls.append(payload["messages"][0]["content"])
            return {
                "structured_response": (
                    first_report if len(calls) == 1 else repaired_report
                ),
                "messages": matching_hotel_evidence_messages(),
            }

    returned = await run_agent_with_repair_async(
        FakeAgent(),
        sample_request(),
        lambda *_: None,
        evidence_context="Verified live hotel candidates from hotel MCP",
    )

    assert len(calls) == 2
    assert "invalid hotel reasons" in calls[1]
    assert returned.accommodations[0].reason.startswith("\u8fd9\u5bb6\u4f4d\u4e8e")


def test_mark_live_hotel_required_tracks_agents_without_assignable_attributes():
    agent = object()

    mark_live_hotel_required(agent, True)

    assert agent_requires_live_hotel(agent) is True
    mark_live_hotel_required(agent, False)
    assert agent_requires_live_hotel(agent) is False


def test_run_agent_with_repair_downgrades_accommodations_after_two_failed_hotel_evidence_attempts():
    first_report = sample_report()
    first_report.accommodations = [verified_accommodation(), verified_accommodation()]
    repaired_report = sample_report()
    repaired_report.accommodations = [verified_accommodation(), verified_accommodation()]
    calls = []

    class FakeAgent:
        requires_live_hotel_evidence = True

        def invoke(self, payload, config=None):
            calls.append(payload)
            return {
                "structured_response": (
                    first_report if len(calls) == 1 else repaired_report
                ),
                "messages": [
                    {"type": "tool_call", "name": "get_weather_context"},
                    {"type": "tool_call", "name": "get_transport_context"},
                    {"type": "tool_call", "name": "search_baidu_places"},
                    {"type": "tool_call", "name": "retrieve_travel_guide_context"},
                ],
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    assert returned.accommodations == []
    assert len(calls) == 2


def test_run_agent_with_repair_downgrades_only_accommodations_without_hotel_evidence():
    first_report = sample_report()
    first_report.accommodations = [verified_accommodation()]
    repaired_report = sample_report()
    supported = verified_accommodation()
    unsupported = AccommodationOption(
        name="Unsupported Hotel",
        reason="Live option",
        realtime_verified=True,
        price_summary="CNY 500 including tax",
        room_summary="Standard room available",
        cancellation_note="Non-refundable",
    )
    repaired_report.accommodations = [supported, unsupported]
    calls = []

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append(payload)
            return {
                "structured_response": (
                    first_report if len(calls) == 1 else repaired_report
                ),
                "messages": matching_hotel_evidence_messages() if len(calls) == 2 else [],
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    assert len(calls) == 2
    assert returned.accommodations[0].realtime_verified is True
    assert returned.accommodations[0].name == "West Lake Hotel"
    assert returned.accommodations[0].price_summary == "CNY 350 including tax"
    assert returned.accommodations[0].room_summary == "Deluxe room available"
    assert returned.accommodations[0].cancellation_note == "Free cancellation before 18:00"
    assert len(returned.accommodations) == 1


def test_run_agent_with_repair_removes_unverified_accommodation_without_evidence():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="Fabricated Hotel",
            reason="Fallback option",
            realtime_verified=False,
            hotel_id="fake-id",
            price_summary="CNY 1 including tax",
            room_summary="Presidential suite available",
            cancellation_note="Free cancellation forever",
        )
    ]

    class FakeAgent:
        def invoke(self, payload, config=None):
            return {
                "structured_response": report,
                "messages": [
                    {"type": "tool_call", "name": "get_weather_context"},
                    {"type": "tool_call", "name": "get_transport_context"},
                    {"type": "tool_call", "name": "search_baidu_places"},
                    {"type": "tool_call", "name": "retrieve_travel_guide_context"},
                ],
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    assert returned.accommodations == []


def test_run_agent_with_repair_downgrades_detail_result_that_precedes_its_call():
    first_report = sample_report()
    first_report.accommodations = [verified_accommodation()]
    repaired_report = sample_report()
    repaired_report.accommodations = [verified_accommodation()]
    calls = []

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append(payload)
            return {
                "structured_response": (
                    first_report if len(calls) == 1 else repaired_report
                ),
                "messages": (
                    [
                        *successful_hotel_messages(
                            "hotel_searchHotels",
                            args=matching_hotel_search_args(),
                            payload={"hotels": [{"name": "West Lake Hotel"}]},
                            call_id="hotel-search",
                        ),
                        {
                            "type": "tool",
                            "name": "hotel_getHotelDetail",
                            "tool_call_id": "hotel-detail",
                            "status": "success",
                            "content": {
                                "price": "CNY 350 including tax",
                                "rooms": ["Deluxe room available"],
                                "cancellationPolicy": "Free cancellation before 18:00",
                            },
                        },
                        {
                            "tool_calls": [
                                {
                                    "id": "hotel-detail",
                                    "name": "hotel_getHotelDetail",
                                    "args": {"hotelName": "West Lake Hotel"},
                                }
                            ]
                        },
                    ]
                    if len(calls) == 2
                    else []
                ),
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    assert len(calls) == 2
    assert returned.accommodations == []


def test_run_agent_with_repair_preserves_verified_partial_hotel_detail():
    first_report = sample_report()
    first_report.accommodations = [verified_accommodation()]
    repaired_report = sample_report()
    repaired_report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="West Lake District",
            reason="Live option",
            realtime_verified=True,
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            cancellation_note="",
        )
    ]
    calls = []

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append(payload)
            return {
                "structured_response": (
                    first_report if len(calls) == 1 else repaired_report
                ),
                "messages": (
                    matching_hotel_evidence_messages()
                    if len(calls) == 2
                    else []
                ),
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    assert len(calls) == 2
    assert returned.accommodations[0].realtime_verified is True
    assert returned.accommodations[0].price_summary == "CNY 350 including tax"
    assert returned.accommodations[0].room_summary == "Deluxe room available"
    assert returned.accommodations[0].cancellation_note == ""


def test_live_hotel_evidence_accepts_rollinggo_hotel_information_list():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="Eastern Wenlan Hotel",
            hotel_id="2865632",
            location_note="Shaoxing Road 95",
            reason="Live hotel option near the station.",
            realtime_verified=True,
            price_summary="415CNY",
            room_summary="Deluxe room available",
            cancellation_note="Free cancellation before 18:00",
        )
    ]
    output = {
        "messages": successful_hotel_messages(
            "hotel_searchHotels",
            args=matching_hotel_search_args(place="Hangzhou"),
            payload={
                "success": True,
                "hotelInformationList": [
                    {
                        "hotelId": 2865632,
                        "nameEn": "Eastern Wenlan Hotel",
                        "address": "Shaoxing Road 95",
                        "price": {"message": "1 night total: 415CNY"},
                    }
                ],
            },
            call_id="hotel-search",
        )
        + successful_hotel_messages(
            "hotel_getHotelDetail",
            args={"hotelId": 2865632},
            payload={
                "hotelId": 2865632,
                "nameEn": "Eastern Wenlan Hotel",
                "address": "Shaoxing Road 95",
                "price": "415CNY",
                "rooms": ["Deluxe room available"],
                "cancellationPolicy": "Free cancellation before 18:00",
            },
            call_id="hotel-detail",
        )
    }

    validate_live_hotel_evidence(output, sample_request(), report)


def test_live_transport_evidence_accepts_successful_ticket_calls_for_both_directions():
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]
    output = {
        "messages": live_ticket_messages() + successful_price_messages("G123", "G456")
    }

    validate_live_transport_evidence(output, sample_request(), report)


def test_live_transport_accepts_prefetched_verified_options_without_agent_tool_messages():
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]

    validate_live_transport_evidence(
        {"messages": []},
        sample_request(),
        report,
        prefetched_evidence=PrefetchedEvidence(live_transport=report.transport),
    )


def test_local_transport_fallback_does_not_satisfy_realtime_evidence():
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]
    fallback_transport = [
        option.model_copy(update={"realtime_verified": False})
        for option in report.transport
    ]

    with pytest.raises(RuntimeError, match="realtime_verified transport"):
        validate_live_transport_evidence(
            {"messages": []},
            sample_request(),
            report,
            prefetched_evidence=PrefetchedEvidence(live_transport=fallback_transport),
        )


def test_live_transport_evidence_accepts_mcp_train_date_argument():
    request = sample_request()
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]
    output = {
        "messages": [
            {
                "tool_calls": [
                    {
                        "id": "outbound-ticket",
                        "name": "12306_query-tickets",
                        "args": {
                            "from_station": request.departure_city,
                            "to_station": request.destination_city,
                            "train_date": request.departure_date.isoformat(),
                        },
                    }
                ]
            },
            {
                "type": "tool",
                "name": "12306_query-tickets",
                "tool_call_id": "outbound-ticket",
                "status": "success",
                "content": [
                    {
                        "type": "text",
                        "text": "{\"success\": true, \"trains\": [{\"train_no\": \"G123\"}]}",
                    }
                ],
            },
            {
                "tool_calls": [
                    {
                        "id": "return-ticket",
                        "name": "12306_query-tickets",
                        "args": {
                            "from_station": request.destination_city,
                            "to_station": request.departure_city,
                            "train_date": request.return_date.isoformat(),
                        },
                    }
                ]
            },
            {
                "type": "tool",
                "name": "12306_query-tickets",
                "tool_call_id": "return-ticket",
                "status": "success",
                "content": [
                    {
                        "type": "text",
                        "text": "{\"success\": true, \"trains\": [{\"train_no\": \"G456\"}]}",
                    }
                ],
            },
            *successful_price_messages("G123", "G456"),
        ]
    }

    validate_live_transport_evidence(output, request, report)


def test_live_transport_evidence_accepts_city_station_mcp_arguments():
    request = sample_request()
    request.departure_city = "上海"
    request.destination_city = "杭州"
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]
    output = {
        "messages": [
            {
                "tool_calls": [
                    {
                        "id": "outbound-ticket",
                        "name": "12306_query-tickets",
                        "args": {
                            "from_station": "上海虹桥",
                            "to_station": "杭州东",
                            "train_date": request.departure_date.isoformat(),
                        },
                    }
                ]
            },
            {
                "type": "tool",
                "name": "12306_query-tickets",
                "tool_call_id": "outbound-ticket",
                "status": "success",
                "content": [
                    {
                        "type": "text",
                        "text": "{\"success\": true, \"trains\": [{\"train_no\": \"G123\"}]}",
                    }
                ],
            },
            {
                "tool_calls": [
                    {
                        "id": "return-ticket",
                        "name": "12306_query-tickets",
                        "args": {
                            "from_station": "杭州东",
                            "to_station": "上海虹桥",
                            "train_date": request.return_date.isoformat(),
                        },
                    }
                ]
            },
            {
                "type": "tool",
                "name": "12306_query-tickets",
                "tool_call_id": "return-ticket",
                "status": "success",
                "content": [
                    {
                        "type": "text",
                        "text": "{\"success\": true, \"trains\": [{\"train_no\": \"G456\"}]}",
                    }
                ],
            },
            *successful_price_messages("G123", "G456"),
        ]
    }

    validate_live_transport_evidence(output, request, report)


def test_live_transport_evidence_accepts_json_string_tool_arguments():
    request = sample_request()
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]
    output = {
        "messages": [
            {
                "additional_kwargs": {
                    "tool_calls": [
                        {
                            "id": "outbound-ticket",
                            "function": {
                                "name": "12306_query-tickets",
                                "arguments": (
                                    f'{{"from_station":"{request.departure_city}",'
                                    f'"to_station":"{request.destination_city}",'
                                    f'"train_date":"{request.departure_date.isoformat()}"}}'
                                ),
                            },
                        }
                    ]
                }
            },
            {
                "type": "tool",
                "name": "12306_query-tickets",
                "tool_call_id": "outbound-ticket",
                "status": "success",
                "content": [
                    {
                        "type": "text",
                        "text": "{\"success\": true, \"trains\": [{\"train_no\": \"G123\"}]}",
                    }
                ],
            },
            {
                "additional_kwargs": {
                    "tool_calls": [
                        {
                            "id": "return-ticket",
                            "function": {
                                "name": "12306_query-tickets",
                                "arguments": (
                                    f'{{"from_station":"{request.destination_city}",'
                                    f'"to_station":"{request.departure_city}",'
                                    f'"train_date":"{request.return_date.isoformat()}"}}'
                                ),
                            },
                        }
                    ]
                }
            },
            {
                "type": "tool",
                "name": "12306_query-tickets",
                "tool_call_id": "return-ticket",
                "status": "success",
                "content": [
                    {
                        "type": "text",
                        "text": "{\"success\": true, \"trains\": [{\"train_no\": \"G456\"}]}",
                    }
                ],
            },
            *successful_price_messages("G123", "G456"),
        ]
    }

    validate_live_transport_evidence(output, request, report)


def test_live_transport_evidence_rejects_one_direction_only():
    report = sample_report()
    report.transport = [verified_transport_option("outbound", "G123")]
    output = {"messages": live_ticket_messages(include_return=False) + successful_price_messages("G123")}

    with pytest.raises(RuntimeError, match="outbound=True, return=False"):
        validate_live_transport_evidence(output, sample_request(), report)


@pytest.mark.parametrize(
    ("ticket_status", "ticket_content"),
    [("error", {"error": "unavailable"}), ("success", [])],
)
def test_live_transport_evidence_rejects_failed_or_empty_ticket_results(ticket_status, ticket_content):
    report = sample_report()
    report.transport = [verified_transport_option("outbound", "G123")]
    output = {
        "messages": live_ticket_messages(
            ticket_status=ticket_status, ticket_content=ticket_content
        )
        + successful_price_messages("G123")
    }

    with pytest.raises(RuntimeError, match="successful 12306 ticket evidence"):
        validate_live_transport_evidence(output, sample_request(), report)


def test_live_transport_evidence_rejects_verified_candidate_without_matching_price_lookup():
    report = sample_report()
    report.transport = [verified_transport_option("outbound", "G123")]

    with pytest.raises(RuntimeError, match="G123"):
        validate_live_transport_evidence(
            {"messages": live_ticket_messages()}, sample_request(), report
        )


def test_live_transport_evidence_rejects_ticket_payload_without_reported_train():
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]
    output = {
        "messages": live_ticket_messages(
            ticket_content={"trains": [{"train_no": "G999"}, {"train_no": "G456"}]}
        )
        + successful_price_messages("G123", "G456")
    }

    with pytest.raises(RuntimeError, match="returned 12306 ticket records.*G123"):
        validate_live_transport_evidence(output, sample_request(), report)


def test_live_transport_evidence_rejects_provider_failed_ticket_payload_with_train():
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]
    output = {
        "messages": live_ticket_messages(
            ticket_content={
                "success": False,
                "trains": [{"train_no": "G123"}, {"train_no": "G456"}],
            }
        )
        + successful_price_messages("G123", "G456")
    }

    with pytest.raises(RuntimeError, match="returned 12306 ticket records"):
        validate_live_transport_evidence(output, sample_request(), report)


def test_live_transport_evidence_rejects_price_payload_without_reported_train_price():
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]
    output = {
        "messages": live_ticket_messages()
        + [
            {
                "tool_calls": [
                    {
                        "id": "price-g123",
                        "name": "12306_query-ticket-price",
                        "args": {"train_no": "G123"},
                    }
                ]
            },
            {
                "type": "tool",
                "name": "12306_query-ticket-price",
                "tool_call_id": "price-g123",
                "status": "success",
                "content": {
                    "data": [
                        {
                            "train_code": "G999",
                            "prices": [{"seat": "second", "price": 73}],
                        }
                    ]
                },
            },
            *successful_price_messages("G456"),
        ]
    }

    with pytest.raises(RuntimeError, match="fare evidence.*G123"):
        validate_live_transport_evidence(output, sample_request(), report)


def test_live_transport_evidence_rejects_price_payload_without_actual_price_value():
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]
    output = {
        "messages": live_ticket_messages()
        + [
            {
                "tool_calls": [
                    {
                        "id": "price-g123",
                        "name": "12306_query-ticket-price",
                        "args": {"train_no": "G123"},
                    }
                ]
            },
            {
                "type": "tool",
                "name": "12306_query-ticket-price",
                "tool_call_id": "price-g123",
                "status": "success",
                "content": {
                    "data": [
                        {
                            "train_code": "G123",
                            "prices": [{"seat": "second"}],
                        }
                    ]
                },
            },
            *successful_price_messages("G456"),
        ]
    }

    with pytest.raises(RuntimeError, match="fare evidence.*G123"):
        validate_live_transport_evidence(output, sample_request(), report)


def test_live_transport_evidence_accepts_non_verified_transport_fallback():
    report = sample_report()
    fallback = verified_transport_option("outbound", "G123")
    fallback.realtime_verified = False
    report.transport = [fallback]

    validate_live_transport_evidence({"messages": []}, sample_request(), report)


def test_run_agent_with_repair_removes_verified_transport_without_live_evidence():
    report = sample_report()
    fallback = verified_transport_option("outbound", "G123")
    fallback.realtime_verified = True
    report.transport = [fallback]

    class FakeAgent:
        requires_live_transport_evidence = True

        def invoke(self, payload, config=None):
            return {
                "structured_response": report,
                "messages": [
                    {"type": "tool_call", "name": "get_weather_context"},
                    {"type": "tool_call", "name": "get_transport_context"},
                    {"type": "tool_call", "name": "search_baidu_places"},
                    {"type": "tool_call", "name": "retrieve_travel_guide_context"},
                ],
            }

    returned = run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)

    assert returned is report
    assert returned.transport == []


def test_run_agent_with_repair_removes_unverified_concrete_train_number():
    report = sample_report()
    fallback = verified_transport_option("outbound", "G9999")
    fallback.realtime_verified = False
    report.transport = [fallback]

    class FakeAgent:
        def invoke(self, payload, config=None):
            return {"structured_response": report, "messages": []}

    returned = run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)

    assert returned.transport == []


def test_run_agent_with_repair_keeps_agent_selected_attractions_without_post_validation():
    report = sample_report()
    report.attractions = [
        Recommendation(
            name="Imaginary Museum",
            location_note="West Lake",
            reason="Agent selected this attraction after using available tools.",
            realtime_verified=True,
            image_url="https://upload.wikimedia.org/example.jpg",
            image_source="Wikimedia Commons",
            image_credit="Example author",
            image_license="CC BY-SA 4.0",
            image_page_url="https://commons.wikimedia.org/wiki/File:Example.jpg",
        )
    ]

    class FakeAgent:
        def invoke(self, payload, config=None):
            return {"structured_response": report, "messages": []}

    returned = run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)

    assert returned.attractions == report.attractions
    assert returned.attractions[0].image_url == "https://upload.wikimedia.org/example.jpg"


def _run_report_with_baidu_attractions(
    report: PlanReport, tool_attractions: list[dict[str, object]]
) -> PlanReport:
    class FakeAgent:
        def invoke(self, payload, config=None):
            return {
                "structured_response": report,
                "messages": [
                    {
                        "tool_calls": [
                            {
                                "id": "baidu-places",
                                "name": "search_baidu_places",
                                "args": {"destination_city": "Hangzhou"},
                            }
                        ]
                    },
                    {
                        "type": "tool",
                        "name": "search_baidu_places",
                        "tool_call_id": "baidu-places",
                        "status": "success",
                        "content": tool_attractions,
                    },
                ],
            }

    return run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )


def _baidu_attraction(index: int) -> dict[str, object]:
    return {
        "name": f"Attraction {index}",
        "reason": f"Tool reason {index}",
        "location_note": f"Verified address {index}",
        "realtime_verified": True,
        "image_url": f"https://upload.wikimedia.org/attraction-{index}.jpg",
        "image_source": "Wikimedia Commons",
        "image_credit": f"Author {index}",
        "image_license": "CC BY-SA 4.0",
        "image_page_url": f"https://commons.wikimedia.org/wiki/File:Attraction_{index}.jpg",
    }


def test_run_agent_with_repair_keeps_agent_attraction_fields_from_structured_report():
    report = sample_report()
    report.attractions = [
        Recommendation(
            name="Attraction 0",
            reason="Personalized model reason",
            location_note="Fabricated address",
            realtime_verified=False,
            image_url="https://example.com/fabricated.jpg",
            image_source="Fabricated source",
            image_credit="Fabricated author",
            image_license="Fabricated license",
            image_page_url="https://example.com/fabricated-page",
        )
    ]

    returned = _run_report_with_baidu_attractions(report, [_baidu_attraction(0)])

    assert len(returned.attractions) == 1
    attraction = returned.attractions[0]
    assert attraction.name == "Attraction 0"
    assert attraction.reason == "Personalized model reason"
    assert attraction.location_note == "Fabricated address"
    assert attraction.realtime_verified is False
    assert attraction.image_url == "https://example.com/fabricated.jpg"
    assert attraction.image_source == "Fabricated source"
    assert attraction.image_credit == "Fabricated author"
    assert attraction.image_license == "Fabricated license"
    assert attraction.image_page_url == "https://example.com/fabricated-page"


def test_run_agent_with_repair_keeps_agent_selected_attraction_order_and_duplicates():
    report = sample_report()
    report.attractions = [
        Recommendation(
            name="Attraction 4",
            reason="Model selected this attraction twice",
            realtime_verified=True,
        ),
        Recommendation(
            name="Attraction 4",
            reason="Duplicate model selection",
            realtime_verified=True,
        ),
    ]
    tool_attractions = [_baidu_attraction(index) for index in range(6)]
    tool_attractions.insert(2, _baidu_attraction(1))

    returned = _run_report_with_baidu_attractions(report, tool_attractions)

    assert [item.name for item in returned.attractions] == [
        "Attraction 4",
        "Attraction 4",
    ]
    assert returned.attractions[0].reason == "Model selected this attraction twice"
    assert not any(
        "fewer than six verified Baidu attractions" in reminder
        for reminder in returned.practical_reminders
    )


def test_run_agent_with_repair_keeps_agent_attractions_without_shortfall_rewrite():
    report = sample_report()
    report.attractions = [
        Recommendation(
            name="Attraction 1",
            reason="Model-selected subset",
            realtime_verified=True,
        ),
        Recommendation(
            name="Invented Attraction",
            reason="Unsupported model addition",
            realtime_verified=True,
        ),
    ]

    returned = _run_report_with_baidu_attractions(
        report,
        [_baidu_attraction(0), _baidu_attraction(1), _baidu_attraction(0)],
    )

    assert [item.name for item in returned.attractions] == [
        "Attraction 1",
        "Invented Attraction",
    ]
    assert all(item.realtime_verified for item in returned.attractions)
    assert not any(
        "fewer than six verified Baidu attractions" in reminder
        for reminder in returned.practical_reminders
    )


def test_run_agent_with_repair_does_not_filter_agent_selected_lodging_named_attractions():
    report = sample_report()
    report.attractions = [
        Recommendation(
            name="上海陆家嘴浦东南路亚朵酒店",
            reason="Model treated a hotel as an attraction.",
            location_note="浦东南路1351号",
            realtime_verified=True,
        ),
        Recommendation(
            name="东方明珠广播电视塔",
            reason="Model selected a real attraction.",
            location_note="世纪大道1号",
            realtime_verified=True,
        ),
    ]

    returned = _run_report_with_baidu_attractions(
        report,
        [
            {
                "name": "上海陆家嘴浦东南路亚朵酒店",
                "reason": "Tool returned lodging POI",
                "location_note": "浦东南路1351号",
                "realtime_verified": True,
                "tag": "酒店;住宿服务",
            },
            {
                "name": "东方明珠广播电视塔",
                "reason": "Tool returned attraction POI",
                "location_note": "世纪大道1号",
                "realtime_verified": True,
                "tag": "旅游景点;观光塔",
            },
        ],
    )

    assert [item.name for item in returned.attractions] == [
        "上海陆家嘴浦东南路亚朵酒店",
        "东方明珠广播电视塔",
    ]
    assert returned.attractions[0].reason == "Model treated a hotel as an attraction."


def test_run_agent_with_repair_preserves_tool_returned_area_fallback_without_shortfall_reminder():
    report = sample_report()
    report.attractions = [
        Recommendation(
            name="Hangzhou Core Scenic Area",
            reason="Model-personalized fallback reason",
            location_note="Fabricated location",
            realtime_verified=False,
            image_url="https://example.com/fabricated.jpg",
            image_source="Fabricated source",
            image_credit="Fabricated credit",
            image_license="Fabricated license",
            image_page_url="https://example.com/fabricated-page",
        )
    ]
    tool_fallback = {
        "name": "Hangzhou Core Scenic Area",
        "reason": "Tool-provided area-level guidance",
        "location_note": "Central city or major scenic area",
        "realtime_verified": False,
        "image_url": "",
        "image_source": "",
        "image_credit": "",
        "image_license": "",
        "image_page_url": "",
    }

    returned = _run_report_with_baidu_attractions(report, [tool_fallback])

    assert len(returned.attractions) == 1
    attraction = returned.attractions[0]
    assert attraction.name == "Hangzhou Core Scenic Area"
    assert attraction.reason == "Model-personalized fallback reason"
    assert attraction.location_note == "Fabricated location"
    assert attraction.realtime_verified is False
    assert attraction.image_url == "https://example.com/fabricated.jpg"
    assert attraction.image_source == "Fabricated source"
    assert attraction.image_credit == "Fabricated credit"
    assert attraction.image_license == "Fabricated license"
    assert attraction.image_page_url == "https://example.com/fabricated-page"
    assert not any(
        "fewer than six verified Baidu attractions" in reminder
        for reminder in returned.practical_reminders
    )


def test_run_agent_with_repair_keeps_verified_attraction_from_tool_message_without_status():
    report = sample_report()
    report.attractions = [
        Recommendation(
            name="九溪十八涧",
            location_note="浙江省杭州市西湖区西湖风景名胜区内",
            reason="百度地图实时POI显示这是杭州的可核验景点。",
            realtime_verified=True,
        )
    ]

    class FakeToolMessage:
        name = "search_baidu_places"
        tool_call_id = "baidu-places"
        content = '[{"name": "九溪十八涧", "location_note": "浙江省杭州市西湖区西湖风景名胜区内"}]'

    class FakeAgent:
        def invoke(self, payload, config=None):
            return {
                "structured_response": report,
                "messages": [
                    {
                        "tool_calls": [
                            {
                                "id": "baidu-places",
                                "name": "search_baidu_places",
                                "args": {"destination_city": "Hangzhou"},
                            }
                        ]
                    },
                    FakeToolMessage(),
                ],
            }

    returned = run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)

    assert len(returned.attractions) == 1
    assert returned.attractions[0].name == "九溪十八涧"


def test_run_agent_with_repair_keeps_verified_attraction_from_tool_message_artifact_models():
    report = sample_report()
    report.attractions = [
        Recommendation(
            name="九溪十八涧",
            location_note="浙江省杭州市西湖区西湖风景名胜区内",
            reason="百度地图实时POI显示这是杭州的可核验景点。",
            realtime_verified=True,
        )
    ]

    class FakeToolMessage:
        name = "search_baidu_places"
        tool_call_id = "baidu-places"
        status = "success"
        artifact = [
            Recommendation(
                name="九溪十八涧",
                location_note="浙江省杭州市西湖区西湖风景名胜区内",
                reason="百度地图实时POI显示这是杭州的可核验景点。",
                realtime_verified=True,
            )
        ]
        content = "tool output"

    class FakeAgent:
        def invoke(self, payload, config=None):
            return {
                "structured_response": report,
                "messages": [
                    {
                        "tool_calls": [
                            {
                                "id": "baidu-places",
                                "name": "search_baidu_places",
                                "args": {"destination_city": "Hangzhou"},
                            }
                        ]
                    },
                    FakeToolMessage(),
                ],
            }

    returned = run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)

    assert len(returned.attractions) == 1
    assert returned.attractions[0].name == "九溪十八涧"


def test_run_agent_with_repair_keeps_agent_attraction_when_baidu_payload_failed():
    report = sample_report()
    report.attractions = [
        Recommendation(
            name="Imaginary Museum",
            location_note="West Lake",
            reason="Agent claimed live Baidu evidence.",
            realtime_verified=True,
        )
    ]

    class FakeAgent:
        def invoke(self, payload, config=None):
            return {
                "structured_response": report,
                "messages": [
                    {
                        "tool_calls": [
                            {
                                "id": "baidu-places",
                                "name": "search_baidu_places",
                                "args": {"destination_city": "Hangzhou"},
                            }
                        ]
                    },
                    {
                        "type": "tool",
                        "name": "search_baidu_places",
                        "tool_call_id": "baidu-places",
                        "status": "success",
                        "content": {
                            "success": False,
                            "results": [{"name": "Imaginary Museum"}],
                        },
                    },
                ],
            }

    returned = run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)

    assert returned.attractions == report.attractions


def test_run_agent_with_repair_keeps_agent_attraction_when_baidu_status_failed():
    report = sample_report()
    report.attractions = [
        Recommendation(
            name="Imaginary Museum",
            location_note="West Lake",
            reason="Agent claimed live Baidu evidence.",
            realtime_verified=True,
        )
    ]

    class FakeAgent:
        def invoke(self, payload, config=None):
            return {
                "structured_response": report,
                "messages": [
                    {
                        "tool_calls": [
                            {
                                "id": "baidu-places",
                                "name": "search_baidu_places",
                                "args": {"destination_city": "Hangzhou"},
                            }
                        ]
                    },
                    {
                        "type": "tool",
                        "name": "search_baidu_places",
                        "tool_call_id": "baidu-places",
                        "status": "success",
                        "content": {
                            "status": 1,
                            "results": [{"name": "Imaginary Museum"}],
                        },
                    },
                ],
            }

    returned = run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)

    assert returned.attractions == report.attractions


def test_live_hotel_evidence_rejects_location_note_backed_only_by_price_field():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="West Lake Hotel",
            location_note="CNY 350 including tax",
            reason="Live option",
            realtime_verified=True,
            price_summary="CNY 350 including tax",
            room_summary="Deluxe room available",
            cancellation_note="Free cancellation before 18:00",
        )
    ]
    output = {
        "messages": successful_hotel_messages(
            "hotel_searchHotels",
            args={"hotelName": "West Lake Hotel"},
            payload={
                "hotels": [
                    {
                        "name": "West Lake Hotel",
                        "address": "West Lake District",
                        "price": "CNY 350 including tax",
                    }
                ]
            },
            call_id="hotel-search",
        )
        + successful_hotel_messages(
            "hotel_getHotelDetail",
            args={"hotelName": "West Lake Hotel"},
            payload={
                "hotelName": "West Lake Hotel",
                "address": "West Lake District",
                "price": "CNY 350 including tax",
                "rooms": ["Deluxe room available"],
                "cancellationPolicy": "Free cancellation before 18:00",
            },
            call_id="hotel-detail",
        )
    }

    with pytest.raises(RuntimeError, match="hotel_getHotelDetail"):
        validate_live_hotel_evidence(output, sample_request(), report)


def test_run_agent_with_repair_returns_valid_report_when_evidence_is_incomplete():
    report = sample_report()
    calls = []

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append(payload)
            return {
                "structured_response": report,
                "messages": [{"type": "tool_call", "name": "get_weather_context"}],
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    assert returned is report
    assert len(calls) == 1


def test_run_agent_with_repair_returns_valid_report_after_first_invalid_output():
    calls = []
    report = sample_report()

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append((payload, config))
            if len(calls) == 1:
                return {"structured_response": {"overview": {"destination": "Hangzhou"}}}
            return {
                "structured_response": report,
                "messages": [
                    {"type": "tool_call", "name": "get_weather_context"},
                    {"type": "tool_call", "name": "get_transport_context"},
                    {"type": "tool_call", "name": "search_baidu_places"},
                    {"type": "tool_call", "name": "retrieve_travel_guide_context"},
                ],
            }

    stages = []

    assert run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: stages.append(stage)
    ) == report
    assert len(calls) == 2
    configs = [config for _, config in calls]
    assert all(config is not None for config in configs)
    assert {config["configurable"]["thread_id"] for config in configs} == {
        configs[0]["configurable"]["thread_id"]
    }
    assert stages == ["agent_startup", "agent_generation", "validation", "repair", "validation"]


def test_run_agent_with_repair_raises_clear_error_after_repair_failure():
    class FakeAgent:
        def invoke(self, payload, config=None):
            return {"structured_response": {"overview": {"destination": "Hangzhou"}}}

    with pytest.raises(RuntimeError, match="Agent did not return a valid PlanReport"):
        run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)


def test_run_agent_with_repair_error_includes_repair_failure_reason_for_invalid_structure():
    class FakeAgent:
        def invoke(self, payload, config=None):
            return {"structured_response": {"overview": {"destination": "Hangzhou"}}}

    with pytest.raises(RuntimeError) as exc_info:
        run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)

    assert "Field required" in str(exc_info.value)


def test_run_agent_with_repair_times_out_hanging_initial_generation_promptly(monkeypatch):
    monkeypatch.setattr(agent_runtime, "AGENT_INVOCATION_TIMEOUT_SECONDS", 0.01)

    class HangingAgent:
        def invoke(self, payload, config=None):
            threading.Event().wait()

    start = time.monotonic()
    with pytest.raises(
        RuntimeError,
        match=r"Agent invocation timed out during first_generation after 0.01 seconds",
    ):
        run_agent_with_repair(
            HangingAgent(), sample_request(), lambda stage, message: None
        )

    assert time.monotonic() - start < 0.5


def test_run_agent_with_repair_reports_agent_timeout_when_deadline_expires_during_initial_generation():
    class HangingAgent:
        def invoke(self, payload, config=None):
            threading.Event().wait()

    start = time.monotonic()
    with pytest.raises(
        RuntimeError,
        match=r"Agent invocation timed out during first_generation after .* seconds",
    ):
        run_agent_with_repair(
            HangingAgent(),
            sample_request(),
            lambda stage, message: None,
            deadline=GenerationDeadline(0.01),
        )

    assert time.monotonic() - start < 0.5


def test_run_agent_with_repair_wraps_first_generation_invoke_exception():
    class FailingAgent:
        def invoke(self, payload, config=None):
            raise OSError("provider connection lost")

    with pytest.raises(
        RuntimeError,
        match=r"Agent invocation failed during first_generation: provider connection lost",
    ):
        run_agent_with_repair(
            FailingAgent(), sample_request(), lambda stage, message: None
        )


def test_run_agent_with_repair_wraps_repair_invoke_exception():
    calls = 0

    class FailingAgent:
        def invoke(self, payload, config=None):
            nonlocal calls
            calls += 1
            if calls == 1:
                return {"structured_response": {"overview": {"destination": "Hangzhou"}}}
            raise TimeoutError("model timed out")

    with pytest.raises(
        RuntimeError,
        match=r"Agent invocation failed during repair_generation: model timed out",
    ):
        run_agent_with_repair(
            FailingAgent(), sample_request(), lambda stage, message: None
        )


def test_run_agent_with_repair_times_out_hanging_repair_generation_promptly(monkeypatch):
    monkeypatch.setattr(agent_runtime, "AGENT_INVOCATION_TIMEOUT_SECONDS", 0.01)
    calls = 0

    class HangingRepairAgent:
        def invoke(self, payload, config=None):
            nonlocal calls
            calls += 1
            if calls == 1:
                return {"structured_response": {"overview": {"destination": "Hangzhou"}}}
            threading.Event().wait()

    start = time.monotonic()
    with pytest.raises(
        RuntimeError,
        match=r"Agent invocation timed out during repair_generation after 0.01 seconds",
    ):
        run_agent_with_repair(
            HangingRepairAgent(), sample_request(), lambda stage, message: None
        )

    assert time.monotonic() - start < 0.5


@pytest.mark.asyncio
async def test_run_agent_with_repair_accepts_rewritten_hotel_reason_with_evidence_ref():
    calls = []
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name="Hotel A",
            reason="A practical arrival-day base because it keeps the stay close to the rail hub while preserving budget flexibility.",
            realtime_verified=True,
            location_note="Hangzhou East Railway Station west square",
            price_summary="CNY 420 per night",
            room_summary="Deluxe king room",
            cancellation_note="Free cancellation before 18:00",
            evidence_refs=["hotel.location"],
        )
    ]

    class FakeAgent:
        async def ainvoke(self, payload, config=None):
            calls.append((payload, config))
            return {
                "structured_response": report,
                "messages": [],
            }

    returned = await run_agent_with_repair_async(
        FakeAgent(),
        sample_request(),
        lambda stage, message: None,
        prefetched_evidence=PrefetchedEvidence(live_hotels=report.accommodations),
    )

    assert returned == report
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_run_agent_with_repair_uses_prefetched_hotels_without_reason_validation():
    calls = []
    report = sample_report()
    report.accommodations = []
    selected_hotels = [
        AccommodationOption(
            name=f"Hotel {index}",
            reason=f"Model-selected trip-fit reason {index}.",
            realtime_verified=True,
            hotel_id=f"hotel-{index}",
            location_note=f"Location {index}",
            price_summary=f"CNY {400 + index}",
        )
        for index in range(1, 7)
    ]

    class FakeAgent:
        async def ainvoke(self, payload, config=None):
            calls.append((payload, config))
            return {
                "structured_response": report,
                "messages": [],
            }

    returned = await run_agent_with_repair_async(
        FakeAgent(),
        sample_request(),
        lambda stage, message: None,
        prefetched_evidence=PrefetchedEvidence(live_hotels=selected_hotels),
    )

    assert returned.accommodations == selected_hotels
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_run_agent_with_repair_removes_invalid_unrefetched_hotel_after_repair():
    calls = []

    def invalid_report() -> PlanReport:
        report = sample_report()
        report.accommodations = [
            AccommodationOption(
                name="Hotel A",
                reason="A practical arrival-day base because it keeps the stay close to the rail hub while preserving budget flexibility.",
                realtime_verified=True,
                location_note="Hangzhou East Railway Station west square",
                price_summary="CNY 420 per night",
                evidence_refs=["hotel.pool"],
            )
        ]
        return report

    class FakeAgent:
        async def ainvoke(self, payload, config=None):
            calls.append((payload, config))
            return {
                "structured_response": invalid_report(),
                "messages": [],
            }

    returned = await run_agent_with_repair_async(
        FakeAgent(),
        sample_request(),
        lambda stage, message: None,
    )

    assert returned.accommodations == []
    assert len(calls) == 2
