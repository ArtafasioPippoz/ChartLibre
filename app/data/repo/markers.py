"""Markers kept by name in the project (__markers__): a character, a shape or a path drawn once and used again.

A saved marker is the same text a series stores ("★", "(5, 1, 0)", SVG path data): choosing one copies the text
into the series, so removing or replacing a saved marker leaves the charts that use it as they are. Saving and
removing one are single Undo steps.
"""
from __future__ import annotations

from datetime import UTC, datetime

from app.data.repo._common import ensure_connection_wrapper

TABLE = "__markers__"


class MarkersMixin:
    """The project's saved markers."""

    @ensure_connection_wrapper
    def save_marker(self, name: str, marker: str) -> str:
        """Keep *marker* under *name* (replacing one of that name); returns the name."""
        clean, text = str(name or "").strip(), str(marker or "").strip()
        if not clean or not text:
            raise ValueError("A saved marker needs a name and a marker.")
        self.snapshot_for_undo([TABLE], label=f"Save marker '{clean}'")
        self._con.execute(
            f"CREATE TABLE IF NOT EXISTS {TABLE} (name TEXT PRIMARY KEY, marker TEXT NOT NULL, added TEXT NOT NULL)")
        self._con.execute(f"INSERT OR REPLACE INTO {TABLE} (name, marker, added) VALUES (?, ?, ?)",
                          (clean, text, datetime.now(UTC).isoformat(timespec="seconds")))
        self._commit()
        return clean

    @ensure_connection_wrapper
    def saved_markers(self) -> dict[str, str]:
        """The saved markers, name to text, in the order of their names."""
        if not self._con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
            return {}
        rows = self._con.execute(f"SELECT name, marker FROM {TABLE} ORDER BY name COLLATE NOCASE")
        return {str(name): str(marker) for name, marker in rows}

    @ensure_connection_wrapper
    def remove_marker(self, name: str) -> bool:
        if str(name) not in self.saved_markers():
            return False
        self.snapshot_for_undo([TABLE], label=f"Remove marker '{name}'")
        self._con.execute(f"DELETE FROM {TABLE} WHERE name = ?", (str(name),))
        self._commit()
        return True
