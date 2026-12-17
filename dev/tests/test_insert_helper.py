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


def test_the_workpad_writes_quoted_names_and_lists_its_functions(qapp, repo) -> None:
    from app.widgets.workpad_panel import WorkpadPanel

    panel = WorkpadPanel(None, repo=lambda: repo)
    helper = panel._helper
    assert helper.tables_list.labels() == ["Birds"]
    helper.tables_list.choose("Birds")
    assert panel._command.toPlainText() == "'Birds'"
    assert helper.columns_list.labels() == ["mass", "species"]  # one table: its columns, none of the hidden ones
    helper.columns_list.choose("mass")
    assert panel._command.toPlainText() == "'Birds''mass'"
    assert helper.tables_list.currentIndex() == 0 and helper.tables_list.currentText() == "Tables"  # the list shows its title again
    functions = helper.functions_list.labels()
    assert {"get(table, column)", "tables()", "mean(data)", "Model(name).predict(table)"} <= set(functions)
    panel._command.clear()
    helper.functions_list.choose("tables()")
    panel.run()
    assert "Birds" in panel._transcript.toPlainText()  # what the list wrote runs as it is
    panel.deleteLater()


def test_the_assistant_writes_plain_names_and_requests(qapp, repo) -> None:
    from app.widgets.assistant_panel import AssistantPanel

    panel = AssistantPanel(None, repo=lambda: repo, current_figure=lambda: None)
    helper = panel._helper
    assert "Compare groups" in helper.functions_list.labels()
    helper.functions_list.choose("Describe a table")
    helper.tables_list.labels()
    helper.tables_list.choose("Birds")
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
    assert helper.columns_list.labels() == ["length", "wing"]
    selected["table"] = None
    pick = helper.columns_list
    labels = pick.labels()  # none selected: each table's name, not chosen, over its columns
    assert [l.strip() for l in labels] == ["mass", "species", "length", "wing"]
    assert [pick.itemText(i) for i in range(pick.count())][1:2] == ["Birds"]
    helper.deleteLater()


def test_the_assistant_functions_list_lists_the_analyses(qapp, repo) -> None:
    from app.widgets.assistant_panel import AssistantPanel

    panel = AssistantPanel(None, repo=lambda: repo, current_figure=lambda: None)
    pick = panel._helper.functions_list
    labels = pick.labels()
    assert "Are there differences?" in labels and "Partition" in labels
    pick.choose("Partition")
    assert panel._question.toPlainText() == "Run the analysis Partition on "
    panel.deleteLater()


def test_list_items_carry_an_icon_where_menus_do(qapp, repo) -> None:
    from app.widgets.assistant_panel import AssistantPanel

    panel = AssistantPanel(None, repo=lambda: repo, current_figure=lambda: None)
    for pick in (panel._helper.tables_list, panel._helper.functions_list):
        pick.refill()
        items = [i for i in range(pick.count()) if pick.itemData(i) is not None]
        assert items and all(pick.itemIcon(i).isNull() != CONTEXT_MENU_ICONS for i in items)
    panel.deleteLater()


def test_the_workpad_more_list_runs_its_commands(qapp, repo, monkeypatch) -> None:
    from app.widgets.workpad_panel import CALCULATE, WorkpadPanel

    panel = WorkpadPanel(None, repo=lambda: repo)
    panel.set_mode(CALCULATE)
    assert "Save the session as Python..." not in panel._more.labels()  # nothing run yet
    panel.run("z = 2")
    assert "Save the session as Python..." in panel._more.labels()
    panel._more.choose("New session")
    assert panel._history == ["z = 2"] and not panel._script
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
    stored = sympy_store.get(repo, form.save(ask=False))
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


