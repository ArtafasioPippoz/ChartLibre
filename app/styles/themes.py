"""Application styles: the QSS themes, their palettes, and applying one."""
from __future__ import annotations

import platform
import re
from pathlib import Path

from PySide6 import QtWidgets
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from app.utils.logger import applogger
from app.styles.palettes import themed_qss
from app.styles import icons as _icons
from app.styles.icons import _substitute_qss_symbols, substitute_ui_font
from app.styles.metrics import _STYLES_DIR, PlatformStyle
from app.utils.config import get_value


# Styles
# ----------------------------------------------------------------------
def _load_qss(name: str) -> tuple[str | None, Path | None]:
    """Load a QSS file by name from the app styles directory."""
    return _read_qss_path(_STYLES_DIR / name)


def _read_qss_path(path: Path) -> tuple[str | None, Path | None]:
    """Load a QSS file by path, from anywhere on disk.

    A sheet that has gone missing or cannot be read leaves the application
    on no sheet at all rather than raising, which is the same answer
    :func:`_load_qss` has always given.
    """
    if not path.exists():
        applogger.warning("QSS not found: %s", path)
        return None, None

    try:
        return path.read_text(encoding="utf-8"), path
    except (OSError, UnicodeDecodeError):
        applogger.exception("Failed to read QSS: %s", path)
        return None, None


#: What the user can choose between, and what each choice does.
#:
#: A *theme* is one of this application's stylesheets (the .qss files in
#: app/styles) plus a palette; "Automatic" picks the one for this desktop.
APP_STYLE_AUTOMATIC: str = "automatic"

#: theme key -> (stylesheet file, palette key). Light or dark is a choice of its own, for every sheet
#: (CONFIG_APP_APPEARANCE): the sheets carry no opaque surface colours worth speaking of, so a dark copy of each
#: would differ from it only in tokens.
APP_STYLE_QSS: dict[str, tuple[str, str]] = {
    "fluent_win11": ("fluent_win11.qss", "light"),
    "macos_native": ("macos_native.qss", "light"),
    # The macOS sheet with GNOME's controls in Ubuntu's colours (_yaru_sheet): Linux's own, and to be tried anywhere.
    "linux": ("macos_native.qss", "light"),
}

# Any other sheet dropped into app/styles/ is a theme too, on the light
# palette: the Settings dropdown lists the .qss files shipped here and
# "Automatic", nothing else.
_NAMED_SHEETS = {name for name, _palette in APP_STYLE_QSS.values()}
for _sheet in sorted(_STYLES_DIR.glob("*.qss")):
    if _sheet.name not in _NAMED_SHEETS:
        APP_STYLE_QSS[_sheet.stem] = (_sheet.name, "light")

CONFIG_APP_STYLE: str = "app_style"

#: Labels for the themes; a sheet without one is shown by its file name.
APP_STYLE_LABELS: dict[str, str] = {
    APP_STYLE_AUTOMATIC: "Automatic",
    "fluent_win11": "Windows 11",
    "macos_native": "macOS",
    "linux": "Linux",
}
for _key in APP_STYLE_QSS:
    APP_STYLE_LABELS.setdefault(_key, _key.replace("_", " ").title())


def available_app_styles() -> list[tuple[str, str]]:
    """Return every selectable style as (stored key, label to show):
    Automatic, then each stylesheet shipped in app/styles."""
    # On Linux the macOS sheet is the Linux style whatever it is called: one entry there, not two of the same look.
    linux = _is_linux_desktop(platform.system().lower())
    return [(key, label) for key, label in APP_STYLE_LABELS.items() if not (linux and key == "macos_native")]


def _automatic_qss_name() -> str | None:
    """Return the stylesheet this desktop would pick for itself."""
    system = platform.system().lower()
    if system.startswith("win"):
        return "fluent_win11.qss"
    # Linux too: the macOS sheet, in Ubuntu's colours (_yaru_sheet).
    return "macos_native.qss"


