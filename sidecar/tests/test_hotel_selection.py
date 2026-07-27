from travel_planner_agent.hotel_selection import (
    SelectedHotelRecommendation,
    _assemble_selected_hotels,
)
from travel_planner_agent.schemas import AccommodationOption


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
