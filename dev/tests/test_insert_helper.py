"""Tables, Columns, Functions over the workpad's command and the assistant's question; Send with a local server."""
from __future__ import annotations

from app.styles.style import CONTEXT_MENU_ICONS

import time

import pandas as pd
import pytest

from app.data.sqlite_repo import SqliteRepo


@pytest.fixture
def repo(tmp_path):
    project = SqliteRepo(db_path=tmp_path / "h.dhub")
    project.import_dataframe(pd.DataFrame({"mass": [1.0, 2.0], "species": ["a", "b"]}), table_name="Birds",
                             normalize_columns=False)
    yield project
    project.close()


def _labels(menu) -> list[str]:
    menu.aboutToShow.emit()
    return [action.text() for action in menu.actions() if not action.isSeparator()]


def test_the_workpad_writes_quoted_names_and_lists_its_functions(qapp, repo) -> None:
    from app.widgets.workpad_panel import WorkpadPanel

    panel = WorkpadPanel(None, repo=lambda: repo)
    helper = panel._helper
    tables = helper.tables_button.menu()
    assert _labels(tables) == ["Birds"]
    tables.actions()[0].trigger()
    assert panel._command.toPlainText() == "'Birds'"
    columns = helper.columns_button.menu()
    assert _labels(columns) == ["mass", "species"]  # one table: its columns at once, none of the hidden ones
    columns.actions()[0].trigger()
    assert panel._command.toPlainText() == "'Birds''mass'"
    functions = _labels(helper.functions_button.menu())
    assert {"get(table, column)", "tables()", "mean(data)", "Model(name).predict(table)"} <= set(functions)
    panel._command.clear()
    next(a for a in helper.functions_button.menu().actions() if a.text() == "tables()").trigger()
    panel.run()
    assert "Birds" in panel._transcript.toPlainText()  # what the menu wrote runs as it is
    panel.deleteLater()


def test_the_assistant_writes_plain_names_and_requests(qapp, repo) -> None:
    from app.widgets.assistant_panel import AssistantPanel

    panel = AssistantPanel(None, repo=lambda: repo, current_figure=lambda: None)
    helper = panel._helper
    requests = helper.functions_button.menu()
    assert "Compare groups" in _labels(requests)
    next(a for a in requests.actions() if a.text() == "Describe a table").trigger()
    helper.tables_button.menu().aboutToShow.emit()
    helper.tables_button.menu().actions()[0].trigger()
    assert panel._question.toPlainText() == "Describe the table Birds"
    panel.deleteLater()


def test_send_reaches_a_provider_whose_check_is_asynchronous(qapp, repo, monkeypatch) -> None:
    """Ollama: Send asked the server again in the background and dropped the question while it waited."""
    from app.plugin_api.ai import AIProvider
    from app.widgets import assistant_panel

    class Local(AIProvider):
        Name = "Local"
        KEY_NAME = ""
        SENDS_DATA = False
        CHECKS_NETWORK = True

        def unavailable(self) -> str:
            return ""

    monkeypatch.setattr(assistant_panel, "_load_provider", lambda name: Local())
    panel = assistant_panel.AssistantPanel(None, repo=lambda: repo, current_figure=lambda: None)
    deadline = time.monotonic() + 5
    while not panel._ready and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    asked: list[str] = []
    monkeypatch.setattr(panel, "_conversation", lambda: type("C", (), {"ask": lambda self, text: asked.append(text)})())
    panel._question.setPlainText("How many birds?")
    panel._send()
    assert asked == ["How many birds?"] and panel._ready
    panel.deleteLater()


def test_columns_lists_only_the_selected_table(qapp, repo) -> None:
    import pandas as pd

    from app.widgets.insert_helper import InsertHelper

    repo.import_dataframe(pd.DataFrame({"length": [1.0], "wing": [2.0]}), table_name="Fish", normalize_columns=False)
    selected = {"table": "Fish"}
    helper = InsertHelper(None, repo=lambda: repo, functions=lambda: [], current_table=lambda: selected["table"])
    assert _labels(helper.columns_button.menu()) == ["length", "wing"]  # no sub-menu per table
    selected["table"] = None
    menu = helper.columns_button.menu()
    menu.aboutToShow.emit()
    assert [a.text() for a in menu.actions()] == ["Birds", "Fish"]  # none selected: a sub-menu per table
    helper.deleteLater()


