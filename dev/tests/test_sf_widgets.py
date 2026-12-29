"""The SF Symbols look's widgets: they choose, switch and report as the Qt controls they stand for."""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap, QStandardItemModel
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QTableWidget, QWidget

from app.styles.themes import apply_platform_style
from app.widgets import sf_widgets as sf
from dev import sf_showcase as show
from app.widgets.nav_bar import NavBarItem, NavigationBar


def test_sidebar_selects_one_row_and_says_which(qapp):
    sidebar = show.SFSidebar()
    sidebar.add_section("Project")
    rows = [sidebar.add_item(key, key, QIcon()) for key in ("file", "tables")]
    seen: list[str] = []
    sidebar.current_changed.connect(seen.append)
    QTest.mouseClick(rows[0], Qt.MouseButton.LeftButton)
    sidebar.select("tables")
    assert seen == ["file", "tables"] and sidebar.current() == "tables" and not rows[0].isChecked()


def test_switch_answers_a_click_anywhere_and_the_space_bar(qapp):
    switch = show.SFSwitch()
    switch.resize(switch.sizeHint())
    QTest.mouseClick(switch, Qt.MouseButton.LeftButton, pos=QPoint(33, 12))
    assert switch.isChecked()
    QTest.keyClick(switch, Qt.Key.Key_Space)
    assert not switch.isChecked()


def test_segments_change_the_inspector_page(qapp):
    inspector = show.SFInspector()
    pages = [inspector.add_page(name) for name in ("Figure", "Axes")]
    seen: list[int] = []
    inspector.current_changed.connect(seen.append)
    button = inspector.segments.button(pages[1])
    assert button is not None
    button.click()
    assert seen == [1] and inspector._stack.currentIndex() == 1


def test_popup_is_as_wide_as_its_value(qapp):
    popup = show.SFPopup()
    popup.addItems(["A", "A much longer value"])
    short = popup.sizeHint().width()
    popup.setCurrentIndex(1)
    assert popup.sizeHint().width() > short


def test_the_chosen_row_is_grey_with_no_accent_band(qapp):
    table = show.SFTable()
    table.setModel(QStandardItemModel(3, 2, table))
    table.resize(300, 200)
    table.selectRow(1)
    picture = table.viewport().grab().toImage()
    edge, middle = (picture.pixelColor(round(x * picture.devicePixelRatio()),
                                       round((table.rowViewportPosition(1) + 14) * picture.devicePixelRatio()))
                    for x in (1, 150))
    assert middle.saturation() < 20 and edge.saturation() < 20 and middle != edge


def test_everything_draws_and_follows_the_theme(qapp):
    """Light, dark and light again with the widgets alive: a sheet set on a palette change used to call itself."""
    group = show.SFGroup()
    group.add_row("Grid", show.SFSwitch())
    group.add_row("Width", show.SFValueField("8"), show.SFPopup())
    capsule = show.SFCapsule(exclusive=True)
    capsule.add_button(QIcon(), "One")
    capsule.add_separator()
    table = show.SFTable()
    table.setModel(QStandardItemModel(3, 2, table))
    table.selectRow(1)
    scroller = show.SFScrollArea()
    scroller.setWidget(QLabel("x"))
    widgets = [group, capsule, table, scroller, show.SFSidebar(), show.SFToolbar("Title", "Subtitle"),
               show.SFSearchField("Search"), show.SFInspector()]
    try:
        grounds = []
        for appearance in ("light", "dark", "light"):
            apply_platform_style(qapp, appearance=appearance)
            for widget in widgets:
                widget.resize(300, 200) if widget.maximumHeight() > 1000 else widget.resize(300, widget.height())
                assert not widget.grab().isNull()
            grounds.append(widgets[4].grab().toImage().pixelColor(100, 100).lightness())
        assert grounds[0] == grounds[2] > 200 > 80 > grounds[1]
    finally:
        apply_platform_style(qapp)


def _navigation() -> NavigationBar:
    return NavigationBar({"Project": {key: NavBarItem(key, QIcon(), QWidget()) for key in ("file", "tables")}},
                         mac_rows=True)