def _is_linux_desktop(system: str) -> bool:
    """Neither macOS nor Windows: Linux and the other free desktops, which wear Ubuntu's colours."""
    return system != "darwin" and not system.startswith("win")


#: The macOS sheet's red, AppKit's systemRed and its hover and pressed shades -> Yaru's red and its shades.
_YARU_REDS = {"#FF3B30": "#C7162B", "#E0342A": "#B31427", "#C52E25": "#9E1222"}

#: Ubuntu's own controls (Yaru's, as GTK draws them) where the macOS sheet leaves them to Cocoa or draws them as
#: macOS does: a light face with a thin warm edge and small corners; fields white with the same edge, the accent's
#: when typing; minus and plus in cells of their own; a filled triangle on a pop-up; tabs square, the chosen one
#: underlined in the accent; sidebars with the chosen row the accent from edge to edge; the button that does the
#: job green. Two parts, because a later rule of the same weight wins: the plain push button goes right after the
#: sheet's own plain-button rule, so the coloured, icon-only and guided buttons further down keep beating it,
#: hover included; the rest goes at the end, over the sheet's macOS fields, pop-up buttons, tabs and sidebars.
_UBUNTU_BUTTONS = """
QPushButton {
  background: palette(button);
  color: palette(button-text);
  border: 1px solid @EDGE@;
  border-radius: 4px;
  padding: 4px 12px;
  min-height: 18px;
  font-weight: normal;
}
QPushButton:hover {
  background: @FACE_HOVER@;
}
QPushButton:pressed, QPushButton:checked {
  background: @FACE_PRESSED@;
}
QPushButton:disabled {
  color: palette(mid);
  border-color: rgba(@SHADOW_RGB@, 0.10);
}
QPushButton:flat {
  background: transparent;
  border-color: transparent;
}
QPushButton:flat:hover {
  background: rgba(@SHADOW_RGB@, 0.06);
}
"""

