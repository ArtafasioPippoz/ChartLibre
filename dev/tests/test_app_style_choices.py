"""Settings: the app styles offered, and the default chart style's grouping."""
from __future__ import annotations

from app.dialogs.settings_dialog import _mpl_style_choices
from app.styles.style import (
    APP_STYLE_AUTOMATIC,
    APP_STYLE_QSS,
    available_app_styles,
    resolve_app_style,
)
from app.utils.config import MPLSTYLES_DIR


def test_only_automatic_and_the_shipped_sheets_are_offered() -> None:
    keys = [key for key, _label in available_app_styles()]
    assert keys[0] == APP_STYLE_AUTOMATIC
    assert set(keys[1:]) <= set(APP_STYLE_QSS) and "linux" in keys
    assert not any(key.startswith(("qt:", "file:")) for key in keys)
    assert "ubuntu_native" not in keys  # Linux wears the macOS sheet in Ubuntu's colours, no sheet of its own


def test_a_stored_qt_style_or_file_reads_as_automatic() -> None:
    assert resolve_app_style("qt:Fusion") == APP_STYLE_AUTOMATIC
    assert resolve_app_style("file:/somewhere/mine.qss") == APP_STYLE_AUTOMATIC
    assert resolve_app_style("ubuntu_native") == APP_STYLE_AUTOMATIC  # the old Ubuntu sheet: Linux's own now


def test_the_default_chart_style_is_grouped_by_folder() -> None:
    choices = _mpl_style_choices()
    assert choices[0] == ("ChartLibreDefault", "ChartLibreDefault")
    assert choices[1] == ("", "Matplotlib default")
    assert choices[2] is None
    values = [choice[0] for choice in choices if choice is not None]
    # Whatever the folders' case: the settings sort them by their lower-case name, and a disk that ignores
    # case can hold "Journals" where the repository says "journals".
    apps = [value for value in values if value.lower().startswith("apps/")]
    journals = [value for value in values if value.lower().startswith("journals/")]
    assert apps and journals and values.index(apps[0]) < values.index(journals[0])
    assert choices[choices.index(None, 3)] is None  # a separator between Apps and Journals
    on_disk = {p.relative_to(MPLSTYLES_DIR).with_suffix("").as_posix() for p in MPLSTYLES_DIR.rglob("*.mplstyle")}
    assert set(values) - {""} == on_disk  # nothing lost, nothing invented


def test_light_or_dark_is_a_choice_of_its_own_and_the_old_dark_style_reads_as_dark(monkeypatch) -> None:
    from app.styles import themes

    assert "dark" not in APP_STYLE_QSS  # no longer a style: a theme, for every style
    stored = {"app_style": "dark"}
    monkeypatch.setattr(themes, "get_value", lambda key, default=None: stored.get(key, default))
    assert themes.resolve_app_appearance() == "dark"
    assert resolve_app_style() == APP_STYLE_AUTOMATIC  # on this desktop's own sheet
    stored["app_appearance"] = "system"
    assert themes.resolve_app_appearance() == "system"
    assert themes.resolve_app_appearance("nonsense") == "light"


def test_the_dark_palette_has_a_readable_mid() -> None:
    from PySide6.QtGui import QColor, QPalette

    from app.styles.palettes import DARK

    mid = DARK.qpalette().color(QPalette.ColorRole.Mid)
    assert mid.lightness() - QColor(DARK.window).lightness() > 100  # captions and tab names read on the dark
