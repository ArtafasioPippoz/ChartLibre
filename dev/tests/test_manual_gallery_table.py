"""The manual's gallery appendix is the one the coverage table gives (python -m dev.manual.make_gallery_table)."""
from __future__ import annotations

from dev.manual import make_gallery_table


def test_the_appendix_is_up_to_date() -> None:
    assert make_gallery_table.OUTPUT.read_text(encoding="utf-8") == make_gallery_table.table()