_UBUNTU_CONTROLS = """
QPushButton[primary="true"], QPushButton[accent="true"], QPushButton#primaryDialogButton {
  background: @SUGGESTED@;
  color: #ffffff;
  border: 1px solid @SUGGESTED_PRESSED@;
  border-radius: 4px;
  font-weight: normal;
}
QPushButton[primary="true"]:hover, QPushButton[accent="true"]:hover, QPushButton#primaryDialogButton:hover {
  background: @SUGGESTED_HOVER@;
}
QPushButton[primary="true"]:pressed, QPushButton[accent="true"]:pressed,
QPushButton#primaryDialogButton:pressed {
  background: @SUGGESTED_PRESSED@;
}
QPushButton[primary="true"]:disabled, QPushButton[accent="true"]:disabled,
QPushButton#primaryDialogButton:disabled {
  background: rgba(@SHADOW_RGB@, 0.08);
  color: palette(mid);
  border-color: rgba(@SHADOW_RGB@, 0.10);
}
QPushButton[destructive="true"] {
  border-radius: 4px;
  font-weight: normal;
}
QLineEdit, QAbstractSpinBox, QComboBox:editable {
  background: palette(base);
  color: palette(text);
  border: 1px solid @EDGE@;
  border-radius: 4px;
  padding: 3px 6px;
  min-height: 20px;
}
QLineEdit:focus, QAbstractSpinBox:focus, QComboBox:editable:focus {
  border: 1px solid palette(highlight);
}
QLineEdit:disabled, QAbstractSpinBox:disabled {
  background: palette(window);
  color: palette(mid);
}
QAbstractSpinBox {
  padding-right: 66px;
}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
  background: transparent;
  border: none;
  border-left: 1px solid @EDGE@;
  border-radius: 0px;
  width: 32px;
  height: 22px;
  subcontrol-origin: border;
  subcontrol-position: center right;
  top: 0px;
  bottom: 0px;
}
QAbstractSpinBox::up-button {
  right: 1px;
}
QAbstractSpinBox::down-button {
  right: 34px;
}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {
  background: rgba(@SHADOW_RGB@, 0.06);
}
QAbstractSpinBox::up-button:pressed, QAbstractSpinBox::down-button:pressed {
  background: rgba(@SHADOW_RGB@, 0.14);
}
QAbstractSpinBox::up-arrow, QAbstractSpinBox::down-arrow {
  width: 10px;
  height: 10px;
  top: 0px;
  bottom: 0px;
}
QAbstractSpinBox::up-arrow {
  image: url(@ICON:spin_plus@);
}
QAbstractSpinBox::down-arrow {
  image: url(@ICON:spin_minus@);
}
QComboBox {
  background: palette(button);
  color: palette(button-text);
  border: 1px solid @EDGE@;
  border-radius: 4px;
  padding: 3px 28px 3px 8px;
  min-height: 20px;
}
QComboBox:hover {
  background: @FACE_HOVER@;
}
QComboBox:on {
  background: @FACE_PRESSED@;
}
QComboBox:disabled {
  color: palette(mid);
  border-color: rgba(@SHADOW_RGB@, 0.10);
}
QComboBox::drop-down {
  background: transparent;
  border: none;
  width: 24px;
  subcontrol-origin: padding;
  subcontrol-position: center right;
  right: 2px;
}
QComboBox::down-arrow {
  width: 9px;
  height: 9px;
  image: url(@ICON:combo_triangle@);
}
QComboBox QAbstractItemView::item:hover, QComboBox QAbstractItemView::item:selected {
  background: palette(highlight);
  color: palette(highlighted-text);
}
QWidget#inspectorSectionBody QLineEdit,
QWidget#inspectorSectionBody QSpinBox,
QWidget#inspectorSectionBody QDoubleSpinBox,
QWidget#inspectorSectionBody QComboBox,
QWidget#inspectorSectionBody QPlainTextEdit {
  border: 1px solid @EDGE@;
  border-radius: 4px;
  padding: 2px 6px;
}
QWidget#inspectorSectionBody QSpinBox,
QWidget#inspectorSectionBody QDoubleSpinBox {
  padding-right: 66px;
}
QWidget#inspectorSectionBody QComboBox {
  padding: 2px 28px 2px 8px;
}
QWidget#inspectorSectionBody QLineEdit:focus,
QWidget#inspectorSectionBody QSpinBox:focus,
QWidget#inspectorSectionBody QDoubleSpinBox:focus,
QWidget#inspectorSectionBody QPlainTextEdit:focus {
  border: 1px solid palette(highlight);
}
QWidget#inspectorSectionBody QComboBox:focus {
  border: 1px solid @EDGE@;
}
QCheckBox::indicator, QRadioButton::indicator {
  width: 14px;
  height: 14px;
  background: @FACE@;
  border: 1px solid @EDGE@;
}
QCheckBox::indicator {
  border-radius: 3px;
}
QRadioButton::indicator {
  border-radius: 8px;
}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {
  border-color: @EDGE_HOVER@;
}
QCheckBox::indicator:checked, QCheckBox::indicator:indeterminate {
  background: palette(highlight);
  border-color: palette(highlight);
  image: url(@ICON:checkbox_tick@);
}
QRadioButton::indicator:checked {
  background: qradialgradient(cx: 0.5, cy: 0.5, radius: 0.5, fx: 0.5, fy: 0.5,
    stop: 0 rgb(@ACCENT_RGB@), stop: 0.42 rgb(@ACCENT_RGB@), stop: 0.5 @FACE@, stop: 1 @FACE@);
}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {
  background: palette(window);
  border-color: rgba(@SHADOW_RGB@, 0.12);
}
QCheckBox::indicator:checked:disabled {
  background: rgba(@SHADOW_RGB@, 0.25);
}
QTabWidget::pane {
  border: none;
  border-top: 1px solid @EDGE@;
  top: -1px;
}
QTabBar {
  background: transparent;
  border: none;
  border-radius: 0px;
  padding: 0px;
}
QTabBar::tab {
  background: transparent;
  color: palette(mid);
  border: none;
  border-bottom: 3px solid transparent;
  border-radius: 0px;
  padding: 5px 14px 3px 14px;
  margin: 0px;
  font-weight: normal;
}
QTabBar::tab:hover:!selected {
  background: transparent;
  color: palette(text);
  border-bottom: 3px solid rgba(@SHADOW_RGB@, 0.12);
}
QTabBar::tab:selected, QTabBar::tab:selected:hover {
  background: transparent;
  color: palette(text);
  border: none;
  border-bottom: 3px solid palette(highlight);
}
QToolButton#navigationItem {
  border-radius: 0px;
}
QToolButton#navigationItem:checked, QToolButton#navigationItem:checked:hover {
  background: palette(highlight);
  color: palette(highlighted-text);
  font-weight: normal;
}
QListWidget#chartList::item {
  border-radius: 0px;
}
QListWidget#chartList::item:selected {
  background: palette(highlight);
  color: palette(highlighted-text);
}
QScrollBar:vertical {
  background: transparent;
  width: 10px;
  margin: 0px;
}
QScrollBar:horizontal {
  background: transparent;
  height: 10px;
  margin: 0px;
}
QScrollBar::handle {
  background: rgba(@SHADOW_RGB@, 0.28);
  border-radius: 3px;
  margin: 2px;
}
QScrollBar::handle:vertical {
  min-height: 24px;
}
QScrollBar::handle:horizontal {
  min-width: 24px;
}
QScrollBar::handle:hover {
  background: rgba(@SHADOW_RGB@, 0.45);
}
QScrollBar::add-line, QScrollBar::sub-line {
  width: 0px;
  height: 0px;
}
QScrollBar::add-page, QScrollBar::sub-page {
  background: transparent;
}
"""


