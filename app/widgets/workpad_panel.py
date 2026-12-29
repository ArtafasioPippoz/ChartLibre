"""The SymPy workpad's panel: commands typed and run, what they gave, the names defined (app.utils.workpad)."""

from __future__ import annotations

import html
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent, QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.utils.i18n import _
from app.widgets.fit_function_form import FitFunctionForm
from app.widgets.function_picker import OWN, FunctionPicker, fit_catalog
from app.widgets.inspector import SegmentedControl
from app.widgets.insert_helper import Function, InsertHelper
from app.widgets.nav_bar import NavPanel
from app.widgets.pick_list import PickList
from app.utils.workpad import UnsafeCommand, Workpad

def _help() -> str:
    """What the session understands, shown in it until a command is typed."""
    return "<br>".join(html.escape(line) for line in (
        _("Calculations on the project's data, with SymPy. For example:"),
        "m = get('Penguins', 'body_mass_g'); mean(m)",
        _("get(table, column) a column · tables() · columns(table)"),
        _("save(table, {'x': xs, 'y': ys}) a new table · plot('Scatter', x=xs, y=ys) a chart"),
        _("mean, std, median, minimum, maximum, count · everything in SymPy"),
        _("Ctrl+Return runs · Up and Down bring back the commands run"),
    ))


def friendly_error(error: BaseException) -> str:
    """What went wrong, in words: the error's own text stays under it."""
    if isinstance(error, NameError):
        name = getattr(error, "name", None) or str(error).split("'")[1:2] or [""]
        name = name if isinstance(name, str) else name[0]
        return _("{name} is not defined: write it first (name = ...), or pick it from the menus.").format(name=name)
    if isinstance(error, SyntaxError):
        return _("The command is not written correctly (line {line}).").format(line=error.lineno or 1)
    if isinstance(error, KeyError):
        return _("Not found: {what}. The menus list the tables and columns there are.").format(what=error)
    if isinstance(error, ZeroDivisionError):
        return _("Division by zero.")
    if isinstance(error, TypeError):
        return _("A function got values it does not take.")
    return _("The command did not work.")


class _CommandBox(QPlainTextEdit):
    """The command: Up on its first line and Down on its last bring back the commands run."""

    def __init__(self, parent: QWidget | None, history: list[str]) -> None:
        super().__init__(parent)
        self._history = history
        self._at: int | None = None  # where in the history, None when the text is the user's own
        self._draft = ""

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        cursor = self.textCursor()
        if key == Qt.Key.Key_Up and self._history and cursor.blockNumber() == 0:
            if self._at is None:
                self._draft, self._at = self.toPlainText(), len(self._history)
            self._at = max(0, self._at - 1)
            self._show(self._history[self._at])
            return
        if key == Qt.Key.Key_Down and self._at is not None and cursor.blockNumber() == self.blockCount() - 1:
            self._at += 1
            if self._at >= len(self._history):
                self._at = None
                self._show(self._draft)
            else:
                self._show(self._history[self._at])
            return
        if event.text():
            self._at = None
        super().keyPressEvent(event)

    def _show(self, text: str) -> None:
        self.setPlainText(text)
        self.moveCursor(QTextCursor.MoveOperation.End)


#: The session's own words, for the Functions menu: (shown, written, what it does). "" is a separator.
_FUNCTIONS: tuple[tuple[str, str, str], ...] = (
    ("get(table, column)", "get('', '')", "A column's values: numbers as an array, else a list"),
    ("get(table)", "get('')", "Every column of a table, as a dict"),
    ("tables()", "tables()", "The project's tables"),
    ("columns(table)", "columns('')", "A table's columns"),
    ("save(table, {...})", "save('', {'x': xs, 'y': ys})", "A new table from columns of values"),
    ("plot(type, x=, y=, group=)", "plot('Scatter', x=xs, y=ys)", "A chart of values, or of a table's columns"),
    ("", "", ""),
    ("mean(data)", "mean()", "The mean, missing values left out"),
    ("std(data)", "std()", "The standard deviation (n - 1)"),
    ("median(data)", "median()", "The median"),
    ("minimum(data)", "minimum()", "The smallest value"),
    ("maximum(data)", "maximum()", "The largest value"),
    ("count(data)", "count()", "How many values"),
    ("", "", ""),
    ("Analysis(name, table, columns)", "Analysis('', '', [])", "Run an analysis of the application"),
    ("analysis_names()", "analysis_names()", "The analyses there are"),
    ("describe_analysis(name)", "describe_analysis('')", "What an analysis reads and its parameters"),
    ("Chart(type, table, ...)", "Chart('', '')", "Draw a chart of a table"),
    ("Model(name).predict(table)", "Model('').predict('')", "Predict with a saved model"),
    ("models()", "models()", "The project's saved models"),
    ("functions()", "functions()", "The project's saved functions"),
)


