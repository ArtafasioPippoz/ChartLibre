"""The series copied in the Series panel, to paste on another axis: its descriptor as it was when copied.

Kept while the application runs, so it can be pasted in another chart, or in another project that has the same data.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

#: The longest name a menu shows; a longer one is cut there.
NAME_LENGTH = 24


@dataclass(frozen=True, slots=True)
class CopiedSeries:
    """One series: its query, the columns it takes for its roles, and its style."""

    name: str
    sql_query: str
    roles: dict[str, Any] = field(default_factory=dict)
    style: dict[str, Any] = field(default_factory=dict)

    @property
    def short_name(self) -> str:
        """The name, cut to NAME_LENGTH characters with an ellipsis."""
        name = " ".join(self.name.split())
        return name if len(name) <= NAME_LENGTH else name[:NAME_LENGTH].rstrip() + "…"


_copied: CopiedSeries | None = None


def copy_series(series: CopiedSeries) -> None:
    global _copied
    _copied = deepcopy(series)


def copied_series() -> CopiedSeries | None:
    """The series last copied, None when there is none yet."""
    return _copied


def clear() -> None:
    global _copied
    _copied = None
