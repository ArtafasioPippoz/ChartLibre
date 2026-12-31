"""STDF V4, the file of a semiconductor tester: one row per tested die, its bins and every test's result.

Read with struct alone. A record is REC_LEN (U2), REC_TYP, REC_SUB and REC_LEN bytes; FAR, the first, says
the byte order. The records read: FAR, MIR, WIR, WRR, WCR, PIR, PRR, PTR, FTR, HBR, SBR, TSR; the others are
skipped by their length. A record may end early: the fields left out are empty.

Datasets:

- Dies: Lot, Wafer, Die X, Die Y, Site, Part ID, Hard bin, Soft bin, Bin name, Pass, Retest (how many times
  the die was tested before), then a column "<number> <name>" per test. A functional test is 1 (pass) or 0.
  A retested die keeps every row, in the file's order: the last one is its result. A table holds at most
  2000 columns, so only the first MAX_TEST_COLUMNS tests by number have one.
- Measurements: the same first columns, then Test number, Test name and Result: one row per die and test
  result, every test of the file.
- Tests: number, name, unit, low and high limit (those of the test's first record, the standard's default).
- Bins: hard or soft, number, name, P or F, count.
"""
from __future__ import annotations

import gzip
import math
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.plugin_api.importers import ALL_DATASETS, FileImporter, ImportedData

DIES, TESTS, BINS, MEASUREMENTS = "Dies", "Tests", "Bins", "Measurements"
#: The test columns the dies get. SQLite holds 2000 columns in a table; the rest stay free for the die's
#: own columns and for those added later (Part Average Testing adds three).
MAX_TEST_COLUMNS = 1900
#: WF_UNITS -> mm: inches, centimetres, millimetres, mils.
_MM = {1: 25.4, 2: 10.0, 3: 1.0, 4: 0.0254}
_NO_COORDINATE = -32768
_NO_BIN = 65535


class _Fields:
    """One record's fields, read in order; None once the record has ended."""

    def __init__(self, data: bytes, order: str) -> None:
        self.data, self.order, self.at = data, order, 0

    def _take(self, size: int) -> bytes | None:
        if self.at + size > len(self.data):
            self.at = len(self.data)
            return None
        self.at += size
        return self.data[self.at - size:self.at]

    def _number(self, code: str, size: int) -> Any:
        raw = self._take(size)
        return None if raw is None else struct.unpack(self.order + code, raw)[0]

    def u1(self) -> int | None:
        return self._number("B", 1)

    def u2(self) -> int | None:
        return self._number("H", 2)

    def u4(self) -> int | None:
        return self._number("I", 4)

    def i1(self) -> int | None:
        return self._number("b", 1)

    def i2(self) -> int | None:
        return self._number("h", 2)

    def r4(self) -> float | None:
        return self._number("f", 4)

    def c1(self) -> str:
        raw = self._take(1)
        return "" if raw is None else raw.decode("latin-1").strip()

    def cn(self) -> str:
        length = self.u1()
        raw = self._take(length) if length else None
        return "" if raw is None else raw.decode("latin-1").strip()


def _records(path: str, notes: list[str]) -> Iterator[tuple[tuple[int, int], _Fields]]:
    """Every record: (type, subtype) and its fields."""
    with open(path, "rb") as file:
        opener = gzip.open if file.read(2) == b"\x1f\x8b" else open
    with opener(path, "rb") as file:
        head = file.read(6)
        # FAR: length 2, type 0, subtype 10, CPU_TYPE (1: big-endian, 2: little), STDF_VER 4.
        if len(head) < 6 or head[2:4] != bytes((0, 10)) or head[4] not in (1, 2) or head[5] != 4:
            raise ValueError("Not an STDF version 4 file (VAX byte order is not read).")
        order = ">" if head[4] == 1 else "<"
        try:
            while header := file.read(4):
                if len(header) < 4:
                    break
                length, kind, sub = struct.unpack(order + "HBB", header)
                data = file.read(length)
                if len(data) < length:
                    break
                yield (kind, sub), _Fields(data, order)
            else:
                return
        except EOFError:  # a gzip file cut short
            pass
        notes.append("The file is cut short: what was read before the cut is here.")


