"""Closing a project checks it and compacts it."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from app.data.sqlite_repo import SqliteRepo
from app.main_window import main_window as main_window_module
from app.main_window.main_window import MainWindow


def _pages(path: Path, pragma: str) -> int:
    with closing(sqlite3.connect(path)) as con:
        return con.execute(f"PRAGMA {pragma}").fetchone()[0]


@pytest.fixture
def window(qapp, repo, tmp_db_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(main_window_module, "show_message", lambda *a, **k: pytest.fail(f"message: {a[1:]} {k}"))
    window = MainWindow(repo, tmp_db_path)
    yield window
    window.deleteLater()


def test_closing_compacts_the_file_without_a_word(window, repo, tmp_db_path, monkeypatch) -> None:
    monkeypatch.setattr(main_window_module, "ask", lambda *a, **k: pytest.fail("asked"))
    repo.get_figure_descriptor(0)  # connect
    repo._con.execute("CREATE TABLE big (x BLOB)")
    repo._con.executemany("INSERT INTO big VALUES (?)", [(b"x" * 4000,) for _ in range(200)])
    repo._con.execute("DELETE FROM big")

    full = _pages(tmp_db_path, "page_count") + _pages(tmp_db_path, "freelist_count")

    window.close()

    assert _pages(tmp_db_path, "freelist_count") <= 1  # what opening and ANALYZE leave
    assert _pages(tmp_db_path, "page_count") < full - 150


def test_closing_offers_to_fix_what_can_be_fixed(window, repo, tmp_db_path, monkeypatch) -> None:
    repo.get_figure_descriptor(0)
    repo._con.execute('CREATE TABLE "__rebuild_x" (x)')
    asked: list[str] = []
    monkeypatch.setattr(main_window_module, "ask", lambda _p, message_id, **k: asked.append(message_id) or True)

    window.close()

    assert asked == ["database.fix_problems"]
    after = SqliteRepo(db_path=tmp_db_path)
    try:
        assert after.check_database().is_healthy
    finally:
        after.close()
