"""The SymPy panel's first page: a function for Fit Curve, from a model already written, saved in the project.

A model of the list - one of the project's own functions, a common one, or one of the library's by category -
fills the formula, its parameters and their starting values; New starts an empty one. The parameters follow
the formula as it is edited (a value written stays); a preview draws the formula and its curve. Saved, the
function is one of the project's (app.data_operations.sympy_store) and Fit Curve lists it among them.

Two kinds: a formula, y = f(x) - or z = f(x, y), a surface, when it uses y - and Python code, a def whose
arguments are the parameters, x (and y) the data as NumPy arrays, for what one formula cannot say. A
function also goes to a Python file and comes back from one (write_file, read_file): plain assignments, read
without being run.
"""

from __future__ import annotations

from app.functions import complex_field, safe_formula
import ast
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.utils.i18n import _
from app.widgets.function_editor import ComplexFieldRow, format_assignments, number_box, parse_assignments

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

#: What the Model list's items are: (kind, key). Kinds: the empty form, a common model of MODELS, a function
#: of the project, a function of the library.
CUSTOM, COMMON, PROJECT, LIBRARY = "custom", "common", "project", "library"

#: The function's kinds, as sympy_store keeps them.
FORMULA, CODE = "expression", "code"

#: The code a new Python function starts from: a class as a fit function plug-in is written (base_function).
CODE_TEMPLATE = '''class my_function:
    # Parameter names: execute gets their values as p, in this order.
    params = ["a", "b", "c"]

    @staticmethod
    def execute(x, p):
        # x: NumPy array (surface: execute(x, y, p)); np is NumPy.
        a, b, c = p
        return a * np.exp(-b * x) + c

    @staticmethod
    def initial_guess(x, y):
        # Optional: starting values from the data, or None.
        return [float(np.ptp(y)), 1.0 / float(np.ptp(x) or 1.0), float(np.min(y))]

    # Optional: jacobian(x, p), d execute / d parameter, a column each. Without it
    # Fit Curve has SymPy differentiate execute, or takes finite differences.
'''

#: The first line of a function's Python file.
FILE_HEADER = '"""A ChartLibre function for Fit Curve: Functions and scripts > Import reads it (without running it)."""'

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


def _definition(code: str) -> ast.ClassDef | ast.FunctionDef:
    """The first class or def of *code*; ValueError when there is none or it is not Python."""
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        raise ValueError(_("The code is not Python written correctly (line {line}).").format(
            line=error.lineno or 1)) from error
    node = next((item for item in tree.body if isinstance(item, (ast.ClassDef, ast.FunctionDef))), None)
    if node is None:
        raise ValueError(_("The code needs a class: class name: params = [...], def execute(x, p): ..."))
    return node


def code_parameters(code: str) -> tuple[str, list[str]]:
    """The first class of *code* - or def, as older functions are written: its name and its parameters (the
    class's params; the def's arguments that are not coordinates). ValueError when it cannot be read."""
    from app.data_operations.sympy_store import class_info

    node = _definition(code)
    if isinstance(node, ast.ClassDef):
        info = class_info(code, node.name)
        assert info is not None
        return node.name, info[0]
    return node.name, [arg.arg for arg in node.args.args if arg.arg not in _COORDINATES]


def uses_y(kind: str, text: str) -> bool:
    """Whether the function is a surface, z = f(x, y): its formula or its def reads y, its class's execute
    takes (x, y, p)."""
    if kind == CODE:
        from app.data_operations.sympy_store import class_info

        try:
            node = _definition(text)
            if isinstance(node, ast.ClassDef):
                info = class_info(text, node.name)
                return bool(info and info[1] == 2)
        except ValueError:
            return False
    try:
        tree = ast.parse(text.replace("^", "**") if kind == FORMULA else text, mode="eval" if kind == FORMULA
                         else "exec")
    except SyntaxError:
        return False
    return any(isinstance(node, ast.Name) and node.id == "y" for node in ast.walk(tree))


def _names_in(formula: str) -> set[str]:
    try:
        tree = ast.parse(formula.replace("^", "**"), mode="eval")
    except SyntaxError:
        return set()
    return {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}


def _first_position(tree: ast.AST, name: str) -> tuple[int, int]:
    return min((node.lineno, node.col_offset) for node in ast.walk(tree)
               if isinstance(node, ast.Name) and node.id == name)


