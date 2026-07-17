from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook


@dataclass(frozen=True)
class GuideRow:
    content: str
    metadata: dict[str, str]


def load_travel_guide_rows(path: Path) -> list[GuideRow]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    rows: list[GuideRow] = []

    try:
        for sheet in workbook.worksheets:
            iterator = sheet.iter_rows(values_only=True)
            headers = [str(cell).strip() if cell is not None else "" for cell in next(iterator, [])]
            for row_index, row in enumerate(iterator, start=2):
                pairs = []
                for header, value in zip(headers, row):
                    if header and value is not None:
                        pairs.append(f"{header}: {value}")
                content = "\n".join(pairs).strip()
                if content:
                    rows.append(GuideRow(content=content, metadata={"sheet": sheet.title, "row": str(row_index)}))
    finally:
        workbook.close()

    return rows


def retrieve_guide_snippets(path: Path, destination_city: str, limit: int = 5) -> list[GuideRow]:
    rows = load_travel_guide_rows(path)
    matched = [row for row in rows if destination_city in row.content]
    return (matched or rows)[:limit]
