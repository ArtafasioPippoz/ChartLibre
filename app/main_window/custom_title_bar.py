"""Title strips: a full caption bar on Windows, the sidebar toggle at the top of the rail elsewhere."""
from __future__ import annotations

import weakref
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QByteArray, QPoint, QSize, Qt
from PySide6.QtGui import (
    QIcon,
    QImage,
    QMouseEvent,
    QMoveEvent,
    QPainter,
    QPixmap,
    QShowEvent,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSpacerItem,
    QToolButton,
    QWidget,
)

from app import SVG
from app.main_window.full_screen_lights import LIGHT_SIZE, LIGHTS_LEFT, FullScreenLights
from app.styles.icons import symbol_icon
from app.widgets.sf_widgets import CAPSULE_HEIGHT, TOOLBAR_HEIGHT
from app.styles.style import action_presentation, svg_icon_document
from app.utils.i18n import _

if TYPE_CHECKING:
    from app.main_window.main_window import MainWindow

#: Windows: icon + title on the left, min/max/close on the right, each as
#: tall as the strip and CAPTION_BUTTON_WIDTH wide, edge to edge with no gap
#: between them - a caption button's hover fills the whole button, so a gap
#: or a taller box than the strip reads as an oversized target.
CUSTOM_TITLE_BAR_HEIGHT: int = 30
CAPTION_BUTTON_WIDTH: int = 40
#: The glyph inside a caption button.
CAPTION_GLYPH_SIZE: int = 12

#: macOS: where the traffic lights end, measured from the window's left edge, once they are lowered to the line of
#: the toolbars (mac_toolbar_line).
MAC_TOOLBAR_LIGHTS_END: int = 79
#: The gap macOS apps leave after the lights, before the sidebar button.
_MAC_SIDEBAR_BUTTON_GAP: int = 12

#: The four caption glyphs, as SVG body (24 x 24 box, drawn with the stroke
#: svg_icon_document gives them).
_CAPTION_GLYPHS: dict[str, str] = SVG.CAPTION