def write_file(path: str, data: Mapping[str, Any]) -> None:
    """The function (FitFunctionForm.data) as a Python file: its name, description, formula and starting values."""
    values = {str(k): float(v) for k, v in dict(data.get("values") or {}).items()}
    code = str(data.get("source_type")) == CODE
    lines = [FILE_HEADER, "",
             f"name = {str(data['function_name'])!r}",
             f"description = {str(data.get('description', ''))!r}",
             f"reference = {str(data.get('reference', ''))!r}"]
    if not code:
        lines.append(f"formula = {str(data['code_string'])!r}")
    lines += [f"values = {values!r}",
              f"x_range = ({float(data.get('from', X_FROM))!r}, {float(data.get('to', X_TO))!r})",
              f"y_range = ({float(data.get('y_from', X_FROM))!r}, {float(data.get('y_to', X_TO))!r})", ""]
    if code:  # the function itself, as Python: x (and y) and np are given when Fit Curve runs it
        lines += ["", str(data["code_string"]).rstrip(), ""]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))


def _plane_of(found: Mapping[str, Any]) -> tuple[float, ...]:
    """The x and y ranges a file gives, as one rectangle; the usual one when it does not."""
    try:
        (left, right), (low, high) = found["x_range"], found["y_range"]
        return float(left), float(right), float(low), float(high)
    except (KeyError, TypeError, ValueError):
        return complex_field.PLANE


def read_file(path: str) -> dict[str, Any]:
    """The function a Python file of write_file holds: name, description, formula, values. Its assignments are
    read as literals, nothing in it is run; ValueError when it holds no formula."""
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        raise ValueError(_("The file is not Python written correctly.")) from error
    found: dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                found[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                continue  # not a literal: not one of ours
    formula = found.get("formula")
    definition = next((node for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef))), None)
    if isinstance(formula, str) and formula.strip():
        kind, text = FORMULA, formula.strip()
    elif definition is not None:
        kind, text = CODE, (ast.get_source_segment(source, definition) or "") + "\n"
    else:
        raise ValueError(_("The file has no function: it needs formula = '...' or a def."))
    values = found.get("values") if isinstance(found.get("values"), dict) else {}
    return {"name": str(found.get("name") or (definition.name if definition else "")),
            "description": str(found.get("description") or ""), "reference": str(found.get("reference") or ""),
            "kind": kind, "formula": text, "plane": _plane_of(found),
            "values": {str(k): float(v) for k, v in values.items()}}


def _formula_expression(formula: str) -> Any:
    """The formula as SymPy; ValueError when it cannot be read."""
    from app.functions import library

    text = formula.replace("^", "**")
    try:
        return safe_formula.sympify(text, locals=library.sympy_locals(formula_parameters(formula), code=text))
    except Exception as error:
        raise ValueError(_("SymPy cannot read the formula: {error}").format(error=error)) from error


def _class_expression(code: str) -> tuple[Any, int]:
    """A class's execute run on symbols - the model as a SymPy formula - and its dimension; ValueError, saying
    why, when there is no class or SymPy cannot follow execute."""
    from app.data_operations.sympy_store import symbolic_execute

    node = _definition(code)
    if not isinstance(node, ast.ClassDef):
        raise ValueError(_("Symbolic derivatives need a class with execute(x, p)."))
    try:
        expression, ndim, _params = symbolic_execute(code, node.name)
    except Exception as error:
        raise ValueError(_("SymPy cannot follow execute ({error}).").format(
            error=error or type(error).__name__)) from error
    return expression, ndim


def variable_derivatives(kind: str, text: str) -> dict[str, Any]:
    """The function's derivatives by its variables, simplified: {"x": dy/dx} for a curve, {"x": dz/dx,
    "y": dz/dy} for a surface; ValueError, saying why, when SymPy cannot read it."""
    import sympy

    if kind == FORMULA:
        expression, ndim = _formula_expression(text), 2 if uses_y(FORMULA, text) else 1
    else:
        expression, ndim = _class_expression(text)
    return {name: sympy.simplify(sympy.diff(expression, sympy.Symbol(name))) for name in ("x", "y")[:ndim]}


class _FormulaBox(QPlainTextEdit):
    """The formula: one line of text, wrapped over a box of three lines so a long one is read whole. Return
    writes no line break; text() and setText() as a line edit's."""

    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.setTabChangesFocus(True)
        font = FitFunctionForm._monospace()
        font.setPointSizeF(font.pointSizeF() * 1.15)
        self.setFont(font)
        self.setFixedHeight(self.fontMetrics().lineSpacing() * 3 + 14)

    def keyPressEvent(self, event: Any) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.ignore()  # the dialog's default button, not a line break
            return
        super().keyPressEvent(event)

    def insertFromMimeData(self, source: Any) -> None:
        if source.hasText():  # pasted on one line
            self.insertPlainText(" ".join(source.text().split()))
            return
        super().insertFromMimeData(source)

    def text(self) -> str:
        return self.toPlainText()

    def setText(self, text: str) -> None:
        self.setPlainText(text)
        self.moveCursor(self.textCursor().MoveOperation.End)


