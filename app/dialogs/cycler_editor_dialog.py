"""CyclerEditorDialog: the style's property cycle, axes.prop_cycle, edited as a table, so nobody has to write its text.

A row per step of the cycle - the first series takes the first row, the second the second, and after the last the
cycle starts again - and a column per property (colour, line style, marker, width, marker size, opacity), each cell
with the editor the property has elsewhere. The colours can be taken at once from a colormap or from another style.
The text the style file keeps is written below as the table changes, and can be edited too: what parses is shown
back in the table. The model is app.styles.prop_cycle.CycleSpec.
"""
from __future__ import annotations

import ast
from functools import lru_cache
from pathlib import Path

from matplotlib import rcParams
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QWidget,
)

from app.dialogs.two_panels_dialog_base import PanelDialog
from app.styles.prop_cycle import PROPERTIES, CycleSpec, colormap_colors, parse_cycler_text
from app.styles.style import show_as_arrow, stdSizeAndlayout
from app.utils.i18n import _
from app.widgets.drop_down_controls.color_picker import ColorPickerButton
from app.widgets.drop_down_controls.colormap_combo import ColormapCombo
from app.widgets.drop_down_controls.line_combo import LineStyleCombo
from app.widgets.drop_down_controls.marker_combo import MarkerStyleCombo

#: The column titles of the properties the editor knows; another property a style holds shows its own name.
_TITLES = {
    "color": "Colour", "linestyle": "Line style", "marker": "Marker", "linewidth": "Line width",
    "markersize": "Marker size", "alpha": "Opacity",
}
#: The numbers' ranges: low, high, step.
_RANGES = {"linewidth": (0.0, 20.0, 0.25), "markersize": (0.0, 50.0, 0.5), "alpha": (0.0, 1.0, 0.05)}

_PREVIEW_W, _PREVIEW_H = 420, 120


def _title(prop: str) -> str:
    return _(_TITLES[prop]) if prop in _TITLES else prop


@lru_cache(maxsize=1)
def _styles_with_colours() -> tuple[tuple[str, tuple[str, ...]], ...]:
    """The shipped styles whose cycle has colours: (name, colours), by name."""
    from matplotlib import rc_params_from_file

    from app.utils.config import MPLSTYLES_DIR

    found: list[tuple[str, tuple[str, ...]]] = []
    for path in sorted(Path(MPLSTYLES_DIR).rglob("*.mplstyle"), key=lambda p: p.stem.lower()):
        try:
            if "prop_cycle" not in path.read_text(encoding="utf-8"):
                continue
            cycle = rc_params_from_file(str(path), use_default_template=False)["axes.prop_cycle"]
        except Exception:  # a style that does not read is not offered
            continue
        colours = tuple(str(c) for c in cycle.by_key().get("color", []))
        if colours:
            found.append((path.stem, colours))
    return tuple(found)


def _other_value(text: str) -> object:
    """A value typed for a property the editor has no control for: a number or a list as such, else the text."""
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return text


