"""KLARF 1.2, a defect inspection's file: one row per defect, placed in mm from the wafer's centre.

The file is statements ended by ";": a keyword and its values. DefectRecordSpec names the columns of the
DefectList rows that follow; a file may hold several wafers, each with its WaferID and DefectList. Lengths are
micrometres. A defect is at XINDEX * die pitch + XREL, less SampleCenterLocation (the wafer's centre in the
same die coordinates). Columns: Lot, Wafer, Defect ID, x_mm, y_mm, Die X, Die Y, then the file's others as
it names them (sizes in µm). KLARF 1.8, written with braces, is not read.
"""
from __future__ import annotations

import re
from typing import Any

import pandas as pd

from app.plugin_api.importers import FileImporter, ImportedData

#: Columns this reader places itself, and their names in the table.
_PLACED = ("DEFECTID", "XREL", "YREL", "XINDEX", "YINDEX")


def _statements(text: str) -> list[list[str]]:
    """Each statement's words; a quoted string is one word."""
    found, words = [], []
    for token in re.findall(r'"[^"]*"|;|[^\s;]+', text):
        if token == ";":
            if words:
                found.append(words)
            words = []
        else:
            words.append(token.strip('"'))
    if words:  # the file ends before the ";"
        found.append([*words, ""])
    return found


def _number(word: str) -> Any:
    for kind in (int, float):
        try:
            return kind(word)
        except ValueError:
            continue
    return word


def _rows(words: list[str], columns: list[str]) -> tuple[list[dict[str, Any]], bool]:
    """The DefectList's rows, and whether every word made a whole row."""
    rows, at = [], 0
    while columns and at < len(words):
        row: dict[str, Any] = {}
        for column in columns:
            if column == "IMAGELIST":  # as many pairs as IMAGECOUNT says
                at += 2 * int(row.get("IMAGECOUNT") or 0)
                continue
            if at >= len(words):
                return rows, False
            row[column] = _number(words[at])
            at += 1
        rows.append(row)
    return rows, True


def read_klarf(path: str) -> tuple[pd.DataFrame, dict[str, Any], list[str]]:
    with open(path, encoding="latin-1") as file:
        text = file.read()
    if "Record FileRecord" in text:
        raise ValueError("This is KLARF 1.8 (written with braces): only KLARF 1.2 is read.")
    if not text.lstrip().startswith("FileVersion"):
        raise ValueError("Not a KLARF file: it does not start with FileVersion.")
    metadata: dict[str, Any] = {}
    notes: list[str] = []
    columns: list[str] = []
    pitch: tuple[float, float] | None = None
    #: A centre given before any WaferID is every wafer's.
    centre = common_centre = (0.0, 0.0)
    lot = wafer = ""
    rows: list[dict[str, Any]] = []
    ended = False
    for words in _statements(text):
        key, values = words[0], words[1:]
        if key == "LotID" and values:
            lot = metadata["Lot"] = values[0]
        elif key == "WaferID" and values:
            wafer, centre = values[0], common_centre
        elif key == "DiePitch":
            pitch = (float(values[0]), float(values[1]))
            metadata["Die width (mm)"], metadata["Die height (mm)"] = pitch[0] / 1000, pitch[1] / 1000
        elif key == "SampleCenterLocation":
            centre = (float(values[0]), float(values[1]))
            if not wafer:
                common_centre = centre
        elif key == "SampleSize" and len(values) >= 2:
            size = float(values[1])  # in mm; some files give it in µm as the other lengths
            metadata["Wafer diameter (mm)"] = size / 1000 if size > 1000 else size
        elif key == "OrientationMarkLocation" and values:
            metadata["Mark at"] = values[0].capitalize()
        elif key in ("DeviceID", "StepID", "ResultTimestamp"):
            metadata[key] = " ".join(values)
        elif key == "DefectRecordSpec":
            columns = values[1:]
        elif key == "DefectList":
            if pitch is None or not {"XREL", "YREL", "XINDEX", "YINDEX"} <= set(columns):
                raise ValueError("The defects cannot be placed: the file needs DiePitch and, in DefectRecordSpec, "
                                 "XREL, YREL, XINDEX and YINDEX.")
            found, whole = _rows([w for w in values if w], columns)
            if not whole:
                notes.append("A defect row is incomplete: it and what follows it are left out.")
            for row in found:
                rows.append({"Lot": lot, "Wafer": wafer, "Defect ID": row.get("DEFECTID"),
                             "x_mm": (row["XINDEX"] * pitch[0] + row["XREL"] - centre[0]) / 1000,
                             "y_mm": (row["YINDEX"] * pitch[1] + row["YREL"] - centre[1]) / 1000,
                             "Die X": row["XINDEX"], "Die Y": row["YINDEX"],
                             **{name: value for name, value in row.items() if name not in _PLACED}})
        elif key == "EndOfFile":
            ended = True
    if not ended:
        notes.append("The file has no EndOfFile: it may be cut short.")
    frame = pd.DataFrame(rows, columns=None if rows else ["Lot", "Wafer", "Defect ID", "x_mm", "y_mm",
                                                          "Die X", "Die Y"])
    return frame, metadata, notes


class KlarfImporter(FileImporter):
    Name = "KLARF defect inspection"
    Description = "A KLARF 1.2 file: one row per defect, its position in mm from the wafer's centre, size and class."
    Suffixes = [".klarf", ".klf", ".001"]
    Category = "Lab instruments"
    Order = 31

    def read(self, path: str, dataset: str | None = None) -> ImportedData:
        del dataset
        frame, metadata, notes = read_klarf(str(path))
        units = {name: "µm" for name in ("XSIZE", "YSIZE", "DSIZE") if name in frame.columns}
        units.update({"x_mm": "mm", "y_mm": "mm"})
        return ImportedData(frame=frame, metadata=metadata, units=units, notes=notes)
