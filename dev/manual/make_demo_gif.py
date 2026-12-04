"""Make the README's demo animation: import, plot, fit, export, on the global temperature record.

    python dev/manual/make_demo_gif.py        # writes docs/images/demo.gif

The real application, driven through its own entry points on a new project in a temporary folder, with a
settings file of its own; its windows are rendered without being shown on screen. Pillow joins the frames.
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

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QToolButton, QWidget

import make_screenshots as shots  # sets the macOS look before the main window is imported
from app.utils import config

OUTPUT = ROOT / "docs" / "images" / "demo.gif"
SIZE = (1280, 800)
WIDTH = 1100  # of the GIF, in pixels


def _hidden(widget: QWidget) -> QWidget:
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    widget.show()
    return widget


def _frame(base: QPixmap, caption: str, over: QPixmap | None = None, at: QPoint | None = None) -> QPixmap:
    """*base* with a caption along the bottom and, for a dialog or a menu, *over* on top of it, dimmed behind."""
    picture = QPixmap(base)
    ratio = picture.devicePixelRatio()
    width, height = picture.width() / ratio, picture.height() / ratio
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if over is not None:
        painter.fillRect(0, 0, int(width), int(height), QColor(0, 0, 0, 90))
        size = over.deviceIndependentSize()
        where = at or QPoint(int((width - size.width()) / 2), int((height - size.height()) / 2))
        painter.drawPixmap(where, over)
    font = QFont(painter.font())
    font.setPixelSize(24)
    font.setBold(True)
    painter.setFont(font)
    text_width = painter.fontMetrics().horizontalAdvance(caption) + 48
    left, top = int((width - text_width) / 2), int(height - 76)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(20, 24, 32, 230))
    painter.drawRoundedRect(left, top, text_width, 50, 12, 12)
    painter.setPen(QColor("white"))
    painter.drawText(left, top, text_width, 50, Qt.AlignmentFlag.AlignCenter, caption)
    painter.end()
    return picture


def main() -> int:
    from PIL import Image

    app = QApplication(sys.argv)
    scratch = Path(tempfile.mkdtemp(prefix="chartlibre-gif-"))
    settings = scratch / "user.json"
    settings.write_text(json.dumps({"language": "en", "app_appearance": "light", "packs_asked": True}))
    config.USER_CONFIG_PATH = settings  # nothing of this computer's settings or recent files shows

    from app.utils.i18n import set_language

    set_language("en")
    shots.style.ensure_icon_theme()
    shots.style.apply_platform_style(app, preference="macos_native")

    from app.analysis_api import _drop_scratch, _filled_dialog, make_chart
    from app.data.sqlite_repo import SqliteRepo
    from app.dialogs.import_data_dialog import ImportDataDialog

    source = scratch / "global_temperature.csv"
    shutil.copy(ROOT / "dev" / "demo" / "sample data" / "global_temperature.csv", source)
    path = scratch / "Climate.dhub"
    SqliteRepo.create_empty(path)
    repo = SqliteRepo(db_path=path)
    window = shots.main_window_module.MainWindow(repo=repo, db_path=path)
    window.resize(*SIZE)
    _hidden(window)
    shots._hide_in_window_menu_bar(window)
    frames: list[tuple[QPixmap, int]] = []

    def shot(caption: str, milliseconds: int, over: QPixmap | None = None, at: QPoint | None = None) -> None:
        shots._settle(app)
        shots._quieten_status_bar(window)
        frames.append((_frame(window.grab(), caption, over, at), milliseconds))

    def show_figure(figure_id: int) -> None:
        window.refresh()
        window._reload_tabs(select_figure_id=figure_id)
        shots._show_page(window, "tables")
        window._table_panel.select_table("global_temperature")
        shots._lay_out_data_page(window)
        window._main_split.setSizes([560, SIZE[0] - 560])
        shots._settle(app, 20)
        shots._fit_chart(window)

    shots._show_page(window, "tables")
    shots._lay_out_data_page(window)
    shot("ChartLibre - a new, empty project", 1400)

    dialog = ImportDataDialog(repo, parent=window)
    dialog.resize(1040, 640)
    _hidden(dialog)
    dialog.load_file(source)
    shots._settle(app, 20)
    shot("1. Import a file", 2600, dialog.grab())
    dialog._on_accept()
    dialog.close()
    window.refresh()
    window._table_panel.select_table("global_temperature")
    shots._lay_out_data_page(window)
    shot("The table is in the project", 1800)

    chart = make_chart(repo, "global_temperature", "Scatter", "anomaly_c", x="year",
                       title="Global temperature anomaly since 1880")
    figure_id = int(chart.figure_id)
    show_figure(figure_id)
    shot("2. Plot two columns", 2600)

    # The Fit Curve window itself, as its Fit button and then OK work it: its window is in the pictures.
    fit, _name, _casting = _filled_dialog(repo, "Fit Curve", "global_temperature", {"x": ["year"], "y": ["anomaly_c"]},
                                          {"confidence_band": True}, "", "same_axis", lambda: figure_id)
    fit.current_figure_id = figure_id
    fit.source_chart_radio.setChecked(True)  # on the chart just drawn: the curve goes on its axis
    fit.series_selector.set_figure_id(figure_id, select_all_series=True)

    def wait() -> None:
        shots._settle(app, 3)
        while fit.job_running:
            shots._settle(app, 1)
        shots._settle(app, 20)

    fit.resize(1120, 700)
    _hidden(fit)
    fit.on_fit()
    wait()
    shot("3. Fit a model", 3200, fit.grab())
    fit.ok()
    wait()
    fit.close()
    _drop_scratch(repo, fit)
    show_figure(figure_id)
    shot("The fitted curve and its confidence band", 3000)

    panel = window._tabs.currentWidget()
    menus = [(button, button.menu()) for button in panel.findChildren(QToolButton) if button.menu() is not None]
    for button, menu in menus:
        if any("report" in action.text().lower() for action in menu.actions()):
            _hidden(menu)
            shots._settle(app)
            corner = button.mapTo(window, QPoint(0, button.height()))
            corner.setX(min(corner.x(), SIZE[0] - menu.width() - 8))
            shot("4. Export the picture, the report or the data", 3200, menu.grab(), corner)
            menu.close()
            break
    else:
        print("no export menu found:", [[a.text() for a in m.actions()] for _b, m in menus])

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
