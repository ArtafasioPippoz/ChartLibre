"""The STDF V4 importer, on files written here record by record."""
from __future__ import annotations

import gzip
import struct
from pathlib import Path

import pytest

from dev.packs.semiconductors.importers.stdf import BINS, TESTS, StdfImporter


def _write(path: Path, order: str, *, cut: int = 0, packed: bool = False) -> Path:
    def pack(fmt: str, *values: object) -> bytes:
        return struct.pack(order + fmt, *values)

    def cn(text: str) -> bytes:
        return bytes([len(text)]) + text.encode()

    def record(kind: int, sub: int, body: bytes) -> bytes:
        return pack("HBB", len(body), kind, sub) + body

    def ptr(value: float, *, full: bool) -> bytes:
        body = pack("IBBBBf", 1001, 1, 0, 0, 0, value)
        if full:  # the first record names the test and its limits; the next ones leave them out
            body += cn("Vth") + cn("") + pack("Bbbbff", 0, 0, 0, 0, 0.5, 0.9) + cn("V")
        return record(15, 10, body)

    def part(x: int, flags: int, hard: int, value: float, *, full: bool = False) -> bytes:
        return (record(5, 10, pack("BB", 1, 0)) + ptr(value, full=full)
                + record(15, 20, pack("IBBB", 2000, 1, 0, 0x80 if flags else 0))
                + record(5, 20, pack("BBBHHHhhI", 1, 0, flags, 2, hard, hard, x, -1, 5) + cn(f"p{x}")))

    data = (record(0, 10, bytes((1 if order == ">" else 2, 4)))
            + record(1, 10, pack("IIBcccHc", 0, 0, 1, b"P", b"N", b" ", 0, b" ") + cn("A17") + cn("chip"))
            + record(2, 30, pack("fffBchhcc", 300.0, 10.0, 8.0, 3, b"D", 0, 1, b"R", b"D"))
            + record(2, 10, pack("BBI", 1, 255, 0) + cn("W01"))
            + part(0, 0, 1, 0.7, full=True) + part(1, 0x08, 5, 1.2) + part(1, 0, 1, 0.8)
            + record(1, 40, pack("BBHI", 255, 0, 5, 1) + b"F" + cn("leak"))
            + record(99, 99, b"unknown"))
    data = data[:len(data) - cut]
    path.write_bytes(gzip.compress(data) if packed else data)
    return path


@pytest.mark.parametrize(("order", "packed"), [("<", False), (">", False), ("<", True)])
def test_dies_tests_and_bins(tmp_path: Path, order: str, packed: bool) -> None:
    path = _write(tmp_path / "a.stdf", order, packed=packed)
    read = StdfImporter().read(str(path))
    dies = read.frame
    assert dies[["Lot", "Wafer", "Part ID"]].iloc[0].tolist() == ["A17", "W01", "p0"]
    assert dies["Die X"].tolist() == [0, 1, 1] and dies["Die Y"].tolist() == [-1, -1, -1]
    assert dies["Hard bin"].tolist() == [1, 5, 1] and dies["Pass"].tolist() == [1, 0, 1]
    assert dies["Retest"].tolist() == [0, 0, 1] and dies["Bin name"].tolist() == ["", "leak", ""]
    assert dies["1001 Vth"].tolist() == pytest.approx([0.7, 1.2, 0.8])
    assert dies["2000"].tolist() == [1, 0, 1] and read.units == {"1001 Vth": "V"}
    assert read.metadata["Die width (mm)"] == 8.0 and read.metadata["Rows grow"] == "down" and not read.notes
    tests = StdfImporter().read(str(path), TESTS).frame.set_index("Number")
    assert tests.loc[1001, "Low limit"] == pytest.approx(0.5) and tests.loc[1001, "High limit"] == pytest.approx(0.9)
    assert StdfImporter().read(str(path), BINS).frame.values.tolist() == [["Hard", 5, "leak", "F", 1]]


def test_a_file_cut_short_gives_what_it_holds_and_says_so(tmp_path: Path) -> None:
    read = StdfImporter().read(str(_write(tmp_path / "a.std", "<", cut=30)))
    assert read.frame["Part ID"].tolist() == ["p0", "p1"] and read.notes  # the cut is in the third die


def test_another_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "a.stdf"
    path.write_text("x,y\n1,2\n")
    with pytest.raises(ValueError, match="STDF"):
        StdfImporter().read(str(path))


def test_wafers_named_only_at_their_end_are_not_retests(tmp_path: Path) -> None:
    def record(kind: int, sub: int, body: bytes) -> bytes:
        return struct.pack("<HBB", len(body), kind, sub) + body

    data = record(0, 10, bytes((2, 4)))
    for name in (b"W01", b"W02"):
        data += record(2, 10, struct.pack("<BBI", 1, 255, 0))
        data += record(5, 20, struct.pack("<BBBHHHhhI", 1, 0, 0, 0, 1, 1, 3, 4, 0))
        data += record(2, 20, struct.pack("<BB6I", 1, 255, 0, 1, 0, 0, 1, 0) + b"\x03" + name)
    path = tmp_path / "a.stdf"
    path.write_bytes(data)
    frame = StdfImporter().read(str(path)).frame
    assert frame["Wafer"].tolist() == ["W01", "W02"] and frame["Retest"].tolist() == [0, 0]