def read_stdf(path: str, *, long: bool = False
              ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any], list[str]]:
    """The dies, the tests, the bins, the file's information and what to say about it.

    The dies have a column per test (the first MAX_TEST_COLUMNS); with *long*, a row per die and test.
    """
    notes: list[str] = []
    metadata: dict[str, Any] = {}
    tests: dict[int, dict[str, Any]] = {}
    names: dict[int, str] = {}
    bin_records: dict[tuple[str, int], dict[str, Any]] = {}
    dies: list[dict[str, Any]] = []
    open_parts: dict[tuple[int, int], dict[int, float]] = {}
    wafer: dict[int, str] = {}
    skipped = 0

    def test(number: int) -> dict[str, Any]:
        return tests.setdefault(number, {"Number": number, "Name": "", "Unit": "", "Low limit": math.nan,
                                         "High limit": math.nan})

    for kind, f in _records(path, notes):
        if kind == (1, 10):  # MIR
            f.u4(), f.u4(), f.u1(), f.c1(), f.c1(), f.c1(), f.u2(), f.c1()
            for key in ("Lot", "Part type", "Node", "Tester type", "Job", "Job revision", "Sublot", "Operator"):
                if text := f.cn():
                    metadata[key] = text
        elif kind == (2, 10):  # WIR
            head, _group, _start = f.u1(), f.u1(), f.u4()
            wafer[head] = f.cn()
        elif kind == (2, 20):  # WRR: the wafer's name may only be here
            head = f.u1()
            f.u1(), f.u4(), f.u4(), f.u4(), f.u4(), f.u4(), f.u4()
            name = f.cn()
            current = wafer.pop(head, "")
            if name and not current:
                for die in dies:
                    if die["Wafer"] == "" and die["_head"] == head:
                        die["Wafer"] = name
        elif kind == (2, 30):  # WCR
            size, height, width, unit = f.r4(), f.r4(), f.r4(), f.u1()
            flat, centre_x, centre_y, x_way, y_way = f.c1(), f.i2(), f.i2(), f.c1(), f.c1()
            scale = _MM.get(unit or 0)
            for key, value in (("Wafer diameter (mm)", size), ("Die width (mm)", width), ("Die height (mm)", height)):
                if value and scale:
                    metadata[key] = round(value * scale, 4)
            for key, value in (("Centre column", centre_x), ("Centre row", centre_y)):
                if value is not None and value != _NO_COORDINATE:
                    metadata[key] = value
            for key, value in (("Flat", flat), ("Columns grow", {"L": "left", "R": "right"}.get(x_way)),
                               ("Rows grow", {"U": "up", "D": "down"}.get(y_way))):
                if value:
                    metadata[key] = value
        elif kind == (5, 10):  # PIR
            open_parts[(f.u1(), f.u1())] = {}
        elif kind in ((15, 10), (15, 20)):  # PTR, FTR
            number, head, site, flags = f.u4(), f.u1(), f.u1(), f.u1()
            if flags is None:
                continue
            info = test(number)
            results = open_parts.setdefault((head, site), {})
            if kind == (15, 20):
                if not flags & 0x70:  # executed, finished, with a pass or fail
                    results[number] = 0.0 if flags & 0x80 else 1.0
                continue
            f.u1()  # PARM_FLG
            result = f.r4()
            if result is not None and not flags & 0x32:  # valid, executed, not aborted
                results[number] = result
            text, _alarm, option = f.cn(), f.cn(), f.u1()
            info["Name"] = info["Name"] or text
            f.i1(), f.i1(), f.i1()
            low, high, unit = f.r4(), f.r4(), f.cn()
            info["Unit"] = info["Unit"] or unit
            if option is not None:
                for key, value, missing in (("Low limit", low, 0x50), ("High limit", high, 0xA0)):
                    if value is not None and not option & missing and math.isnan(info[key]):
                        info[key] = value
        elif kind == (5, 20):  # PRR
            head, site, flags, _count = f.u1(), f.u1(), f.u1() or 0, f.u2()
            hard, soft, x, y = f.u2(), f.u2(), f.i2(), f.i2()
            f.u4()
            part = f.cn()
            name = wafer.get(head, "")
            x = None if x in (None, _NO_COORDINATE) else x
            y = None if y in (None, _NO_COORDINATE) else y
            dies.append({"_head": head, "Wafer": name, "Die X": x, "Die Y": y, "Site": site, "Part ID": part,
                         "Hard bin": hard, "Soft bin": None if soft == _NO_BIN else soft,
                         "Pass": None if flags & 0x10 else int(not flags & 0x08),
                         "_results": open_parts.pop((head, site), {})})
        elif kind in ((1, 40), (1, 50)):  # HBR, SBR
            head, _site, number, count = f.u1(), f.u1(), f.u2(), f.u4()
            grade, name = f.c1(), f.cn()
            which = "Hard" if kind == (1, 40) else "Soft"
            row = bin_records.setdefault((which, number), {"Type": which, "Number": number, "Name": "",
                                                           "Pass or fail": "", "_all": None, "_sites": 0})
            row["Name"], row["Pass or fail"] = row["Name"] or name, row["Pass or fail"] or grade
            if head == 255:  # the count over every site
                row["_all"] = count
            else:
                row["_sites"] += count or 0
        elif kind == (10, 30):  # TSR
            f.u1(), f.u1(), f.c1()
            number = f.u4()
            f.u4(), f.u4(), f.u4()
            if name := f.cn():
                names[number] = name
        elif kind == (15, 15):  # MPR
            skipped += 1

    if skipped:
        notes.append(f"{skipped} multiple-result records (MPR) are not read.")
    for number, info in tests.items():
        info["Name"] = info["Name"] or names.get(number, "")
    columns = {number: f"{number} {info['Name']}".strip() for number, info in sorted(tests.items())}
    rows, results = [], []
    seen: dict[tuple[str, int, int], int] = {}
    for die in dies:
        # Counted here, once every wafer has its name: it may come only at the wafer's end (WRR).
        place, retest = (die["Wafer"], die["Die X"], die["Die Y"]), 0
        if None not in place:
            retest = seen.get(place, 0)
            seen[place] = retest + 1
        passed = die["Pass"]
        grade = bin_records.get(("Hard", die["Hard bin"]), {})
        if passed is None and grade.get("Pass or fail") in ("P", "F"):
            passed = int(grade["Pass or fail"] == "P")
        results.append(die["_results"])
        rows.append({"Lot": metadata.get("Lot", ""), "Wafer": die["Wafer"], "Die X": die["Die X"],
                     "Die Y": die["Die Y"], "Site": die["Site"], "Part ID": die["Part ID"],
                     "Hard bin": die["Hard bin"], "Soft bin": die["Soft bin"], "Bin name": grade.get("Name", ""),
                     "Pass": passed, "Retest": retest})
    fixed = ["Lot", "Wafer", "Die X", "Die Y", "Site", "Part ID", "Hard bin", "Soft bin", "Bin name", "Pass",
             "Retest"]
    frame = pd.DataFrame(rows, columns=fixed)
    if long:
        frame = _measurements(frame, results, tests)
    else:
        kept = list(columns)[:MAX_TEST_COLUMNS]
        frame = pd.concat([frame, pd.DataFrame({columns[number]: [found.get(number) for found in results]
                                                for number in kept})], axis=1)
    test_table = pd.DataFrame([tests[number] for number in columns],
                              columns=["Number", "Name", "Unit", "Low limit", "High limit"])
    bin_table = pd.DataFrame(
        [{"Type": r["Type"], "Number": r["Number"], "Name": r["Name"], "Pass or fail": r["Pass or fail"],
          "Count": r["_all"] if r["_all"] is not None else r["_sites"]} for r in bin_records.values()],
        columns=["Type", "Number", "Name", "Pass or fail", "Count"])
    return frame, test_table, bin_table, metadata, notes


