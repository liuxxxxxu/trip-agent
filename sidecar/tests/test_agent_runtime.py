from datetime import date

import pytest
from pydantic import ValidationError

from travel_planner_agent.agent_runtime import (
    agent_requires_live_hotel,
    build_agent_user_message,
    extract_plan_report,
    mark_live_hotel_required,
    normalize_plan_report_for_display,
    _station_matches_requested_place,
    run_agent_with_repair,
    tool_attempts_from_output,
    validate_live_hotel_evidence,
    validate_live_transport_evidence,
    validate_required_evidence,
)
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
            "accommodations": [
                {
                    "name": f"Hotel {index}",
                    "reason": f"Convenient option {index}",
                    "location_note": f"Area {index}",
                }
                for index in range(6)
            ],
            "attractions": [
                {
                    "name": "West Lake",
                    "reason": "Easy to visit at a relaxed pace",
                    "location_note": "West Lake scenic area",
                }
            ],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": ["weather unavailable", "RAG unavailable"],
        }
    )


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


def verified_accommodation() -> AccommodationOption:
    return AccommodationOption(
        name="West Lake Hotel",
        hotel_id="hotel-123",
        reason="Live option",
        realtime_verified=True,
        price_summary="CNY 350 including tax",
        room_summary="Deluxe room available",
        cancellation_note="Free cancellation before 18:00",
    )


def required_tool_messages(*, include_train: bool = True, include_hotel: bool = True):
    messages = [{"type": "tool_call", "name": "get_weather_context"}]
    if include_train:
        messages.append({"type": "tool_call", "name": "search_train_candidates"})
    if include_hotel:
        messages.append({"type": "tool_call", "name": "search_hotel_candidates"})
    messages.extend(
        [
            {"type": "tool_call", "name": "search_baidu_places"},
            {"type": "tool_call", "name": "retrieve_travel_guide_context"},
        ]
    )
    return messages


