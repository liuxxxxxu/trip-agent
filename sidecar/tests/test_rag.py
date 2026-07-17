from pathlib import Path

import pytest
from openpyxl import Workbook

from travel_planner_agent.rag.travel_guide import load_travel_guide_rows


def test_load_travel_guide_rows_from_spreadsheet(tmp_path):
    guide_path = tmp_path / "travel_guide.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["destination", "tip"])
    sheet.append(["杭州", "Use public transit around the lake"])
    workbook.save(guide_path)
    workbook.close()

    rows = load_travel_guide_rows(guide_path)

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
