from datetime import date

from travel_planner_agent.schemas import TrainCandidateBundle
from travel_planner_agent.tools.trains import search_train_candidates


def test_search_train_candidates_returns_three_each_direction(monkeypatch):
    from travel_planner_agent.tools import trains

    def fake_fetch(*args, **kwargs):
        return TrainCandidateBundle.model_validate(
            {
                "outbound": [
                    {
                        "direction": "outbound",
                        "train_no": f"G12{index}",
                        "departure_station": "Shanghai Hongqiao",
                        "arrival_station": "Taian",
                        "departure_time": f"0{index}:30",
                        "arrival_time": f"1{index}:30",
                        "duration": "04:00",
                        "seat_summary": "second_class: available",
                        "price_summary": "CNY 540",
                        "reason": "MCP-12306 evidence",
                        "realtime_verified": True,
                    }
                    for index in range(4)
                ],
                "return": [
                    {
                        "direction": "return",
                        "train_no": f"G98{index}",
                        "departure_station": "Taian",
                        "arrival_station": "Shanghai Hongqiao",
                        "departure_time": f"1{index}:30",
                        "arrival_time": f"2{index}:30",
                        "duration": "04:00",
                        "seat_summary": "second_class: available",
                        "price_summary": "CNY 540",
                        "reason": "MCP-12306 evidence",
                        "realtime_verified": True,
                    }
                    for index in range(4)
                ],
                "evidence_status": "available",
                "message": "ok",
            }
        )

    monkeypatch.setattr(trains, "fetch_train_candidate_bundle", fake_fetch)

    bundle = search_train_candidates.invoke(
        {
            "departure_city": "Shanghai",
            "destination_city": "Taian",
            "departure_date": date(2026, 7, 24),
            "return_date": date(2026, 7, 26),
            "outbound_departure_time_start": "08:00",
            "outbound_departure_time_end": "12:00",
            "return_departure_time_start": "11:00",
            "return_departure_time_end": "14:00",
        }
    )

    assert len(bundle.outbound) == 3
    assert len(bundle.return_) == 3
    assert bundle.evidence_status == "available"


def test_search_train_candidates_degrades_when_fetch_fails(monkeypatch):
    from travel_planner_agent.tools import trains

    def fail_fetch(*args, **kwargs):
        raise RuntimeError("mcp unavailable")

    monkeypatch.setattr(trains, "fetch_train_candidate_bundle", fail_fetch)

    bundle = search_train_candidates.invoke(
        {
            "departure_city": "Shanghai",
            "destination_city": "Taian",
            "departure_date": date(2026, 7, 24),
            "return_date": date(2026, 7, 26),
            "outbound_departure_time_start": "08:00",
            "outbound_departure_time_end": "12:00",
            "return_departure_time_start": "11:00",
            "return_departure_time_end": "14:00",
        }
    )

    assert bundle.evidence_status == "unavailable"
    assert bundle.outbound == []
    assert bundle.return_ == []
    assert "mcp unavailable" in bundle.message
