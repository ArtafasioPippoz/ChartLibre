"""Analyses that run beside the main window: opened without blocking it, minimised while they compute.

Only for an analysis that says RUNS_IN_BACKGROUND: its Preview must be a LivePreview. One written inside a savepoint
would take back, with itself, what the user changed meanwhile in the main window.
"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer


def _open_ones(window: Any) -> list[Any]:
    """The analyses open beside *window*."""
    found = getattr(window, "_background_analyses", None)
    if found is None:
        found = window._background_analyses = []
    return found


def show_again(window: Any, dialog_class: type) -> bool:
    """Bring back the window of *dialog_class* already open, minimised or behind; False when there is none."""
    for dialog in _open_ones(window):
        if type(dialog).__name__ == dialog_class.__name__:
            dialog.setWindowState(dialog.windowState() & ~Qt.WindowState.WindowMinimized)
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()
            return True
    return False


def open_beside(window: Any, dialog: Any) -> None:
    """Show *dialog* with *window* still usable; what it wrote is shown, and its next step opened, as it closes."""
    dialog.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowSystemMenuHint
                          | Qt.WindowType.WindowMinMaxButtonsHint | Qt.WindowType.WindowCloseButtonHint)
    dialog.setModal(False)
    _open_ones(window).append(dialog)

    def finished(_result: int) -> None:
        if dialog not in _open_ones(window):
            return  # closed with its project: nothing of it is shown in the next one
        _open_ones(window).remove(dialog)
        figures = list(dialog.created_figure_ids)
        window._table_panel.reload()
        if figures:
            window._reload_tabs(select_figure_id=figures[0])
        step, settings = dialog.next_request, getattr(dialog, "next_settings", None)
        dialog.deleteLater()
        if step is not None:  # once this window's OK is over: the next one holds the event loop until it closes
            QTimer.singleShot(0, window, lambda: window._open_next_step(step, settings=settings))

    def previewed(figure_id: int) -> None:
        if dialog in _open_ones(window):  # not as it is closed with its project
            window._on_analysis_preview(figure_id)

    dialog.preview_drawn.connect(previewed)
    dialog.finished.connect(finished)
    dialog.show()


def set_previews_aside(window: Any) -> None:
    """The project is about to be copied or exported: without the charts that nobody has kept yet."""
    for dialog in _open_ones(window):
        dialog.discard_unapplied()


def close_all(window: Any) -> None:
    """The project is being left: the analyses on it are stopped and closed, nothing written."""
    open_ones = _open_ones(window)
    dialogs = list(open_ones)
    open_ones.clear()
    for dialog in dialogs:
        dialog.reject()
        dialog.deleteLater()