def _yaru_sheet(app: QApplication, qss: str) -> str:
    """The macOS sheet as Linux wears it: Yaru's reds, Ubuntu's controls, sizes in the desktop's points.

    The sheet's sizes are written against macOS's 13-point text; a Linux desktop's text is smaller in points (11
    in Ubuntu) and every one of them scales with it, so a caption stays smaller than the text around it.
    """
    for mac, yaru in _YARU_REDS.items():
        qss = qss.replace(mac, yaru)
    base = app.font().pointSizeF()
    if base > 0:
        qss = re.sub(
            r"font-size:\s*(\d+(?:\.\d+)?)pt",
            lambda m: f"font-size: {round(float(m.group(1)) * base / 13.0, 1):g}pt",
            qss,
        )
    plain = re.search(r"^QPushButton \{[^}]*\}\n", qss, flags=re.MULTILINE)
    at = plain.end() if plain else len(qss)
    return qss[:at] + _UBUNTU_BUTTONS + qss[at:] + _UBUNTU_CONTROLS


def resolve_app_style(preference: str | None = None) -> str:
    """Return a valid app-style key, falling back to automatic.

    An unknown value reads as automatic rather than as "no stylesheet": a typo
    in config.json, or a Qt style or stylesheet path chosen in an older
    version (``qt:...``, ``file:...``), should leave the app looking normal
    rather than unstyled.
    """
    clean = str(preference or "").strip()
    if not clean:
        clean = str(get_value(CONFIG_APP_STYLE, "") or "").strip()

    lowered = clean.lower()
    return lowered if lowered in APP_STYLE_QSS else APP_STYLE_AUTOMATIC


#: Light, dark, or as the desktop is: for whichever style. "Dark" used to be a style of its own (the Fluent sheet,
#: dark); a stored ``app_style: dark`` still reads as dark, on this desktop's own sheet.
CONFIG_APP_APPEARANCE: str = "app_appearance"
APP_APPEARANCES: tuple[tuple[str, str], ...] = (
    ("light", "Light"),
    ("dark", "Dark"),
    ("system", "Same as the system"),
)


