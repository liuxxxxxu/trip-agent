from pathlib import Path

import pytest

from travel_planner_agent.rag.travel_guide import load_travel_guide_rows


def test_load_travel_guide_rows_from_spreadsheet():
    rows = load_travel_guide_rows(Path("ref_info/travel_guide.xlsx"))

    assert len(rows) > 0
    assert all(row.content for row in rows[:5])


def test_load_travel_guide_rows_closes_workbook_when_row_iteration_fails(monkeypatch):
    class BrokenSheet:
        title = "broken"

        def iter_rows(self, values_only):
            raise RuntimeError("row parsing failed")

    class Workbook:
        worksheets = [BrokenSheet()]
        closed = False

        def close(self):
            self.closed = True

    workbook = Workbook()
    monkeypatch.setattr("travel_planner_agent.rag.travel_guide.load_workbook", lambda *args, **kwargs: workbook)

    with pytest.raises(RuntimeError, match="row parsing failed"):
        load_travel_guide_rows(Path("broken.xlsx"))

    assert workbook.closed is True
