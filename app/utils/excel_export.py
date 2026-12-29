"""The project's tables as one Excel workbook: the data alone, a sheet for each table."""
from __future__ import annotations

import math
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pandas as pd

from app.data.repo._common import ROW_ID
from app.data.sqlite_repo import DatabaseError, SqliteRepo
from app.plugin_api.data_operations.roles_base import APPLICATION_COLUMNS

#: Excel's own limits: a sheet's rows, the heading's included; a cell's characters; a sheet name's.
SHEET_ROWS = 1_048_576
_CELL_TEXT = 32_767
_NAME_LENGTH = 31
#: Excel keeps 15 digits of a number: a longer one - a code, an identifier - is written as text, whole.
_EXACT = 10**15


def sheet_name(name: str, taken: set[str]) -> str:
    """*name* as Excel takes it - 31 characters, none of []:*?/\\ - unlike those *taken*, which it joins."""
    clean = re.sub(r"[\[\]:*?/\\\x00-\x1f]", "_", str(name)).strip("'").strip() or "Table"
    if clean.casefold() == "history":  # Excel keeps this name for itself
        clean += "_"
    found, number = clean[:_NAME_LENGTH], 2
    while found.casefold() in taken:
        end = f" ({number})"
        found, number = clean[:_NAME_LENGTH - len(end)] + end, number + 1
    taken.add(found.casefold())
    return found


def exported_sources(repo: SqliteRepo, *, queries: bool = True, generated: bool = False) -> list[str]:
    """The tables a workbook holds, in the list's order; the saved queries and what the analyses wrote, if asked."""
    sources = repo.list_data_sources()
    return [str(row.Table) for row in sources.itertuples(index=False)
            if (row.kind == "table" or queries) and (generated or not str(row.Table).startswith("_"))]


def write_tables_workbook(repo: SqliteRepo, path: Path, names: list[str]) -> Path:
    """Write the tables and queries *names* to *path*: their columns' names, then every row, hidden ones too.

    Without the application's own columns (Hide, Selected, the row's number). A table longer than a sheet goes on in the next.
    """
    from openpyxl import Workbook

    if not names:
        raise ValueError("There are no tables to export")
    target = Path(path)
    if target.suffix.lower() != ".xlsx":
        target = target.with_name(target.name + ".xlsx")
    book = Workbook(write_only=True)
    taken: set[str] = set()
    for name in names:
        source = repo.get_data_source(name)
        if source is None:
            continue
        try:
            frame = repo.query_df(f"SELECT * FROM {source.from_clause()}")
        except (DatabaseError, pd.errors.DatabaseError) as error:  # a saved query on a column that is gone: said by name, not with its SQL
            raise ValueError(f"{name}: {error.__cause__ or error}") from error
        frame = frame[[column for column in frame.columns if column not in APPLICATION_COLUMNS | {ROW_ID}]]
        rows = frame.itertuples(index=False, name=None)
        left = len(frame)
        while True:
            sheet = book.create_sheet(sheet_name(name, taken))
            sheet.append(list(_cells(sheet, frame.columns)))
            for _place, row in zip(range(min(left, SHEET_ROWS - 1)), rows):
                sheet.append(list(_cells(sheet, row)))
            left -= SHEET_ROWS - 1
            if left <= 0:
                break
    book.save(target)
    return target


def _cells(sheet: Any, values: Any) -> Iterator[Any]:
    """*values* as Excel's cells: text stays text, even one that starts as a formula; no value, an empty cell."""
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    for value in values:
        value = value.item() if hasattr(value, "item") else value
        if value is None or value is pd.NaT or value is pd.NA or isinstance(value, float) and not math.isfinite(value):
            yield None
        elif isinstance(value, (bool, float)) or isinstance(value, int) and abs(value) < _EXACT:
            yield value
        else:
            text = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)
            cell = WriteOnlyCell(sheet, ILLEGAL_CHARACTERS_RE.sub("", text)[:_CELL_TEXT])
            cell.data_type = "s"
            yield cell