def successful_tool_messages(
    tool_name: str, payload: object, args: dict[str, object] | None = None
):
    call_id = f"{tool_name}-call"
    return [
        {
            "tool_calls": [
                {
                    "id": call_id,
                    "name": tool_name,
                    "args": args or {},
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


def train_bundle_payload() -> dict[str, object]:
    return {
        "outbound": [verified_transport_option("outbound", "G123").model_dump()],
        "return": [verified_transport_option("return", "G456").model_dump()],
        "evidence_status": "available",
        "message": "live train candidates",
    }


def hotel_bundle_payload() -> dict[str, object]:
    return {
        "candidates": [
            {
                **verified_accommodation().model_dump(),
                "evidence_level": "search_and_detail",
            }
        ],
        "evidence_status": "available",
        "message": "live hotel candidates",
    }


def successful_required_evidence_messages():
    return [
        *required_tool_messages(),
        *successful_tool_messages(
            "search_train_candidates",
            train_bundle_payload(),
            train_bundle_args(),
        ),
        *successful_tool_messages(
            "search_hotel_candidates",
            hotel_bundle_payload(),
            hotel_bundle_args(),
        ),
    ]


def train_bundle_args(**overrides) -> dict[str, object]:
    request = sample_request()
    args = {
        "departure_city": request.departure_city,
        "destination_city": request.destination_city,
        "departure_date": request.departure_date.isoformat(),
        "return_date": request.return_date.isoformat(),
        "outbound_departure_time_start": request.outbound_departure_time_start,
        "outbound_departure_time_end": request.outbound_departure_time_end,
        "return_departure_time_start": request.return_departure_time_start,
        "return_departure_time_end": request.return_departure_time_end,
    }
    args.update(overrides)
    return args


def hotel_bundle_args(**overrides) -> dict[str, object]:
    request = sample_request()
    args = {
        "destination_city": request.destination_city,
        "check_in_date": request.departure_date.isoformat(),
        "stay_nights": max(1, (request.return_date - request.departure_date).days),
        "budget_min": request.budget_min,
        "budget_max": request.budget_max,
        "preference_tags": request.preference_tags,
        "freeform_requirements": request.freeform_requirements,
    }
    args.update(overrides)
    return args


def test_build_agent_user_message_contains_structured_request_fields():
    message = build_agent_user_message(sample_request())

    assert "departure_city: Shanghai" in message
    assert "destination_city: Hangzhou" in message
    assert "departure_date: 2026-08-10" in message
    assert "return_date: 2026-08-12" in message
    assert "budget_min: 1500" in message
    assert "preference_tags: food, relaxed" in message
    assert "preference_instruction: use the provided preference tags naturally" in message
    assert "near subway" in message
    assert "outbound_departure_time_start: 08:00" in message
    assert "outbound_departure_time_end: 12:00" in message
    assert "return_departure_time_start: 14:00" in message
    assert "return_departure_time_end: 19:00" in message


def test_build_agent_user_message_uses_neutral_summary_for_empty_preferences():
    request = sample_request().model_copy(update={"preference_tags": []})

    message = build_agent_user_message(request)

    assert "preference_tags:" in message
    assert "preference_tags: []" in message
    assert "未提供偏好" not in message
    assert "No specific preferences" not in message
    assert (
        "preference_instruction: write a neutral Chinese summary; do not mention missing preferences"
        in message
    )


def test_extract_plan_report_accepts_langchain_structured_response():
    report = sample_report()

    assert extract_plan_report({"structured_response": report}) is report
    assert extract_plan_report({"structured_response": report.model_dump()}) == report


def test_extract_plan_report_accepts_langchain_plan_report_tool_call():
    report = sample_report()

    class FakeAIMessage:
        content = ""
        tool_calls = [{"name": "PlanReport", "args": report.model_dump()}]
        invalid_tool_calls = []

    extracted = extract_plan_report(
        {
            "messages": [
                {"role": "user", "content": "Generate a PlanReport."},
                FakeAIMessage(),
            ]
        }
    )

    assert extracted == report


def test_extract_plan_report_accepts_openai_style_plan_report_arguments():
    report = sample_report()

    extracted = extract_plan_report(
        {
            "messages": [
                {
                    "additional_kwargs": {
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "PlanReport",
                                    "arguments": report.model_dump_json(),
                                }
                            }
                        ]
                    }
                }
            ]
        }
    )

    assert extracted == report


def test_extract_plan_report_accepts_plan_report_instance():
    report = sample_report()

    assert extract_plan_report(report) is report


def test_extract_plan_report_accepts_fenced_assistant_json_content():
    report = sample_report()

    extracted = extract_plan_report(
        {
            "messages": [
                {
                    "role": "assistant",
                    "content": f"```json\n{report.model_dump_json()}\n```",
                }
            ]
        }
    )

    assert extracted == report


def test_extract_plan_report_accepts_assistant_json_with_surrounding_text():
    report = sample_report()

    extracted = extract_plan_report(
        {
            "messages": [
                {
                    "role": "assistant",
                    "content": f"Here is the repaired PlanReport:\n{report.model_dump_json()}",
                }
            ]
        }
    )

    assert extracted == report


def test_extract_plan_report_surfaces_plan_report_validation_error_from_json():
    with pytest.raises(ValidationError) as exc_info:
        extract_plan_report(
            {
                "messages": [
                    {
                        "role": "assistant",
                        "content": '{"transportation": {"outbound": []}}',
                    }
                ]
            }
        )

    assert "overview" in str(exc_info.value)
    assert "messages" not in str(exc_info.value)


def test_travel_butler_system_prompt_requires_six_hotels_and_attraction_details():
    from pathlib import Path

    prompt_text = (
        Path(__file__).resolve().parents[1]
        / "travel_planner_agent"
        / "agent_factory.py"
    ).read_text(encoding="utf-8")

    assert "6" in prompt_text
    assert "location_note" in prompt_text
    assert "attractions" in prompt_text
    assert "reason" in prompt_text


def test_station_matches_requested_place_ignores_city_suffix():
    assert _station_matches_requested_place("上海市", "上海")
    assert _station_matches_requested_place("杭州东站", "杭州")


def test_extract_plan_report_accepts_assistant_message_json_content():
    report = sample_report()

    assert extract_plan_report(
        {"messages": [{"role": "assistant", "content": report.model_dump_json()}]}
    ) == report


def test_extract_plan_report_ignores_tool_message_json_content():
    report = sample_report()

    with pytest.raises(ValidationError):
        extract_plan_report(
            {"messages": [{"type": "tool", "content": report.model_dump_json()}]}
        )


def test_validate_required_evidence_requires_controlled_train_and_hotel_tools():
    validate_required_evidence({"messages": required_tool_messages()})


def test_validate_required_evidence_rejects_raw_mcp_tool_names():
    output = {
        "messages": [
            {"type": "tool_call", "name": "get_weather_context"},
            {"type": "tool_call", "name": "12306_query-tickets"},
            {"type": "tool_call", "name": "hotel_searchHotels"},
            {"type": "tool_call", "name": "search_baidu_places"},
            {"type": "tool_call", "name": "retrieve_travel_guide_context"},
        ]
    }

    with pytest.raises(RuntimeError, match="transport, hotel"):
        validate_required_evidence(output)


def test_validate_required_evidence_rejects_missing_tool_calls():
    with pytest.raises(RuntimeError, match="required evidence tools were not attempted"):
        validate_required_evidence(
            {"messages": [{"type": "tool_call", "name": "get_weather_context"}]}
        )


class FakeMessage:
    def __init__(self, name):
        self.name = name


def test_validate_required_evidence_accepts_message_objects():
    validate_required_evidence(
        {
            "messages": [
                FakeMessage("get_weather_context"),
                FakeMessage("search_train_candidates"),
                FakeMessage("search_hotel_candidates"),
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
                            {"function": {"name": "search_train_candidates"}},
                            {"function": {"name": "search_hotel_candidates"}},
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
                {"tool_calls": [{"name": "search_train_candidates"}]},
                {
                    "additional_kwargs": {
                        "tool_calls": [
                            {"function": {"name": "search_hotel_candidates"}},
                            {"function": {"name": "search_baidu_places"}},
                            {"function": {"name": "retrieve_travel_guide_context"}},
                        ]
                    }
                },
            ]
        }
    ) == {
        "get_weather_context",
        "search_train_candidates",
        "search_hotel_candidates",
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
                    {"name": "search_train_candidates"},
                ]
            },
            {
                "additional_kwargs": {
                    "tool_calls": [
                        {"function": {"name": "search_hotel_candidates"}},
                        {"function": {"name": "search_baidu_places"}},
                    ]
                }
            },
            FakeAIMessage(),
        ]
    }

    validate_required_evidence(output)


