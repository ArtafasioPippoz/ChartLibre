"""Linux: the macOS sheet in Ubuntu's colours with Ubuntu's controls, and no sheet of its own to keep."""
from __future__ import annotations

import platform

import pytest
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from app.styles import themes, widgets


@pytest.fixture
def on_linux(qapp: QApplication, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    yield qapp
    monkeypatch.undo()
    themes.apply_platform_style(qapp)


@pytest.mark.parametrize("appearance", ["light", "dark"])
def test_linux_wears_the_macos_sheet_in_yaru_colours(on_linux: QApplication, appearance: str) -> None:
    style = themes.apply_platform_style(on_linux, "automatic", appearance)
    assert style.qss_file is not None and style.qss_file.name == "macos_native.qss"
    assert on_linux.palette().color(QPalette.ColorRole.Highlight).name() == "#e95420"
    sheet = on_linux.styleSheet()
    assert "#C7162B" in sheet and "#FF3B30" not in sheet  # Yaru's red, not AppKit's
    assert "47, 111, 228" not in sheet  # no blue left
    # The plain button's face comes before the coloured ones, which keep winning on hover.
    assert sheet.index("QPushButton:hover") < sheet.index('QPushButton[destructive="true"] {')
    assert widgets.field_label("Name:") == "Name"  # GNOME writes no colon
    assert "@" not in sheet.replace("@media", "")  # every token and image of GNOME's controls resolved
    assert "#26a33e" in sheet  # the button that does the job: Ubuntu's green
    assert "border-bottom: 3px solid palette(highlight)" in sheet  # square tabs, the chosen one underlined
    from app.styles import icons

    assert icons.monochrome_icons()  # sidebars: one ink, no coloured tiles


def test_macos_keeps_its_blue(qapp: QApplication) -> None:
    themes.apply_platform_style(qapp, "macos_native", "light")
    assert qapp.palette().color(QPalette.ColorRole.Highlight).name() == "#2f6fe4"
    from app.styles import icons

    assert not icons.monochrome_icons()  # the Mac's sidebars keep their coloured tiles
    themes.apply_platform_style(qapp)




def test_the_linux_style_is_offered_everywhere_and_once_on_linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    offered = dict(themes.available_app_styles())
    assert offered["linux"] == "Linux" and offered["macos_native"] == "macOS"
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    offered = dict(themes.available_app_styles())
    assert offered["linux"] == "Linux" and "macos_native" not in offered


def test_the_linux_style_on_a_mac_keeps_ubuntu_controls(qapp: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    themes.apply_platform_style(qapp, "linux", "light")
    try:
        assert qapp.palette().color(QPalette.ColorRole.Highlight).name() == "#e95420"
        assert "spin_plus" in qapp.styleSheet() or "QAbstractSpinBox::up-arrow" in qapp.styleSheet()
        assert "QCheckBox::indicator" in qapp.styleSheet()  # not left to Cocoa
    finally:
        monkeypatch.undo()
        themes.apply_platform_style(qapp)