def _measurements(dies: pd.DataFrame, results: list[dict[int, float]],
                  tests: dict[int, dict[str, Any]]) -> pd.DataFrame:
    """One row per die and test result: the die's columns repeated, then the test and its result."""
    counts = [len(found) for found in results]
    total = sum(counts)
    numbers = np.fromiter((number for found in results for number in found), dtype=np.int64, count=total)
    frame = dies.iloc[np.repeat(np.arange(len(dies)), counts)].reset_index(drop=True)
    frame["Test number"] = numbers
    frame["Test name"] = [tests[number]["Name"] for number in numbers.tolist()]
    frame["Result"] = np.fromiter((value for found in results for value in found.values()), dtype=float,
                                  count=total)
    return frame


class StdfImporter(FileImporter):
    Name = "STDF tester data"
    Description = "A semiconductor tester's STDF V4 file: one row per die with its bins and test results."
    Suffixes = [".stdf", ".std"]
    Category = "Lab instruments"
    Order = 30

    def datasets(self, path: str) -> list[str]:
        del path  # every STDF file holds the four
        return [DIES, TESTS, BINS, MEASUREMENTS]

    def read(self, path: str, dataset: str | None = None) -> ImportedData:
        long = dataset == MEASUREMENTS
        dies, tests, bins, metadata, notes = read_stdf(str(Path(path)), long=long)
        if dataset == TESTS:
            return ImportedData(frame=tests, metadata=metadata, notes=notes)
        if dataset == BINS:
            return ImportedData(frame=bins, metadata=metadata, notes=notes)
        if long:
            return ImportedData(frame=dies, metadata=metadata, notes=notes)
        if len(tests) > MAX_TEST_COLUMNS:
            notes.append(f"The file has {len(tests)} tests, more than a table holds: the dies have the first "
                         f"{MAX_TEST_COLUMNS} by number. The Measurements dataset has every result.")
        if dataset == ALL_DATASETS:  # the tables do not stack: the dies, and say so
            notes.append("These are the dies; choose Tests or Bins for the other tables.")
        labels = (f"{number} {name}".strip() for number, name in zip(tests["Number"], tests["Name"], strict=True))
        units = {label: unit for label, unit in zip(labels, tests["Unit"], strict=True)
                 if unit and label in dies.columns}
        return ImportedData(frame=dies, metadata=metadata, units=units, notes=notes)