def test_live_transport_evidence_accepts_successful_controlled_train_bundle():
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]

    validate_live_transport_evidence(
        {
            "messages": successful_tool_messages(
                "search_train_candidates",
                train_bundle_payload(),
                train_bundle_args(),
            )
        },
        sample_request(),
        report,
        require_live_transport=True,
    )


def test_live_transport_evidence_rejects_wrong_trip_train_wrapper_bundle():
    report = sample_report()
    report.transport = [
        verified_transport_option("outbound", "G123"),
        verified_transport_option("return", "G456"),
    ]

    with pytest.raises(RuntimeError, match="current PlanRequest"):
        validate_live_transport_evidence(
            {
                "messages": successful_tool_messages(
                    "search_train_candidates",
                    train_bundle_payload(),
                    train_bundle_args(destination_city="Suzhou"),
                )
            },
            sample_request(),
            report,
            require_live_transport=True,
        )


def test_live_transport_evidence_rejects_raw_mcp_ticket_evidence():
    report = sample_report()
    report.transport = [verified_transport_option("outbound", "G123")]
    output = {
        "messages": successful_tool_messages(
            "12306_query-tickets",
            {"trains": [{"train_no": "G123"}]},
        )
    }

    with pytest.raises(RuntimeError, match="search_train_candidates"):
        validate_live_transport_evidence(output, sample_request(), report)


