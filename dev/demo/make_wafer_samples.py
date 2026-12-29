"""Write the sample files of the wafer test: an STDF V4 lot and a KLARF 1.2 inspection, all invented.

    python -m dev.demo.make_wafer_samples

- lot_A17.stdf: three wafers of 10 mm dies, the die at the centre (15, 15). Tests 1001 Vth, 1002 Idss,
  1003 Rdson and 2000 functional, with specification limits. In it, for PAT to find: a few passing dies far
  from their wafer's population yet inside the specification; on W02 a block of failing dies with a passing
  one inside (GDBN); on W03 dies tested again.
- defects_W02.klarf: a scratch, a cluster and loose particles. defects_W02.csv: the same in mm, for Wafer
  Map.
"""
from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

FOLDER = Path(__file__).resolve().parents[2] / "user" / "Sample Files" / "semiconductors" / "wafer test"
#: number, name, unit, median, sigma, low, high (the specification).
TESTS = ((1001, "Vth", "V", 0.70, 0.012, 0.55, 0.85), (1002, "Idss", "A", 2.0e-6, 1.5e-7, 0.0, 5.0e-6),
         (1003, "Rdson", "ohm", 0.045, 0.0008, 0.0, 0.060))
FUNCTIONAL = 2000
CENTRE, DIE = 15, 10.0


def _cn(text: str) -> bytes:
    return bytes([len(text)]) + text.encode("latin-1")


def _record(kind: int, sub: int, body: bytes) -> bytes:
    return struct.pack("<HBB", len(body), kind, sub) + body


def _dies() -> list[tuple[int, int]]:
    return [(c, r) for r in range(31) for c in range(31)
            if np.hypot((abs(c - CENTRE) + 0.5) * DIE, (abs(r - CENTRE) + 0.5) * DIE) <= 147]


def stdf() -> bytes:
    rng = np.random.default_rng(7)
    out = [_record(0, 10, bytes((2, 4))),
           _record(1, 10, struct.pack("<IIBcccHc", 0, 0, 1, b"P", b"N", b" ", 0, b" ") + _cn("A17")
                   + _cn("SAMPLE-MOSFET") + _cn("station1") + _cn("sampletester")),
           _record(2, 30, struct.pack("<fffBchhcc", 300.0, DIE, DIE, 3, b"D", CENTRE, CENTRE, b"R", b"U"))]
    named: set[int] = set()
    counts: dict[int, int] = {}

    def ptr(number: int, name: str, unit: str, low: float, high: float, value: float) -> bytes:
        body = struct.pack("<IBBBBf", number, 1, 0, 0 if low <= value <= high else 0x80, 0, value)
        if number not in named:  # the first record names the test and its limits
            named.add(number)
            body += _cn(name) + _cn("") + struct.pack("<Bbbbff", 0, 0, 0, 0, low, high) + _cn(unit)
        return _record(15, 10, body)

    def part(x: int, y: int, values: list[float], works: bool, serial: int) -> None:
        inside = [low <= v <= high for v, (*_t, low, high) in zip(values, TESTS, strict=True)]
        hard = 6 if not works else 1 if all(inside) else 3 + inside.index(False)
        counts[hard] = counts.get(hard, 0) + 1
        out.append(_record(5, 10, struct.pack("<BB", 1, 0)))
        out.extend(ptr(number, name, unit, low, high, value)
                   for value, (number, name, unit, _m, _s, low, high) in zip(values, TESTS, strict=True))
        out.append(_record(15, 20, struct.pack("<IBBB", FUNCTIONAL, 1, 0, 0 if works else 0x80)))
        out.append(_record(5, 20, struct.pack("<BBBHHHhhI", 1, 0, 0 if hard == 1 else 0x08, 4, hard, hard, x, y, 12)
                           + _cn(str(serial))))

    serial = 0
    for index, wafer in enumerate(("W01", "W02", "W03")):
        out.append(_record(2, 10, struct.pack("<BBI", 1, 255, 0) + _cn(wafer)))
        dies = _dies()
        outliers = {dies[i] for i in rng.choice(len(dies), 6, replace=False)}
        block = {(x, y) for x in (20, 21, 22) for y in (9, 10, 11)} - {(21, 10)} if wafer == "W02" else set()
        retest: list[tuple[int, int]] = []
        for x, y in dies:
            serial += 1
            # Each wafer's own centre of Vth: what dynamic PAT follows.
            values = [float(rng.normal(median + (0.01 * index if number == 1001 else 0), sigma))
                      for number, _n, _u, median, sigma, _l, _h in TESTS]
            if (x, y) in outliers:
                which = int(rng.integers(3))
                values[which] = TESTS[which][3] + 9 * TESTS[which][4]
            works = (x, y) not in block and rng.random() > 0.015
            if wafer == "W02" and (x, y) == (21, 10):
                works = True
            if wafer == "W03" and not works:
                retest.append((x, y))
            part(x, y, values, works, serial)
        for x, y in retest:
            serial += 1
            part(x, y, [float(rng.normal(t[3], t[4])) for t in TESTS], bool(rng.random() < 0.6), serial)
        out.append(_record(2, 20, struct.pack("<BBIIIIII", 1, 255, 0, len(dies), 0, 0, 0, 0) + _cn(wafer)))
    names = {1: "good", 3: "Vth", 4: "Idss", 5: "Rdson", 6: "functional"}
    for sub in (40, 50):
        out.extend(_record(1, sub, struct.pack("<BBHI", 255, 0, number, count) + (b"P" if number == 1 else b"F")
                           + _cn(names[number])) for number, count in sorted(counts.items()))
    return b"".join(out)


