"""One window on macOS, Windows and Linux: the same parts in the same places, each system's own controls on them."""
from __future__ import annotations

import pandas as pd
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QSize
from PySide6.QtGui import QIcon, QPixmap

import app.main_window.main_window as main_window_module
import app.main_window.menus as menus_module
from app.data.sqlite_repo import SqliteRepo
from app.styles import icons, themes

#: IS_MACOS, IS_WINDOWS, the style.
SYSTEMS = {"macos": (True, False, "macos_native"), "windows": (False, True, "fluent_win11"),
           "linux": (False, False, "linux")}


@pytest.fixture(params=list(SYSTEMS))
def window(qapp, tmp_path, monkeypatch, request):
    macos, windows, sheet = SYSTEMS[request.param]
    monkeypatch.setattr(main_window_module, "IS_MACOS", macos)
    monkeypatch.setattr(menus_module, "IS_MACOS", macos)
    monkeypatch.setattr(main_window_module, "IS_WINDOWS", windows)
    themes.apply_platform_style(qapp, sheet)
    repo = SqliteRepo(db_path=tmp_path / "p.dhub")
    repo.import_dataframe(pd.DataFrame({"x": [1, 2], "y": [3, 4]}), table_name="t", normalize_columns=False)
    built = main_window_module.MainWindow(repo=repo, db_path=repo.db_path)
    built.show()
    qapp.processEvents()
    built.resize(1500, 720)
    built._set_side_hidden(False)
    built._select_navigation("tables")
    qapp.processEvents()
    yield built
    built.close()
    built.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)  # or every later sheet repaints it too
    repo.close()
    themes.apply_platform_style(qapp)


def test_chart_properties_are_at_the_right_of_the_chart(window, qapp) -> None:
    window.set_inspector_shown(True)
    qapp.processEvents()
    assert window._main_split.indexOf(window._inspector_host) == 2
    assert window._properties_control.isVisible()


def test_a_table_is_edited_where_it_is(window, qapp) -> None:
    window._table_panel.select_table("t")
    window._edit_table_in_place("t")
    qapp.processEvents()
    assert window._preview.editing and window._table_editor.isVisible() and not window._table_bar.isVisible()
    window._table_editor.keep()
    qapp.processEvents()


def test_the_sidebar_button_hides_the_left_side_and_stays_in_reach(window, qapp) -> None:
    button = window._custom_title_bar.sidebar_button
    button.click()
    qapp.processEvents()
    assert window._left_panel.isHidden() and button.isVisible()
    assert window._custom_title_bar.search_button.isVisible()
    button.click()
    qapp.processEvents()
    assert window._left_panel.isVisible() and button.isVisible()


def test_settings_are_in_reach(window) -> None:
    row = window._left_panel.button("settings")
    assert (row is None) == main_window_module.IS_MACOS  # there they are in the application's menu


def test_a_sidebar_icon_has_two_inks(qapp) -> None:
    """The glyph and its white twin were painted on one pixmap when it already had the icon's size: both white."""
    source = QPixmap(40, 40)
    source.setDevicePixelRatio(1)
    source.fill("red")
    icon = icons.mono_icon(QIcon(source), 20)
    ink, white = (icon.pixmap(QSize(20, 20), QIcon.Mode.Normal, state).toImage().pixelColor(5, 5).name()
                  for state in (QIcon.State.Off, QIcon.State.On))
    assert ink == icons._symbol_tint() and white == "#ffffff"