def resolve_app_appearance(preference: str | None = None) -> str:
    """Return "light", "dark" or "system": *preference*, else what config.json says, else light."""
    clean = str(preference or get_value(CONFIG_APP_APPEARANCE, "") or "").strip().lower()
    if not clean and str(get_value(CONFIG_APP_STYLE, "") or "").strip().lower() == "dark":
        clean = "dark"
    return clean if clean in dict(APP_APPEARANCES) else "light"


def _wants_dark(app: QApplication, appearance: str) -> bool:
    """Whether *appearance* is dark here: "system" asks the desktop, with no scheme of the application's own."""
    if appearance != "system":
        return appearance == "dark"
    hints = app.styleHints()
    hints.unsetColorScheme()
    return hints.colorScheme() == Qt.ColorScheme.Dark


_POPUP_CONTAINER_SHEET = "background: palette(base); border: none;"
_combo_init_patched = False


def _frameless_combo_popups() -> None:
    """Give every combo's pop-up container a frameless sheet as the combo is made.

    On macOS the container paints a grey menu panel inside the pop-up window,
    which the system already frames with its rounded edge and shadow: two
    frames. The application's sheet does not reach that private widget, a
    sheet on the container itself does. Set once per combo, when it is built
    (every combo here is built from Python, subclasses included) - not from
    an application-wide event filter, which crashed PySide on objects being
    destroyed.
    """
    global _combo_init_patched
    if _combo_init_patched:
        return
    original = QtWidgets.QComboBox.__init__

    def init(self: QtWidgets.QComboBox, *args: object, **kwargs: object) -> None:
        original(self, *args, **kwargs)
        container = self.view().parentWidget()
        if container is not None and not container.styleSheet():
            container.setStyleSheet(_POPUP_CONTAINER_SHEET)

    QtWidgets.QComboBox.__init__ = init  # type: ignore[method-assign]
    _combo_init_patched = True


#: Selectors Cocoa draws better than any sheet: a plain push button (in a button box too), and the box of a check
#: box or an option button, in any state.
_NATIVE_MAC_SELECTOR = re.compile(
    r"^(?:QDialogButtonBox\s+)?QPushButton(?::[a-z-]+)*$|^(?:QCheckBox|QRadioButton)::indicator(?::[a-z-]+)*$"
)
#: What such a rule may still say without taking the drawing from Cocoa.
_NATIVE_MAC_KEPT = ("icon-size",)


def _without_native_mac_rules(qss: str) -> str:
    """*qss* without what it says about the controls in ``_NATIVE_MAC_SELECTOR``, bar ``_NATIVE_MAC_KEPT``."""
    qss = re.sub(r"/\*.*?\*/", "", qss, flags=re.DOTALL)

    def rule(match: re.Match[str]) -> str:
        selectors = [part.strip() for part in match.group(1).split(",")]
        if not all(_NATIVE_MAC_SELECTOR.match(selector) for selector in selectors):
            return match.group(0)
        kept = [d.strip() for d in match.group(2).split(";") if d.strip().startswith(_NATIVE_MAC_KEPT)]
        return f"{match.group(1).strip()} {{ {'; '.join(kept)}; }}\n" if kept else ""

    return re.sub(r"([^{}]+)\{([^{}]*)\}", rule, qss)


def _native_mac_controls(app: QApplication, qss: str, dark: bool) -> str:
    """On macOS, buttons, check boxes and option buttons as Cocoa draws them, in the theme's light or dark.

    The system's settings (Preview's, say) are the model: a check box is a rounded square filled with the accent
    and a white tick when on, a thin edge when off. Qt's macOS style draws exactly those - NSButton's - so long as
    no sheet draws them itself (the Dark theme's Fluent sheet does: its rules for them go), and in the
    appearance the application asks for: the theme's, not the desktop's, or a dark desktop drew dark controls on
    the light theme's cards.
    """
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
    return _without_native_mac_rules(qss) + _MAC_COLOURED_BUTTONS


