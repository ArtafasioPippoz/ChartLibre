"""The function picker: its search, its two kinds, its pictures, and a function written in it."""
from __future__ import annotations

import time

import numpy as np
import pandas as pd
import pytest
from PySide6.QtGui import QColor

from app.data_operations import sympy_store
from app.functions import library, previews
from app.widgets import function_picker
from app.widgets.function_picker import FunctionPicker


def _payloads(*names: str) -> list[dict]:
    return [{"name": name, "description": library.get(name)["description"],
             "keywords": library.get(name).get("keywords", ""), "p0": library.get(name)["values"]} for name in names]


@pytest.fixture
def picker(qapp, repo):
    built = FunctionPicker(repo=lambda: repo)
    built.fill({"Peaks": _payloads("Gaussian peak", "Voigt peak"),
                "Special functions": _payloads("Dawson function", "Bessel J")})
    yield built
    built.close()


def _shown(picker: FunctionPicker) -> list[str]:
    return [item.text(0) for item in picker.items() if not item.isHidden()]


def test_every_word_searched_must_be_there_wherever_it_is(picker) -> None:
    picker.search.setText("special")  # the category
    assert _shown(picker) == ["Dawson function", "Bessel J"]
    assert picker.tree.topLevelItem(0).isHidden() and picker.tree.topLevelItem(1).isExpanded()
    picker.search.setText("special bess")
    assert _shown(picker) == ["Bessel J"]
    picker.search.setText("")
    assert len(_shown(picker)) == 4 and not picker.tree.topLevelItem(1).isExpanded()


def test_a_routine_and_code_are_numerical_a_formula_is_not() -> None:
    kinds = {name: previews.is_numerical({"name": name})
             for name in ("Gaussian peak", "Bessel J", "Voigt peak", "Jacobi sn")}
    assert kinds == {"Gaussian peak": False, "Bessel J": False, "Voigt peak": True, "Jacobi sn": True}
    stored = {"name": "f", "_sympy_stored": True, "code_string": "a*x", "source_type": "expression"}
    assert not previews.is_numerical(stored)
    assert previews.is_numerical({**stored, "source_type": "code"})


@pytest.mark.parametrize("entry", library.entries(), ids=lambda entry: entry["name"])
def test_every_library_function_has_a_picture(entry) -> None:
    values = previews.sample({"name": entry["name"]})
    assert values is not None and values.ndim == entry["ndim"]
    drawn = previews.scaled(values)
    assert np.nanmin(drawn) >= 0 and np.nanmax(drawn) <= 1
    assert np.nanmax(drawn) > np.nanmin(drawn) or entry["name"] == "Constant"


def test_code_is_never_run_for_a_picture(qapp) -> None:
    code = {"name": "bad", "_sympy_stored": True, "source_type": "code", "params": ["a"], "p0": [1.0], "ndim": 1,
            "code_string": "def bad(a):\n    raise SystemExit\n"}
    colour = QColor("black")
    assert function_picker.create_preview(code, colour) is None
    calling = {**code, "name": "f", "source_type": "expression", "code_string": "bad(x, a)"}
    assert function_picker.create_preview(calling, colour) is None
    assert function_picker.create_preview({**calling, "code_string": "a*x^2"}, colour) is not None


def test_a_picture_is_drawn_when_its_row_is_seen(qapp, picker, monkeypatch) -> None:
    drawn: list[str] = []
    monkeypatch.setattr(function_picker, "_PIXMAPS", {})
    monkeypatch.setattr(function_picker, "create_preview", lambda payload, *_a: drawn.append(payload["name"]))
    picker.resize(360, 400)
    picker.show()
    qapp.processEvents()
    assert drawn == []  # every category is closed
    picker.tree.topLevelItem(0).setExpanded(True)
    deadline = time.monotonic() + 10
    while len(drawn) < 2 and time.monotonic() < deadline:
        qapp.processEvents()
        picker.tree.viewport().repaint()
    qapp.processEvents()
    assert drawn == ["Gaussian peak", "Voigt peak"]  # once each


def _write(picker: FunctionPicker, name: str, formula: str) -> None:
    picker.form.name.setText(name)
    picker.form.formula.setText(formula)
    assert picker.form.save(ask=False) == name


