"""Every file in "Sample Files/" imports, and every format with a free writer has one there."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.utils import data_sources

ROOT = Path(__file__).resolve().parents[2] / "user" / "Sample Files"
FILES = sorted(p for p in ROOT.rglob("*") if p.is_file() and p.name not in ("README.txt", "SOURCES.txt") and not p.name.startswith("."))
#: No free writer makes these, so they have no sample (closed formats are only explained, never read).
NO_SAMPLE = {".xls", ".xlsb", ".sas7bdat", ".jmp", ".jrp", ".mtw", ".mpx", ".mpj", ".opju", ".opj",
             # Other spellings of a suffix that has one.
             ".pq", ".arrow", ".ipc", ".nc4", ".cdf", ".netcdf", ".dx", ".jcamp", ".xye", ".klf", ".001",
             ".std", ".zsav", ".rdata", ".rda", ".s1p", ".s3p", ".s4p", ".s5p", ".s6p", ".s8p"}


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_sample_imports(path: Path) -> None:
    if path.suffix == ".sqlite":
        assert data_sources.list_sqlite_tables(str(path)) == ["parts"]
        return
    assert data_sources.is_importable(path)
    frame = data_sources.read_any_file(str(path))
    assert not frame.empty


def test_every_format_has_a_sample() -> None:
    missing = set(data_sources.IMPORTABLE_SUFFIXES) - {p.suffix for p in FILES} - NO_SAMPLE
    assert not missing, sorted(missing)