class CyclerEditorDialog(PanelDialog):
    """The style's property cycle as a table; ``cycle_text()`` is its text when accepted."""

    def __init__(self, current: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent, title=_("Property cycle"), size=None)
        spec = CycleSpec.from_text(current) if current.strip() else None
        if spec is None:  # nothing yet, or what was there does not read: Matplotlib's own colours to start from
            spec = CycleSpec.from_cycler(rcParams["axes.prop_cycle"])
            if not spec.columns:
                spec = CycleSpec({"color": ["#1f77b4"]})
        self.spec = spec
        self._updating = False

        # --- the table ---------------------------------------------------------
        steps = self.add_card(_("Each series takes a row in turn; after the last row the cycle starts again"),
                              "cyclerStepsCard", stretch=1)
        self.table = QTableWidget(self)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.setMinimumHeight(180)
        steps.layout().addWidget(self.table)

        row_buttons = QHBoxLayout()
        stdSizeAndlayout(row_buttons)
        self.add_step_button = self._button(_("Add row"), _("A new row, with a colour, line style or marker not yet "
                                                            "used"), self._add_step, row_buttons)
        self.remove_step_button = self._button(_("Remove row"), _("Take the selected row away"),
                                               self._remove_step, row_buttons)
        self.up_button = self._button(_("Up"), _("Move the selected row up: an earlier series takes it"),
                                      lambda: self._move_step(-1), row_buttons)
        self.down_button = self._button(_("Down"), _("Move the selected row down"), lambda: self._move_step(1),
                                        row_buttons)
        show_as_arrow(self.up_button)
        show_as_arrow(self.down_button, down=True)
        row_buttons.addStretch(1)
        self.property_combo = QComboBox(self)
        self.property_combo.setToolTip(_("A property the series take in turn"))
        for prop in PROPERTIES:
            self.property_combo.addItem(_title(prop), prop)
        row_buttons.addWidget(self.property_combo)
        self.property_button = self._button(_("Add column"), "", self._toggle_property, row_buttons)
        self.property_combo.currentIndexChanged.connect(self._refresh_buttons)
        steps.layout().addLayout(row_buttons)

        # --- colours from elsewhere --------------------------------------------
        colours = self.add_card(_("Colours from"), "cyclerColoursCard")
        from_row = QHBoxLayout()
        stdSizeAndlayout(from_row)
        self.colormap_combo = ColormapCombo(self)
        self.colormap_combo.setToolTip(_("A colormap: its colours taken at even steps"))
        self.colormap_combo.set_current_colormap("viridis")
        from_row.addWidget(self.colormap_combo, 1)
        self.count_spin = QSpinBox(self)
        self.count_spin.setRange(1, 32)
        self.count_spin.setValue(max(2, len(self.spec)))
        self.count_spin.setPrefix(_("Colours") + " ")
        from_row.addWidget(self.count_spin)
        self._button(_("Use"), _("Make the colour column these colours, as many rows as colours"),
                     self._colours_from_colormap, from_row)
        self.style_combo = QComboBox(self)
        self.style_combo.setToolTip(_("Another style's colours, in its order"))
        for name, _colours in _styles_with_colours():
            self.style_combo.addItem(name, name)
        from_row.addWidget(self.style_combo, 1)
        self._button(_("Use"), _("Make the colour column this style's colours"), self._colours_from_style, from_row)
        colours.layout().addLayout(from_row)

        # --- preview and text --------------------------------------------------
        self.preview = QLabel(self)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(_PREVIEW_H)
        self.preview.setToolTip(_("A series for each row, in order"))
        self.add_card(_("Preview"), "cyclerPreviewCard").layout().addWidget(self.preview)
        self.text = QLineEdit(self)
        self.text.setToolTip(_("The cycle as the style file keeps it. It can be edited: for example "
                               "cycler('color', ['0072B2', 'D55E00']) + cycler('linestyle', ['-', '--'])."))
        self.message = QLabel(self)
        self.message.setWordWrap(True)
        self.message.setObjectName("cyclerMessage")
        text_card = self.add_card(_("As text"), "cyclerTextCard")
        text_card.layout().addWidget(self.text)
        text_card.layout().addWidget(self.message)
        self.text.textEdited.connect(self._from_text)

        self._ok = self.add_action("apply", self.accept, default=True)
        self.add_action("close", self.reject)
        self.table.itemSelectionChanged.connect(self._refresh_buttons)
        self._rebuild()

    # --- public ---------------------------------------------------------------
    def cycle_text(self) -> str:
        """The cycle as the style file keeps it."""
        return self.text.text().strip()

    # --- building -------------------------------------------------------------
    def _button(self, text: str, tip: str, slot, layout: QHBoxLayout) -> QPushButton:
        button = QPushButton(text, self)
        if tip:
            button.setToolTip(tip)
        button.clicked.connect(slot)
        layout.addWidget(button)
        return button

    def _rebuild(self, select: int | None = None) -> None:
        """The table again from the model (after a row or a column came or went), then the text and preview."""
        current = self.table.currentRow() if select is None else select
        self._updating = True
        props = self.spec.properties
        self.table.clear()
        self.table.setRowCount(len(self.spec))
        self.table.setColumnCount(len(props))
        self.table.setHorizontalHeaderLabels([_title(p) for p in props])
        self.table.setVerticalHeaderLabels([str(i + 1) for i in range(len(self.spec))])
        for step in range(len(self.spec)):
            for column, prop in enumerate(props):
                self.table.setCellWidget(step, column, self._cell_editor(step, prop))
        self.table.resizeRowsToContents()
        if 0 <= current < len(self.spec):
            self.table.selectRow(current)
        self._updating = False
        self._show()

    def _cell_editor(self, step: int, prop: str) -> QWidget:
        """The control of one cell, writing to the model as it changes."""
        value = self.spec.value(step, prop)
        if prop == "color":
            picker = ColorPickerButton(self.table)
            picker.set_color(str(value))
            picker.colorChanged.connect(lambda colour, s=step: self._set(s, "color", colour))
            return picker
        if prop == "linestyle":
            combo = LineStyleCombo(self.table)
            combo.set_current_linestyle(str(value))
            combo.activated.connect(lambda _i, s=step, c=combo: self._set(s, "linestyle", c.current_linestyle()))
            return combo
        if prop == "marker":
            marker = MarkerStyleCombo(self.table)
            marker.set_current_marker(str(value))
            marker.activated.connect(lambda _i, s=step, c=marker: self._set(s, "marker", c.current_marker()))
            return marker
        if prop in _RANGES:
            spin = QDoubleSpinBox(self.table)
            low, high, step_size = _RANGES[prop]
            spin.setRange(low, high)
            spin.setSingleStep(step_size)
            spin.setDecimals(2)
            try:
                spin.setValue(float(value))  # pyright: ignore[reportArgumentType]
            except (TypeError, ValueError):
                spin.setValue(low)
            spin.valueChanged.connect(lambda number, s=step, p=prop: self._set(s, p, number))
            return spin
        line = QLineEdit(repr(value) if not isinstance(value, str) else value, self.table)
        line.editingFinished.connect(lambda s=step, p=prop, w=line: self._set(s, p, _other_value(w.text())))
        return line

    # --- changes --------------------------------------------------------------
    def _set(self, step: int, prop: str, value: object) -> None:
        if self._updating:
            return
        self.spec.set_value(step, prop, value)
        self.table.selectRow(step)
        self._show()

    def _selected(self) -> int:
        row = self.table.currentRow()
        return row if 0 <= row < len(self.spec) else len(self.spec) - 1

    def _add_step(self) -> None:
        at = self.spec.insert_step(self._selected() + 1 if self.table.currentRow() >= 0 else None)
        self._rebuild(at)

    def _remove_step(self) -> None:
        row = self._selected()
        self.spec.remove_step(row)
        self._rebuild(min(row, len(self.spec) - 1))

    def _move_step(self, by: int) -> None:
        row = self._selected()
        to = row + by
        if 0 <= to < len(self.spec):
            self.spec.move_step(row, to)
            self._rebuild(to)

    def _toggle_property(self) -> None:
        prop = str(self.property_combo.currentData())
        if prop in self.spec.columns:
            self.spec.remove_property(prop)
        else:
            self.spec.add_property(prop)
        self._rebuild()

    def _colours_from_colormap(self) -> None:
        self.spec.set_colors(colormap_colors(self.colormap_combo.current_colormap(), self.count_spin.value()))
        self._rebuild()

    def _colours_from_style(self) -> None:
        wanted = self.style_combo.currentData()
        for name, colours in _styles_with_colours():
            if name == wanted:
                self.spec.set_colors(list(colours))
                self._rebuild()
                return

    def _from_text(self, text: str) -> None:
        """Typed text: shown in the table when it parses; OK waits for one that does."""
        spec = CycleSpec.from_text(text) if parse_cycler_text(text) is not None else None
        if spec is None:
            self.message.setText(_("Not a cycle that can be read yet."))
            self._ok.setEnabled(False)
            return
        self.spec = spec
        self._rebuild()  # the text, being typed in, keeps its focus and is not rewritten under the cursor

    # --- showing --------------------------------------------------------------
    def _refresh_buttons(self) -> None:
        many = len(self.spec) > 1
        row = self.table.currentRow()
        self.remove_step_button.setEnabled(many)
        self.up_button.setEnabled(many and row > 0)
        self.down_button.setEnabled(many and 0 <= row < len(self.spec) - 1)
        prop = str(self.property_combo.currentData())
        present = prop in self.spec.columns
        self.property_button.setText(_("Remove column") if present else _("Add column"))
        self.property_button.setEnabled(not present or len(self.spec.columns) > 1)

    def _show(self) -> None:
        """The text, the message and the preview after a change."""
        error = self.spec.error()
        if not self.text.hasFocus():
            self.text.setText(self.spec.to_text())
            self.text.setCursorPosition(0)  # its start in view, where the colours are
        self.message.setText(_("Matplotlib cannot use this cycle: {error}").format(error=error) if error else "")
        self._ok.setEnabled(error is None)
        self._refresh_buttons()
        self._show_preview(error is None)

    def _show_preview(self, valid: bool) -> None:
        if not valid:
            self.preview.setPixmap(QPixmap())
            return
        scale = 2  # drawn at twice the size, sharp on a Retina display
        figure = Figure(figsize=(_PREVIEW_W / 72, _PREVIEW_H / 72), dpi=72 * scale)
        face = str(rcParams.get("axes.facecolor", "white"))
        figure.patch.set_facecolor("white" if face.lower() in ("", "none") else face)
        ax = figure.add_axes((0.02, 0.06, 0.96, 0.88))
        ax.set_axis_off()
        ax.set_prop_cycle(self.spec.to_cycler())
        n = len(self.spec)
        xs = [0, 1, 2, 3, 4]
        for i in range(n):
            # Each row a series a little above the one before, so that their order reads top to bottom.
            ax.plot(xs, [n - i + 0.25 * (j % 2) for j in xs])
        ax.set_ylim(0.5, n + 0.75)
        canvas = FigureCanvasAgg(figure)
        canvas.draw()
        buffer = canvas.buffer_rgba()
        height, width = buffer.shape[:2]
        pixmap = QPixmap.fromImage(QImage(bytes(buffer), width, height, QImage.Format.Format_RGBA8888))
        pixmap.setDevicePixelRatio(scale)
        self.preview.setPixmap(pixmap)
