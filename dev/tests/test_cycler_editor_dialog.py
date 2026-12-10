"""The cycler editor's window: the style's property cycle as a table (dev/plans/cycler_editor_plan.txt, step 3)."""
from __future__ import annotations

from matplotlib.colors import to_hex

from app.dialogs.cycler_editor_dialog import CyclerEditorDialog
from app.styles.prop_cycle import parse_cycler_text

JOURNAL = "cycler('color', ['000000', 'D55E00']) + cycler('linestyle', ['-', '--'])"


def _dialog(text: str = JOURNAL) -> CyclerEditorDialog:
    return CyclerEditorDialog(text)


def test_the_cycle_is_a_table_and_its_text(qapp) -> None:
    dialog = _dialog()
    try:
        assert (dialog.table.rowCount(), dialog.table.columnCount()) == (2, 2)
        assert dialog.table.horizontalHeaderItem(1).text() == "Line style"
        assert dialog.cycle_text() == JOURNAL
        assert dialog._ok.isEnabled()
        assert not dialog.preview.pixmap().isNull()
    finally:
        dialog.close()


def test_rows_added_moved_and_removed(qapp) -> None:
    dialog = _dialog()
    try:
        dialog.table.selectRow(1)
        dialog.add_step_button.click()
        assert dialog.table.rowCount() == 3 and dialog.table.currentRow() == 2
        assert dialog.spec.value(2, "linestyle") == "-."
        dialog.up_button.click()
        assert dialog.spec.value(1, "linestyle") == "-." and dialog.table.currentRow() == 1
        dialog.remove_step_button.click()
        assert [dialog.spec.value(i, "linestyle") for i in range(2)] == ["-", "--"]
        assert parse_cycler_text(dialog.cycle_text()) is not None
    finally:
        dialog.close()


def test_a_column_added_and_removed(qapp) -> None:
    dialog = _dialog()
    try:
        dialog.property_combo.setCurrentIndex(dialog.property_combo.findData("marker"))
        assert dialog.property_button.text() == "Add column"
        dialog.property_button.click()
        assert dialog.table.columnCount() == 3 and "marker" in dialog.cycle_text()
        assert dialog.property_button.text() == "Remove column"
        dialog.property_button.click()
        assert dialog.table.columnCount() == 2
    finally:
        dialog.close()


def test_a_cell_edited_writes_the_text(qapp) -> None:
    dialog = _dialog()
    try:
        dialog.table.cellWidget(1, 0).colorChanged.emit("1f77b4")
        assert "'1f77b4'" in dialog.cycle_text()
    finally:
        dialog.close()


def test_colours_from_a_colormap_and_from_a_style(qapp) -> None:
    dialog = _dialog()
    try:
        dialog.colormap_combo.set_current_colormap("viridis")
        dialog.count_spin.setValue(4)
        dialog._colours_from_colormap()
        assert dialog.table.rowCount() == 4
        assert to_hex(str(dialog.spec.value(0, "color"))) == "#440154"
        assert dialog.spec.columns["linestyle"] == ["-", "--", "-", "--"]
        assert dialog.style_combo.count() > 0
        dialog._colours_from_style()
        assert dialog.table.rowCount() == len(dialog.spec) >= 2
    finally:
        dialog.close()


def test_typed_text_fills_the_table_and_bad_text_holds_ok(qapp) -> None:
    dialog = _dialog()
    try:
        dialog.text.setText("cycler('color', ['red', 'blue', 'green'])")
        dialog.text.textEdited.emit(dialog.text.text())
        assert dialog.table.rowCount() == 3 and dialog.table.columnCount() == 1
        assert dialog._ok.isEnabled()
        dialog.text.textEdited.emit("cycler('color', ['red'")
        assert not dialog._ok.isEnabled() and dialog.message.text()
    finally:
        dialog.close()


def test_what_matplotlib_refuses_is_said(qapp) -> None:
    dialog = _dialog("cycler('linestyle', ['zigzag'])")
    try:
        assert not dialog._ok.isEnabled()
        assert dialog.message.text().startswith("Matplotlib cannot use this cycle")
    finally:
        dialog.close()


def test_empty_starts_from_the_current_cycle(qapp) -> None:
    dialog = _dialog("")
    try:
        assert dialog.table.rowCount() >= 1 and dialog._ok.isEnabled()
    finally:
        dialog.close()


def test_it_fits_a_1280_by_720_screen(qapp) -> None:
    dialog = _dialog("cycler('color', " + repr([f"{i:02x}0000" for i in range(12)]) + ")")
    try:
        dialog.property_combo.setCurrentIndex(dialog.property_combo.findData("marker"))
        dialog.property_button.click()
        hint = dialog.minimumSizeHint()
        assert hint.width() <= 1280 and hint.height() <= 720 - 40, hint
        dialog.show()
        qapp.processEvents()
        assert dialog.sizeHint().width() <= 1280 and dialog.sizeHint().height() <= 720 - 40, dialog.sizeHint()
    finally:
        dialog.close()
