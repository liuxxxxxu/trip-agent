import json
import threading

from travel_planner_agent.hotel_selection import (
    SelectedHotelRecommendation,
    _assemble_or_fallback,
    _assemble_selected_hotels,
    select_hotel_recommendations,
)
from travel_planner_agent.schemas import AccommodationOption, PlanRequest


def request() -> PlanRequest:
    return PlanRequest(
        departure_city="Shanghai",
        destination_city="Hangzhou",
        departure_date="2026-08-01",
        return_date="2026-08-03",
        outbound_departure_time_start="08:00",
        outbound_departure_time_end="12:00",
        return_departure_time_start="14:00",
        return_departure_time_end="20:00",
        budget_min=100,
        budget_max=1000,
    )


def hotel(index: int) -> AccommodationOption:
    return AccommodationOption(
        name=f"Hangzhou candidate hotel {index}",
        reason="provider reason",
        location_note=f"Location {index}",
        realtime_verified=True,
        hotel_id=f"hotel-{index}",
        price_summary=f"CNY {300 + index}",
        room_summary=f"Room {index}",
        cancellation_note=f"Cancellation policy {index}",
    )


def test_assemble_selected_hotels_preserves_provider_facts_and_replaces_reason():
    candidates = [hotel(1), hotel(2)]
    selected = _assemble_selected_hotels(
        candidates,
        [
            SelectedHotelRecommendation(
                hotel_id="hotel-2",
                reason="Close to the requested area with clear price and room details.",
            )
        ],
        limit=6,
    )

    assert len(selected) == 1
    assert selected[0].hotel_id == "hotel-2"
    assert selected[0].name == "Hangzhou candidate hotel 2"
    assert selected[0].price_summary == "CNY 302"
    assert selected[0].room_summary == "Room 2"
    assert selected[0].cancellation_note == "Cancellation policy 2"
    assert selected[0].reason.startswith("Close to the requested area")


def test_assemble_selected_hotels_ignores_unknown_ids_and_names():
    selected = _assemble_selected_hotels(
        [hotel(1)],
        [
            SelectedHotelRecommendation(
                hotel_id="missing",
                name="Nonexistent hotel",
                reason="This should not enter the result.",
            )
        ],
        limit=6,
    )

    assert selected == []


def test_assemble_selected_hotels_limits_to_six_and_dedupes():
    candidates = [hotel(index) for index in range(1, 10)]
    selected = _assemble_selected_hotels(
        candidates,
        [
            SelectedHotelRecommendation(
                hotel_id=f"hotel-{index}", reason=f"Recommendation reason {index}"
            )
            for index in [1, 2, 2, 3, 4, 5, 6, 7]
        ],
        limit=6,
    )

    assert [option.hotel_id for option in selected] == [
        "hotel-1",
        "hotel-2",
        "hotel-3",
        "hotel-4",
        "hotel-5",
        "hotel-6",
    ]


def test_assemble_selected_hotels_returns_empty_for_non_positive_limit():
    selected = _assemble_selected_hotels(
        [hotel(1)],
        [SelectedHotelRecommendation(hotel_id="hotel-1", reason="Useful hotel details.")],
        limit=-1,
    )

    assert selected == []


def test_select_hotel_recommendations_falls_back_to_first_limit_candidates():
    candidates = [
        hotel(1),
        hotel(2).model_copy(update={"realtime_verified": False}),
        hotel(3),
        hotel(4).model_copy(update={"realtime_verified": False}),
    ]

    selected = select_hotel_recommendations(candidates, request(), None, limit=2)

    assert [option.hotel_id for option in selected] == ["hotel-1", "hotel-3"]


def test_assemble_selected_hotels_rejects_unverified_selected_candidate():
    unverified = hotel(1).model_copy(update={"realtime_verified": False})

    selected = _assemble_selected_hotels(
        [unverified],
        [SelectedHotelRecommendation(hotel_id="hotel-1", reason="Useful hotel details.")],
    )

    assert selected == []


def test_assemble_or_fallback_uses_verified_candidates_for_invalid_selections():
    candidates = [
        hotel(1).model_copy(update={"realtime_verified": False}),
        hotel(2),
        hotel(3),
    ]

    selected = _assemble_or_fallback(
        candidates,
        [SelectedHotelRecommendation(hotel_id="missing", reason="Unknown hotel.")],
        limit=2,
    )

    assert [option.hotel_id for option in selected] == ["hotel-2", "hotel-3"]