#: The buttons Cocoa has no colour for - the accent's, the red of one that deletes - keep the sheet's colours on
#: a Cocoa push button's shape: as round, words of the same weight, and the same 24-point face (a 20-point one
#: looked small beside Cocoa's in every dialog). A layout counts a Cocoa button by a rect 4 points below its
#: widget's top and 8 above its bottom, its face starting at that rect's top; it counts a coloured one the same
#: way in a plain row, so there the coloured one is the face alone and lines up (Localization's New language...
#: and Remove...). A dialog's button box counts the coloured one by its whole widget: there 4 points above the
#: face put it on the Cocoa one's line. A red one is counted by its whole widget everywhere, its face 4 points
#: down as in the box (mark_destructive_button): the margins a layout reads were Cocoa's only until the button
#: changed parent, then none. Across, a Cocoa button's face fills its widget: no side margin, or a red or blue
#: one stood 6 points further in than its neighbours (Clear log, Restore, Delete off the dialog's edge, 14
#: points from the next button instead of 8). The Fluent sheet's took their shape from its plain-button rule,
#: gone on macOS.
_MAC_COLOURED_BUTTONS = """
QPushButton[primary="true"], QPushButton[accent="true"], QPushButton[destructive="true"],
QDialogButtonBox QPushButton[primary="true"], QMessageBox QPushButton[primary="true"],
QPushButton#primaryDialogButton {
  border-radius: 6px;
  padding: 2px 14px;
  min-height: 18px;
  max-height: 18px;
  margin: 0px;
  font-weight: normal;
}
QDialogButtonBox QPushButton[primary="true"], QDialogButtonBox QPushButton[accent="true"],
QPushButton[destructive="true"], QDialogButtonBox QPushButton#primaryDialogButton {
  margin: 4px 0px 0px 0px;
}
/* Up, Down and Delete share a narrow panel's row: the red one keeps its whole word. */
QFrame#seriesSelectorCard QPushButton[destructive="true"] {
  padding: 2px 4px;
}
"""


def apply_platform_style(
    app: QApplication, preference: str | None = None, appearance: str | None = None
) -> PlatformStyle:
    """Apply the configured theme or Qt style.

    ``preference`` overrides what config.json says, so the settings dialog can
    show a choice before committing it; ``appearance`` does the same for light or dark.

    Every path here sets *both* the stylesheet and the palette, including to
    nothing.  A style change has to undo the previous one completely: leaving a
    dark palette under a light sheet is how a theme switcher produces a window
    that belongs to neither theme.
    """
    system = platform.system().lower()
    style_key = resolve_app_style(preference)

    if style_key == APP_STYLE_AUTOMATIC:
        qss_name = _automatic_qss_name()
    else:
        qss_name, _palette = APP_STYLE_QSS[style_key]
    palette_key = "dark" if _wants_dark(app, resolve_app_appearance(appearance)) else "light"
    yaru = style_key == "linux" or (_is_linux_desktop(system) and str(qss_name).startswith("macos_native"))
    if yaru:
        palette_key = f"yaru_{palette_key}"

    qss, path = _load_qss(qss_name) if qss_name else ("", None)
    if yaru and qss:
        qss = _yaru_sheet(app, qss)
    # Labels follow the sheet, not the machine: the Windows 11 look on a Mac writes "Title", not "Title:".
    from app.styles.widgets import set_label_colon

    set_label_colon(str(qss_name).startswith("macos") and not yaru if qss_name else None)

    # No app.setStyle() override here, deliberately: macos_native.qss's own
    # header explains why most standard controls (QMenu, QScrollBar,
    # QLineEdit...) are left unstyled on purpose - Qt's native Aqua/Fluent
    # style plugins already draw those authentically (QPushButton,
    # QComboBox and QCheckBox are the exceptions that file's own header
    # explains too), and forcing Fusion app-wide to fix one narrow
    # rendering gap (see apply_fusion_for_item_view_styling below) would
    # throw that away for every other widget in the application. The gap
    # gets a surgical fix
    # instead, on just the specific views that need it.

    # Read the sheet first, then theme it: themed_qss hands back the palette it
    # resolved, and the palette has to be installed even when there is no sheet
    # to go with it - a desktop with no QSS of its own still gets the theme's
    # colours through Qt.
    themed, palette = themed_qss(qss or "", palette_key)
    themed = substitute_ui_font(themed)
    # Images a sheet needs (a combo's chevrons): url(@ICON:name@), drawn from
    # the system's own symbols rather than shipped as artwork.
    _icons._ACTIVE_THEME_IS_DARK = palette.dark  # before the images: their ink is the theme's
    _icons._MONOCHROME_ICONS = yaru  # the Linux style's sidebars: one ink, not coloured tiles
    themed = _substitute_qss_symbols(themed)
    if system == "darwin" and not yaru:
        themed = _native_mac_controls(app, themed, palette.dark)
    elif system == "darwin":  # the Linux style on a Mac: GNOME's controls, in the theme's light or dark
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark if palette.dark else Qt.ColorScheme.Light)
    _icons._ACTIVE_THEME_IS_DARK = palette.dark
    app.setPalette(palette.qpalette())

    if not themed:
        # Nothing to install, so clear whatever the previous choice left rather
        # than leaving half of it behind.
        app.setStyleSheet("")
        return PlatformStyle(system, None)

    app.setStyleSheet(themed)
    if str(qss_name).startswith("macos_native") and not yaru:
        _frameless_combo_popups()
    return PlatformStyle(system, path)