def test_the_navigation_bar_wears_the_rows_and_collapses_to_icons(qapp):
    rail = _navigation()
    rows = [rail.button(key) for key in ("file", "tables")]
    assert all(isinstance(row, sf.SFSidebarRow) and row.height() == sf.ROW_HEIGHT for row in rows)
    rail.set_compact(True)
    assert all(row.text() == "" and row.accessibleName() for row in rows)
    rail.set_compact(False)
    assert [row.text() for row in rows] == ["file", "tables"]


def test_a_row_opens_its_page_once_whether_clicked_or_toggled_by_voiceover(qapp):
    rail = _navigation()
    seen: list[str] = []
    rail.panel_changed.connect(lambda key, _panel: seen.append(key))
    rail.button("file").click()
    qapp.processEvents()
    assert seen == ["file"]
    rail.button("tables").toggle()  # what an accessibility press does: no clicked signal
    qapp.processEvents()
    assert seen == ["file", "tables"] and rail.selected_key == "tables"


def test_the_icon_is_in_the_accent_only_in_the_active_window(qapp, monkeypatch):
    pixmap = QPixmap(36, 36)
    pixmap.fill(QColor("black"))
    row = sf.SFSidebarRow("File", QIcon(pixmap))
    row.resize(180, sf.ROW_HEIGHT)
    saturation = []
    for active in (True, False):
        monkeypatch.setattr(sf.SFSidebarRow, "isActiveWindow", lambda _self, on=active: on)
        picture = row.grab().toImage()
        scale = picture.devicePixelRatio()
        saturation.append(picture.pixelColor(round(22 * scale), round(16 * scale)).saturation())
    assert saturation[0] > 100 > 20 > saturation[1]


def _panel(*controls: QWidget) -> QWidget:
    page = QWidget()
    page.setProperty("inspectorPage", True)
    for control in controls:
        control.setParent(page)
    return page


def test_panel_controls_change_face_only_in_the_panel_of_the_mac_style(qapp, monkeypatch):
    box, menu = sf.PanelCheck("Loop"), sf.PanelCombo()
    menu.addItems(["One", "Two"])
    page = _panel(box, menu)
    monkeypatch.setattr(sf, "mac_look", lambda: False)
    assert not sf.in_panel(box)
    monkeypatch.setattr(sf, "mac_look", lambda: True)
    assert sf.in_panel(box) and sf.in_panel(menu) and not sf.in_panel(sf.PanelCheck("Loop"))
    page.deleteLater()


def test_panel_switch_answers_on_the_switch_and_on_its_words(qapp, monkeypatch):
    monkeypatch.setattr(sf, "mac_look", lambda: True)
    box = sf.PanelCheck("Loop")
    page = _panel(box)
    box.resize(300, 28)
    QTest.mouseClick(box, Qt.MouseButton.LeftButton, pos=QPoint(290, 14))
    assert box.isChecked()
    QTest.mouseClick(box, Qt.MouseButton.LeftButton, pos=QPoint(5, 14))
    assert not box.isChecked()
    QTest.mouseClick(box, Qt.MouseButton.LeftButton, pos=QPoint(150, 14))  # the room between them
    assert not box.isChecked()
    page.deleteLater()


def test_banded_table_draws_one_band_per_run_of_chosen_cells(qapp, monkeypatch):
    drawn: list[object] = []
    monkeypatch.setattr(sf, "_round", lambda _painter, rect, *_rest: drawn.append(rect))

    def bands(mac: bool) -> list:
        drawn.clear()
        monkeypatch.setattr(sf, "mac_look", lambda: mac)
        table = QTableWidget(3, 3)
        sf.mark_banded(table)
        table.setColumnHidden(1, True)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.resize(400, 200)
        table.selectRow(1)
        table.viewport().grab()
        return sorted(drawn, key=lambda rect: rect.left())

    assert bands(False) == []
    first, last = bands(True)  # the two cells shown of the chosen row
    assert first.right() > last.left()  # joined across the hidden column
    assert first.top() == last.top() and first.height() < 40  # and cut above and below
