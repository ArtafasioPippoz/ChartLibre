"""The SymPy panel's first page: a function for Fit Curve, from a model already written, saved in the project.

A model of the list fills the formula, its parameters and their starting values; the parameters follow the
formula as it is edited (a value written stays); a preview draws the formula and its curve. Saved, the
function is one of the project's (app.data_operations.sympy_store) and Fit Curve lists it among them.
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.utils.i18n import _
from app.widgets.function_editor import format_assignments, parse_assignments

#: The coordinates: never parameters.
_COORDINATES = ("x", "y", "z")
#: Names a formula uses that are SymPy's constants, not parameters.
_CONSTANTS = ("pi", "E", "I", "oo", "e")

#: The models offered: (key, shown, formula, starting values). The key names the function saved.
MODELS: tuple[tuple[str, str, str, dict[str, float]], ...] = (
    ("linear", "Linear", "a*x + b", {"a": 1.0, "b": 0.0}),
    ("quadratic", "Quadratic", "a*x**2 + b*x + c", {"a": 1.0, "b": 0.0, "c": 0.0}),
    ("exp_decay", "Exponential decay", "a*exp(-b*x) + c", {"a": 1.0, "b": 0.5, "c": 0.0}),
    ("gauss", "Gaussian peak", "a*exp(-(x - mu)**2/(2*sigma**2))", {"a": 1.0, "mu": 5.0, "sigma": 1.0}),
    ("logistic", "Logistic (S curve)", "L/(1 + exp(-k*(x - x0)))", {"L": 1.0, "k": 1.0, "x0": 5.0}),
    ("power", "Power", "a*x**b", {"a": 1.0, "b": 2.0}),
    ("sine", "Sine wave", "a*sin(w*x + phi) + c", {"a": 1.0, "w": 1.0, "phi": 0.0, "c": 0.0}),
    ("custom", "Empty: I write it", "", {}),
)

#: The preview's x range, also stored as the function's default range.
X_FROM, X_TO = 0.0, 10.0


def formula_parameters(formula: str) -> list[str]:
    """The parameters of *formula*, in the order they first appear: its names that are not called, not
    coordinates nor constants. ValueError when it is not a formula."""
    try:
        tree = ast.parse(formula.replace("^", "**"), mode="eval")
    except SyntaxError as error:
        raise ValueError(_("The formula is not written correctly.")) from error
    called = {node.func.id for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id not in called and node.id not in _COORDINATES \
                and node.id not in _CONSTANTS and node.id not in names:
            names.append(node.id)
    # ast.walk is breadth first: sort by where each name is written, as the user reads them.
    return sorted(names, key=lambda name: _first_position(tree, name))


def _first_position(tree: ast.AST, name: str) -> tuple[int, int]:
    return min((node.lineno, node.col_offset) for node in ast.walk(tree)
               if isinstance(node, ast.Name) and node.id == name)


class FitFunctionForm(QWidget):
    """A model, its name, formula and parameters, a preview, and Save; *repo()* is the open project."""

    #: Saved and Fit Curve wanted: the function's name.
    fit_requested = Signal(str)
    #: Saved: the function's name.
    saved = Signal(str)

    def __init__(self, parent: QWidget | None, *, repo: Callable[[], Any]) -> None:
        super().__init__(parent)
        self._repo = repo
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.model = QComboBox(self)
        for key, shown, _formula, _values in MODELS:
            self.model.addItem(_(shown), key)
        self.model.setToolTip(_("A model to start from: it fills the formula and the parameters"))
        self.name = QLineEdit(self)
        self.name.setToolTip(_("The name Fit Curve lists it under: letters, digits and _"))
        self.formula = QLineEdit(self)
        self.formula.setPlaceholderText("a*exp(-b*x) + c")
        self.formula.setToolTip(_("y as a function of x; sin, exp, log, sqrt, pi... are SymPy's"))
        self.parameters = QLineEdit(self)
        self.parameters.setToolTip(_("The starting values of the fit: found in the formula, change them here"))
        form.addRow(_("Model"), self.model)
        form.addRow(_("Name"), self.name)
        form.addRow("y =", self.formula)
        form.addRow(_("Starting values"), self.parameters)
        column.addLayout(form)

        self.preview = QLabel(self)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(150)
        self.preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        column.addWidget(self.preview)
        self.message = QLabel(self)
        self.message.setWordWrap(True)
        self.message.setProperty("muted", True)
        column.addWidget(self.message)

        row = QHBoxLayout()
        row.addStretch(1)
        self.save_button = QPushButton(_("Save in the project"), self)
        self.save_button.setToolTip(_("Fit Curve lists it among the project's functions"))
        self.save_button.clicked.connect(lambda: self.save())
        row.addWidget(self.save_button)
        self.fit_button = QPushButton(_("Save and open Fit Curve"), self)
        self.fit_button.setDefault(True)
        self.fit_button.clicked.connect(self.save_and_fit)
        row.addWidget(self.fit_button)
        column.addLayout(row)
        column.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._draw)
        self.model.currentIndexChanged.connect(self._model_chosen)
        self.formula.textChanged.connect(self._formula_changed)
        self.parameters.textChanged.connect(lambda: self._timer.start())
        self.model.setCurrentIndex(next(i for i, m in enumerate(MODELS) if m[0] == "exp_decay"))
        self._model_chosen()

    # -- Filling -------------------------------------------------------------

    def _model_chosen(self, *_args: Any) -> None:
        """The model's formula and values in the form, under a name no function of the project has."""
        key, _shown, formula, values = MODELS[self.model.currentIndex()]
        self.name.setText(self._free_name(key if key != "custom" else "my_function"))
        self.parameters.setText(format_assignments(values))
        self.formula.setText(formula)
        self.formula.setFocus()
        self._formula_changed()

    def _free_name(self, base: str) -> str:
        taken = self._taken()
        name, n = base, 1
        while name in taken:
            n += 1
            name = f"{base}_{n}"
        return name

    def _taken(self) -> set[str]:
        from app.data_operations import sympy_store

        try:
            return {row["function_name"] for row in sympy_store.rows(self._repo())}
        except Exception:
            return set()

    def _formula_changed(self, *_args: Any) -> None:
        """The parameters follow the formula: a new name comes in at 1, a value written stays."""
        try:
            names = formula_parameters(self.formula.text() or "0")
        except ValueError:
            self._timer.start()
            return
        written, _problem = parse_assignments(self.parameters.text())
        wanted = {name: written.get(name, 1.0) for name in names}
        if wanted != written:
            self.parameters.blockSignals(True)
            self.parameters.setText(format_assignments(wanted))
            self.parameters.blockSignals(False)
        self._timer.start()

    # -- Reading -------------------------------------------------------------

    def problem(self) -> str:
        """What stops the function from being saved, or ""."""
        name = self.name.text().strip()
        if not name.isidentifier():
            return _("The name: letters, digits and _, not starting with a digit.")
        if not self.formula.text().strip():
            return _("Write the formula, y as a function of x.")
        try:
            names = formula_parameters(self.formula.text())
        except ValueError as error:
            return str(error)
        if not names:
            return _("The formula has no parameters for the fit to find (a, b...).")
        _values, problem = parse_assignments(self.parameters.text())
        return problem

    def data(self) -> dict[str, Any]:
        """The function as sympy_store.save takes it."""
        names = formula_parameters(self.formula.text())
        written, _problem = parse_assignments(self.parameters.text())
        return {
            "function_name": self.name.text().strip(), "source_type": "expression", "symbols": ",".join(names),
            "code_string": self.formula.text().strip(), "description": self.model.currentText(),
            "from": str(X_FROM), "to": str(X_TO), "points": "200",
            "values": {name: written.get(name, 1.0) for name in names},
        }

    # -- Saving --------------------------------------------------------------

    def save(self, *, ask: bool = True) -> str | None:
        """Keep the function in the project; its name, or None (a problem, or not overwritten)."""
        from app.data_operations import sympy_store

        if problem := self.problem():
            self._say(problem, error=True)
            return None
        data = self.data()
        name = data["function_name"]
        if ask and name in self._taken():
            answer = QMessageBox.question(self, _("Save in the project"),
                                          _("A function named {name} exists. Replace it?").format(name=name))
            if answer != QMessageBox.StandardButton.Yes:
                return None
        try:
            sympy_store.save(self._repo(), data)
        except Exception as error:  # the store refuses it: its reason is the answer
            self._say(str(error), error=True)
            return None
        self._say(_("Saved: Fit Curve lists {name} among the project's functions.").format(name=name))
        self.saved.emit(name)
        return name

    def save_and_fit(self) -> None:
        if name := self.save():
            self.fit_requested.emit(name)

    # -- Preview -------------------------------------------------------------

    def _say(self, text: str, *, error: bool = False) -> None:
        self.message.setText(text)
        self.message.setStyleSheet("color:#dc2626;" if error else "")

    def _draw(self) -> None:
        """The formula written as maths and its curve over X_FROM..X_TO at the starting values."""
        problem = self.problem() if self.formula.text().strip() else ""
        self._say(problem, error=bool(problem))
        try:
            image = _render(self.formula.text(), parse_assignments(self.parameters.text())[0],
                            self.devicePixelRatioF(), self.palette().window().color().name(),
                            self.palette().windowText().color().name())
        except Exception:
            image = None
        if image is None:
            self.preview.clear()
            self.preview.setText(_("The preview shows here when the formula is right."))
            return
        self.preview.setPixmap(QPixmap.fromImage(image))


