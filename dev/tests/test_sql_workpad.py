"""SQL workpad: the guard, the authorizer, the copy, Apply and Undo."""
import os

import pytest

from app.data.sqlite_repo import SqliteRepo
from app.data import sql_workpad as sql_engine
from app.data.sql_workpad import RefusedStatement, SqlSession


@pytest.fixture
def session(tmp_path, monkeypatch):
    repo = SqliteRepo(db_path=tmp_path / "t.dhub")
    repo._connect()
    repo._con.execute("CREATE TABLE T (a INTEGER, b TEXT)")
    repo._con.executemany("INSERT INTO T VALUES (?, ?)", [(1, "x;y"), (2, "z")])
    repo._con.execute("CREATE TABLE __own__ (k)")
    repo._con.commit()
    guard = {"on": True}
    monkeypatch.setattr(sql_engine, "sql_guard_enabled", lambda: guard["on"])
    pad = SqlSession(lambda: repo)
    yield pad, repo, guard
    pad.cancel()
    repo.close()


def count(repo):
    return repo._con.execute("SELECT COUNT(*) FROM T").fetchone()[0]


def test_reading_and_the_text_guard(session):
    pad, _repo, _guard = session
    columns, rows, _ = pad.run("SELECT a, b FROM T WHERE b = 'x;y';")
    assert columns == ["a", "b"] and rows == [(1, "x;y")]
    for sql in ("SELECT 1; DELETE FROM T", "DELETE FROM T", "ATTACH 'x' AS y", "PRAGMA writable_schema = 1",
                "SELECT 'open"):
        with pytest.raises(RefusedStatement):
            pad.run(sql)
    assert not pad.on_copy


def test_writing_happens_on_a_copy(session):
    pad, repo, guard = session
    guard["on"] = False
    pad.run("DELETE FROM T WHERE a = 1")
    assert pad.on_copy and count(repo) == 2
    assert pad.run("SELECT COUNT(*) FROM T")[1] == [(1,)]
    path = pad._copy_path
    pad.cancel()
    assert not os.path.exists(path) and count(repo) == 2


def test_the_authorizer_keeps_the_own_tables(session):
    pad, _repo, guard = session
    guard["on"] = False
    for sql in ("DELETE FROM __own__", "DROP TABLE __own__", "UPDATE sqlite_master SET sql = ''",
                "CREATE TRIGGER t AFTER INSERT ON T BEGIN SELECT 1; END"):
        with pytest.raises((RefusedStatement, Exception)):
            pad.run(sql)
    assert pad.run("SELECT COUNT(*) FROM __own__")[1] == [(0,)]


def test_apply_and_undo(session):
    pad, repo, guard = session
    guard["on"] = False
    pad.run("DELETE FROM T WHERE a = 1")
    pad.run("CREATE TABLE N AS SELECT a * 10 AS c FROM T")
    assert pad.apply() and not pad.on_copy
    assert count(repo) == 1 and repo._con.execute("SELECT c FROM N").fetchone()[0] == 20
    assert repo.undo_last() is not None
    assert count(repo) == 2
    assert not repo._con.execute("SELECT 1 FROM sqlite_master WHERE name='N'").fetchone()


def test_panel_copy_and_save_query(session, qapp, monkeypatch):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QInputDialog

    from app.widgets.sql_workpad_panel import SqlWorkpadPanel

    _pad, repo, _guard = session
    panel = SqlWorkpadPanel(None, repo=lambda: repo)
    panel.run("SELECT a FROM T ORDER BY a")
    panel.copy_rows()
    assert QGuiApplication.clipboard().text() == "a\n1\n2"
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Qa", True))
    panel.save_as_query()
    assert any(q.name == "Qa" for q in repo.list_queries())
    panel._session.cancel()


def test_export_writes_the_result_as_read(session, qapp, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog

    from app.widgets.sql_workpad_panel import SqlWorkpadPanel

    _pad, repo, _guard = session
    target = tmp_path / "out"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    panel = SqlWorkpadPanel(None, repo=lambda: repo)
    assert not panel._export_button.isEnabled()
    panel.run("SELECT a, b, NULL AS n FROM T UNION ALL SELECT 3, 'è, \"q\"', 1.5")
    assert panel._export_button.isEnabled()
    panel.export_csv()
    written = (tmp_path / "out.csv").read_bytes().decode("utf-8")
    assert written == 'a,b,n\r\n1,x;y,\r\n2,z,\r\n3,"è, ""q""",1.5\r\n'
    panel._session.cancel()


def test_export_holds_the_rows_the_table_leaves_out(session, qapp, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog

    from app.widgets import sql_workpad_panel

    _pad, repo, guard = session
    monkeypatch.setattr(sql_engine, "MAX_ROWS", 1)
    monkeypatch.setattr(sql_workpad_panel, "MAX_ROWS", 1)
    target = tmp_path / "all.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
    panel = sql_workpad_panel.SqlWorkpadPanel(None, repo=lambda: repo)
    panel.run("SELECT a FROM T ORDER BY a")
    assert panel._result.rowCount() == 1
    panel.export_csv()
    assert target.read_text().split() == ["a", "1", "2"]
    guard["on"] = False
    panel.run("DELETE FROM T RETURNING a")  # writes: its rows are never fetched by running it again
    panel.export_csv()
    assert len(target.read_text().split()) == 2 and not panel._cut
    panel.run("SELECT 7 UNION ALL SELECT 8")
    panel.cancel()  # the copy it ran on is gone: only what is shown is left to write
    panel.export_csv()
    assert target.read_text().split() == ["7", "7"]
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path), ""))
    panel.export_csv()  # a folder's name with .csv added is a file beside it
    assert (tmp_path.parent / (tmp_path.name + ".csv")).exists()
    panel._session.cancel()