#: The panel's two pages.
FIT, CALCULATE = 0, 1


class WorkpadPanel(NavPanel):
    """A SymPy session on the project; *repo()* is the open project."""

    #: The project changed (a table or a chart): the figures made, to show.
    project_changed = Signal(list)

    def __init__(self, parent: QWidget | None, *, repo: Callable[[], Any],
                 current_table: Callable[[], str | None] | None = None) -> None:
        super().__init__(parent)
        self._pad = Workpad(repo, changed=self.project_changed.emit)
        self._entries: list[str] = []
        self._script: list[str] = []  # the commands that ran, for Save
        self._history: list[str] = []

        # Two ways in: a function for Fit Curve, or calculations on the spot.
        self._mode = SegmentedControl(self)
        self._mode.add_segment(_("Functions"), _("Write a function, saved for Fit Curve and Function"))
        self._mode.add_segment(_("Calculate"), _("Commands run on the project's data, with SymPy"))
        self.add_widget(self._mode)

        self._fit_form = FitFunctionForm(self, repo=repo)
        self._fit_form.hide_models()
        # A formula or Python code, on top. A formula starts from the list - the library's and the project's
        # formulas, searched and pictured: Edit fills the form; code is written in its editor, in the list's place.
        self._kind_tabs = QTabWidget(self)
        self._kind_tabs.tabBar().setExpanding(True)
        self._picker = FunctionPicker(self, repo=repo, form=self._fit_form)
        self._picker.saved.connect(lambda name: self.refresh_functions(select=name))
        self._kind_tabs.addTab(self._picker, _("Formula"))
        code_page = QWidget(self)
        code_column = QVBoxLayout(code_page)
        code_column.setContentsMargins(0, 6, 0, 0)
        self._code_functions = QComboBox(code_page)
        self._code_functions.setToolTip(_("The project's Python functions: one to change, or a new one"))
        self._code_functions.activated.connect(self._code_function_chosen)
        code_column.addWidget(self._code_functions)
        code = self._fit_form.code
        code.setMinimumHeight(code.fontMetrics().lineSpacing() * 10 + 12)
        code.setMaximumHeight(16777215)
        code_column.addWidget(code, 1)
        self._kind_tabs.addTab(code_page, _("Python code"))
        self._kind_tabs.currentChanged.connect(self._kind_tab_changed)
        self._fit_form.kind_shown.connect(self._kind_follows_form)
        self._functions_card = self.add_frame(_("Functions"), self._kind_tabs, object_name="workpadFunctionsCard",
                                              stretch=1)
        self._fit_card = self.add_frame(_("Function"), self._fit_form, object_name="workpadFitCard")
        self._preview_card = self.add_frame(_("Preview"), self._fit_form.preview_box,
                                            object_name="workpadPreviewCard")
        self._file_card = self.add_frame(_("File"), self._fit_form.file_box, object_name="workpadFileCard")

        self._transcript = QTextBrowser(self)
        self._transcript.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self._transcript.setMinimumHeight(120)
        self._session_card = self.add_frame(_("Session"), self._transcript, object_name="workpadSessionCard",
                                            stretch=1)

        box = QWidget(self)
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        self._helper = InsertHelper(box, repo=repo, functions=self._available_functions, quote=True,
                                   current_table=current_table)
        self._helper.insert.connect(self._insert)
        column.addWidget(self._helper)
        self._command = _CommandBox(box, self._history)
        self._command.setPlaceholderText(_("e.g. m = get('Penguins', 'body_mass_g'); mean(m)"))
        self._command.setFixedHeight(self._command.fontMetrics().lineSpacing() * 4 + 12)
        # The help in the session goes as soon as a command is being written.
        self._command.textChanged.connect(self._render_transcript)
        column.addWidget(self._command)
        QShortcut(QKeySequence("Ctrl+Return"), self._command).activated.connect(self.run)
        row = QHBoxLayout()
        # The less used commands: a drop-down list, as Tables, Columns and Functions above.
        self._more = PickList(box, _("More"), _("The function helper, the equation helper, Save, New session"))
        self._more.add(_("Function..."), self.open_function_helper,
                       _("From a formula, the analyses and charts that suit it"))
        self._more.add(_("Equation..."), lambda: self.open_function_helper(equations=True),
                       _("From equations, a system, an inequality or a differential equation: ways to solve and draw"))
        self._more.add_separator()
        self._save_index = self._more.count()
        self._more.add(_("Save the session as Python..."), lambda: self.save_script())
        self._more.add(_("New session"), self.new_session)
        row.addWidget(self._more)
        row.addStretch(1)
        self._run_button = QPushButton(_("Run"), box)
        self._run_button.setToolTip(_("Ctrl+Return"))
        self._run_button.setDefault(True)
        self._run_button.clicked.connect(self.run)
        row.addWidget(self._run_button)
        column.addLayout(row)
        self._command_card = self.add_frame(_("Command"), box, object_name="workpadCommandCard")

        self._names = QTextBrowser(self)
        self._names.setMaximumHeight(110)
        self._names_card = self.add_frame(_("Names"), self._names, object_name="workpadNamesCard")
        self._mode.current_changed.connect(self.set_mode)
        self.set_mode(FIT)
        self._render()

    def set_mode(self, mode: int) -> None:
        """FIT: the function for the fit alone; CALCULATE: the session, its command and its names."""
        if self._mode.current_index() != mode:
            self._mode.set_current_index(mode)
        for card in (self._functions_card, self._fit_card, self._preview_card, self._file_card):
            card.parentWidget().setVisible(mode == FIT)
        for card in (self._session_card, self._command_card):
            card.parentWidget().setVisible(mode == CALCULATE)
        self._names_card.parentWidget().setVisible(mode == CALCULATE and bool(self._pad.names()))
        (self._fit_form.formula if mode == FIT else self._command).setFocus()

    def refresh_functions(self, select: str = "") -> None:
        """The formulas and the Python functions as the project has them now; *select*, one of its own, chosen."""
        from app.widgets.fit_function_form import CODE

        catalog = fit_catalog(self._fit_form._repo(), packs=False)
        code_names = [str(item.get("name", "")) for item in catalog.get(OWN, []) if item.get("source_type") == CODE]
        # The list is of formulas: code is opened over its editor.
        if formulas := [item for item in catalog.pop(OWN, []) if item.get("source_type") != CODE]:
            catalog[OWN] = formulas
        self._picker.fill(catalog)
        chosen = next((item for item in self._picker.items() if select and item.text(0) == select), None)
        if chosen is not None:
            self._picker.select(chosen)
        self._code_functions.clear()
        self._code_functions.addItem(_("New function"), "")
        for name in code_names:
            self._code_functions.addItem(name, name)
        self._code_functions.setCurrentIndex(max(0, self._code_functions.findData(select)))

    def _code_function_chosen(self, index: int) -> None:
        """A Python function of the project in the form, or a new one."""
        from app.widgets.fit_function_form import CODE, PROJECT

        name = self._code_functions.itemData(index)
        self._fit_form.refresh_models()
        if name:
            self._fit_form.select_model(PROJECT, name)
        else:
            self._fit_form.new_function()
            self._fit_form.kind.setCurrentIndex(self._fit_form.kind.findData(CODE))

    def _kind_tab_changed(self, index: int) -> None:
        """Formula or Python code: the form's kind follows; a code tab opened on a formula starts a new one."""
        from app.widgets.fit_function_form import CODE, FORMULA

        kind = (FORMULA, CODE)[index]
        if self._fit_form.kind_of() != kind:
            if kind == CODE:
                self._code_function_chosen(0)
            else:
                self._fit_form.new_function()
                self._fit_form.kind.setCurrentIndex(self._fit_form.kind.findData(FORMULA))

    def _kind_follows_form(self, *_args: Any) -> None:
        from app.widgets.fit_function_form import CODE

        self._kind_tabs.setCurrentIndex(int(self._fit_form.kind_of() == CODE))

    def showEvent(self, event: Any) -> None:
        self.refresh_functions()
        super().showEvent(event)

    def _available_functions(self) -> list[Function]:
        """The session's words, then the project's saved functions (each written as a call)."""
        offered: list[Function] = [(label, text, _(tip) if tip else "") for label, text, tip in _FUNCTIONS]
        try:
            saved = dict(self._pad.namespace["functions"]()) if "functions" in self._pad.namespace else {}
        except Exception:
            saved = {}
        if saved:
            offered.append(("", "", ""))
            offered.extend((f"{name}(...)", f"{name}()", str(description or "")) for name, description in
                           sorted(saved.items()))
        return offered

    def _insert(self, text: str) -> None:
        """A name chosen in the helper, at the cursor; inside a call's quotes or brackets when it has them."""
        self._command.insertPlainText(text)
        self._command.setFocus()

    def open_function_helper(self, equations: bool = False) -> None:
        """The function helper: a formula in, commands for its analyses and charts written in the command box."""
        from app.widgets.function_helper_dialog import FunctionHelperDialog

        dialog = FunctionHelperDialog(self, text=self._command.textCursor().selectedText(), equations=equations)
        dialog.commands.connect(self._insert_block)
        dialog.exec()

    def _insert_block(self, text: str) -> None:
        """Several lines at the end of the command box, after what is there."""
        current = self._command.toPlainText()
        self._command.setPlainText(current + ("\n" if current.strip() else "") + text)
        self._command.setFocus()

    def new_session(self) -> None:
        """Forget every name and the session's text."""
        self._pad.reset()
        self._entries.clear()
        self._script.clear()
        self._render()

    def run(self, source: str | None = None) -> None:
        """Run the command typed (or *source*), and show what it gave."""
        text = (source if isinstance(source, str) else self._command.toPlainText()).strip()
        if not text:
            return
        entry = f"<pre style='margin:6px 0 0 0;color:#2563eb;'>&gt;&gt;&gt; {html.escape(text)}</pre>"
        self._ask_about_untrusted_functions()
        try:
            printed, value = self._pad.run(text)
        except UnsafeCommand as error:
            entry += f"<pre style='margin:0;color:#b45309;'>{html.escape(str(error))}</pre>"
        except Exception as error:  # the user's command: its error is the answer, in words then as Python says it
            entry += f"<p style='margin:0;color:#dc2626;'>{html.escape(friendly_error(error))}</p>" \
                     f"<pre style='margin:0;color:#6b7280;font-size:8pt;'>{html.escape(type(error).__name__)}: " \
                     f"{html.escape(str(error))}</pre>"
        else:
            if printed:
                entry += f"<pre style='margin:0;'>{html.escape(printed.rstrip())}</pre>"
            if value is not None:
                entry += f"<pre style='margin:0;'>{html.escape(_shown(value))}</pre>"
            self._script.append(text)
            if not isinstance(source, str):
                self._command.clear()
        if not self._history or self._history[-1] != text:
            self._history.append(text)
        self._command._at = None
        self._entries.append(entry)
        self._render()

    def _ask_about_untrusted_functions(self) -> None:
        """The project's saved analysis functions made elsewhere: run only once trusted, asked once a session."""
        from PySide6.QtWidgets import QMessageBox

        from app.utils import workpad

        try:
            saved = self._pad._repo().analysis_functions()
        except Exception:  # no project open
            return
        asked = getattr(self, "_asked_functions", set())
        new = [row for row in saved if not workpad.is_trusted(row) and workpad.fingerprint(row) not in asked]
        if not new:
            return
        self._asked_functions = asked | {workpad.fingerprint(row) for row in new}
        box = QMessageBox(QMessageBox.Icon.Warning, _("Run the project's functions?"),
                          _("This project keeps analysis functions that were not made on this computer: {names}.\n\n"
                            "They are Python code and run with your permissions, like a program. Trust them only if "
                            "you trust who gave you the project; otherwise the workpad leaves them out.").format(
                              names=", ".join(row["name"] for row in new)),
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.setDetailedText("\n\n".join(f"# {row['name']}\n{row['code']}" for row in new))
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            workpad.trust(new)

    def session_script(self) -> str:
        """The commands that worked, in order, as Python: pasted into the workpad they give the same names."""
        header = ("# A ChartLibre SymPy workpad session: the commands that worked, in order.\n"
                  "# Paste them into the workpad (get, put, plot, Analysis, Chart... are its words), or run each\n"
                  "# line there with Run.\n\nfrom sympy import *\n\n")
        return header + "\n\n".join(self._script) + "\n"

    def save_script(self, path: str | None = None) -> str | None:
        """Write the session as a .py file (asked for when no *path*); the path written, or None."""
        if not self._script:
            return None
        if path is None:
            path, _filter = QFileDialog.getSaveFileName(self, _("Save the session"), "workpad.py", "Python (*.py)")
        if not path:
            return None
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(self.session_script())
        return path

    def _render(self) -> None:
        self._render_transcript()
        rows = "".join(f"<tr><td><b>{html.escape(name)}</b></td><td>&nbsp;{html.escape(value)}</td></tr>"
                       for name, value in sorted(self._pad.names().items()))
        self._names.setHtml(f"<table>{rows}</table>" if rows else f"<i>{_('No names yet.')}</i>")
        # The names show once there are some.
        self._names_card.parentWidget().setVisible(bool(rows) and self._mode.current_index() == CALCULATE)
        self._more.set_item_enabled(self._save_index, bool(self._script))

    def _render_transcript(self) -> None:
        """The session; its help while it is empty and nothing is being written."""
        intro = "" if self._entries or self._command.toPlainText() else \
            f"<p style='color:#6b7280;font-size:9pt;'>{_help()}</p>"
        self._transcript.setHtml(intro + "".join(self._entries))
        bar = self._transcript.verticalScrollBar()
        bar.setValue(bar.maximum())


def _shown(value: Any) -> str:
    """*value* as the session shows it: SymPy's pretty print for an expression, else its text."""
    try:
        import sympy

        if isinstance(value, sympy.Basic | sympy.MatrixBase):
            return sympy.pretty(value, use_unicode=True)
    except Exception:
        pass  # SymPy cannot print it: its plain text
    return str(value)