def apply_fusion_for_item_view_styling(view: QWidget) -> None:
    """Force Fusion on one view whose selection/header styling must render
    as this application's own QSS says, not as the native platform style's
    own approximation of it.

    The narrow case this exists for: TableListPanel and TablePreviewPanel
    both style QAbstractItemView selection (a rounded "capsule" on the
    sidebar, a flat highlight on the file list) and header colours
    directly, and the native macOS and Windows Qt styles paint a fair
    amount of that themselves - a table's selected-row highlight in
    particular - in ways a stylesheet cannot always override. Fusion draws
    itself entirely from the palette and the stylesheet, so it is the one
    Qt style guaranteed to render what these files actually say.

    Scoped to the one view that needs it via ``QWidget.setStyle`` rather
    than ``QApplication.setStyle`` - the rest of the application keeps
    whatever native style (or Fusion, if that is what was actually chosen)
    it already had. See macos_native.qss's own header for why every other
    standard control is deliberately left native.

    The scroll bars are put back on the application's style afterwards,
    and that is not a detail: a widget's style *is* inherited by its
    children, so Fusion on the view reached the two scroll bars as well
    and drew them as Fusion draws them with no stylesheet to follow - a
    square black handle between two stepper arrows, beside the rounded
    native ones on every other scrolling widget in the window. Nothing
    about a scroll bar was the reason for Fusion here; the selection and
    the header were.
    """
    # Owned by the view: QWidget.setStyle does not take ownership, and an
    # unowned Python style was freed while the view still drew with it - a
    # "QCommonStyle already deleted" seen at random, a crash at worst.
    fusion = QtWidgets.QStyleFactory.create("Fusion")
    fusion.setParent(view)
    view.setStyle(fusion)

    for reader in ("verticalScrollBar", "horizontalScrollBar"):
        # getattr: the helper's argument is a QWidget, and only a scroll
        # area has these. Nothing else needs putting back.
        scrollbar = getattr(view, reader, None)
        bar = scrollbar() if callable(scrollbar) else None
        if isinstance(bar, QtWidgets.QScrollBar):
            # None is the application's style. Asking for it (QApplication.style()) could return the Python
            # object of a style freed earlier at the same address: "already deleted", seen at random.
            bar.setStyle(None)


# ----------------------------------------------------------------------