def test_apply_keeps_indexes_and_views(session):
    pad, repo, guard = session
    con = repo._con
    con.execute("CREATE INDEX t_b ON T (b)")
    con.execute("CREATE UNIQUE INDEX t_a ON T (a)")
    con.execute("CREATE VIEW big AS SELECT a FROM T WHERE a > 1")
    con.execute("CREATE VIEW __own_view__ AS SELECT 1 AS k")
    con.commit()
    guard["on"] = False
    pad.run("DELETE FROM T WHERE a = 1")  # T is dropped and made again by Apply, its indexes with it
    pad.run("CREATE VIEW small AS SELECT a FROM big WHERE a < 5")  # reads another view
    pad.run("CREATE INDEX t_ab ON T (a, b)")
    pad.run("DROP VIEW big")
    pad.run("CREATE VIEW big AS SELECT a FROM T WHERE a > 0")
    assert pad.apply()

    def kinds(kind):
        return {name for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type=?", (kind,))}
    assert kinds("index") >= {"t_b", "t_a", "t_ab"} and kinds("view") == {"big", "small", "__own_view__"}
    assert [tuple(row) for row in con.execute("SELECT a FROM small")] == [(2,)]
    with pytest.raises(Exception, match="UNIQUE"):
        con.execute("INSERT INTO T VALUES (2, 'dup')")
    con.rollback()
    assert repo.undo_last() is not None and count(repo) == 2 and {"t_b", "t_a"} <= kinds("index")


LONG = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 2000000000) SELECT COUNT(*) FROM n"


def test_a_statement_is_stopped_when_asked(session):
    pad, _repo, _guard = session
    asked = []
    with pytest.raises(RefusedStatement, match="^Stopped.$"):
        pad.run(LONG, stop=lambda: asked.append(1) is None and len(asked) > 3)
    assert asked and pad.run("SELECT 1")[1] == [(1,)]


def test_stop_in_the_panel(session, qapp):
    from PySide6.QtCore import QTimer

    from app.widgets.sql_workpad_panel import SqlWorkpadPanel

    _pad, repo, guard = session
    panel = SqlWorkpadPanel(None, repo=lambda: repo)
    panel.show()
    seen = []

    def during():
        seen.append((panel.running, panel._stop_button.isVisible(), panel._run_button.isVisible(),
                     panel._command.isEnabled(), panel._apply.isEnabled()))
        panel.run("SELECT 1")  # a second statement waits for the first
        panel.stop()
    QTimer.singleShot(150, during)
    panel.run(LONG)
    assert seen == [(True, True, False, False, False)]
    assert panel._message.text() == "Stopped." and not panel.running
    assert panel._run_button.isVisible() and not panel._stop_button.isVisible() and panel._command.isEnabled()
    assert panel._result.rowCount() == 0 and len(panel._history) == 1
    panel.run("SELECT a FROM T")  # and it runs again
    assert panel._result.rowCount() == 2
    guard["on"] = False
    panel.run("DELETE FROM T WHERE a = 1")
    assert panel._apply.isEnabled()
    panel._session.cancel()


def test_the_dialog_waits_for_a_statement_to_stop(session, qapp, tmp_path):
    from PySide6.QtCore import QTimer

    from dev.developer.sql_workpad_dialog import SqlWorkpadDialog

    _pad, repo, _guard = session
    repo.close()
    dialog = SqlWorkpadDialog(None, tmp_path / "t.dhub")
    closed = []

    def during():
        dialog.reject()  # asked to close mid-statement: it stops the statement, the window stays
        closed.append(dialog.panel.running)
    QTimer.singleShot(150, during)
    dialog.panel.run(LONG)
    assert closed == [True] and dialog._repo is not None
    dialog.reject()
    assert dialog._repo is None
