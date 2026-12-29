"""Make the README's demo animation: import, a few striking charts, two analyses, a fit, export.

    python dev/manual/make_demo_gif.py        # writes app/docs/images/demo.gif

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

OUTPUT = ROOT / "app" / "docs" / "images" / "demo.gif"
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

    samples = ROOT / "user" / "Sample Files"
    path = scratch / "Demo.dhub"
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

    def show_figure(figure_id: int, table: str) -> None:
        window.refresh()
        window._reload_tabs(select_figure_id=figure_id)
        shots._show_page(window, "tables")
        window._table_panel.select_table(table)
        shots._lay_out_data_page(window)
        window._main_split.setSizes([480, SIZE[0] - 480])
        shots._settle(app, 20)
        shots._fit_chart(window)

    def import_file(name: str, caption: str = "") -> str:
        source = scratch / name
        shutil.copy(samples / name, source)
        dialog = ImportDataDialog(repo, parent=window)
        dialog.resize(1040, 640)
        _hidden(dialog)
        dialog.load_file(source)
        shots._settle(app, 20)
        if caption:
            shot(caption, 2400, dialog.grab())
        dialog._on_accept()
        dialog.close()
        window.refresh()
        return Path(name).stem

    def chart(table: str, kind: str, values: str, caption: str, title: str, **roles: str) -> int:
        figure_id = int(make_chart(repo, table, kind, values, title=title, roles=roles).figure_id)
        show_figure(figure_id, table)
        shot(caption, 1900)
        return figure_id

    def analysis(name: str, table: str, roles: dict, parameters: dict, caption: str, size=(1120, 700),
                 figure_id: int | None = None):
        """The analysis' own window with its results, as its first button leaves it; then OK. Returns the dialog's
        figures (or draws on *figure_id*)."""
        dialog, _name, _casting = _filled_dialog(repo, name, table, roles, parameters, "",
                                                 "same_axis" if figure_id else "new_figure", lambda: figure_id)
        if figure_id is not None:
            dialog.current_figure_id = figure_id
            dialog.source_chart_radio.setChecked(True)  # on the chart drawn: the curve goes on its axis
            dialog.series_selector.set_figure_id(figure_id, select_all_series=True)

        def wait() -> None:
            shots._settle(app, 3)
            while dialog.job_running:
                shots._settle(app, 1)
            shots._settle(app, 20)

        dialog.resize(*size)
        _hidden(dialog)
        if figure_id is not None:
            dialog.on_fit()
        else:
            dialog.preview()  # its Preview button: the report in the window
        wait()
        shot(caption, 3800, dialog.grab())
        dialog.ok()
        wait()
        figures = [int(f) for f in dialog.drawn_figure_ids()]
        dialog.close()
        _drop_scratch(repo, dialog)
        return figures

    penguins = import_file("penguins.csv", "1. Import CSV, Excel, JSON... - the types are recognised")

    # 2. Charts: a few of the 65 types, each made from the table in one step.
    chart(penguins, "Violin Plot", "body_mass_g", "", "Body mass by species", group="species")
    # The cover, first in the animation: a finished chart rather than an empty project.
    frames.pop()
    frames.insert(0, (_frame(window.grab(), "ChartLibre - free, open source data analysis"), 2200))
    chart(penguins, "Ridgeline Plot", "flipper_length_mm", "2. Charts: ridgelines...", "Flipper length by species",
          group="species")
    chart(penguins, "Joint Plot", "bill_depth_mm", "...joint distributions...", "Bill length and depth",
          x="bill_length_mm", group="species")
    surface = import_file("sample_3d_surface.xlsx")
    chart(surface, "Surface Plot (Scattered)", "y", "...3D surfaces...", "A surface",
          x="x", z="z")
    # Complex numbers (their pack): the plane z = x + iy as a table, the function drawn by the chart.
    import numpy as np
    import pandas as pd

    grid = np.linspace(-2.0, 2.0, 21)
    gx, gy = np.meshgrid(grid, grid)
    repo.import_dataframe(pd.DataFrame({"re_z": gx.ravel(), "im_z": gy.ravel()}), table_name="complex_plane")
    window.refresh()
    chart("complex_plane", "Domain Colouring", "im_z", "...complex functions: zeros and poles...",
          "f(z) = (z - 1)(z + i)² / (z³ + 2)", x="re_z")
    chart("complex_plane", "Riemann Surface", "im_z", "...Riemann surfaces - 65 types in all",
          "The Riemann surface of z^(1/2)", x="re_z")

    # 3. Analyses: a question answered in words, with its figures.
    figures = analysis("Are there differences?", penguins, {"response": ["body_mass_g"], "group": ["species"]}, {},
                       "3. Ask a question: the right test is chosen and answered in words")
    if figures:
        show_figure(figures[-1], penguins)
        shot("...with the figures that show it", 2200)
    figures = analysis("Principal Components", penguins,
                       {"response": ["bill_length_mm", "bill_depth_mm", "flipper_length_mm", "body_mass_g"],
                        "by": ["species"]}, {}, "Principal components, clustering, regression, DOE, SPC...")
    if figures:
        show_figure(figures[-1], penguins)
        shot("Every analysis draws its own charts", 2200)

    figures = analysis("Clustering", penguins, {"x": ["bill_length_mm"], "y": ["bill_depth_mm"]}, {"clusters": 3},
                       "Clustering: k-means, Ward, mixtures, DBSCAN...")
    if figures:
        show_figure(figures[-1], penguins)
        shot("...each cluster on its own chart", 2200)
    passengers = import_file("air_passengers.csv")
    figures = analysis("Time Series", passengers, {"response": ["passengers_thousands"], "time": ["date"]}, {},
                       "Time series: trend, season and a forecast")
    if figures:
        show_figure(figures[-1], passengers)
        shot("...with its prediction interval", 2200)

    # 4. Fit a model on a chart: the curve goes on its axis.
    temperature = import_file("global_temperature.csv")
    figure_id = int(make_chart(repo, temperature, "Scatter", "anomaly_c", x="year",
                               title="Global temperature anomaly since 1880").figure_id)
    analysis("Fit Curve", temperature, {"x": ["year"], "y": ["anomaly_c"]}, {"confidence_band": True},
             "4. Fit a model - your own formula, or one of the library", figure_id=figure_id)
    show_figure(figure_id, temperature)
    shot("The fitted curve and its confidence band", 2600)

    panel = window._tabs.currentWidget()
    menus = [(button, button.menu()) for button in panel.findChildren(QToolButton) if button.menu() is not None]
    for button, menu in menus:
        if any("report" in action.text().lower() for action in menu.actions()):
            _hidden(menu)
            shots._settle(app)
            corner = button.mapTo(window, QPoint(0, button.height()))
            corner.setX(min(corner.x(), SIZE[0] - menu.width() - 8))
            shot("5. Export the picture, the report or the data", 3000, menu.grab(), corner)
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