def test_assemble_or_fallback_uses_verified_candidates_for_empty_selections():
    candidates = [hotel(1), hotel(2), hotel(3)]

    selected = _assemble_or_fallback(candidates, [], limit=2)

    assert [option.hotel_id for option in selected] == ["hotel-1", "hotel-2"]
    assert [option.reason for option in selected] == ["provider reason", "provider reason"]


def test_assemble_or_fallback_requires_complete_model_selection_for_unknown_selections():
    candidates = [hotel(1), hotel(2), hotel(3)]

    selected = _assemble_or_fallback(
        candidates,
        [
            SelectedHotelRecommendation(hotel_id="hotel-1", reason="Good location."),
            SelectedHotelRecommendation(hotel_id="missing", reason="Unknown hotel."),
        ],
        limit=2,
    )

    assert [option.hotel_id for option in selected] == ["hotel-1", "hotel-2"]
    assert [option.reason for option in selected] == ["provider reason", "provider reason"]


def test_assemble_or_fallback_requires_complete_model_selection_for_blocked_selections():
    candidates = [hotel(1), hotel(2), hotel(3)]

    selected = _assemble_or_fallback(
        candidates,
        [
            SelectedHotelRecommendation(hotel_id="hotel-1", reason="Good location."),
            SelectedHotelRecommendation(hotel_id="hotel-2", reason="Use MCP payload."),
        ],
        limit=2,
    )

    assert [option.hotel_id for option in selected] == ["hotel-1", "hotel-2"]
    assert [option.reason for option in selected] == ["provider reason", "provider reason"]


def test_assemble_or_fallback_uses_verified_candidates_for_blocked_selections():
    candidates = [hotel(1), hotel(2).model_copy(update={"realtime_verified": False})]

    selected = _assemble_or_fallback(
        candidates,
        [SelectedHotelRecommendation(hotel_id="hotel-1", reason="Use MCP payload.")],
        limit=1,
    )

    assert [option.hotel_id for option in selected] == ["hotel-1"]
    assert selected[0].reason == "provider reason"


def test_assemble_selected_hotels_rejects_lowercase_internal_terms():
    for term in ("mcp", "rag", "json", "payload", "tool", "工具", "查价成功"):
        selected = _assemble_selected_hotels(
            [hotel(1)],
            [SelectedHotelRecommendation(hotel_id="hotel-1", reason=f"Contains {term}.")],
        )

        assert selected == []


def test_assemble_selected_hotels_rejects_chinese_internal_terms():
    for term in ("\u5de5\u5177", "\u67e5\u4ef7\u6210\u529f"):
        selected = _assemble_selected_hotels(
            [hotel(1)],
            [SelectedHotelRecommendation(hotel_id="hotel-1", reason=f"Contains {term}.")],
        )

        assert selected == []


class FakeHotelSelectionModel:
    def invoke(self, prompt):
        return type(
            "Message",
            (),
            {
                "content": json.dumps(
                    {
                        "selections": [
                            {
                                "hotel_id": "hotel-3",
                                "reason": "Closer to the requested sights with clear pricing for an easy stay.",
                            },
                            {
                                "hotel_id": "hotel-1",
                                "reason": "Complete address and room details make this a practical budget choice.",
                            },
                        ]
                    }
                )
            },
        )()


def test_select_hotel_recommendations_falls_back_when_model_selects_too_few_hotels():
    candidates = [hotel(index) for index in range(1, 9)]

    selected = select_hotel_recommendations(
        candidates,
        request(),
        config=object(),
        model=FakeHotelSelectionModel(),
        limit=6,
    )

    assert [option.hotel_id for option in selected] == [
        "hotel-1",
        "hotel-2",
        "hotel-3",
        "hotel-4",
        "hotel-5",
        "hotel-6",
    ]


class SixHotelSelectionModel:
    def invoke(self, prompt):
        return type(
            "Message",
            (),
            {
                "content": json.dumps(
                    {
                        "selections": [
                            {
                                "hotel_id": f"hotel-{index}",
                                "reason": f"Model-selected reason {index}.",
                            }
                            for index in [3, 1, 2, 4, 5, 6]
                        ]
                    }
                )
            },
        )()


