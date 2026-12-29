"""Make the Chart builder's animation: columns selected in the Data page, roles pressed, the chart drawn as it goes.

    python dev/manual/make_builder_gif.py [frames folder]     # writes app/docs/images/chart_builder.gif

As make_demo_gif.py: the real application on a new project in a temporary folder, with a settings file of its
own, its windows rendered without being shown on screen. The builder is drawn beside the main window, where a
toolbox would float.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dev" / "manual"))

from PySide6.QtCore import QItemSelection, QItemSelectionModel, Qt
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication

import make_screenshots as shots  # sets the macOS look before the main window is imported
from make_demo_gif import _frame, _hidden
from app.utils import config

OUTPUT = ROOT / "app" / "docs" / "images" / "chart_builder.gif"
SIZE = (1320, 760)
MARGIN = 28  # of the desktop around the main window
TITLE = 28  # height of a title bar
OVERLAP = 40  # how far the builder floats over the main window's right edge
DROP = 70  # how far below the main window's top it floats
WIDTH = 1100  # of the GIF, in pixels


def _window_frame(painter: QPainter, x: float, y: float, content: QPixmap, title: str, lights: bool) -> None:
    """*content* as a window at (x, y): a soft shadow, rounded corners, a title bar with *title* (and the three
    lights of a main window; a toolbox has none)."""
    size = content.deviceIndependentSize()
    width, height = size.width(), size.height() + TITLE
    painter.setPen(Qt.PenStyle.NoPen)
    for spread in range(14, 0, -1):  # the shadow: rounded rectangles, wider and fainter
        painter.setBrush(QColor(0, 0, 0, 7))
        painter.drawRoundedRect(QRectF(x - spread, y - spread + 8, width + 2 * spread, height + 2 * spread),
                                12 + spread, 12 + spread)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(x, y, width, height), 11, 11)
    painter.save()
    painter.setClipPath(shape)
    painter.fillRect(QRectF(x, y, width, TITLE), QColor("#ececec"))
    painter.drawPixmap(int(x), int(y + TITLE), content)
    painter.restore()
    painter.setPen(QColor(0, 0, 0, 40))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(shape)
    if lights:
        for index, colour in enumerate(("#ff5f57", "#febc2e", "#28c840")):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colour))
            painter.drawEllipse(QRectF(x + 14 + index * 20, y + TITLE / 2 - 6, 12, 12))
    font = QFont(painter.font())
    font.setPixelSize(13)
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor("#4a4a4a"))
    painter.drawText(QRectF(x, y, width, TITLE), Qt.AlignmentFlag.AlignCenter, title)


def _desktop(main_picture: QPixmap, tool: QPixmap) -> QPixmap:
    """The main window on a desktop, the builder floating over its right edge as a toolbox."""
    ratio = main_picture.devicePixelRatio()
    tool_size = tool.deviceIndependentSize()
    tool_x = MARGIN + SIZE[0] - OVERLAP
    width = tool_x + tool_size.width() + MARGIN
    height = MARGIN + max(SIZE[1] + TITLE, DROP + tool_size.height() + TITLE) + MARGIN
    canvas = QPixmap(int(width * ratio), int(height * ratio))
    canvas.setDevicePixelRatio(ratio)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    background = QLinearGradient(0, 0, width, height)
    background.setColorAt(0, QColor("#c3d3e8"))
    background.setColorAt(1, QColor("#e3d9ec"))
    painter.fillRect(QRectF(0, 0, width, height), background)
    _window_frame(painter, MARGIN, MARGIN, main_picture, "ChartLibre - Demo.dhub", True)
    _window_frame(painter, tool_x, MARGIN + DROP, tool, "Chart builder", False)
    painter.end()
    return canvas


def main() -> int:
    from PIL import Image

    app = QApplication(sys.argv)
    scratch = Path(tempfile.mkdtemp(prefix="chartlibre-gif-"))
    settings = scratch / "user.json"
    settings.write_text(json.dumps({"language": "en", "app_appearance": "light", "packs_asked": True}))
    config.USER_CONFIG_PATH = settings

    from app.utils.i18n import set_language

    set_language("en")
    shots.style.ensure_icon_theme()
    shots.style.apply_platform_style(app, preference="macos_native")

    from app.data.sqlite_repo import SqliteRepo
    from app.dialogs.chart_builder_window import ChartBuilderWindow
    from app.dialogs.import_data_dialog import ImportDataDialog

    path = scratch / "Demo.dhub"
    SqliteRepo.create_empty(path)
    repo = SqliteRepo(db_path=path)
    window = shots.main_window_module.MainWindow(repo=repo, db_path=path)
    window.resize(*SIZE)
    _hidden(window)
    shots._hide_in_window_menu_bar(window)

    source = scratch / "penguins.csv"
    shutil.copy(ROOT / "user" / "Sample Files" / "penguins.csv", source)
    dialog = ImportDataDialog(repo, parent=window)
    _hidden(dialog)
    dialog.load_file(source)
    shots._settle(app, 20)
    dialog._on_accept()
    dialog.close()
    window.refresh()
    table = "penguins"
    shots._show_page(window, "tables")
    window._table_panel.select_table(table)
    shots._lay_out_data_page(window)
    window._main_split.setSizes([470, SIZE[0] - 470])
    shots._settle(app, 20)

    builder = ChartBuilderWindow(repo, table=table, columns=[], parent=window,
                                 selected_axis=window._chart_builder_selected_axis,
                                 profile_of=window._chart_builder_profile)
    window._preview.columns_selected.connect(builder.set_selection)
    builder.chart_changed.connect(window._on_chart_builder_changed)
    window._chart_builder = builder
    window._reload_tabs(select_figure_id=builder.figure_id)
    _hidden(builder)
    frames: list[tuple[QPixmap, int]] = []

    def select(*columns: str) -> None:
        view = window._preview.view
        model = view.model()
        names = [model.column_name(i) for i in range(model.columnCount())]
        selection = QItemSelection()
        for name in columns:
            index = names.index(name)
            selection.select(model.index(0, index), model.index(model.rowCount() - 1, index))
        view.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        shots._settle(app, 5)

    def shot(caption: str, milliseconds: int) -> None:
        if builder._timer.isActive():
            builder._timer.stop()
            builder._redraw()
        shots._settle(app, 20)
        shots._fit_chart(window)
        shots._settle(app)
        shots._quieten_status_bar(window)
        canvas = _desktop(window.grab(), builder.grab())
        frames.append((_frame(canvas, caption), milliseconds))

    shot("Chart builder: a chart made one role at a time", 2200)
    select("bill_length_mm")
    shot("Select a column in the table...", 1800)
    builder.press_role("x")
    shot("...press x: a sketch until the roles are there", 2200)
    select("bill_depth_mm")
    builder.press_role("y")
    shot("Another column, press y: the scatter plot", 2200)
    select("species")
    builder.press_role("color")
    shot("species on color", 2200)
    builder.add_axis()
    builder._side.setCurrentIndex(builder._side.findData("right"))
    builder.select_chart_type("Violin Plot")
    select("body_mass_g")
    builder.press_role("value")
    shot("Add axis: a violin plot beside it...", 2000)
    select("species")
    builder.press_role("group")
    shot("OK keeps it - one Undo takes it all back", 3000)
    builder._on_ok()

    images = []
    for index, (pixmap, _ms) in enumerate(frames):
        png = scratch / f"frame{index}.png"
        pixmap.save(str(png))
        if len(sys.argv) > 1:
            shutil.copy(png, Path(sys.argv[1]) / png.name)
        image = Image.open(png).convert("RGB")
        image = image.resize((WIDTH, round(image.height * WIDTH / image.width)), Image.Resampling.LANCZOS)
        images.append(image.quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(OUTPUT, save_all=True, append_images=images[1:], duration=[ms for _p, ms in frames],
                   loop=0, optimize=True)
    print(f"wrote {OUTPUT.relative_to(ROOT)}: {len(images)} frames, {OUTPUT.stat().st_size / 1e6:.2f} MB")
    window.close()
    repo.close()
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