def caption_icon(kind: str, normal: str, active: str | None = None) -> QIcon:
    """A caption-button glyph in *normal* ink, and in *active* while hovered.

    Drawn here rather than taken from the style's title-bar pixmaps: those
    are the Windows style's own size and colour, which no stylesheet can
    change, and the close button needs a white glyph on its red hover.
    """
    icon = QIcon()
    size = CAPTION_GLYPH_SIZE
    for mode, colour in ((QIcon.Mode.Normal, normal), (QIcon.Mode.Active, active or normal)):
        renderer = QSvgRenderer(QByteArray(svg_icon_document(_CAPTION_GLYPHS[kind], colour).encode("utf-8")))
        ratio = 2  # sharp on a high-density display; Qt scales it down elsewhere
        image = QImage(size * ratio, size * ratio, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(ratio)
        icon.addPixmap(pixmap, mode)
    return icon


class CustomTitleBar(QFrame):
    """Custom chrome that delegates movement/resizing to the window system.

    Built for Windows first (no native chrome at all under
    Qt.FramelessWindowHint - "no border under Windows and square corners
    under Mac" was the original report) - a left-aligned icon and title,
    square min/max/close buttons on the right, Qt's own standard glyphs.

    macOS keeps its native window chrome instead: this strip only
    leaves room for AppKit's own traffic lights and puts the sidebar
    toggle beside them, where Claude, Finder and Music have it. On Linux the
    same strip is at the top of the rail with no lights in it, under the
    desktop's own title bar. The toggle hides the whole left side.
    """

    def __init__(
        self,
        window: MainWindow,
        *,
        is_macos: bool,
        in_rail: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        # *window* is what the buttons act on (close, minimise, zoom,
        # startSystemMove); *parent* is who owns this widget. They are the
        # same for the Windows caption strip, which the window lays out
        # itself, and different on macOS, where the rail holds the strip -
        # passing the window as parent there left Qt and the layout
        # disagreeing about the owner, which crashed the interpreter when
        # Python later collected the window (SIGBUS in deleteChildren).
        super().__init__(parent if parent is not None else window)
        # A weak proxy, not the window itself. The buttons here act on the
        # window, but this widget does not own it - and on macOS it is a
        # grandchild of it (the rail holds the strip), so a strong
        # reference closes a cycle: window -> rail -> strip -> window.
        # Python's collector is then free to break that cycle in an order
        # Qt does not expect, which crashed the interpreter outright
        # (SIGBUS inside QObjectPrivate::deleteChildren, at whichever
        # unrelated line the collector happened to run on). Every call
        # below goes through the proxy unchanged.
        self._window: MainWindow = weakref.proxy(window)
        # Passed in, not re-imported: main_window.py already decided which
        # of IS_WINDOWS/IS_MACOS triggered building this at all (see
        # _create_central_host) - re-deriving IS_MACOS here independently
        # would silently ignore whatever that caller (or a test
        # monkeypatching it) actually decided, the same reason
        # NavigationBar takes is_macos as a parameter rather than importing
        # it itself.
        self._is_macos = is_macos
        self.setObjectName("customTitleBar")
        #: At the top of the rail (macOS, Linux) the strip is on the toolbars' line - on macOS the lights are lowered
        #: to it (mac_toolbar_line); on Windows it is the caption across the whole window.
        self._in_rail = in_rail or is_macos
        self.setFixedHeight(TOOLBAR_HEIGHT if self._in_rail else CUSTOM_TITLE_BAR_HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.title_label: QLabel | None = None
        self.sidebar_button: QToolButton | None = None
        self.search_button: QToolButton | None = None
        self._caption_ink = "#000000"
        self._lights_spacer: QSpacerItem | None = None
        self._full_screen_lights: FullScreenLights | None = None

        if self._in_rail:
            self._build_rail_controls()
        else:
            layout = QHBoxLayout(self)
            layout.setSpacing(4)
            self._build_windows_controls(layout)

    # ------------------------------------------------------------------
    # Windows: icon, title, square right-aligned buttons
    # ------------------------------------------------------------------
    def _build_windows_controls(self, layout: QHBoxLayout) -> None:
        layout.setContentsMargins(8, 0, 0, 0)
        icon_label = QLabel(self)
        icon_label.setPixmap(self._window.windowIcon().pixmap(18, 18))
        icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(icon_label)
        layout.addWidget(self._build_sidebar_button())
        layout.addWidget(self._build_search_button())
        self.title_label = QLabel(self._window.windowTitle(), self)
        self.title_label.setObjectName("titleBarTitle")
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.title_label, 1)

        ink = self.palette().windowText().color().name()
        self._caption_ink = ink
        self.minimize_button = self._window_button("minimize", ink, self._window.showMinimized, _("Minimize"))
        self.maximize_button = self._window_button("maximize", ink, self._toggle_maximized, _("Maximize"))
        self.close_button = self._window_button("close", ink, self._window.close, _("Close"), "titleBarCloseButton", active="#ffffff")
        # Their own row with no spacing: the strip's 4 px between widgets put
        # a gap between the three buttons, and a hover box on each.
        caption = QHBoxLayout()
        caption.setContentsMargins(0, 0, 0, 0)
        caption.setSpacing(0)
        for button in (self.minimize_button, self.maximize_button, self.close_button):
            caption.addWidget(button)
        layout.addLayout(caption)
        self._window.windowTitleChanged.connect(self.title_label.setText)

    def _window_button(
        self,
        kind: str,
        ink: str,
        callback: Any,
        tooltip: str,
        object_name: str = "titleBarButton",
        *,
        active: str | None = None,
    ) -> QToolButton:
        button = QToolButton(self)
        button.setObjectName(object_name)
        button.setAutoRaise(True)
        button.setIcon(caption_icon(kind, ink, active))
        button.setIconSize(QSize(CAPTION_GLYPH_SIZE, CAPTION_GLYPH_SIZE))
        button.setToolTip(tooltip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setFixedSize(CAPTION_BUTTON_WIDTH, CUSTOM_TITLE_BAR_HEIGHT)
        button.clicked.connect(callback)
        return button

    # ------------------------------------------------------------------
    # In the rail: on macOS room for the native traffic lights, then the sidebar toggle
    # ------------------------------------------------------------------
    def _build_rail_controls(self) -> None:
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        if self._is_macos:
            self._lights_spacer = QSpacerItem(0, 0, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)
            row.addSpacerItem(self._lights_spacer)
        row.addWidget(self._build_sidebar_button(), 0, Qt.AlignmentFlag.AlignVCenter)
        # The rail's search, within reach while the whole left side is hidden.
        row.addSpacing(6)
        row.addWidget(self._build_search_button(), 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        if self._is_macos:
            self._full_screen_lights = FullScreenLights(self, lambda: self._window.close(), self._leave_full_screen)
        self.refresh_lights_inset()

    def show_full_screen_lights(self, shown: bool) -> None:
        """Our own three buttons where macOS' were: it hides those in full screen."""
        if self._full_screen_lights is not None:
            self._full_screen_lights.setVisible(shown)

    def _leave_full_screen(self) -> None:
        self._window.setWindowState(self._window.windowState() & ~Qt.WindowState.WindowFullScreen)

    def refresh_lights_inset(self) -> None:
        """Leave room on the left so the toggle clears the traffic lights.

        The lights sit at a fixed place in the window, and this strip moves
        between the rail (inside its left margin) and the panel beside it
        (flush with the window edge) as the rail is hidden and shown. So
        the room is worked out from where the strip actually is in the
        window, not from a parent's margin: that guess went stale when the
        strip moved back into the rail, and the toggle came back 8 pt to
        the right of where it had been. Runs on every move (moveEvent).
        """
        if self._lights_spacer is None:
            return
        window = self.window()
        left = self.mapTo(window, QPoint(0, 0)).x() if window is not self else 0
        if self._full_screen_lights is not None:
            self._full_screen_lights.move(LIGHTS_LEFT - left, (TOOLBAR_HEIGHT - LIGHT_SIZE) // 2)
        inset = max(MAC_TOOLBAR_LIGHTS_END + _MAC_SIDEBAR_BUTTON_GAP - left, 0)
        self._lights_spacer.changeSize(
            inset, 0,
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum,
        )
        layout = self.layout()
        if layout is not None:
            layout.invalidate()

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        self.refresh_lights_inset()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.refresh_lights_inset()

    # ------------------------------------------------------------------
    # Shared: the sidebar toggle
    # ------------------------------------------------------------------
    def _build_sidebar_button(self) -> QToolButton:
        """The control that collapses the navigation rail to icons.

        In the title bar rather than in the rail itself: it has to stay
        reachable once the rail is narrow, and this is the strip that is
        already above it on both platforms.
        """
        button = QToolButton(self)
        button.setObjectName("titleBarSidebarButton")
        button.setAutoRaise(True)
        button.setCheckable(True)
        button.setIcon(action_presentation("sidebar_toggle")[0])
        # Larger than a toolbar glyph, and a little taller than it was (ID47): it sits beside the traffic
        # lights and is read against them, as the one in Claude's own window. 26 tall in a 32 strip
        # centres it on their line (y = 16).
        button.setIconSize(QSize(21, 21))
        button.setFixedSize(30, 26)
        if self._in_rail:  # a round capsule, as Chart properties' at the other end
            button.setIconSize(QSize(18, 18))
            button.setFixedSize(CAPSULE_HEIGHT, CAPSULE_HEIGHT)
        button.setCursor(Qt.CursorShape.ArrowCursor)
        button.setToolTip(self._sidebar_tooltip(False))
        button.toggled.connect(self._on_sidebar_toggled)
        self.sidebar_button = button
        return button

    def _build_search_button(self) -> QToolButton:
        """A lens beside the sidebar button: brings the sidebar back, the cursor in its search."""
        button = QToolButton(self)
        button.setObjectName("titleBarSidebarButton")
        button.setAutoRaise(True)
        button.setIcon(symbol_icon("magnifyingglass", "system-search"))
        button.setIconSize(QSize(18, 18))
        button.setFixedSize(*((CAPSULE_HEIGHT, CAPSULE_HEIGHT) if self._in_rail else (30, 26)))
        button.setCursor(Qt.CursorShape.ArrowCursor)
        button.setToolTip(_("Search"))
        button.setAccessibleName(_("Search"))
        button.clicked.connect(lambda _checked=False: self._window.focus_search())
        button.hide()
        self.search_button = button
        return button

    def show_search_button(self, shown: bool) -> None:
        """The lens on view, or not: with the sidebar its search is."""
        if self.search_button is not None:
            self.search_button.setVisible(shown)

    def _sidebar_tooltip(self, collapsed: bool) -> str:
        return _("Show the sidebar") if collapsed else _("Hide the sidebar")

    def _on_sidebar_toggled(self, collapsed: bool) -> None:
        if self.sidebar_button is not None:
            self.sidebar_button.setToolTip(self._sidebar_tooltip(collapsed))
        self._window.set_navigation_compact(collapsed)

    # ------------------------------------------------------------------
    # Shared
    # ------------------------------------------------------------------
    def _toggle_maximized(self) -> None:
        self._window.showNormal() if self._window.isMaximized() else self._window.showMaximized()
        if self._is_macos:
            return
        kind = "restore" if self._window.isMaximized() else "maximize"
        self.maximize_button.setIcon(caption_icon(kind, self._caption_ink))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self._window.windowHandle()
            if handle is not None:
                handle.startSystemMove()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._toggle_maximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
