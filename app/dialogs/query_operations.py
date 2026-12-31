"""The table operations: a form for each - its columns cast into roles, as every analysis' - that writes its SQL.

Each form
collects the choices JMP's Tables menu asks for and returns the statement
app.data.sql_builders writes, which the window (query_builder_dialog) puts on
its Query page and runs. Where the statement needs values from the data -
split's and transpose's labels, recode's values, the bins' edges - the form
reads them here, through the repository, as plain SQL. User query has only the
SQL typed by hand.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import ClassVar

import numpy as np
import pandas as pd
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.data import sql_builders as sb
from app.data.repo._common import check_sql_expression
from app.data.repo.project import AGGREGATES
from app.data.sqlite_repo import ROW_ID, SqliteRepo
from app.dialogs.query_icons import operation_icon
from app.plugin_api.data_operations.column_roles import ColumnRole, ColumnRolesWidget
from app.styles.style import TitledCard, action_presentation, apply_fusion_for_item_view_styling, field_label, stdSizeAndlayout
from app.utils.config import get_constant
from app.utils.date_format import localized_strftime
from app.utils.i18n import _
from app.utils.import_cleaning import DAY_FIRST, local_date_order
from app.utils.logger import applogger
from app.widgets.sf_widgets import mark_list

#: The most distinct values Recode lists.
RECODE_LIMIT = get_constant("query_recode_values", 200)
_NONE = "(none)"
#: A part of a text that is a number, and one that is a code: its zeros in front would be lost.
_NUMBER, _CODE = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?"), re.compile(r"[+-]?0\d")
#: The separators Split text looks for, in this order.
_SEPARATORS = (";", "|", "\t", ",", "_", "-", "/", ":", " ")
#: An icon over its name, blue when chosen; the text's own colour under both themes.
CHOICE_STYLE = """
QToolButton[operationChoice="true"] { border: 1px solid transparent; border-radius: 8px; padding: 4px 2px; background: transparent; }
QToolButton[operationChoice="true"]:hover { background: rgba(127, 127, 127, 0.14); }
QToolButton[operationChoice="true"]:checked { background: rgba(10, 122, 255, 0.16); border-color: rgba(10, 122, 255, 0.65); }
"""


def choice_button(parent: QWidget, icon: str, text: str, tooltip: str, *, size: int) -> QToolButton:
    """One of a few choices: its drawing over its name, held down when chosen."""
    button = QToolButton(parent)
    button.setProperty("operationChoice", True)
    button.setStyleSheet(CHOICE_STYLE)
    button.setCheckable(True)
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
    button.setIcon(operation_icon(icon, parent.palette().windowText().color().name(), size=size))
    button.setIconSize(QSize(size, size))
    button.setText(text)
    button.setToolTip(tooltip)
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return button


def _check_list(parent: QWidget) -> QListWidget:
    view = QListWidget(parent)
    view.setSpacing(3)  # the rows breathe: a check list of names was a tight stack
    # Fusion draws the check boxes; the native macOS style hid the unchecked ones.
    apply_fusion_for_item_view_styling(view)
    return view


def _fill_checks(view: QListWidget, names: Sequence[str], checked: set[str]) -> None:
    view.clear()
    for name in names:
        item = QListWidgetItem(name, view)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if name in checked else Qt.CheckState.Unchecked)


def _checked(view: QListWidget) -> list[str]:
    return [view.item(i).text() for i in range(view.count())
            if view.item(i).checkState() == Qt.CheckState.Checked]


class OperationForm(QWidget):
    """One operation: the table, its columns cast into ROLES, its options, and the SQL they make."""

    #: The operation's id (its drawing too), its name and the sentence about it.
    KEY: ClassVar[str] = ""
    NAME: ClassVar[str] = ""
    DESCRIPTION: ClassVar[str] = ""
    ROLES: ClassVar[tuple[ColumnRole, ...]] = ()
    #: The title over the options; none where they speak for themselves.
    OPTIONS: ClassVar[str] = "Options"

    #: A choice changed: the statement written from the ones before is stale.
    changed = Signal()

    def __init__(self, repo: SqliteRepo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._repo = repo
        self.page = QVBoxLayout(self)
        self.page.setContentsMargins(0, 0, 0, 0)
        self.page.setSpacing(10)
        self.roles: ColumnRolesWidget | None = None
        if self.ROLES:
            self.table = self.table_combo()
            self.roles = ColumnRolesWidget(self.ROLES, self, show_types=False)
            row = QFormLayout()
            stdSizeAndlayout(row)
            row.addRow(QLabel(field_label(_("Table")), self), self.table)
            self.roles.columns_card_layout.insertLayout(0, row)
            self.page.addWidget(self.roles, 1)
        options = TitledCard(self, _(self.OPTIONS) if self.OPTIONS else "")
        options.title_label.setVisible(bool(self.OPTIONS))
        self.form = QFormLayout()
        stdSizeAndlayout(self.form)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        options.card.layout().addLayout(self.form)
        self.build()
        if self.form.rowCount():
            self.page.addWidget(options)
        else:
            options.hide()
        if self.roles is not None:
            self.table.currentTextChanged.connect(self._reload)
            self.roles.changed.connect(self.cast_changed)
            self._reload()
        self._announce_changes()

    def build(self) -> None:
        """Add the options to ``self.form``, and what is not a column of one table to ``self.page``."""

    def reload(self, table: str) -> None:
        """*table* was chosen, its columns are shown and no role is filled: fill the ones that have a usual answer."""

    def cast_changed(self) -> None:
        """A column went into a role, or out of it."""

    def _reload(self, *_args: object) -> None:
        assert self.roles is not None
        table = self.table.currentText()
        declared = {str(row[1]): str(row[2]) for row in self._repo.table_info(table)} if table else {}
        self.roles.set_columns(pd.DataFrame(columns=self.columns(table)), declared=declared)
        self.reload(table)

    def _announce_changes(self) -> None:
        """Whatever is chosen or typed in the form says so (``changed``)."""
        def say(*_args: object) -> None:
            self.changed.emit()

        if self.roles is not None:
            self.roles.changed.connect(say)
        finder = self.roles
        for combo in self.findChildren(QComboBox):
            combo.currentIndexChanged.connect(say)
        for line in self.findChildren(QLineEdit):
            # Not the box that finds a column, nor a spin box's own line.
            if (finder is None or not finder.isAncestorOf(line)) and not isinstance(line.parent(), QAbstractSpinBox):
                line.textChanged.connect(say)
        for box in self.findChildren(QCheckBox):
            box.toggled.connect(say)
        for spin in self.findChildren(QSpinBox):
            spin.valueChanged.connect(say)
        for button in self.findChildren(QToolButton):
            if button.isCheckable():
                button.toggled.connect(say)
        for grid in self.findChildren(QTableWidget):
            grid.itemChanged.connect(say)

    # -- helpers ----------------------------------------------------------
    def current_table(self) -> str:
        """The table the form reads (the first, of two)."""
        return self.table.currentText() if self.roles is not None else ""

    def set_table(self, name: str) -> None:
        """Read *name*, when it is a table of the project."""
        if self.roles is not None and self.table.findText(name) >= 0:
            self.table.setCurrentText(name)

    def cast(self, role: str) -> list[str]:
        """The columns in *role*, in their order there."""
        return self.roles.casting().columns(role) if self.roles is not None else []

    def cast_one(self, role: str) -> str:
        """The one column in *role*; ValueError when none is."""
        columns = self.cast(role)
        if not columns:
            label = next(_(each.label) for each in self.ROLES if each.key == role)
            raise ValueError(_("{role}: choose at least {count} column(s).").format(role=label, count=1))
        return columns[0]

    def tables(self) -> list[str]:
        return list(self._repo.list_table_names())

    def columns(self, table: str) -> list[str]:
        return [c for c in self._repo.get_columns(table) if c not in ("Hide", "Selected")] if table else []

    def numeric_columns(self, table: str) -> list[str]:
        numeric = []
        for row in self._repo.table_info(table) if table else []:
            declared = str(row[2]).upper()
            if any(token in declared for token in ("INT", "REAL", "NUM", "DEC", "FLOA", "DOUB")):
                numeric.append(str(row[1]))
            elif not declared and self._holds_numbers(table, str(row[1])):
                numeric.append(str(row[1]))  # computed: a new table's column says no type
        return [c for c in numeric if c not in ("Hide", ROW_ID)]

    def _holds_numbers(self, table: str, column: str) -> bool:
        kinds = self._repo.query_df(f"SELECT DISTINCT typeof({sb.q(column)}) AS k FROM {sb.q(table)}")["k"]
        return bool(set(kinds) & {"integer", "real"}) and set(kinds) <= {"integer", "real", "null"}

    def numeric_one(self, role: str) -> str:
        """The one column in *role*, which must hold numbers."""
        column = self.cast_one(role)
        if column not in self.numeric_columns(self.table.currentText()):
            raise ValueError("Choose a numeric column.")
        return column

    def choice(self, *choices: tuple[str, str]) -> QComboBox:
        """A combo of (value, label), the value as its data."""
        combo = self.combo()
        for value, label in choices:
            combo.addItem(label, value)
        return combo

    def row(self, *widgets: QWidget | tuple[QWidget, int]) -> QWidget:
        """Widgets side by side in one form row, as tall as they are (a (widget, stretch) pair stretches)."""
        row = QWidget(self)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in widgets:
            widget, stretch = widget if isinstance(widget, tuple) else (widget, 0)
            layout.addWidget(widget, stretch)
        row.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        return row

    def combo(self) -> QComboBox:
        """A combo that asks for little width: a long table name must not push its label out of the form."""
        combo = QComboBox(self)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(6)
        return combo

    def table_combo(self, on_change=None) -> QComboBox:
        combo = self.combo()
        combo.addItems(self.tables())
        if on_change is not None:
            combo.currentTextChanged.connect(on_change)
        return combo

    def values(self, table: str, column: str, *, limit: int | None = None) -> list[object]:
        """A column's distinct values, in the order they first appear."""
        sql = (f"SELECT {sb.q(column)} AS v FROM {sb.q(table)} WHERE {sb.q(column)} IS NOT NULL "
               f"GROUP BY {sb.q(column)} ORDER BY MIN(rowid)") + (f" LIMIT {int(limit)}" if limit else "")
        return self._repo.query_df(sql)["v"].tolist()

    def sql(self) -> str:
        raise NotImplementedError