class FitFunctionForm(QWidget):
    """A model, its name, formula or code and parameters, and Save; *repo()* is the open project.

    Two more parts, for the panel to put in frames of their own: *preview_box*, the formula and its curve, and
    *file_box*, Import and Export.
    """

    #: Save goes ahead: what the window drew inside a savepoint must go first, or the function would go with it.
    about_to_save = Signal()
    #: The formula's row or the code shown: the kind chosen, or of the function filled in.
    kind_shown = Signal()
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
        self.model.setMaxVisibleItems(24)
        self.model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model.setMinimumContentsLength(8)
        self.model.setToolTip(_("A model to start from: the project's functions, common ones and the library's; "
                                "it fills the formula and the parameters"))
        self.new_button = QPushButton(_("New"), self)
        self.new_button.setToolTip(_("A new function, empty: write its formula"))
        self.new_button.clicked.connect(self.new_function)
        model_row = QHBoxLayout()
        model_row.setContentsMargins(0, 0, 0, 0)
        model_row.addWidget(self.model, 1)
        model_row.addWidget(self.new_button)
        self.kind = QComboBox(self)
        self.kind.addItem(_("Formula"), FORMULA)
        self.kind.addItem(_("Python code"), CODE)
        self.kind.setToolTip(_("A formula, y = f(x) or z = f(x, y); or Python code, for what one formula "
                               "cannot say"))
        self.name = QLineEdit(self)
        self.name.setToolTip(_("The name Fit Curve lists it under: letters, digits and _"))
        self.description = QLineEdit(self)
        self.description.setToolTip(_("What the function is, in a few words: Fit Curve shows it"))
        self.reference = QLineEdit(self)
        self.reference.setPlaceholderText("https://en.wikipedia.org/wiki/...")
        self.reference.setToolTip(_("Where it comes from: a book, a paper, a page (Wikipedia, Wolfram MathWorld)"))
        self.formula = _FormulaBox(self)
        self.formula.setPlaceholderText("a*exp(-b*x) + c")
        self.formula.setToolTip(_("y as a function of x - or z of x and y, a surface; sin, exp, log, sqrt, pi... "
                                  "are SymPy's"))
        form.addRow(_("Model"), model_row)
        self._fields = form
        form.addRow(_("Type"), self.kind)
        form.addRow(_("Name"), self.name)
        form.addRow(_("Description"), self.description)
        form.addRow(_("Reference"), self.reference)
        form.addRow("y =", self.formula)
        # f over the complex plane: what is drawn of it, and the rectangle of the plane.
        self.complex_row = ComplexFieldRow(self)
        form.addRow("", self.complex_row)
        self.plane_row = QWidget(self)
        plane = QHBoxLayout(self.plane_row)
        plane.setContentsMargins(0, 0, 0, 0)
        self.plane = tuple(number_box(self.plane_row, value) for value in complex_field.PLANE)
        for label, box in zip(("Re", "…", "Im", "…"), self.plane, strict=True):
            plane.addWidget(QLabel(label, self.plane_row))
            plane.addWidget(box, 1)
        self.plane_row.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        form.addRow(_("Range"), self.plane_row)
        self._form = form
        column.addLayout(form)

        # The code: below the form, as wide as the frame, taking the height there is.
        self.code = QPlainTextEdit(self)
        self.code.setFont(self._monospace())
        self.code.setTabChangesFocus(False)
        self.code.setTabStopDistance(self.code.fontMetrics().horizontalAdvance(" ") * 4)
        self.code.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.code.setFixedHeight(self.code.fontMetrics().lineSpacing() * 14 + 12)
        self.code.setPlaceholderText(CODE_TEMPLATE)
        self.code.setToolTip(_("A def: its arguments are the parameters; x (and y) are the data, NumPy arrays; "
                               "it may import from NumPy and SymPy only"))
        column.addWidget(self.code)

        values_form = QFormLayout()
        values_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.parameters = QLineEdit(self)
        self.parameters.setToolTip(_("The starting values of the fit: found in the formula, change them here"))
        values_form.addRow(_("Starting values"), self.parameters)
        column.addLayout(values_form)

        self.message = QLabel(self)
        self.message.setWordWrap(True)
        self.message.setProperty("muted", True)
        column.addWidget(self.message)
        row = QHBoxLayout()
        self.derivatives_button = QPushButton(_("Symbolic derivatives"), self)
        self.derivatives_button.setToolTip(_("SymPy's derivative of the function by x - by x and by y for a "
                                             "surface - shown under the curve"))
        self.derivatives_button.clicked.connect(self.symbolic_derivatives)
        row.addWidget(self.derivatives_button)
        row.addStretch(1)
        self.save_button = QPushButton(_("Save in the project"), self)
        self.save_button.setToolTip(_("Fit Curve lists it among the project's functions"))
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(lambda: self.save())
        row.addWidget(self.save_button)
        column.addLayout(row)

        # The formula as maths over its curve, on white as a chart is printed.
        self.preview_box = QWidget(self)
        preview_column = QVBoxLayout(self.preview_box)
        preview_column.setContentsMargins(0, 0, 0, 0)
        self.preview = QLabel(self.preview_box)
        self.preview.setObjectName("fitFunctionPreview")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(170)
        self.preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.preview.setStyleSheet("#fitFunctionPreview { background: #ffffff; color: #4b5563; "
                                   "border-radius: 4px; }")
        preview_column.addWidget(self.preview)
        # The derivatives SymPy found, under the curve: shown once asked, for a formula.
        self.derivatives = QLabel(self.preview_box)
        self.derivatives.setWordWrap(True)
        self.derivatives.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.derivatives.setVisible(False)
        preview_column.addWidget(self.derivatives)

        # Import and Export: two buttons in a frame of their own.
        self.file_box = QWidget(self)
        file_row = QHBoxLayout(self.file_box)
        file_row.setContentsMargins(0, 0, 0, 0)
        self.import_button = QPushButton(_("Import..."), self.file_box)
        self.import_button.setToolTip(_("A function saved to a .py file: it fills the form, Save keeps it in the "
                                        "project"))
        self.import_button.clicked.connect(lambda: self.import_file())
        self.export_button = QPushButton(_("Export..."), self.file_box)
        self.export_button.setToolTip(_("The formula or the code, its parameters and their values, in a .py file"))
        self.export_button.clicked.connect(lambda: self.save_file())
        file_row.addWidget(self.import_button)
        file_row.addWidget(self.export_button)
        file_row.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._draw)
        self.formula.textChanged.connect(self._formula_changed)
        self.code.textChanged.connect(self._formula_changed)
        self.kind.currentIndexChanged.connect(self._kind_changed)
        self.complex_row.box.toggled.connect(self._formula_changed)
        self.complex_row.part.currentIndexChanged.connect(self._formula_changed)
        for box in self.plane:
            box.valueChanged.connect(lambda: self._timer.start())
        self._kind_changed()
        self.parameters.textChanged.connect(lambda: self._timer.start())
        self.refresh_models((COMMON, "exp_decay"))
        self.model.currentIndexChanged.connect(self._model_chosen)
        self._model_chosen()

    # -- Filling -------------------------------------------------------------

    @staticmethod
    def _monospace():
        from PySide6.QtGui import QFontDatabase

        return QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)

    def kind_of(self) -> str:
        return str(self.kind.currentData())

    def source(self) -> str:
        """The formula - for a complex field, what is drawn of f(x + iy) - or the code: what the function runs."""
        if self.kind_of() == CODE:
            return self.code.toPlainText()
        text = self.formula.text().strip()
        return self.complex_row.wrapped(text) if text and self.is_complex() else text

    def is_complex(self) -> bool:
        return self.kind_of() == FORMULA and self.complex_row.box.isChecked() \
            and complex_field.is_drawable(self.formula.text())

    def set_plane(self, plane: Sequence[float]) -> None:
        for box, value in zip(self.plane, plane, strict=True):
            box.setValue(float(value))

    def _kind_changed(self, *_args: Any) -> None:
        """The formula's row or the code's; a code function starts from an example."""
        code = self.kind_of() == CODE
        self._form.setRowVisible(self.formula, not code)
        self.code.setVisible(code)
        if code and not self.code.toPlainText().strip():
            self.code.setPlainText(CODE_TEMPLATE.replace("my_function", self.name.text().strip() or "my_function"))
        self._formula_changed()
        self.kind_shown.emit()

    def refresh_models(self, select: tuple[str, str] | None = None) -> None:
        """The Model list again, the project's functions as they are now; *select* (kind, key), else the item
        chosen before. Choosing again does not refill the form."""
        from app.functions import library

        current = select or self.model.currentData() or (CUSTOM, "")
        self.model.blockSignals(True)
        self.model.clear()
        self._add_model(_("Empty: I write it"), (CUSTOM, ""))
        project = [row for row in self._rows() if str(row.get("source_type")) in (FORMULA, CODE)]
        if project:
            self._add_header(_("The project's functions"))
            for row in sorted(project, key=lambda r: str(r["function_name"]).lower()):
                self._add_model(str(row["function_name"]), (PROJECT, str(row["function_name"])),
                                str(row.get("code_string", "")))
        self._add_header(_("Common"))
        for key, shown, formula, _values in MODELS:
            if key != "custom":
                self._add_model(_(shown), (COMMON, key), formula)
        by_category: dict[str, list[dict]] = {}
        for entry in library.entries():
            if entry.get("kind") == "expression":
                by_category.setdefault(str(entry["category"]), []).append(entry)
        for category in sorted(by_category):
            self._add_header(_(category))
            for entry in by_category[category]:
                self._add_model(_(str(entry["name"])), (LIBRARY, str(entry["name"])),
                                f"{_(str(entry.get('description', '')))}\n{entry['code']}")
        index = next((i for i in range(self.model.count()) if self.model.itemData(i) == tuple(current)), 0)
        self.model.setCurrentIndex(index)
        self.model.blockSignals(False)

    def _add_model(self, shown: str, key: tuple[str, str], tooltip: str = "") -> None:
        self.model.addItem(shown, key)
        if tooltip:
            self.model.setItemData(self.model.count() - 1, tooltip, Qt.ItemDataRole.ToolTipRole)

    def _add_header(self, shown: str) -> None:
        """A group's title in the Model list: not chosen."""
        from PySide6.QtGui import QStandardItemModel

        self.model.insertSeparator(self.model.count())
        self.model.addItem(shown)
        model = self.model.model()
        if isinstance(model, QStandardItemModel):
            item = model.item(self.model.count() - 1)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable & ~Qt.ItemFlag.ItemIsEnabled)
            font = item.font()
            font.setBold(True)
            item.setFont(font)

    def select_model(self, kind: str, key: str = "") -> None:
        """Choose (kind, key) in the Model list, filling the form as a click does."""
        index = next(i for i in range(self.model.count()) if self.model.itemData(i) == (kind, key))
        if index == self.model.currentIndex():
            self._model_chosen()
        else:
            self.model.setCurrentIndex(index)

    def new_function(self) -> None:
        """An empty function under a free name, ready to write."""
        self.select_model(CUSTOM)

    def _model_chosen(self, *_args: Any) -> None:
        """The model's formula and values in the form: a function of the project under its own name (Save
        replaces it, asking), any other under a name no function of the project has."""
        from app.data_operations import sympy_store
        from app.functions import library

        kind, key = self.model.currentData() or (CUSTOM, "")
        source_type = FORMULA
        row = sympy_store.get(self._repo(), key) if kind == PROJECT else None
        if row is not None and not sympy_store.is_trusted(row):
            # Another person's function: shown (its formula read, its preview drawn) only once trusted here.
            from app.dialogs.function_trust_dialog import allowed_to_run

            if not allowed_to_run(self, self._repo(), row):
                row = None
        plane = complex_field.PLANE
        if kind == PROJECT and row is not None:
            plane = tuple(float(row.get(end) or value) for end, value in
                          zip(("from", "to", "y_from", "y_to"), (X_FROM, X_TO, X_FROM, X_TO), strict=True))
            name, formula = key, str(row.get("code_string", ""))
            source_type = CODE if str(row.get("source_type")) == CODE else FORMULA
            values = sympy_store.stored_values(row)
            description, reference = str(row.get("description", "")), str(row.get("reference", ""))
        elif kind == LIBRARY and (entry := library.get(key)) is not None:
            name, formula = self._free_name(library.identifier(str(entry.get("class_name") or key))), str(entry["code"])
            values = dict(zip(entry["params"], (float(v) for v in entry["values"])))
            plane = entry.get("plane", plane)
            description, reference = _(str(entry.get("description") or key)), ""
        elif kind == COMMON:
            _key, shown, formula, values = next(m for m in MODELS if m[0] == key)
            name, description, reference = self._free_name(key), _(shown), ""
        else:
            name, formula, values, description, reference = self._free_name("my_function"), "", {}, "", ""
            source_type = self.kind_of()  # New keeps the kind chosen
            if source_type == CODE:
                formula = CODE_TEMPLATE.replace("my_function", name)
        if complex_field.unwrap(formula) is None:
            plane = complex_field.PLANE  # the stored range is of x and y: not of a plane ticked later
        self.set_plane(plane)
        self.fill(name, formula, values, source_type)
        self.description.setText(description)
        self.reference.setText(reference)

    def fill(self, name: str, text: str, values: Mapping[str, float], kind: str = FORMULA) -> None:
        """The form holding this function: *text* its formula, or its code."""
        self.name.setText(name)
        self.parameters.setText(format_assignments(dict(values)))
        self.kind.blockSignals(True)
        self.kind.setCurrentIndex(self.kind.findData(kind))
        self.kind.blockSignals(False)
        self.formula.blockSignals(True)
        self.code.blockSignals(True)
        self.formula.setText(self.complex_row.read(text) if kind == FORMULA else "")
        self.code.setPlainText(text if kind == CODE else "")
        self.formula.blockSignals(False)
        self.code.blockSignals(False)
        self._kind_changed()
        (self.formula if kind == FORMULA else self.code).setFocus()

    def _free_name(self, base: str) -> str:
        taken = self._taken()
        name, n = base, 1
        while name in taken:
            n += 1
            name = f"{base}_{n}"
        return name

    def _rows(self) -> list[dict[str, str]]:
        from app.data_operations import sympy_store

        try:
            return sympy_store.rows(self._repo())
        except Exception:
            return []

    def _taken(self) -> set[str]:
        return {row["function_name"] for row in self._rows()}

    def hide_models(self) -> None:
        """No Model row and no Type row: a list beside the form chooses the model (FunctionPicker), tabs the
        kind, and the code is shown where they put it."""
        self._fields.setRowVisible(0, False)
        self._fields.setRowVisible(1, False)

    def showEvent(self, event: Any) -> None:
        """The project's functions as they are now: made or removed elsewhere since."""
        self.refresh_models()
        super().showEvent(event)

    def parameter_names(self) -> list[str]:
        """The parameters: the formula's names, or the def's arguments. ValueError when it cannot be read."""
        if self.kind_of() == CODE:
            return code_parameters(self.source())[1]
        return formula_parameters(self.source() or "0")

    def _formula_changed(self, *_args: Any) -> None:
        """The parameters follow the formula or the def: a new name comes in at 1, a value written stays; the
        formula's label says y = or z =, a surface."""
        self.derivatives.setVisible(False)  # asked again for the function as it is now
        is_complex = self.is_complex()
        self._form.setRowVisible(self.complex_row, self.kind_of() == FORMULA
                                 and complex_field.is_drawable(self.formula.text()))
        self._form.setRowVisible(self.plane_row, is_complex)
        self.complex_row.part.setVisible(is_complex)
        surface = uses_y(self.kind_of(), self.source())
        label = self._form.labelForField(self.formula)
        if label is not None:
            label.setText("f =" if is_complex else "z =" if surface else "y =")
        try:
            names = self.parameter_names()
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
        if not self.source().strip():
            return _("Write the formula, y as a function of x.") if self.kind_of() == FORMULA else \
                _("Write the code: def name(a, b): ... return ...")
        try:
            names = self.parameter_names()
        except ValueError as error:
            return str(error)
        if self.kind_of() == FORMULA and "z" in _names_in(self.source()):
            return _("A function of x and y gives z: z cannot be in it. Three variables are not supported.")
        if self.is_complex():
            real_only = sorted(_names_in(self.source()) & complex_field.REAL_ONLY)
            if real_only:
                return _("{names}: not a function of a complex number.").format(names=", ".join(real_only))
        elif not names:
            return _("The formula has no parameters for the fit to find (a, b...).") if self.kind_of() == FORMULA \
                else _("The def has no parameters for the fit to find: def name(a, b): ...")
        _values, problem = parse_assignments(self.parameters.text())
        return problem

    def data(self) -> dict[str, Any]:
        """The function as sympy_store.save takes it; a def renamed to the function's name, as the store runs it."""
        name = self.name.text().strip()
        names = self.parameter_names()
        written, _problem = parse_assignments(self.parameters.text())
        text = self.source().strip()
        if self.kind_of() == CODE:
            # The first class (or def) under the function's name: the store runs it by that name.
            text = re.sub(r"^(class|def)\s+\w+", rf"\1 {name}", self.source(), count=1, flags=re.M).rstrip() + "\n"
        plane = [box.value() for box in self.plane] if self.is_complex() else [X_FROM, X_TO, X_FROM, X_TO]
        return {
            "function_name": name, "source_type": self.kind_of(), "symbols": ",".join(names),
            "code_string": text, "description": self.description.text().strip(),
            "reference": self.reference.text().strip(),
            "from": str(plane[0]), "to": str(plane[1]), "points": "200",
            "y_from": str(plane[2]), "y_to": str(plane[3]), "y_points": "200" if self.is_complex() else "50",
            "values": {name: written.get(name, 1.0) for name in names},
        }

    # -- Derivatives ---------------------------------------------------------

    def symbolic_derivatives(self) -> bool:
        """SymPy's dy/dx - dz/dx and dz/dy for a surface - shown under the curve; whether SymPy could."""
        import html

        import sympy

        try:
            # Of a complex field, the function's own derivative, f'(z).
            found = variable_derivatives(self.kind_of(), self.formula.text() if self.is_complex() else self.source())
        except ValueError as error:
            self._say(str(error), error=True)
            return False
        top = "z" if len(found) == 2 else "f" if self.is_complex() else "y"
        mark = "∂" if len(found) == 2 else "d"
        rows = "".join(f"<tr><td>{mark}{top}/{mark}{name}&nbsp;=&nbsp;</td><td><code>"
                       f"{html.escape(sympy.sstr(value))}</code></td></tr>" for name, value in found.items())
        self.derivatives.setText(f"<table>{rows}</table>")
        self.derivatives.setVisible(True)
        return True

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
        self.about_to_save.emit()
        try:
            sympy_store.save(self._repo(), data)
        except Exception as error:  # the store refuses it: its reason is the answer
            self._say(str(error), error=True)
            return None
        self._say((_("Saved: Function draws {name}.") if self.is_complex() else
                   _("Saved: Fit Curve lists {name} among the project's functions.")).format(name=name))
        self.refresh_models((PROJECT, name))
        self.saved.emit(name)
        return name

    # -- Files ---------------------------------------------------------------

    def save_file(self, path: str | None = None) -> str | None:
        """The function to a Python file; the path, or None (a problem, or no file chosen)."""
        if problem := self.problem():
            self._say(problem, error=True)
            return None
        data = self.data()
        if path is None:
            path, _filter = QFileDialog.getSaveFileName(self, _("Save the function"), f"{data['function_name']}.py",
                                                        "Python (*.py)")
            if not path:
                return None
        try:
            write_file(path, data)
        except OSError as error:
            self._say(str(error), error=True)
            return None
        self._say(_("Saved to {path}.").format(path=path))
        return path

    def import_file(self, path: str | None = None) -> bool:
        """A function from a Python file into the form, not saved yet; whether it was read."""
        if path is None:
            path, _filter = QFileDialog.getOpenFileName(self, _("Import a function"), "", "Python (*.py);;"
                                                        + _("All files") + " (*)")
            if not path:
                return False
        try:
            found = read_file(path)
        except (OSError, ValueError) as error:
            self._say(str(error), error=True)
            return False
        name = found["name"] if found["name"].isidentifier() else "my_function"
        self.model.blockSignals(True)
        self.model.setCurrentIndex(0)  # Empty: the form is the file's, no model of the list
        self.model.blockSignals(False)
        self.set_plane(found["plane"] if complex_field.unwrap(found["formula"]) else complex_field.PLANE)
        self.fill(name, found["formula"], found["values"], found["kind"])
        self.description.setText(found["description"])
        self.reference.setText(found["reference"])
        self._say(_("Imported: Save in the project keeps it.") if name not in self._taken() else
                  _("Imported: Save in the project replaces the function {name}.").format(name=name))
        return True

    # -- Preview -------------------------------------------------------------

    def _say(self, text: str, *, error: bool = False) -> None:
        self.message.setText(text)
        self.message.setProperty("error", error)
        self.message.setStyleSheet("color:#dc2626;" if error else "")

    def _draw(self) -> None:
        """The formula written as maths and its curve over X_FROM..X_TO at the starting values - a surface as a
        map of colours. Code is not run while it is written: Fit Curve and Function draw it."""
        problem = self.problem() if self.source().strip() else ""
        if problem or self.message.property("error"):  # a note (Saved...) stays until the next problem
            self._say(problem, error=bool(problem))
        if self.kind_of() == CODE:
            self.preview.clear()
            self.preview.setText(_("Code is run when it is fitted or drawn, not while it is written: Save, then "
                                   "Fit Curve or Function shows it."))
            self.preview.setWordWrap(True)
            return
        try:
            plane = tuple(box.value() for box in self.plane) if self.is_complex() else None
            image = _render(self.source(), parse_assignments(self.parameters.text())[0],
                            self.devicePixelRatioF(), "#ffffff", "#1f2937", plane)
        except Exception:
            image = None
        if image is None:
            self.preview.clear()
            self.preview.setText(_("The preview shows here when the formula is right."))
            return
        self.preview.setWordWrap(False)  # a wrapping label sizes itself by its text, cutting a picture
        pixmap = QPixmap.fromImage(image)
        room = self.preview.width() - 8
        if self.preview.isVisible() and 0 < room < pixmap.width() / pixmap.devicePixelRatio():
            # A narrow panel: the whole chart, smaller, rather than its edges cut.
            pixmap = pixmap.scaledToWidth(round(room * pixmap.devicePixelRatio()),
                                          Qt.TransformationMode.SmoothTransformation)
            pixmap.setDevicePixelRatio(image.devicePixelRatio())
        self.preview.setMinimumHeight(round(pixmap.height() / pixmap.devicePixelRatio()) + 8)  # never cut
        self.preview.setPixmap(pixmap)


