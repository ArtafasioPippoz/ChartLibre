"""The table operations: a form for each - its columns cast into roles, as every analysis' - that writes its SQL.

Select, Join, Union, Stack, Split, Transpose, Recode, Bin, Group, Random sample - and User
query, which has only the SQL typed by hand: each form
collects the choices JMP's Tables menu asks for and returns the statement
app.data.sql_builders writes, which the window (query_builder_dialog) puts on
its Query page and runs. Where the statement needs values from the data -
split's and transpose's labels, recode's values, the bins' edges - the form
reads them here, through the repository, as plain SQL.
"""
from __future__ import annotations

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
from app.data.repo.project import AGGREGATES
from app.data.sqlite_repo import ROW_ID, SqliteRepo
from app.dialogs.query_icons import operation_icon
from app.plugin_api.data_operations.column_roles import ColumnRole, ColumnRolesWidget
from app.styles.style import TitledCard, apply_fusion_for_item_view_styling, field_label, stdSizeAndlayout
from app.utils.config import get_constant
from app.utils.i18n import _
from app.utils.logger import applogger
from app.widgets.sf_widgets import mark_list

#: The most distinct values Recode lists.
RECODE_LIMIT = get_constant("query_recode_values", 200)
_NONE = "(none)"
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
        options = TitledCard(self, _("Options"))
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
        return [c for c in numeric if c not in ("Hide", ROW_ID)]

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


class SelectForm(OperationForm):
    KEY = "select"
    NAME = "Select"
    DESCRIPTION = "Some columns of a table, the rows that pass a test, in the order of a column."
    ROLES = (ColumnRole("columns", "Columns", "The columns to show, in this order; none: all of them."),)

    def build(self) -> None:
        self.where_column = self.combo()
        self.operator = QComboBox(self)
        self.operator.addItems(sb.SELECT_OPERATORS)
        self.operator.setCurrentText("=")
        self.value = QLineEdit(self)
        self.value.setPlaceholderText(_("value"))
        self.operator.currentTextChanged.connect(
            lambda text: self.value.setEnabled(not text.startswith("IS")))
        self.order_column = self.combo()
        self.descending = QCheckBox(_("Descending"), self)
        self.form.addRow(field_label(_("Where")), self.where_column)
        self.form.addRow("", self.row(self.operator, (self.value, 1)))
        self.form.addRow(field_label(_("Order by")), self.order_column)
        self.form.addRow("", self.descending)

    def reload(self, table: str) -> None:
        for combo in (self.where_column, self.order_column):
            combo.clear()
            combo.addItem(_NONE)
            combo.addItems(self.columns(table))

    def sql(self) -> str:
        table = self.table.currentText()
        if not table:
            raise ValueError(_("choose a table"))
        where_column, order_column = self.where_column.currentText(), self.order_column.currentText()
        where = None
        if where_column not in ("", _NONE):
            if not self.operator.currentText().startswith("IS") and not self.value.text().strip():
                raise ValueError(_("give the value to compare {column} with").format(column=where_column))
            where = (where_column, self.operator.currentText(), self.value.text().strip())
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
        table, column = self.table.currentText(), self.cast_one("column")
        if column not in self.numeric_columns(table):
            raise ValueError("Choose a numeric column.")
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


class UserForm(OperationForm):
    """No choices: the statement is the one on the Query page."""

    KEY = "user"
    NAME = "User query"
    DESCRIPTION = "Your own SELECT, typed on the Query page. It can only read: anything that would change the data is refused."


FORMS: tuple[type[OperationForm], ...] = (SelectForm, JoinForm, UnionForm, StackForm, SplitForm, TransposeForm, RecodeForm,
                                          BinForm, GroupForm, SampleForm, UserForm)
