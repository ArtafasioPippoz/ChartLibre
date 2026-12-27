"""Powder diffraction patterns: PANalytical's .xrdml and the two or three columns of .xy and .xye."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import ClassVar

import numpy as np
import pandas as pd

from app.plugin_api.importers import FileImporter, ImportedData


def _local(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


class XrdmlImporter(FileImporter):
    Name = "PANalytical XRDML"
    Description = "A powder diffraction scan: 2theta and intensity."
    Suffixes: ClassVar[list[str]] = [".xrdml"]
    Category = "Materials science"

    def read(self, path: str, dataset: str | None = None) -> ImportedData:
        del dataset
        content = Path(path).read_bytes()
        if b"<!DOCTYPE" in content or b"<!ENTITY" in content:
            raise ValueError("This XRDML file declares its own entities: it is not read.")
        root = ET.fromstring(content)
        frames: list[pd.DataFrame] = []
        metadata: dict[str, str] = {}
        for element in root.iter():
            name = _local(element)
            if name in ("anodeMaterial", "kAlpha1", "kAlpha2") and element.text:
                metadata[name] = element.text.strip()
            if name != "dataPoints":
                continue
            children = {(_local(child), child.get("axis", "")): child for child in element}
            counts = next((children[key] for key in (("intensities", ""), ("counts", "")) if key in children), None)
            angle = next((child for (tag, axis), child in children.items()
                          if tag == "positions" and axis == "2Theta"), None)
            if counts is None or angle is None:
                continue
            intensity = np.array((counts.text or "").split(), dtype=float)
            values = {_local(child): (child.text or "") for child in angle}
            if "listPositions" in values:
                two_theta = np.array(values["listPositions"].split(), dtype=float)
            else:
                two_theta = np.linspace(float(values["startPosition"]), float(values["endPosition"]), intensity.size)
            frames.append(pd.DataFrame({"two_theta": two_theta, "intensity": intensity, "Scan": len(frames) + 1}))
        if not frames:
            raise ValueError("No 2theta scan was found in this XRDML file.")
        frame = pd.concat(frames, ignore_index=True)
        if len(frames) == 1:
            frame = frame.drop(columns="Scan")
        return ImportedData(frame, metadata=metadata, units={"two_theta": "°", "intensity": "counts"})


class XyPatternImporter(FileImporter):
    Name = "XY diffraction pattern"
    Description = "2theta, intensity and, in .xye, its error, separated by blanks."
    Suffixes: ClassVar[list[str]] = [".xy", ".xye"]
    Category = "Materials science"

    def read(self, path: str, dataset: str | None = None) -> ImportedData:
        del dataset
        rows = []
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            parts = [part for part in re.split(r"[\s;]+", line) if part]
            if len(parts) == 1:
                parts = parts[0].split(",")
            else:  # apart by blanks or ";": a comma left is the separator's, or the decimal one
                parts = [part.rstrip(",").replace(",", ".") for part in parts]
            try:
                numbers = [float(part) for part in parts]
            except ValueError:
                continue  # a header or a comment
            if len(numbers) >= 2:
                rows.append(numbers[:3])
        if not rows:
            raise ValueError("The file holds no rows of numbers.")
        width = min(len(row) for row in rows)
        frame = pd.DataFrame([row[:width] for row in rows], columns=["two_theta", "intensity", "error"][:width])
        return ImportedData(frame, units={"two_theta": "°"})