def _render(formula: str, values: dict[str, float], ratio: float, background: str, ink: str,
            plane: tuple[float, ...] | None = None) -> QImage | None:
    """The formula's maths over its curve, as an image; None when it cannot be read or drawn. *plane*: the
    rectangle of the complex plane of a complex field (complex_field.wrap's formula)."""
    import numpy as np
    import sympy
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    if not formula.strip():
        return None
    from app.functions import library

    x, y = sympy.symbols("x y")
    names = formula_parameters(formula)
    text = formula.replace("^", "**")
    # The guards (pos, nz...) and the library's functions are read as the fit reads them.
    expression = safe_formula.sympify(text, locals=library.sympy_locals(names, code=text))
    fixed = expression.subs({sympy.Symbol(k): v for k, v in values.items()})
    surface = y in expression.free_symbols
    figure = Figure(figsize=(3.6, 1.9), dpi=100 * ratio, facecolor=background)
    FigureCanvasAgg(figure)
    axes = figure.add_subplot()
    axes.set_facecolor(background)
    if surface:  # z = f(x, y): a map of colours over the square
        left, right, low, high = plane or (X_FROM, X_TO, X_FROM, X_TO)
        xs, ys = np.meshgrid(np.linspace(left, right, 120 if plane else 80), np.linspace(low, high, 120 if plane else 80))
        with np.errstate(all="ignore"):
            zs = np.asarray(sympy.lambdify((x, y), fixed, modules=library.NUMPY_MODULES)(xs, ys),
                            dtype=float) * np.ones_like(xs)
        if plane:  # a pole, or the point beside it, would take the whole scale
            zs = np.where(np.isfinite(zs), zs, np.nan)
            zs = np.clip(zs, *np.nanpercentile(zs, (1, 99)))
        mesh = axes.pcolormesh(xs, ys, zs, cmap="viridis", shading="auto")
        figure.colorbar(mesh, ax=axes).ax.tick_params(labelsize=6, colors=ink)
    else:
        curve = sympy.lambdify(x, fixed, modules=library.NUMPY_MODULES)
        xs = np.linspace(X_FROM, X_TO, 200)
        with np.errstate(all="ignore"):
            ys = np.asarray(curve(xs), dtype=float) * np.ones_like(xs)
        axes.plot(xs, ys, color="#2563eb", linewidth=1.6)
    axes.tick_params(labelsize=7, colors=ink)
    for spine in axes.spines.values():
        spine.set_color(ink)
        spine.set_alpha(0.3)
    field = complex_field.unwrap(formula) if plane else None
    try:
        if field is not None:
            own = safe_formula.sympify(field[0].replace("^", "**"), locals=library.sympy_locals(names, code=text))
            axes.set_title(f"$f = {sympy.latex(own)}$", fontsize=10, color=ink)
            figure.tight_layout(pad=0.4)
            figure.canvas.draw()
        else:
            axes.set_title(f"${'z' if surface else 'y'} = {sympy.latex(expression)}$", fontsize=10, color=ink)
            figure.tight_layout(pad=0.4)
            figure.canvas.draw()
    except Exception:  # mathtext cannot write it: the formula as typed
        axes.set_title(f"f = {field[0]}" if field else f"{'z' if surface else 'y'} = {formula}", fontsize=9, color=ink)
        figure.tight_layout(pad=0.4)
        figure.canvas.draw()
    width, height = figure.canvas.get_width_height(physical=True)
    image = QImage(bytes(figure.canvas.buffer_rgba()), width, height, QImage.Format.Format_RGBA8888).copy()
    image.setDevicePixelRatio(ratio)
    return image