def test_the_assistant_functions_menu_lists_the_analyses(qapp, repo) -> None:
    from app.widgets.assistant_panel import AssistantPanel

    panel = AssistantPanel(None, repo=lambda: repo, current_figure=lambda: None)
    labels = _labels(panel._helper.functions_button.menu())
    assert "Are there differences?" in labels and "Partition" in labels
    action = next(a for a in panel._helper.functions_button.menu().actions() if a.text() == "Partition")
    action.trigger()
    assert panel._question.toPlainText() == "Run the analysis Partition on "
    panel.deleteLater()


def test_menu_items_carry_an_icon_and_no_shortcut(qapp, repo) -> None:
    from app.widgets.assistant_panel import AssistantPanel

    panel = AssistantPanel(None, repo=lambda: repo, current_figure=lambda: None)
    for button in (panel._helper.tables_button, panel._helper.functions_button):
        menu = button.menu()
        menu.aboutToShow.emit()
        items = [a for a in menu.actions() if not a.isSeparator()]
        assert items and all(not a.icon().isNull() and a.isIconVisibleInMenu() == CONTEXT_MENU_ICONS for a in items)
        assert all(a.shortcut().isEmpty() for a in items)
    panel.deleteLater()


def test_the_workpad_saves_its_session_as_python(qapp, repo, tmp_path) -> None:
    from app.widgets.workpad_panel import WorkpadPanel

    panel = WorkpadPanel(None, repo=lambda: repo)
    panel.run("x = Symbol('x')")
    panel.run("1 / 0")  # fails: not kept
    panel.run("expand((x + 1)**2)")
    path = panel.save_script(str(tmp_path / "session.py"))
    text = open(path, encoding="utf-8").read()
    assert "x = Symbol('x')" in text and "expand((x + 1)**2)" in text and "1 / 0" not in text
    compile(text, "session.py", "exec")  # it is Python
    panel.new_session()
    assert panel.save_script(str(tmp_path / "empty.py")) is None
    panel.deleteLater()


def test_the_workpad_makes_a_function_for_the_fit(qapp, repo) -> None:
    from app.data_operations import sympy_store
    from app.widgets.fit_function_form import formula_parameters
    from app.widgets.workpad_panel import CALCULATE, WorkpadPanel

    assert formula_parameters("L/(1 + exp(-k*(x - x0)))") == ["L", "k", "x0"]
    panel = WorkpadPanel(None, repo=lambda: repo)
    form = panel._fit_form
    assert form.formula.text() == "a*exp(-b*x) + c" and form.problem() == ""  # filled from a model
    form.formula.setText("a*exp(-b*x) + c + d*x")
    assert form.parameters.text() == "a=1, b=0.5, c=0, d=1"  # a new parameter comes in, the values stay
    asked = []
    panel.fit_requested.connect(asked.append)
    form.save_and_fit()
    stored = sympy_store.get(repo, asked[0])
    assert stored["code_string"] == "a*exp(-b*x) + c + d*x" and stored["symbols"] == "a,b,c,d"
    assert form._free_name("exp_decay") == "exp_decay_2"
    form.name.setText("2bad")
    assert form.save() is None and form.message.text()

    panel.set_mode(CALCULATE)
    assert "Ctrl+Return" in panel._transcript.toPlainText()  # the help, while nothing is written
    panel._command.setPlainText("y")
    assert "Ctrl+Return" not in panel._transcript.toPlainText()
    panel.run()
    assert "is not defined" in panel._transcript.toPlainText()  # the error in words
    panel.run("z = 2")
    assert panel._history == ["y", "z = 2"]
    panel.deleteLater()