def test_the_fit_form_lists_the_project_and_library_functions_and_goes_to_a_file(qapp, repo, tmp_path) -> None:
    from app.data_operations import sympy_store
    from app.widgets.fit_function_form import COMMON, LIBRARY, PROJECT, FitFunctionForm, read_file

    sympy_store.save(repo, {"function_name": "mine", "source_type": "expression", "symbols": "a,k",
                            "code_string": "a*x**k", "description": "Mine", "values": {"a": 2.0, "k": 3.0}})
    form = FitFunctionForm(None, repo=lambda: repo)
    keys = [form.model.itemData(i) for i in range(form.model.count())]
    assert (PROJECT, "mine") in keys and (COMMON, "sine") in keys
    assert sum(1 for key in keys if key and key[0] == LIBRARY) > 50  # the library, by category
    form.select_model(PROJECT, "mine")
    assert form.name.text() == "mine" and form.formula.text() == "a*x**k" and form.parameters.text() == "a=2, k=3"
    form.select_model(LIBRARY, "Arctan sigmoid")
    assert form.formula.text() == "A*(atan(k*(x - x0))/pi + 0.5) + offset" and form.problem() == ""
    form._draw()
    assert not form.preview.pixmap().isNull()  # the library's formula draws
    form.new_function()
    assert form.formula.text() == "" and form.name.text() == "my_function"

    form.fill("bell", "a*exp(-(x - m)**2)", {"a": 1.5, "m": 4.0})
    path = form.save_file(str(tmp_path / "bell.py"))
    compile(open(path, encoding="utf-8").read(), "bell.py", "exec")  # it is Python
    assert read_file(path)["values"] == {"a": 1.5, "m": 4.0}
    form.new_function()
    assert form.import_file(path)
    assert (form.name.text(), form.formula.text(), form.parameters.text()) == ("bell", "a*exp(-(x - m)**2)",
                                                                               "a=1.5, m=4")
    assert form.save(ask=False) == "bell"
    assert (PROJECT, "bell") == form.model.currentData()  # saved: listed among the project's, chosen
    (tmp_path / "bad.py").write_text("import os\nos.remove('x')\n")
    assert not form.import_file(str(tmp_path / "bad.py")) and form.message.text()  # read, never run
    form.deleteLater()


def test_the_fit_form_makes_surfaces_and_python_code(qapp, repo, tmp_path) -> None:
    import numpy as np

    from app.data_operations import sympy_store
    from app.styles.widgets import field_label
    from app.widgets.fit_function_form import CODE, FitFunctionForm, read_file

    assert field_label("y =") == "y =" and field_label("z =") == "z ="  # never "y :="
    form = FitFunctionForm(None, repo=lambda: repo)
    label = form._form.labelForField(form.formula)
    form.fill("plane", "a*x + b*y", {})
    assert label.text() == "z =" and form.parameters.text() == "a=1, b=1" and form.problem() == ""
    form._draw()
    assert not form.preview.pixmap().isNull()  # the surface drawn as a map
    assert sympy_store.payload(sympy_store.get(repo, form.save(ask=False)))["ndim"] == 2
    form.formula.setText("a*x + b*y + z")
    assert "z" in form.problem()  # f(x, y, z): not supported, said
    form.formula.setText("a*x")
    assert label.text() == "y ="

    form.kind.setCurrentIndex(form.kind.findData(CODE))
    assert "def " in form.code.toPlainText() and form.parameters.text() == "a=1, b=1, c=1"
    form.name.setText("piecewise")
    form.code.setPlainText("def anything(a, b):\n    return np.where(x < b, a * x, a * b)\n")
    assert form.parameters.text() == "a=1, b=1" and form.problem() == ""
    form.parameters.setText("a=2, b=3")
    assert form.save(ask=False) == "piecewise"
    row = sympy_store.get(repo, "piecewise")
    assert row["source_type"] == "code" and row["code_string"].startswith("def piecewise(a, b):")
    model = sympy_store.make_model(sympy_store.payload(row) | {"name": "piecewise"})
    assert np.allclose(model(np.array([1.0, 5.0]), np.array([2.0, 3.0])), [2.0, 6.0])  # what Fit Curve runs

    path = form.save_file(str(tmp_path / "piecewise.py"))
    found = read_file(path)
    assert found["kind"] == CODE and "def piecewise(a, b):" in found["formula"]
    form.new_function()
    assert form.import_file(path) and form.kind.currentData() == CODE and form.name.text() == "piecewise"
    form.deleteLater()