def test_a_function_written_in_fit_curve_is_its_model(qapp, repo) -> None:
    from app.data_operations.fit_dialog import SeriesFitDialog

    x = np.linspace(0.0, 4.0, 30)
    repo.import_dataframe(pd.DataFrame({"x": x, "y": 3.0 * x + 2.0}), table_name="points", normalize_columns=False)
    figure = repo.create_figure_descriptor(name="Fit")
    axis = repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type="Scatter Plot", title="points",
                                       x_label="x", y_label="y", options={})
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="points",
                                  sql_query='SELECT "x", "y" FROM "points"', roles={"x": "x", "y": "y"}, style={})
    dialog = SeriesFitDialog(repo=repo, figure_id=figure, parent=None)
    try:
        dialog.series_selector.reload(select_all_series=True)
        assert dialog.preview()  # drawn in a savepoint: the function saved must not go with it
        dialog._picker.write()
        assert dialog._picker.is_writing()
        _write(dialog._picker, "my_line", "slope*x + start")
        assert not dialog._picker.is_writing()
        assert dialog._selected_model["name"] == "my_line" and dialog._selected_model["params"] == ["slope", "start"]
        dialog.cancel_operation_changes(refresh=False)
        assert sympy_store.get(repo, "my_line") is not None
        dialog.evaluate(dialog._after_fit, background=False, optimise=True)
        np.testing.assert_allclose(dialog.compute_results()[0].params, [3.0, 2.0], atol=1e-6)

        dialog._picker._edit_current()  # changed under its own name: the model is the new one
        assert dialog._picker.form.name.text() == "my_line"
        _write(dialog._picker, "my_line", "slope*x + start + bend*x**2")
        assert dialog._selected_model["params"] == ["slope", "start", "bend"]
    finally:
        dialog.close()


def test_a_library_function_is_edited_as_a_copy_and_drawn_by_function(qapp, repo) -> None:
    from app.data_operations.function_dialog import SeriesFunctionDialog

    dialog = SeriesFunctionDialog(repo=repo, figure_id=int(repo.create_figure_descriptor(name="F")), parent=None)
    try:
        picker = dialog._picker
        picker.select(next(item for item in picker.items() if item.text(0) == "Linear"))
        picker.edit_button.click()
        assert picker.form.formula.text() == library.get("Linear")["code"]
        _write(picker, "my_copy", "a*x + 7")
        assert dialog._model_tabs.currentIndex() == 1 and dialog._stored_combo.currentData() == "my_copy"
        (result,) = dialog.compute_results()
        assert result.stored["code_string"] == "a*x + 7"

        dialog._edit_function()
        assert picker.is_writing() and dialog._model_tabs.currentIndex() == 0
        _write(picker, "my_copy", "a*x + 8")
        assert dialog.compute_results()[0].stored["code_string"] == "a*x + 8"
    finally:
        dialog.close()


def test_functions_and_scripts_chooses_its_model_in_the_list(qapp, repo) -> None:
    from app.widgets.workpad_panel import WorkpadPanel

    panel = WorkpadPanel(None, repo=lambda: repo)
    try:
        panel.refresh_functions()
        picker, form = panel._picker, panel._fit_form
        assert form.model.isHidden() and not form.kind.isVisible()  # the list and the tabs choose
        picker.select(next(item for item in picker.items() if item.text(0) == "Linear"))
        picker.edit_button.click()
        assert not picker.is_writing() and form.formula.text() == library.get("Linear")["code"]
        _write(picker, "my_line", "a*x + 3")
        assert picker.tree.currentItem().text(0) == "my_line"  # listed among the project's, chosen
        picker.new_button.click()
        assert form.formula.text() == "" and form.name.text() == "my_function"
    finally:
        panel.deleteLater()


def test_python_code_is_written_in_place_of_the_list(qapp, repo) -> None:
    from app.widgets.fit_function_form import CODE
    from app.widgets.workpad_panel import WorkpadPanel

    panel = WorkpadPanel(None, repo=lambda: repo)
    try:
        panel.resize(380, 900)
        panel.show()
        panel.refresh_functions()
        form, tabs = panel._fit_form, panel._kind_tabs
        assert tabs.currentIndex() == 0 and panel._picker.isVisible() and not form.code.isVisible()
        tabs.setCurrentIndex(1)
        assert form.kind_of() == CODE and form.code.isVisible() and not panel._picker.isVisible()
        form.name.setText("my_code")
        form.code.setPlainText("class my_code:\n    params = ['a']\n\n    def execute(x, p):\n        return p[0] * x\n")
        assert form.save(ask=False) == "my_code"
        assert panel._code_functions.currentData() == "my_code"  # listed over the editor, not among the formulas
        assert all(item.text(0) != "my_code" for item in panel._picker.items())
        panel._code_functions.setCurrentIndex(0)
        panel._code_function_chosen(0)
        assert form.kind_of() == CODE and form.name.text() != "my_code"
        tabs.setCurrentIndex(0)
        assert form.kind_of() != CODE and panel._picker.isVisible()
        panel._code_function_chosen(panel._code_functions.findData("my_code"))
        assert tabs.currentIndex() == 1 and form.name.text() == "my_code"  # the tab follows the function
    finally:
        panel.deleteLater()