def test_live_transport_evidence_rejects_verified_candidate_missing_from_bundle():
    report = sample_report()
    report.transport = [verified_transport_option("outbound", "G999")]

    with pytest.raises(RuntimeError, match="G999"):
        validate_live_transport_evidence(
            {
                "messages": successful_tool_messages(
                    "search_train_candidates",
                    train_bundle_payload(),
                    train_bundle_args(),
                )
            },
            sample_request(),
            report,
        )


def test_live_transport_evidence_accepts_non_verified_transport_fallback():
    report = sample_report()
    fallback = verified_transport_option("outbound", "G123")
    fallback.realtime_verified = False
    report.transport = [fallback]

    validate_live_transport_evidence({"messages": []}, sample_request(), report)


def test_live_hotel_evidence_accepts_successful_controlled_hotel_bundle():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    validate_live_hotel_evidence(
        {
            "messages": successful_tool_messages(
                "search_hotel_candidates",
                hotel_bundle_payload(),
                hotel_bundle_args(),
            )
        },
        sample_request(),
        report,
    )


def test_live_hotel_evidence_rejects_wrong_destination_hotel_wrapper_bundle():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="current PlanRequest"):
        validate_live_hotel_evidence(
            {
                "messages": successful_tool_messages(
                    "search_hotel_candidates",
                    hotel_bundle_payload(),
                    hotel_bundle_args(destination_city="Suzhou"),
                )
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_raw_mcp_hotel_evidence():
    report = sample_report()
    report.accommodations = [verified_accommodation()]
    output = {
        "messages": successful_tool_messages(
            "hotel_searchHotels",
            {"hotels": [verified_accommodation().model_dump()]},
        )
    }

    with pytest.raises(RuntimeError, match="search_hotel_candidates"):
        validate_live_hotel_evidence(output, sample_request(), report)


def test_live_hotel_evidence_rejects_search_only_controlled_candidate():
    report = sample_report()
    report.accommodations = [verified_accommodation()]
    payload = hotel_bundle_payload()
    payload["candidates"][0]["evidence_level"] = "search_only"

    with pytest.raises(RuntimeError, match="search_and_detail"):
        validate_live_hotel_evidence(
            {
                "messages": successful_tool_messages(
                    "search_hotel_candidates",
                    payload,
                    hotel_bundle_args(),
                )
            },
            sample_request(),
            report,
        )


def test_live_hotel_evidence_rejects_verified_accommodation_without_successful_hotel_evidence():
    report = sample_report()
    report.accommodations = [verified_accommodation()]

    with pytest.raises(RuntimeError, match="search_hotel_candidates"):
        validate_live_hotel_evidence({"messages": []}, sample_request(), report)


def test_live_hotel_evidence_accepts_non_verified_accommodation_without_hotel_evidence():
    report = sample_report()
    report.accommodations = [
        AccommodationOption(name="West Lake Hotel", reason="Fallback option")
    ]

    validate_live_hotel_evidence({"messages": []}, sample_request(), report)


def test_mark_live_hotel_required_tracks_agents_without_assignable_attributes():
    agent = object()

    mark_live_hotel_required(agent, True)

    assert agent_requires_live_hotel(agent) is True
    mark_live_hotel_required(agent, False)
    assert agent_requires_live_hotel(agent) is False


def test_run_agent_with_repair_repairs_missing_required_evidence_on_first_output():
    calls = []
    report = sample_report()

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append((payload, config))
            return {
                "structured_response": report,
                "messages": (
                    required_tool_messages(include_train=False)
                    if len(calls) == 1
                    else successful_required_evidence_messages()
                ),
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    assert returned is report
    assert len(calls) == 2


def test_run_agent_with_repair_repairs_invalid_plan_report_once():
    calls = []
    valid = sample_report()

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append(payload)
            if len(calls) == 1:
                return {"messages": [{"content": '{"overview": {"destination": "Taian"}}'}]}
            return {
                "messages": [
                    {"type": "tool_call", "name": "get_weather_context"},
                    {"type": "tool_call", "name": "search_train_candidates"},
                    {"type": "tool_call", "name": "search_hotel_candidates"},
                    {"type": "tool_call", "name": "search_baidu_places"},
                    {"type": "tool_call", "name": "retrieve_travel_guide_context"},
                ],
                "structured_response": valid,
            }

    assert run_agent_with_repair(FakeAgent(), sample_request(), lambda *_: None) == valid
    assert len(calls) == 2


def test_run_agent_with_repair_raises_clear_error_after_repaired_required_evidence_failure():
    report = sample_report()

    class FakeAgent:
        def invoke(self, payload, config=None):
            return {
                "structured_response": report,
                "messages": required_tool_messages(include_hotel=False),
            }

    with pytest.raises(RuntimeError, match="Agent did not return a valid PlanReport"):
        run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)


def test_run_agent_with_repair_downgrades_accommodations_after_two_failed_hotel_evidence_attempts():
    first_report = sample_report()
    first_report.accommodations = [
        verified_accommodation().model_copy(update={"name": f"Verified Hotel {index}"})
        for index in range(6)
    ]
    repaired_report = sample_report()
    repaired_report.accommodations = [
        verified_accommodation().model_copy(update={"name": f"Verified Hotel {index}"})
        for index in range(6)
    ]
    calls = []

    class FakeAgent:
        requires_live_hotel_evidence = True

        def invoke(self, payload, config=None):
            calls.append(payload)
            return {
                "structured_response": first_report if len(calls) == 1 else repaired_report,
                "messages": required_tool_messages(),
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    assert len(calls) == 2
    assert all(
        not accommodation.realtime_verified
        for accommodation in returned.accommodations
    )
    assert returned.accommodations[0].name == "Hangzhou accommodation guidance"
    assert returned.accommodations[0].hotel_id == ""
    assert returned.accommodations[0].price_summary == ""
    assert returned.accommodations[0].room_summary == ""
    assert returned.accommodations[0].cancellation_note == ""


def test_run_agent_with_repair_clears_detail_fields_from_unverified_accommodation_without_evidence():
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
    ] + report.accommodations[1:]

    class FakeAgent:
        def invoke(self, payload, config=None):
            return {
                "structured_response": report,
                "messages": required_tool_messages(),
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    accommodation = returned.accommodations[0]
    assert accommodation.realtime_verified is False
    assert accommodation.hotel_id == ""
    assert accommodation.price_summary == ""
    assert accommodation.room_summary == ""
    assert accommodation.cancellation_note == ""


def test_run_agent_with_repair_preserves_verified_wrapper_hotel_candidate():
    first_report = sample_report()
    first_report.accommodations = [verified_accommodation()]
    repaired_report = sample_report()
    repaired_report.accommodations = [verified_accommodation()] + repaired_report.accommodations[1:]
    calls = []

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append(payload)
            return {
                "structured_response": first_report if len(calls) == 1 else repaired_report,
                "messages": (
                    [
                        *required_tool_messages(),
                        *successful_tool_messages(
                            "search_hotel_candidates",
                            hotel_bundle_payload(),
                            hotel_bundle_args(),
                        ),
                    ]
                    if len(calls) == 2
                    else required_tool_messages()
                ),
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    assert len(calls) == 2
    assert returned.accommodations[0].realtime_verified is True
    assert returned.accommodations[0].price_summary == "CNY 350 including tax"


def test_run_agent_with_repair_validates_required_evidence_before_accepting_first_output():
    report = sample_report()
    calls = []

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append(payload)
            return {
                "structured_response": report,
                "messages": required_tool_messages(include_train=False),
            }

    with pytest.raises(RuntimeError, match="Agent did not return a valid PlanReport"):
        run_agent_with_repair(FakeAgent(), sample_request(), lambda stage, message: None)
    assert len(calls) == 2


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
                "messages": successful_required_evidence_messages(),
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


def test_run_agent_with_repair_repairs_underfilled_hotels_and_missing_attraction_detail():
    calls = []
    invalid_report = sample_report()
    invalid_report.accommodations = invalid_report.accommodations[:5]
    invalid_report.attractions = [
        Recommendation(name="West Lake", reason="Easy to visit", location_note="")
    ]
    repaired_report = sample_report()

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append(payload["messages"][0]["content"])
            report = invalid_report if len(calls) == 1 else repaired_report
            return {
                "structured_response": report,
                "messages": successful_required_evidence_messages(),
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    assert returned == repaired_report
    assert len(calls) == 2
    assert "accommodations must include 6 recommendations" in calls[1]


def test_run_agent_with_repair_repairs_missing_attraction_location():
    calls = []
    invalid_report = sample_report()
    invalid_report.attractions = [
        Recommendation(name="West Lake", reason="Easy to visit", location_note="")
    ]
    repaired_report = sample_report()

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append(payload["messages"][0]["content"])
            report = invalid_report if len(calls) == 1 else repaired_report
            return {
                "structured_response": report,
                "messages": successful_required_evidence_messages(),
            }

    returned = run_agent_with_repair(
        FakeAgent(), sample_request(), lambda stage, message: None
    )

    assert returned == repaired_report
    assert len(calls) == 2
    assert "attractions must include location_note and reason" in calls[1]


def test_run_agent_with_repair_accepts_empty_preference_hotel_evidence_args():
    request = sample_request().model_copy(update={"preference_tags": []})
    report = sample_report()
    report.accommodations = [verified_accommodation()] + report.accommodations[1:]
    calls = []

    class FakeAgent:
        def invoke(self, payload, config=None):
            calls.append(payload["messages"][0]["content"])
            return {
                "structured_response": report,
                "messages": [
                    *required_tool_messages(),
                    *successful_tool_messages(
                        "search_train_candidates",
                        train_bundle_payload(),
                        train_bundle_args(),
                    ),
                    *successful_tool_messages(
                        "search_hotel_candidates",
                        hotel_bundle_payload(),
                        hotel_bundle_args(preference_tags=[]),
                    ),
                ],
            }

    returned = run_agent_with_repair(FakeAgent(), request, lambda stage, message: None)

    assert len(calls) == 1
    assert "preference_tags: []" in calls[0]
    assert returned.accommodations[0].realtime_verified is True
    assert returned.accommodations[0].price_summary == "CNY 350 including tax"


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


def test_normalize_plan_report_replaces_placeholder_preference_text():
    request = sample_request().model_copy(update={"preference_tags": []})
    report = sample_report()
    report.overview.preference_fit = "Any neutral boilerplate the model might emit"

    normalized = normalize_plan_report_for_display(report, request)

    assert (
        normalized.overview.preference_fit
        == "按常规休闲节奏安排行程，兼顾交通便利与游览舒适度"
    )


def test_normalize_plan_report_keeps_non_empty_preference_fit():
    request = sample_request()
    report = sample_report()
    report.overview.preference_fit = "  food and relaxed pace  "

    normalized = normalize_plan_report_for_display(report, request)

    assert normalized.overview.preference_fit == "  food and relaxed pace  "


def test_normalize_plan_report_trims_hotels_to_six_and_keeps_order():
    request = sample_request()
    report = sample_report()
    report.accommodations = [
        AccommodationOption(
            name=f"Hotel {index}",
            reason=f"Reason {index}",
            location_note=f"Area {index}",
            price_summary=f"About {600 + index} CNY/night",
            room_summary=f"Room {index}",
            cancellation_note=f"Rule {index}",
        )
        for index in range(7)
    ]

    normalized = normalize_plan_report_for_display(report, request)

    assert len(normalized.accommodations) == 6
    assert normalized.accommodations[0].name == "Hotel 0"
    assert normalized.accommodations[5].name == "Hotel 5"


def test_normalize_plan_report_leaves_attraction_location_and_reason_intact():
    request = sample_request()
    report = sample_report()
    report.attractions = [
        Recommendation(
            name="Broken Bridge",
            reason="Easy to visit",
            location_note="Broken Bridge",
            realtime_verified=True,
        )
    ]

    normalized = normalize_plan_report_for_display(report, request)

    assert normalized.attractions[0].location_note == "Broken Bridge"
    assert normalized.attractions[0].reason == "Easy to visit"