def test_a_class_carries_its_guess_and_jacobian_and_sympy_gives_its_derivative(qapp, repo, tmp_path) -> None:
    import numpy as np

    from app.analysis.fit import analytic_jacobian
    from app.data_operations import sympy_store
    from app.data_operations.fit_dialog.dialog import _StoredFunctionGuess
    from app.widgets.fit_function_form import CODE, FitFunctionForm, read_file

    form = FitFunctionForm(None, repo=lambda: repo)
    form.kind.setCurrentIndex(form.kind.findData(CODE))
    assert form.code.toPlainText().startswith("class ") and form.parameters.text().startswith("a=")
    form.name.setText("decay")
    form.description.setText("Exponential decay with an offset")
    form.reference.setText("https://en.wikipedia.org/wiki/Exponential_decay")
    assert form.problem() == ""
    before = form.code.toPlainText()
    assert form.symbolic_derivatives() and form.code.toPlainText() == before  # SymPy followed execute: dy/dx shown
    assert "dy/dx" in form.derivatives.text() and "∂/∂" not in form.derivatives.text()
    form.code.setPlainText(before.replace("    # Optional: jacobian(x, p), d execute / d parameter, a column each.\n",
                                          "    @staticmethod\n    def jacobian(x, p):\n        a, b, c = p\n"
                                          "        return np.column_stack([np.exp(-b * x), -a * x * np.exp(-b * x),"
                                          " np.ones_like(x)])\n"))
    assert form.save(ask=False) == "decay"

    row = sympy_store.get(repo, "decay")
    assert row["reference"] == "https://en.wikipedia.org/wiki/Exponential_decay"
    assert row["description"] == "Exponential decay with an offset" and row["code_string"].startswith("class decay:")
    payload = sympy_store.payload(row)
    model = sympy_store.make_model(payload | {"name": "decay"})
    x = np.linspace(0.0, 5.0, 30)
    p = np.array([2.0, 0.7, 0.3])
    y = model(x, p)
    assert np.allclose(y, 2.0 * np.exp(-0.7 * x) + 0.3)
    exact = analytic_jacobian(model, x, p, rows=x.size)
    assert exact is not None and np.allclose(exact[:, 1], -2.0 * x * np.exp(-0.7 * x))
    guess = _StoredFunctionGuess(payload).initial_guess(x, y)  # the class's own initial_guess, as Fit Curve asks
    assert guess is not None and len(guess) == 3

    path = form.save_file(str(tmp_path / "decay.py"))
    found = read_file(path)
    assert found["kind"] == CODE and found["reference"].endswith("Exponential_decay")
    form.new_function()
    assert form.import_file(path) and form.reference.text().endswith("Exponential_decay")

    # A model SymPy cannot follow: said, the code left as it was.
    form.code.setPlainText("class odd:\n    params = ['a']\n\n    @staticmethod\n    def execute(x, p):\n"
                           "        return np.cumsum(x) * p[0]\n")
    before = form.code.toPlainText()
    assert not form.symbolic_derivatives() and form.message.text() and form.code.toPlainText() == before

    form.kind.setCurrentIndex(0)
    form.formula.setText("a*exp(-b*x)")
    assert form.symbolic_derivatives() and form.derivatives.isVisibleTo(form)
    assert "dy/dx" in form.derivatives.text() and "-a*b*exp(-b*x)" in form.derivatives.text()
    assert "/db" not in form.derivatives.text()
    form.formula.setText("a*x**2 + b*x*y")  # a surface: by x and by y
    assert form.symbolic_derivatives()
    assert "∂z/∂x" in form.derivatives.text() and "∂z/∂y" in form.derivatives.text() and "b*x" in form.derivatives.text()
    form.deleteLater()