class ConditionRow(QWidget):
    """One test of Select: how it joins those above it, a column, a comparison and a value."""

    changed = Signal()
    removed = Signal()

    def __init__(self, form: OperationForm, *, first: bool) -> None:
        super().__init__(form)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        grid.setColumnStretch(2, 1)
        self.join = QComboBox(self)
        for join, tip in zip(sb.SELECT_JOINS, (_("Both hold"), _("Either holds, or both"), _("One holds, and not both"))):
            self.join.addItem(join, join)
            self.join.setItemData(self.join.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        self.join.setToolTip(_("How this condition joins all those above it: they are read from the top down."))
        self.join.setFixedWidth(74)
        self.column = form.combo()
        self.operator = QComboBox(self)
        self.operator.addItems(sb.SELECT_OPERATORS)
        self.operator.setCurrentText("=")
        self.value = QLineEdit(self)
        self.value.setPlaceholderText(_("value"))
        if first:
            self.join.hide()
            grid.addWidget(QLabel(field_label(_("Where")), self), 0, 0)
        else:
            grid.addWidget(self.join, 0, 0)
            remove = QToolButton(self)
            remove.setIcon(action_presentation("delete")[0])
            remove.setToolTip(_("Take this condition out"))
            remove.setAutoRaise(True)
            remove.clicked.connect(self.removed)
            grid.addWidget(remove, 0, 3)
        grid.setColumnMinimumWidth(0, 74)
        grid.addWidget(self.column, 0, 1, 1, 3 if first else 2)
        grid.addWidget(self.operator, 1, 1)
        grid.addWidget(self.value, 1, 2, 1, 2)
        self.operator.currentTextChanged.connect(lambda text: self.value.setEnabled(not text.startswith("IS")))
        for combo in (self.join, self.column, self.operator):
            combo.currentIndexChanged.connect(lambda _index: self.changed.emit())
        self.value.textChanged.connect(lambda _text: self.changed.emit())

    def test(self) -> tuple[str, str, str, str] | None:
        """(join, column, operator, value); None when no column is chosen."""
        column, operator, value = self.column.currentText(), self.operator.currentText(), self.value.text().strip()
        if column in ("", _NONE):
            return None
        if not operator.startswith("IS") and not value:
            raise ValueError(_("give the value to compare {column} with").format(column=column))
        return self.join.currentText(), column, operator, value


class SelectForm(OperationForm):
    KEY = "select"
    NAME = "Select"
    DESCRIPTION = "Some columns of a table, the rows that pass one or more tests, in the order of a column."
    OPTIONS = ""
    ROLES = (ColumnRole("columns", "Columns", "The columns to show, in this order; none: all of them."),)

    def build(self) -> None:
        self.conditions: list[ConditionRow] = []
        self._rows = QVBoxLayout()
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(10)
        self.add_button = QPushButton(action_presentation("add")[0], _("Add condition"), self)
        self.add_button.setToolTip(_("Another condition, joined to those above it with AND, OR or XOR"))
        self.add_button.clicked.connect(lambda: self.add_condition())
        self.order_column = self.combo()
        self.descending = QCheckBox(_("Descending"), self)
        self.form.addRow(self._rows)
        self.form.addRow("", self.add_button)
        self.add_condition()
        self.form.addRow(field_label(_("Order by")), self.order_column)
        self.form.addRow("", self.descending)

    def reload(self, table: str) -> None:
        for row in self.conditions[1:]:  # of the other table's columns
            self.remove_condition(row)
        for combo in (self.conditions[0].column, self.order_column):
            self._fill(combo, table)

    def _fill(self, combo: QComboBox, table: str) -> None:
        combo.clear()
        combo.addItem(_NONE)
        combo.addItems(self.columns(table))

    def add_condition(self) -> ConditionRow:
        """Another condition under the others."""
        row = ConditionRow(self, first=not self.conditions)
        self._fill(row.column, self.table.currentText())
        row.changed.connect(self.changed)
        row.removed.connect(lambda: self.remove_condition(row))
        self.conditions.append(row)
        self._rows.addWidget(row)
        return row

    def remove_condition(self, row: ConditionRow) -> None:
        self.conditions.remove(row)
        self._rows.removeWidget(row)
        row.hide()
        row.deleteLater()
        self.changed.emit()

    def sql(self) -> str:
        table = self.table.currentText()
        if not table:
            raise ValueError(_("choose a table"))
        order_column = self.order_column.currentText()
        where = [test for test in (row.test() for row in self.conditions) if test is not None]
        order = (order_column, self.descending.isChecked()) if order_column not in ("", _NONE) else None
        return sb.select(table, self.cast("columns") or None, where=where, order=order)


class JoinForm(OperationForm):
    KEY = "join"
    NAME = "Join"
    DESCRIPTION = "Rows of two tables matched on one or more columns: inner, left, right or full outer."

    def build(self) -> None:
        source = TitledCard(self, _("Select Columns"))
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        self.left, self.right = self.table_combo(), self.table_combo()
        self.left_columns, self.right_columns = QListWidget(self), QListWidget(self)
        for place, (title, combo, view) in enumerate(((_("Left"), self.left, self.left_columns),
                                                      (_("Right"), self.right, self.right_columns))):
            grid.addWidget(QLabel(title, self), 0, place)
            grid.addWidget(combo, 1, place)
            view.setObjectName("tableColumnsList")
            mark_list(view, rows=4)
            view.setMinimumHeight(96)
            grid.addWidget(view, 2, place)
            grid.setColumnStretch(place, 1)
        source.card.layout().addLayout(grid)
        self.page.addWidget(source, 1)

        matched = TitledCard(self, _("Match columns"))
        self.match_button = QPushButton(_("Match"), self)
        self.match_button.setToolTip(_("Match the column picked on the left with the one picked on the right."))
        self.match_button.clicked.connect(self.add_pair)
        self.pair_list = QListWidget(self)
        self.pair_list.setToolTip(_("Double-click a pair to take it out."))
        mark_list(self.pair_list, rows=2)
        self.pair_list.setFixedHeight(66)
        self.pair_list.itemDoubleClicked.connect(self._remove_pair)
        row = QHBoxLayout()
        row.addWidget(self.match_button, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.pair_list, 1)
        matched.card.layout().addLayout(row)
        self.page.addWidget(matched)

        self.kinds = QButtonGroup(self)
        kinds = QWidget(self)
        kinds_row = QHBoxLayout(kinds)
        kinds_row.setContentsMargins(0, 0, 0, 0)
        kinds_row.setSpacing(2)
        for place, (label, tip) in enumerate(((_("Inner"), _("Inner: matched rows only")),
                                              (_("Left"), _("Left: every left row")),
                                              (_("Right"), _("Right: every right row")),
                                              (_("Full"), _("Full outer: every row")))):
            name = "join_" + sb.JOIN_KINDS[place].lower().replace(" ", "_")
            button = choice_button(self, name, label, tip, size=26)
            self.kinds.addButton(button, place)
            kinds_row.addWidget(button)
        self.kinds.button(0).setChecked(True)
        self.match = QCheckBox(_("Add a Match column"), self)
        self.match.setToolTip(_("Each row's origin: Both, Left only or Right only."))
        self.form.addRow(kinds)
        self.form.addRow(self.match)
        if self.right.count() > 1:
            self.right.setCurrentIndex(1)
        self.left.currentTextChanged.connect(self._fill)
        self.right.currentTextChanged.connect(self._fill)
        self._fill()

    def current_table(self) -> str:
        return self.left.currentText()

    def set_table(self, name: str) -> None:
        if name == self.left.currentText() or self.left.findText(name) < 0:
            return
        if name == self.right.currentText():  # the two change places, not one table with itself
            self.right.setCurrentText(self.left.currentText())
        self.left.setCurrentText(name)

    def _fill(self, *_args: object) -> None:
        left, right = self.columns(self.left.currentText()), self.columns(self.right.currentText())
        for view, names in ((self.left_columns, left), (self.right_columns, right)):
            view.clear()
            view.addItems(names)
            view.setCurrentRow(0)
        self.pair_list.clear()
        # Start on a column both tables have, the way a person would match them.
        shared = next((name for name in left if name in right), None)
        if shared is not None:
            self._add_pair(shared, shared)

    def _add_pair(self, left: str, right: str) -> None:
        if (left, right) in self.pairs():
            return
        item = QListWidgetItem(f"{left} = {right}", self.pair_list)
        item.setData(Qt.ItemDataRole.UserRole, (left, right))
        self.changed.emit()

    def add_pair(self) -> None:
        """Match the two columns picked."""
        left, right = self.left_columns.currentItem(), self.right_columns.currentItem()
        if left is not None and right is not None:
            self._add_pair(left.text(), right.text())

    def _remove_pair(self, item: QListWidgetItem) -> None:
        self.pair_list.takeItem(self.pair_list.row(item))
        self.changed.emit()

    def pairs(self) -> list[tuple[str, str]]:
        return [tuple(self.pair_list.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(self.pair_list.count())]

    def sql(self) -> str:
        left, right = self.left.currentText(), self.right.currentText()
        return sb.join(left, self.columns(left), right, self.columns(right), self.pairs(),
                       kind=sb.JOIN_KINDS[self.kinds.checkedId()], match_column=self.match.isChecked())


class UnionForm(OperationForm):
    KEY = "union"
    NAME = "Union"
    DESCRIPTION = "Tables one under the other (concatenate), columns matched by name."

    def build(self) -> None:
        self.tables_list = _check_list(self)
        self.tables_list.setMinimumHeight(96)
        _fill_checks(self.tables_list, self.tables(), set(self.tables()[:2]))
        self.tables_list.itemChanged.connect(lambda _item: self.changed.emit())
        tables = TitledCard(self, _("Tables"))
        tables.card.layout().addWidget(self.tables_list)
        self.page.addWidget(tables, 1)
        self.source = QCheckBox(_("Add a Source column with each row's table"), self)
        self.source.setChecked(True)
        self.distinct = QCheckBox(_("Drop repeated rows (UNION instead of UNION ALL)"), self)
        self.form.addRow(self.source)
        self.form.addRow(self.distinct)

    def current_table(self) -> str:
        return next(iter(_checked(self.tables_list)), "")

    def set_table(self, name: str) -> None:
        for item in self.tables_list.findItems(name, Qt.MatchFlag.MatchExactly):
            item.setCheckState(Qt.CheckState.Checked)

    def sql(self) -> str:
        chosen = _checked(self.tables_list)
        return sb.union({name: self.columns(name) for name in chosen},
                        source_column="Source" if self.source.isChecked() else None,
                        distinct=self.distinct.isChecked())


class StackForm(OperationForm):
    KEY = "stack"
    NAME = "Stack"
    DESCRIPTION = "Wide to long: the chosen columns become rows of Label and Data, the others repeated."
    ROLES = (ColumnRole("stack", "Stack", "The columns put one under the other.", minimum=1),)

    def build(self) -> None:
        self.label = QLineEdit("Label", self)
        self.value = QLineEdit("Data", self)
        self.drop = QCheckBox(_("Leave out empty values"), self)
        self.form.addRow(field_label(_("Label column")), self.label)
        self.form.addRow(field_label(_("Data column")), self.value)
        self.form.addRow("", self.drop)

    def reload(self, table: str) -> None:
        self.roles.set_casting({"stack": self.numeric_columns(table)})

    def sql(self) -> str:
        table = self.table.currentText()
        self.cast_one("stack")
        stacked = self.cast("stack")
        keep = [c for c in self.columns(table) if c not in stacked]
        return sb.stack(table, stacked, keep, label=self.label.text().strip() or "Label",
                        value=self.value.text().strip() or "Data", drop_missing=self.drop.isChecked())


class SplitForm(OperationForm):
    KEY = "split"
    NAME = "Split"
    DESCRIPTION = "Long to wide: one column's values become columns, filled from another."
    ROLES = (ColumnRole("label", "Split by", "Its values become the new columns.", minimum=1, maximum=1),
             ColumnRole("value", "Values", "What fills the new columns.", minimum=1, maximum=1),
             ColumnRole("groups", "Group by", "None: the n-th value of every label goes in row n."))

    def build(self) -> None:
        self.aggregate = QComboBox(self)
        self.aggregate.addItems(sb.SPLIT_AGGREGATES)
        self.aggregate.setToolTip(_("How two rows for the same group and label are combined."))
        self.form.addRow(field_label(_("Combine")), self.aggregate)

    def sql(self) -> str:
        table, label, value = self.table.currentText(), self.cast_one("label"), self.cast_one("value")
        labels = self.values(table, label, limit=sb.MAX_NEW_COLUMNS + 1)
        return sb.split(table, label, value, labels, self.cast("groups"), aggregate=self.aggregate.currentText())


class TransposeForm(OperationForm):
    KEY = "transpose"
    NAME = "Transpose"
    DESCRIPTION = "Columns become rows and rows columns, named by a label column or numbered."
    ROLES = (ColumnRole("columns", "Transpose", "The columns that become rows.", minimum=1),
             ColumnRole("label", "Label", "Its values name the new columns; none: row numbers.", maximum=1))

    def reload(self, table: str) -> None:
        self.roles.set_casting({"columns": self.numeric_columns(table)})

    def sql(self) -> str:
        table, label = self.table.currentText(), next(iter(self.cast("label")), "")
        self.cast_one("columns")
        columns = self.cast("columns")
        if label:
            labels = self._repo.query_df(f"SELECT {sb.q(label)} AS v FROM {sb.q(table)} ORDER BY rowid")["v"].tolist()
            return sb.transpose(table, columns, label_column=label, labels=labels)
        rows = int(self._repo.query_df(f"SELECT COUNT(*) AS n FROM {sb.q(table)}")["n"].iloc[0])
        return sb.transpose(table, columns, rows=rows)


class RecodeForm(OperationForm):
    KEY = "recode"
    NAME = "Recode"
    DESCRIPTION = "Replace a column's values with new ones; the values not given stay as they are."
    ROLES = (ColumnRole("column", "Column", "The column whose values change.", minimum=1, maximum=1),)

    def build(self) -> None:
        self._listed: tuple[str, str] | None = None
        self.mapping = QTableWidget(0, 2, self)
        self.mapping.setHorizontalHeaderLabels([_("Value"), _("New value")])
        self.mapping.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.mapping.verticalHeader().setVisible(False)
        self.mapping.setFixedHeight(170)
        self.mapping.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.new_column = QLineEdit(self)
        self.new_column.setPlaceholderText(_("empty: replace the column"))
        self.form.addRow(self.mapping)
        self.form.addRow(field_label(_("New column")), self.new_column)

    def cast_changed(self) -> None:
        table, column = self.table.currentText(), next(iter(self.cast("column")), "")
        if (table, column) == self._listed:
            return  # the new values typed stay
        self._listed = (table, column)
        self._fill_values(column)

    def _fill_values(self, column: str) -> None:
        self.mapping.setRowCount(0)
        if not column:
            self.new_column.clear()
            return
        self.new_column.setText(f"{column}_recoded")
        for value in self.values(self.table.currentText(), column, limit=RECODE_LIMIT):
            row = self.mapping.rowCount()
            self.mapping.insertRow(row)
            text = f"{value:g}" if isinstance(value, float) else str(value)
            old = QTableWidgetItem(text)
            old.setFlags(old.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.mapping.setItem(row, 0, old)
            self.mapping.setItem(row, 1, QTableWidgetItem(""))

    def sql(self) -> str:
        mapping = {}
        for row in range(self.mapping.rowCount()):
            new = (self.mapping.item(row, 1).text() if self.mapping.item(row, 1) else "").strip()
            if new:
                mapping[self.mapping.item(row, 0).text()] = new
        table = self.table.currentText()
        return sb.recode(table, self.columns(table), self.cast_one("column"), mapping,
                         new_column=self.new_column.text().strip() or None)


class BinForm(OperationForm):
    KEY = "bin"
    NAME = "Bin"
    DESCRIPTION = "A numeric column cut into intervals: equal width, equal counts (quantiles) or your edges."
    ROLES = (ColumnRole("column", "Column", "The numeric column to cut.", minimum=1, maximum=1),)

    def build(self) -> None:
        self._named = ""
        self.method = QComboBox(self)
        for method, label in (("equal width", _("Equal width")), ("quantiles", _("Equal counts (quantiles)")),
                              ("edges", _("My edges"))):
            self.method.addItem(label, method)
        self.count = QSpinBox(self)
        self.count.setRange(1, 100)
        self.count.setValue(5)
        self.edges = QLineEdit(self)
        self.edges.setPlaceholderText("0, 10, 20, 50")
        self.labels = QComboBox(self)
        for style, label in (("intervals", _("Intervals [a, b)")), ("numbers", _("Numbers 1, 2, 3...")),
                             ("midpoints", _("Midpoints"))):
            self.labels.addItem(label, style)
        self.new_column = QLineEdit(self)
        self.form.addRow(field_label(_("Bins")), self.method)
        self.form.addRow(field_label(_("How many")), self.count)
        self.form.addRow(field_label(_("Edges")), self.edges)
        self.form.addRow(field_label(_("Labels")), self.labels)
        self.form.addRow(field_label(_("New column")), self.new_column)
        self.method.currentIndexChanged.connect(self._show_rows)
        self._show_rows()

    def cast_changed(self) -> None:
        column = next(iter(self.cast("column")), "")
        if column != self._named:
            self._named = column
            self.new_column.setText(f"{column}_bin" if column else "")

    def _show_rows(self, *_args: object) -> None:
        edges = self.method.currentData() == "edges"
        self.form.setRowVisible(self.count, not edges)
        self.form.setRowVisible(self.edges, edges)

    def sql(self) -> str:
        table, column = self.table.currentText(), self.numeric_one("column")
        values = self._repo.query_df(f"SELECT CAST({sb.q(column)} AS REAL) AS v FROM {sb.q(table)}")["v"]
        edges = [part for part in self.edges.text().replace(";", ",").split(",") if part.strip()]
        try:
            numbers = [float(part) for part in edges]
        except ValueError as exc:
            failure = ValueError("The edges must be numbers separated by commas.")
            applogger.warning("%s", failure, exc_info=exc)
            raise failure from exc
        cuts = sb.bin_edges(values.to_numpy(float), str(self.method.currentData()), self.count.value(), numbers)
        return sb.bin_column(table, self.columns(table), column, list(np.asarray(cuts, dtype=float)),
                             new_column=self.new_column.text().strip() or f"{column}_bin",
                             style=str(self.labels.currentData()))


class GroupForm(OperationForm):
    KEY = "group"
    NAME = "Group"
    DESCRIPTION = "One row per group: counts, sums, means... of the chosen columns (summary table)."
    ROLES = (ColumnRole("groups", "Group by", "One row for each of their combinations."),
             ColumnRole("measured", "Of", "The columns the statistic is computed on."))

    def build(self) -> None:
        self.aggregate = QComboBox(self)
        self.aggregate.addItems(AGGREGATES)
        self.aggregate.setCurrentText("AVG")
        self.form.addRow(field_label(_("Statistic")), self.aggregate)

    def reload(self, table: str) -> None:
        self.roles.set_casting({"measured": self.numeric_columns(table)})

    def sql(self) -> str:
        measures = [("COUNT", None)] + [(self.aggregate.currentText(), c) for c in self.cast("measured")]
        return self._repo._group_select(self.table.currentText(), self.cast("groups"), measures)


class SampleForm(OperationForm):
    KEY = "sample"
    NAME = "Random sample"
    DESCRIPTION = "Some rows drawn at random; with a group, as many from each."
    ROLES = (ColumnRole("groups", "Group by", "None: from the whole table; else as many rows from each group."),)

    def build(self) -> None:
        self.count = QSpinBox(self)
        self.count.setRange(1, 10_000_000)
        self.count.setValue(100)
        note = QLabel(_("A saved query draws again each time it is read: save as a table to keep the same rows."), self)
        note.setWordWrap(True)
        note.setProperty("muted", True)
        self.form.addRow(field_label(_("Rows")), self.count)
        self.form.addRow(note)

    def sql(self) -> str:
        table = self.table.currentText()
        return sb.sample(table, self.columns(table), self.count.value(), self.cast("groups"))


class SortForm(OperationForm):
    KEY = "sort"
    NAME = "Sort"
    DESCRIPTION = "The rows in the order of one or more columns, each ascending or descending."
    ROLES = (ColumnRole("by", "Sort by", "The first column first; the next ones order its ties.", minimum=1),)

    def build(self) -> None:
        self.descending = _check_list(self)
        self.descending.setFixedHeight(96)
        self.descending.setToolTip(_("Ticked: from the highest to the lowest, or from Z to A."))
        self.descending.itemChanged.connect(lambda _item: self.changed.emit())
        self.form.addRow(field_label(_("Descending")), self.descending)

    def cast_changed(self) -> None:
        _fill_checks(self.descending, self.cast("by"), set(_checked(self.descending)))

    def sql(self) -> str:
        self.cast_one("by")
        table, down = self.table.currentText(), _checked(self.descending)
        return sb.sort(table, self.columns(table), [(column, column in down) for column in self.cast("by")])


class TopForm(OperationForm):
    KEY = "top"
    NAME = "Top N"
    DESCRIPTION = "The rows with the highest or the lowest values of a column; with a group, as many from each."
    ROLES = (ColumnRole("by", "Values", "The column whose highest or lowest values are kept.", minimum=1, maximum=1),
             ColumnRole("groups", "Group by", "None: of the whole table; else as many rows from each group."))

    def build(self) -> None:
        self.count = QSpinBox(self)
        self.count.setRange(1, 10_000_000)
        self.count.setValue(10)
        self.side = self.choice(("highest", _("Highest")), ("lowest", _("Lowest")))
        self.form.addRow(field_label(_("Rows")), self.count)
        self.form.addRow(field_label(_("Keep")), self.side)

    def sql(self) -> str:
        table = self.table.currentText()
        return sb.top(table, self.columns(table), self.cast_one("by"), self.count.value(),
                      lowest=self.side.currentData() == "lowest", groups=self.cast("groups"))


class UniqueForm(OperationForm):
    KEY = "unique"
    NAME = "Duplicates"
    DESCRIPTION = "Rows that repeat are left out: one of each stays."
    ROLES = (ColumnRole("keys", "Same", "Rows equal on these columns are duplicates; none: on every column."),)

    def build(self) -> None:
        self.keep = self.choice(("first", _("The first")), ("last", _("The last")))
        self.form.addRow(field_label(_("Keep")), self.keep)

    def sql(self) -> str:
        table = self.table.currentText()
        return sb.unique(table, self.columns(table), self.cast("keys"), last=self.keep.currentData() == "last")


class MissingForm(OperationForm):
    KEY = "no_missing"
    NAME = "Missing values"
    DESCRIPTION = "Rows with empty cells left out, or the empty cells filled."
    ROLES = (ColumnRole("columns", "Columns", "Where to look for empty cells; none: every column (for the mean and the "
                                              "median, every numeric one)."),)

    def build(self) -> None:
        self.way = self.choice(
            ("any", _("Leave out rows with any empty")), ("all", _("Leave out rows all empty")), ("mean", _("Fill with the mean")),
            ("median", _("Fill with the median")), ("previous", _("Fill with the value before")),
            ("next", _("Fill with the value after")), ("value", _("Fill with this value")))
        self.value = QLineEdit(self)
        self.form.addRow(field_label(_("Empty cells")), self.way)
        self.form.addRow(field_label(_("Value")), self.value)
        self.way.currentIndexChanged.connect(self._show_rows)
        self._show_rows()

    def _show_rows(self, *_args: object) -> None:
        self.form.setRowVisible(self.value, self.way.currentData() == "value")

    def sql(self) -> str:
        table, way, chosen = self.table.currentText(), str(self.way.currentData()), self.cast("columns")
        if way in ("mean", "median"):
            numeric = self.numeric_columns(table)
            if set(chosen) - set(numeric):
                raise ValueError("Choose numeric columns only.")
            chosen = chosen or numeric
        return sb.missing(table, self.columns(table), chosen or self.columns(table), way, value=self.value.text())


class NewColumnForm(OperationForm):
    KEY = "new_column"
    NAME = "New column"
    DESCRIPTION = "One column more: a formula of the others, or a difference, a running total, a moving average along the rows."
    ROLES = (ColumnRole("column", "Column", "What the difference, the total or the average is of.", maximum=1),
             ColumnRole("order", "Order by", "The order of the rows; none: the table's.", maximum=1),
             ColumnRole("groups", "Group by", "Starts again in each group."))

    def build(self) -> None:
        self._proposed = ""
        self.way = self.choice(("formula", _("Formula")), ("difference", _("Difference from the row before")),
                               ("cumulative", _("Running total")), ("moving", _("Moving average")))
        self.formula = QLineEdit(self)
        self.formula.setPlaceholderText('"weight" / ("height" * "height")')
        self.formula.setToolTip(_("Column names in double quotes, + - * /, and SQLite's functions: ROUND, ABS, SQRT, LN, "
                                  "UPPER, CASE WHEN..."))
        self.span = QSpinBox(self)
        self.span.setRange(2, 100_000)
        self.span.setValue(3)
        self.name = QLineEdit(self)
        self.form.addRow(field_label(_("New column")), self.name)
        self.form.addRow(field_label(_("Contents")), self.way)
        self.form.addRow(field_label(_("Formula")), self.formula)
        self.form.addRow(field_label(_("Rows")), self.span)
        self.way.currentIndexChanged.connect(self._show_rows)
        self._show_rows()

    def _show_rows(self, *_args: object) -> None:
        self.form.setRowVisible(self.formula, self.way.currentData() == "formula")
        self.form.setRowVisible(self.span, self.way.currentData() == "moving")
        self._propose()

    def cast_changed(self) -> None:
        self._propose()

    def _propose(self) -> None:
        """A name from the column and what is worked out, until one is typed."""
        if self.name.text() != self._proposed:
            return
        way, column = str(self.way.currentData()), next(iter(self.cast("column")), "")
        self._proposed = "computed" if way == "formula" else f"{column}_{way}" if column else ""
        self.name.setText(self._proposed)

    def sql(self) -> str:
        table, way = self.table.currentText(), str(self.way.currentData())
        if way != "formula":
            return sb.new_column(table, self.columns(table), self.name.text(), way, column=self.numeric_one("column"),
                                 groups=self.cast("groups"), order=next(iter(self.cast("order")), ""), span=self.span.value())
        formula = self.formula.text().strip()
        check_sql_expression(formula)
        # AVG("y") alone would make the whole table one row.
        ok, message = self._repo.validate_query(f"SELECT 1 AS one FROM {sb.q(table)} WHERE ({formula}) IS NULL")
        if not ok and "misuse of aggregate" in message:
            raise ValueError('For a value of the whole table add OVER (): "y" - AVG("y") OVER ()')
        return sb.new_column(table, self.columns(table), self.name.text(), way, formula=formula)


class CompareForm(OperationForm):
    KEY = "compare"
    NAME = "Compare"
    DESCRIPTION = "The rows one table has and another has not, or the ones both have."
    ROLES = (ColumnRole("keys", "Same", "Rows equal on these columns are the same row; none: on every column both tables have."),)

    def build(self) -> None:
        self.other = self.table_combo()
        self.kind = self.choice(("differences", _("The differences, with their table")), ("first", _("Only in the table")),
                                ("second", _("Only in the other")), ("both", _("In both")))
        self.form.addRow(field_label(_("Other table")), self.other)
        self.form.addRow(field_label(_("Rows")), self.kind)

    def reload(self, table: str) -> None:
        if self.other.currentText() == table and self.other.count() > 1:  # not a table with itself
            self.other.setCurrentIndex((self.other.currentIndex() + 1) % self.other.count())

    def sql(self) -> str:
        table, other = self.table.currentText(), self.other.currentText()
        return sb.compare(table, self.columns(table), other, self.columns(other), self.cast("keys"),
                          kind=str(self.kind.currentData()))


class SplitTextForm(OperationForm):
    KEY = "split_text"
    NAME = "Split text"
    DESCRIPTION = "A text column cut at a separator into columns: lot-wafer-die into three."
    ROLES = (ColumnRole("column", "Column", "The text to cut.", minimum=1, maximum=1),)

    def build(self) -> None:
        self._listed: tuple[str, str] | None = None
        self.separator = QLineEdit("-", self)
        self.separator.setToolTip(_("One or more characters; \\t is a tab."))
        self.names = QLineEdit(self)
        self.names.setPlaceholderText(_("optional: lot, wafer, die"))
        self.form.addRow(field_label(_("Separator")), self.separator)
        self.form.addRow(field_label(_("New columns")), self.names)

    def cast_changed(self) -> None:
        """The separator the column's first values have."""
        table, column = self.table.currentText(), next(iter(self.cast("column")), "")
        if not column or (table, column) == self._listed:
            return
        self._listed = (table, column)
        first = [str(value) for value in self.values(table, column, limit=20)]
        found = next((mark for mark in _SEPARATORS if first and all(mark in text.strip() for text in first)), None)
        if found:
            self.separator.setText(found.replace("\t", "\\t"))

    def sql(self) -> str:
        table, column = self.table.currentText(), self.cast_one("column")
        separator, columns = self.separator.text().replace("\\t", "\t"), self.columns(table)
        if not separator:
            raise ValueError("Give the separator.")
        parts = self._repo.query_df(f"SELECT {sb.text_parts(column, separator)} AS n FROM {sb.q(table)}")["n"].iloc[0]
        count = 0 if pd.isna(parts) else int(parts)
        names = [name.strip() for name in self.names.text().split(",")][:count]
        names += [""] * (count - len(names))
        names = [name or f"{column}_{place}" for place, name in enumerate(names, 1)]
        cut = self._repo.query_df(sb.split_text(table, columns, column, separator, names))
        return sb.split_text(table, columns, column, separator, names, [name for name in names if self._numbers(cut[name])])

    @staticmethod
    def _numbers(part: pd.Series) -> bool:
        """Every text of *part* is a number, and none a code such as 007."""
        texts = [text for text in part.dropna().astype(str).unique() if text]
        return bool(texts) and all(_NUMBER.fullmatch(text) and not _CODE.match(text) for text in texts)


class DatePartsForm(OperationForm):
    KEY = "date_parts"
    NAME = "Date parts"
    DESCRIPTION = "A date and time split into columns: year, quarter, month, week, day, hour..."
    ROLES = (ColumnRole("column", "Date", "The column with the dates.", minimum=1, maximum=1),)

    def build(self) -> None:
        self._listed: tuple[str, str] | None = None
        self.parts = _check_list(self)
        self.parts.setFixedHeight(170)
        labels = {"year": _("Year"), "quarter": _("Quarter"), "month": _("Month (1 to 12)"), "month_name": _("Month's name"),
                  "week": _("Week (ISO)"), "day": _("Day"), "weekday": _("Weekday's name"), "day_of_year": _("Day of the year"),
                  "hour": _("Hour"), "minute": _("Minute"), "second": _("Second"), "year_month": _("Year and month (2026-12)"),
                  "year_quarter": _("Year and quarter (2026-Q4)"), "date": _("Date alone"), "time": _("Time alone")}
        _fill_checks(self.parts, [labels[part] for part in sb.DATE_PARTS],
                     {labels[part] for part in ("year", "quarter", "month")})
        self.parts.itemChanged.connect(lambda _item: self.changed.emit())
        self.order = self.choice(("ymd", _("Year-month-day")), ("dmy", _("Day/month/year")), ("mdy", _("Month/day/year")),
                                 (sb.DATE_FORMAT, _("Format...")))
        self.order.setToolTip(_("How the dates are written; found from the column when it is chosen. When day and month "
                                "cannot be told apart, this computer's own date order decides."))
        self.format = QLineEdit(self)
        self.format.setPlaceholderText("DD.MM.YYYY HH:mm")
        self.format.setToolTip(_("The dates' format: YYYY year, MM month, DD day, HH:mm:ss time, MMM month name "
                                 "(or strftime codes: %Y, %m, %d, %H:%M:%S, %b)."))
        self.example = QLabel(self)
        self.example.setTextFormat(Qt.TextFormat.PlainText)
        self.example.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # a long date does not widen the page
        self.example.setToolTip(_("The column's first date, as it is written and as it is read (year-month-day)."))
        self.form.addRow(field_label(_("Written as")), self.order)
        self.form.addRow(field_label(_("Format")), self.format)
        self.form.addRow(field_label(_("Read as")), self.example)
        self.form.addRow(field_label(_("Columns")), self.parts)
        self.order.currentIndexChanged.connect(self._show_reading)
        self.format.textChanged.connect(self._show_reading)
        self._show_reading()

    def reload(self, table: str) -> None:
        dates = [column for column in self.columns(table) if self._best(table, column, usual=True)[1]]
        if dates:
            self.roles.set_casting({"column": dates[:1]})

    def cast_changed(self) -> None:
        table, column = self.table.currentText(), next(iter(self.cast("column")), "")
        if not column or (table, column) == self._listed:
            return
        self._listed = (table, column)
        self.order.setCurrentIndex(self.order.findData(self._best(table, column)[0]))
        self._show_reading()

    def _show_reading(self) -> None:
        """The format's field when it is asked for, and the first date as it is read."""
        order = str(self.order.currentData())
        self.form.setRowVisible(self.format, order == sb.DATE_FORMAT)
        table, column = self.table.currentText(), next(iter(self.cast("column")), "")
        text = ""
        if column:
            try:
                read = self._repo.query_df(sb.first_date(table, column, order, date_format=self.format.text()))
                text = f"{read.iloc[0, 0]}  \u2192  {read.iloc[0, 1]}" if len(read) else _("No date written this way")
            except ValueError as exc:  # the format is still being typed
                text = str(exc)
        self.example.setText(text)

    def _best(self, table: str, column: str, *, usual: bool = False) -> tuple[str, int]:
        """The order that reads the most of *column*'s cells (of equals, this computer's own), and how many; *usual*: only the first tried.

        On the first rows: a long table is not read for every column of it.
        """
        first = 100 if usual else 10_000
        orders = ("ymd", "dmy", "mdy") if local_date_order() == DAY_FIRST else ("ymd", "mdy", "dmy")
        counts = [(order, int(self._repo.query_df(sb.dates_read(table, column, order, first=first))["read"].iloc[0]))
                  for order in (orders[:1] if usual else orders)]
        return max(counts, key=lambda each: each[1])

    def sql(self) -> str:
        table, column, order = self.table.currentText(), self.cast_one("column"), str(self.order.currentData())
        written = self.format.text()
        if not int(self._repo.query_df(sb.dates_read(table, column, order, date_format=written))["read"].iloc[0]):
            raise ValueError(f"No date written this way in '{column}'.")
        parts = [part for place, part in enumerate(sb.DATE_PARTS)
                 if self.parts.item(place).checkState() == Qt.CheckState.Checked]
        # The names in the language of the numbers and dates (a date in it, asked for its month and its day).
        month = [localized_strftime(pd.Timestamp(2026, place, 1), "%B") for place in range(1, 13)]
        day = [localized_strftime(pd.Timestamp(2026, 6, place), "%A") for place in range(1, 8)]  # 1 June 2026: a Monday
        return sb.date_parts(table, self.columns(table), column, parts, order=order, date_format=written,
                             months=month, weekdays=day)


class UserForm(OperationForm):
    """No choices: the statement is the one on the Query page."""

    KEY = "user"
    NAME = "User query"
    DESCRIPTION = "Your own SELECT, typed on the Query page. It can only read: anything that would change the data is refused."


FORMS: tuple[type[OperationForm], ...] = (
    SelectForm, SortForm, TopForm,  # rows and columns picked
    SampleForm, UniqueForm, MissingForm,
    JoinForm, UnionForm, CompareForm,  # two tables
    StackForm, SplitForm, TransposeForm,  # another shape
    NewColumnForm, RecodeForm, BinForm,  # a column made
    SplitTextForm, DatePartsForm,
    GroupForm, UserForm,
)