def _render(formula: str, values: dict[str, float], ratio: float, background: str, ink: str) -> QImage | None:
    """The formula's maths over its curve, as an image; None when it cannot be read or drawn."""
    import numpy as np
    import sympy
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    if not formula.strip():
        return None
    x = sympy.Symbol("x")
    names = formula_parameters(formula)
    expression = sympy.sympify(formula.replace("^", "**"), locals={name: sympy.Symbol(name) for name in names})
    curve = sympy.lambdify(x, expression.subs({sympy.Symbol(k): v for k, v in values.items()}), "numpy")
    xs = np.linspace(X_FROM, X_TO, 200)
    with np.errstate(all="ignore"):
        ys = np.asarray(curve(xs), dtype=float) * np.ones_like(xs)
    figure = Figure(figsize=(3.6, 1.9), dpi=100 * ratio, facecolor=background)
    FigureCanvasAgg(figure)
    axes = figure.add_subplot()
    axes.set_facecolor(background)
    axes.plot(xs, ys, color="#2563eb", linewidth=1.6)
    axes.tick_params(labelsize=7, colors=ink)
    for spine in axes.spines.values():
        spine.set_color(ink)
        spine.set_alpha(0.3)
    try:
        axes.set_title(f"$y = {sympy.latex(expression)}$", fontsize=10, color=ink)
        figure.tight_layout(pad=0.4)
        figure.canvas.draw()
    except Exception:  # mathtext cannot write it: the formula as typed
        axes.set_title(f"y = {formula}", fontsize=9, color=ink)
        figure.tight_layout(pad=0.4)
        figure.canvas.draw()
    width, height = figure.canvas.get_width_height(physical=True)
    image = QImage(bytes(figure.canvas.buffer_rgba()), width, height, QImage.Format.Format_RGBA8888).copy()
    image.setDevicePixelRatio(ratio)
    return image
