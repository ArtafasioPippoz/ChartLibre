"""ChartLibre's look, controls and logger are the libreui package: here are the names they have in ChartLibre.

Their source is LibreUi (https://github.com/ArtafasioPippoz/LibreUi), not this folder. ``app.styles.icons``,
``app.utils.logger`` and the others in MODULES are the package's own modules - the same objects, not copies - so
plugins and extension packs import them as they always did. The first of them to be imported gives the package
ChartLibre's settings, translations, drawings and log.

Import them by these names, not as ``libreui...``: a few sizes are read from config.json when a module is first
imported, and only this way is the package connected by then. Nothing here is imported before it is needed: the
version (``app.APP_VERSION``) can be read where no library is installed.
"""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import sys
from pathlib import Path

#: ChartLibre's name -> the package's module.
MODULES: dict[str, str] = {
    "app.utils.logger": "libreui.logger",
    "app.styles.catalogue": "libreui.styles.catalogue",
    "app.styles.icons": "libreui.styles.icons",
    "app.styles.metrics": "libreui.styles.metrics",
    "app.styles.palettes": "libreui.styles.palettes",
    "app.styles.style": "libreui.styles.style",
    "app.styles.themes": "libreui.styles.themes",
    "app.styles.widgets": "libreui.styles.widgets",
    "app.widgets.sf_widgets": "libreui.widgets.sf_widgets",
    "app.widgets.capsule": "libreui.widgets.capsule",
    "app.widgets.inspector": "libreui.widgets.inspector",
    "app.widgets.nav_bar": "libreui.widgets.nav_bar",
    "app.widgets.object_list": "libreui.widgets.object_list",
    "app.widgets.pair_grid": "libreui.widgets.pair_grid",
    "app.widgets.drop_down_controls.icon_combo": "libreui.widgets.icon_combo",
    "app.widgets.drop_down_controls.color_combo": "libreui.widgets.color_combo",
    "app.widgets.drop_down_controls.color_picker": "libreui.widgets.color_picker",
    "app.widgets.drop_down_controls.font_combo": "libreui.widgets.font_combo",
    "app.widgets.drop_down_controls.line_combo": "libreui.widgets.line_combo",
    "app.widgets.drop_down_controls.marker_combo": "libreui.widgets.marker_combo",
    "app.widgets.drop_down_controls.hatch_combo": "libreui.widgets.hatch_combo",
    "app.widgets.drop_down_controls.edge_style_combo": "libreui.widgets.edge_style_combo",
    "app.widgets.drop_down_controls.colormap_combo": "libreui.widgets.colormap_combo",
    "app.plugin_api.charts.dashes": "libreui.utils.dashes",
    "app.plugin_api.charts.markers": "libreui.utils.markers",
    "app.plugin_api.charts.svg_path": "libreui.utils.svg_path",
    "app.widgets.drop_down_controls.path_editor": "libreui.widgets.path_editor",
    "app.widgets.drop_down_controls.style_chooser": "libreui.widgets.style_chooser",
    "app.widgets.drop_down_controls.path_effect_combo": "libreui.widgets.path_effect_combo",
    "app.widgets.drop_down_controls.path_effect_dialog": "libreui.dialogs.path_effect_dialog",
    "app.widgets.drop_down_controls.cycler_button": "libreui.widgets.cycler_button",
    "app.widgets.dictionary_editor": "libreui.widgets.dictionary_editor",
    "app.widgets.chart_panel.navigation_strip": "libreui.widgets.navigation_strip",
    "app.widgets.chart_panel.canvas": "libreui.widgets.mpl_canvas",
    "app.widgets.mpl_cursors": "libreui.utils.mpl_cursors",
    "app.plugin_api.charts.path_effects": "libreui.utils.path_effects",
    "app.styles.prop_cycle": "libreui.utils.prop_cycle",
    "app.dialogs.cycler_editor_dialog": "libreui.dialogs.cycler_editor",
    "app.main_window.full_screen_lights": "libreui.widgets.full_screen_lights",
    "app.utils.restart": "libreui.utils.restart",
    "app.widgets.growing_text": "libreui.widgets.growing_text",
    "app.widgets.number_box": "libreui.widgets.number_box",
    "app.widgets.pick_list": "libreui.widgets.pick_list",
    "app.widgets.stepper": "libreui.widgets.stepper",
    "app.dialogs.two_panels_dialog_base": "libreui.dialogs.panel_dialog",
    "app.dialogs.log_viewer_dialog": "libreui.dialogs.log_viewer",
    "app.utils.messages": "libreui.utils.messages",
    "app.utils.dialog_state": "libreui.utils.dialog_state",
    "app.utils.background": "libreui.utils.background",
    "app.utils.screen_fit": "libreui.utils.screen_fit",
    "app.utils.qt_plugins": "libreui.utils.qt_plugins",
    "app.main_window.mac_toolbar_line": "libreui.utils.mac_toolbar_line",
}

_connected = False


def connect() -> None:
    """Give the package what is ChartLibre's; once."""
    global _connected
    if _connected:
        return
    _connected = True
    import libreui
    from libreui import SVG as shared
    from libreui.logger import AppLogger

    from app import SVG

    def translate(text: str) -> str:
        from app.utils.i18n import tr

        return tr(text)

    libreui.connect(
        "chartlibre",
        # Imported when first asked: app.utils.config itself logs, through this package.
        settings=lambda: importlib.import_module("app.utils.config"),
        translate=translate,
        log_dir=Path(__file__).resolve().parent.parent / "logs",
        log_file="chartlibre.log",
    )
    AppLogger.install_exception_hooks()
    for name in ("MAC_DRAWINGS", "MAC_SYMBOLS", "ACTIONS"):
        getattr(shared, name).update(getattr(SVG, name))


class _Shared(importlib.abc.Loader):
    """Hands back the package's module, left as it is."""

    def __init__(self, name: str) -> None:
        self._name = name

    def create_module(self, spec):
        connect()
        module = importlib.import_module(self._name)
        self._spec = module.__spec__
        return module

    def exec_module(self, module) -> None:
        module.__spec__ = self._spec  # the import system had put this name's in its place


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        name = MODULES.get(fullname)
        return None if name is None else importlib.util.spec_from_loader(fullname, _Shared(name))


def install() -> None:
    """Make the names of MODULES importable; once."""
    if not any(isinstance(finder, _Finder) for finder in sys.meta_path):
        sys.meta_path.insert(0, _Finder())
