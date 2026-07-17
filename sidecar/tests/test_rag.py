from pathlib import Path

from travel_planner_agent.rag.travel_guide import load_travel_guide_rows


def test_load_travel_guide_rows_from_spreadsheet():
    rows = load_travel_guide_rows(Path("ref_info/travel_guide.xlsx"))

    assert len(rows) > 0
    assert all(row.content for row in rows[:5])