def defects() -> np.ndarray:
    """(x, y) in mm from the centre."""
    rng = np.random.default_rng(13)
    t = rng.uniform(0, 1, 60)
    scratch = np.column_stack((-40 + 110 * t + rng.normal(0, 0.7, 60), 20 + 60 * t + rng.normal(0, 0.7, 60)))
    cluster = rng.normal((-60.0, -70.0), 5.0, size=(40, 2))
    r, a = 145 * np.sqrt(rng.uniform(0, 1, 90)), rng.uniform(0, 2 * np.pi, 90)
    return np.vstack((scratch, cluster, np.column_stack((r * np.cos(a), r * np.sin(a)))))


def klarf(points: np.ndarray) -> str:
    pitch = DIE * 1000.0  # µm
    rng = np.random.default_rng(14)
    rows = []
    for number, (x, y) in enumerate(points, start=1):
        # The die (0, 0) is the one whose lower left corner is at the centre.
        xi, yi = int(np.floor(x / DIE)), int(np.floor(y / DIE))
        xrel, yrel = x * 1000 - xi * pitch, y * 1000 - yi * pitch
        size = float(rng.lognormal(-0.5, 0.6))
        rows.append(f" {number} {xrel:.3f} {yrel:.3f} {xi} {yi} {size:.3f} {size:.3f} {size * size:.3f} {size:.3f} "
                    f"{int(rng.integers(1, 4))} 1 0")
    return "\n".join([
        "FileVersion 1 2;", "FileTimestamp 01-01-26 00:00:00;", 'InspectionStationID "SAMPLE" "SAMPLE" "1";',
        "SampleType WAFER;", "ResultTimestamp 01-01-26 00:00:00;", 'LotID "A17";', "SampleSize 1 300000;",
        'DeviceID "SAMPLE-MOSFET";', 'StepID "METAL1";', "SampleOrientationMarkType NOTCH;",
        "OrientationMarkLocation DOWN;", f"DiePitch {pitch:.3f} {pitch:.3f};", "DieOrigin 0.000 0.000;",
        'WaferID "W02";', "Slot 2;", "SampleCenterLocation 0.000 0.000;", "InspectionTest 1;",
        "DefectRecordSpec 12 DEFECTID XREL YREL XINDEX YINDEX XSIZE YSIZE DEFECTAREA DSIZE CLASSNUMBER TEST "
        "CLUSTERNUMBER ;", "DefectList", *rows[:-1], rows[-1] + ";",
        "SummarySpec 3 TESTNO NDEFECT DEFDENSITY ;",
        f"SummaryList\n 1 {len(rows)} {len(rows) / (np.pi * 15 ** 2):.4f};", "EndOfFile;", ""])


def main(folder: Path = FOLDER) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "lot_A17.stdf").write_bytes(stdf())
    points = defects()
    (folder / "defects_W02.klarf").write_text(klarf(points), encoding="ascii")
    (folder / "defects_W02.csv").write_text(
        "x_mm,y_mm\n" + "".join(f"{x:.3f},{y:.3f}\n" for x, y in points), encoding="ascii")
    return folder


if __name__ == "__main__":
    print(main())