def test_select_hotel_recommendations_uses_six_model_ids_and_preserves_reasons():
    candidates = [hotel(index) for index in range(1, 9)]

    selected = select_hotel_recommendations(
        candidates,
        request(),
        config=object(),
        model=SixHotelSelectionModel(),
        limit=6,
    )

    assert [option.hotel_id for option in selected] == [
        "hotel-3",
        "hotel-1",
        "hotel-2",
        "hotel-4",
        "hotel-5",
        "hotel-6",
    ]
    assert selected[0].name == "Hangzhou candidate hotel 3"
    assert selected[0].price_summary == "CNY 303"
    assert selected[0].reason == "Model-selected reason 3."
    assert selected[1].reason == "Model-selected reason 1."
    assert selected[5].reason == "Model-selected reason 6."


class InvalidHotelSelectionModel:
    def invoke(self, prompt):
        return type("Message", (), {"content": "not json"})()


def test_select_hotel_recommendations_falls_back_on_invalid_model_output():
    candidates = [hotel(index) for index in range(1, 9)]

    selected = select_hotel_recommendations(
        candidates,
        request(),
        config=object(),
        model=InvalidHotelSelectionModel(),
        limit=6,
    )

    assert [option.hotel_id for option in selected] == [
        "hotel-1",
        "hotel-2",
        "hotel-3",
        "hotel-4",
        "hotel-5",
        "hotel-6",
    ]


def test_select_hotel_recommendations_falls_back_when_model_invocation_raises():
    class FailingHotelSelectionModel:
        def invoke(self, prompt):
            raise RuntimeError("provider unavailable")

    candidates = [hotel(index) for index in range(1, 9)]

    selected = select_hotel_recommendations(
        candidates,
        request(),
        config=object(),
        model=FailingHotelSelectionModel(),
        limit=6,
    )

    assert [option.hotel_id for option in selected] == [
        "hotel-1",
        "hotel-2",
        "hotel-3",
        "hotel-4",
        "hotel-5",
        "hotel-6",
    ]


def test_select_hotel_recommendations_falls_back_when_model_times_out():
    class HangingHotelSelectionModel:
        def invoke(self, prompt):
            threading.Event().wait()

    candidates = [hotel(index) for index in range(1, 9)]

    selected = select_hotel_recommendations(
        candidates,
        request(),
        config=object(),
        model=HangingHotelSelectionModel(),
        limit=6,
        timeout_seconds=0.01,
    )

    assert [option.hotel_id for option in selected] == [
        "hotel-1",
        "hotel-2",
        "hotel-3",
        "hotel-4",
        "hotel-5",
        "hotel-6",
    ]


def test_select_hotel_recommendations_passes_timeout_to_default_model(monkeypatch):
    captured = {}

    class SelectionModel:
        def invoke(self, prompt):
            return type(
                "Message",
                (),
                {
                    "content": json.dumps(
                        {
                            "selections": [
                                {
                                    "hotel_id": "hotel-1",
                                    "reason": "Clear price and room facts match the trip budget.",
                                }
                            ]
                        }
                    )
                },
            )()

    def fake_build_chat_model(config, *, timeout=None):
        captured["config"] = config
        captured["timeout"] = timeout
        return SelectionModel()

    monkeypatch.setattr(
        "travel_planner_agent.agent_factory.build_chat_model",
        fake_build_chat_model,
    )

    selected = select_hotel_recommendations(
        [hotel(1)],
        request(),
        config="config",
        limit=1,
        timeout_seconds=7,
    )

    assert [option.hotel_id for option in selected] == ["hotel-1"]
    assert captured == {"config": "config", "timeout": 7}


def test_select_hotel_recommendations_falls_back_on_partial_invalid_model_output():
    class PartiallyInvalidModel:
        def invoke(self, prompt):
            return type(
                "Message",
                (),
                {
                    "content": json.dumps(
                        {
                            "selections": [
                                {"hotel_id": "hotel-3", "reason": "Great location."},
                                {"hotel_id": "missing", "reason": "Unknown hotel."},
                            ]
                        }
                    )
                },
            )()

    candidates = [hotel(index) for index in range(1, 5)]
    selected = select_hotel_recommendations(
        candidates,
        request(),
        config=object(),
        model=PartiallyInvalidModel(),
        limit=2,
    )

    assert [option.hotel_id for option in selected] == ["hotel-1", "hotel-2"]
    assert [option.reason for option in selected] == ["provider reason", "provider reason"]


def test_select_hotel_recommendations_returns_all_verified_candidates_when_fewer_than_limit():
    candidates = [hotel(index) for index in range(1, 4)]

    selected = select_hotel_recommendations(
        candidates,
        request(),
        config=object(),
        model=SixHotelSelectionModel(),
        limit=6,
    )

    assert [option.hotel_id for option in selected] == ["hotel-3", "hotel-1", "hotel-2"]
