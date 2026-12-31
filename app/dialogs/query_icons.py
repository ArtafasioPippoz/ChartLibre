"""The drawings of the table operations and of the four joins, after JMP's Tables menu.

Two colours: the text's own ink, and blue for what the operation makes or takes.
"""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

#: What the operation makes: the badges' blue.
ACCENT = "#0A7AFF"
#: The pixels a point of a drawing has: sharp on every screen.
_RATIO = 3

_ARROW = '<path d="M13.5 16H18M16.2 13.6L18.6 16L16.2 18.4"/>'

#: Each drawing in a 32 x 32 box: lines in {ink}, {blue} for the result.
_DRAWINGS: dict[str, str] = {
    # The window's own, on the Tables toolbar: one table made into another.
    "table_operations": '<rect x="2.5" y="5" width="15" height="13" rx="2"/><path d="M2.5 9.4H17.5M10 5V18M2.5 13.7H17.5"/>'
                        '<path d="M22 6.5C25.5 6.5 27 8.5 27 11.5M24.8 9.6L27 11.8L29.2 9.6" stroke="{blue}"/>'
                        '<rect x="14.5" y="15" width="15" height="13" rx="2" fill="{blue}" stroke="{blue}"/>'
                        '<path d="M14.5 19.4H29.5M22 15V28M14.5 23.7H29.5" stroke="#ffffff" stroke-width="1.2"/>',
    # A column and a row picked out of a table.
    "select": '<rect x="12" y="5" width="8" height="22" fill="{blue}" fill-opacity=".85" stroke="none"/>'
              '<rect x="4" y="5" width="24" height="22" rx="2.5"/><path d="M4 12H28M4 19.5H28M12 5V27M20 5V27"/>',
    # Two tables side by side on a shared column.
    "join": '<rect x="12.5" y="6" width="7" height="20" fill="{blue}" fill-opacity=".85" stroke="none"/>'
            '<rect x="3" y="6" width="16.5" height="20" rx="2.5"/><rect x="12.5" y="6" width="16.5" height="20" rx="2.5"/>'
            '<path d="M3 12.5H29"/>',
    # One table under another.
    "union": '<rect x="6" y="4" width="20" height="10.5" rx="2"/><path d="M6 9.2H26M16 4V14.5"/>'
             '<g stroke="{blue}"><rect x="6" y="17.5" width="20" height="10.5" rx="2"/><path d="M6 22.7H26M16 17.5V28"/></g>',
    # Three short columns made one long one.
    "stack": '<path d="M3 11H11.5V21H3ZM5.8 11V21M8.7 11V21"/>' + _ARROW +
             '<path d="M22 4H28V28H22Z" fill="{blue}" fill-opacity=".85" stroke="{blue}"/>'
             '<path d="M22 12H28M22 20H28" stroke="#ffffff"/>',
    # One long column made three short ones.
    "split": '<path d="M4 4H10V28H4ZM4 12H10M4 20H10"/>' + _ARROW +
             '<path d="M20.5 11H29.5V21H20.5Z" fill="{blue}" fill-opacity=".85" stroke="{blue}"/>'
             '<path d="M23.5 11V21M26.5 11V21" stroke="#ffffff"/>',
    # A row turned into a column.
    "transpose": '<rect x="10" y="4" width="18" height="6" rx="1.5"/><path d="M16 4V10M22 4V10"/>'
                 '<path d="M4 10.5H10V28.5H4ZM4 16.5H10M4 22.5H10" fill="{blue}" fill-opacity=".85" stroke="{blue}"/>'
                 '<path d="M4 16.5H10M4 22.5H10" stroke="#ffffff"/>'
                 '<path d="M24 14.5C24 20 20.5 23 15 23M17.6 20.2L14.8 23L17.6 25.8"/>',
    # One value changed for another.
    "recode": '<rect x="3" y="6" width="9" height="20" rx="1.5"/><path d="M3 12.7H12M3 19.3H12"/>'
              '<path d="M5 16H10" stroke-width="2.2"/>' + _ARROW +
              '<rect x="20.5" y="6" width="9" height="20" rx="1.5"/>'
              '<rect x="20.5" y="12.7" width="9" height="6.6" fill="{blue}" fill-opacity=".85" stroke="{blue}"/>',
    # A run of numbers cut into intervals.
    "bin": '<path d="M3 27H29"/><g fill="{blue}" fill-opacity=".85" stroke="none"><rect x="5" y="18" width="4.6" height="8"/>'
           '<rect x="11" y="11" width="4.6" height="15"/><rect x="17" y="6" width="4.6" height="20"/>'
           '<rect x="23" y="14" width="4.6" height="12"/></g>',
    # Rows brought together into one sum.
    "group": '<path d="M3 6H11M3 11H11M3 21H11M3 26H11"/><path d="M13 5C15.5 5 14 8.5 16 8.5C14 8.5 15.5 12 13 12'
             'M13 20C15.5 20 14 23.5 16 23.5C14 23.5 15.5 27 13 27"/>'
             '<path d="M28.5 10V8H20.5L25 16L20.5 24H28.5V22" stroke="{blue}" stroke-width="2.2"/>',
    # A few rows drawn at random: a die.
    "sample": '<rect x="5" y="5" width="22" height="22" rx="4.5"/><g fill="{blue}" stroke="none">'
              '<circle cx="11" cy="11" r="2.3"/><circle cx="21" cy="11" r="2.3"/><circle cx="16" cy="16" r="2.3"/>'
              '<circle cx="11" cy="21" r="2.3"/><circle cx="21" cy="21" r="2.3"/></g>',
    # Rows from the shortest to the longest, downwards.
    "sort": '<path d="M4 8H9M4 13.3H12M4 18.7H15M4 24H18" stroke-width="2"/>'
            '<path d="M25 7V25M21.2 21.2L25 25L28.8 21.2" stroke="{blue}" stroke-width="2"/>',
    # The highest rows, over a line, kept.
    "top": '<g fill="{blue}" fill-opacity=".85" stroke="none"><rect x="4" y="4.5" width="24" height="4.6" rx="1"/>'
           '<rect x="4" y="10.6" width="19" height="4.6" rx="1"/></g><path d="M3 18H29" stroke-dasharray="2.4 2.6"/>'
           '<rect x="4" y="21" width="13" height="2.6" rx="1"/><rect x="4" y="26" width="8" height="2.6" rx="1"/>',
    # Of two equal rows, one struck out.
    "unique": '<rect x="4" y="5" width="24" height="9" rx="2" fill="{blue}" fill-opacity=".85" stroke="{blue}"/>'
              '<path d="M12 5V14M20 5V14" stroke="#ffffff"/>'
              '<rect x="4" y="18" width="24" height="9" rx="2" stroke-dasharray="2.4 2.4"/><path d="M12.5 19.5L19.5 25.5M19.5 19.5L12.5 25.5"/>',
    # A table with an empty cell filled.
    "no_missing": '<rect x="4" y="5" width="24" height="22" rx="2.5"/><path d="M4 12.3H28M4 19.6H28M12 5V27M20 5V27"/>'
                  '<rect x="12" y="12.3" width="8" height="7.3" fill="{blue}" fill-opacity=".85" stroke="{blue}"/>'
                  '<path d="M16 14V18M14 16H18" stroke="#ffffff"/>',
    # A table and one column more.
    "new_column": '<rect x="3" y="5" width="15" height="22" rx="2.5"/><path d="M3 12.3H18M3 19.6H18M10.5 5V27"/>'
                  '<rect x="21" y="5" width="8" height="22" rx="2" fill="{blue}" fill-opacity=".85" stroke="{blue}"/>'
                  '<path d="M25 13V19M22.8 16H27.2" stroke="#ffffff"/>',
    # Two tables, not equal.
    "compare": '<rect x="2.5" y="6" width="8.5" height="20" rx="2"/><path d="M2.5 12.7H11M2.5 19.3H11"/>'
               '<rect x="21" y="6" width="8.5" height="20" rx="2"/><path d="M21 12.7H29.5M21 19.3H29.5"/>'
               '<path d="M13.5 14H18.5M13.5 18H18.5M17.6 11L14.4 21" stroke="{blue}" stroke-width="1.8"/>',
    # A text cut in three.
    "split_text": '<rect x="3" y="4.5" width="26" height="8" rx="2"/><path d="M7 8.5H10M14.5 8.5H17.5M22 8.5H25"/>'
                  '<path d="M16 14.5V18.5M13.9 16.6L16 18.7L18.1 16.6"/>'
                  '<g fill="{blue}" fill-opacity=".85" stroke="{blue}"><rect x="3" y="20.5" width="6.6" height="7.5" rx="1.5"/>'
                  '<rect x="12.7" y="20.5" width="6.6" height="7.5" rx="1.5"/><rect x="22.4" y="20.5" width="6.6" height="7.5" rx="1.5"/></g>',
    # A calendar's page, one day picked.
    "date_parts": '<rect x="4" y="6" width="24" height="21.5" rx="3"/><path d="M4 12.5H28M10 3.5V8M22 3.5V8"/>'
                  '<g fill="#8a8a8e" stroke="none"><circle cx="10" cy="17" r="1.5"/><circle cx="16" cy="17" r="1.5"/>'
                  '<circle cx="22" cy="17" r="1.5"/><circle cx="10" cy="23" r="1.5"/></g>'
                  '<rect x="13.6" y="20" width="10.8" height="5.4" rx="1.6" fill="{blue}" stroke="none"/>',
    # A statement written by hand.
    "user": '<rect x="3.5" y="5" width="25" height="22" rx="3"/><path d="M3.5 10.5H28.5"/>'
            '<path d="M8.5 15L12 18.2L8.5 21.4M15 21.6H22" stroke="{blue}" stroke-width="2.2"/>',
}

_LEFT_CIRCLE, _RIGHT_CIRCLE = '<circle cx="12" cy="16" r="8"/>', '<circle cx="20" cy="16" r="8"/>'
_BOTH = _LEFT_CIRCLE + _RIGHT_CIRCLE
_FILL = '<g fill="{blue}" fill-opacity=".85" stroke="none">'
#: The four joins as two circles, blue where the rows are kept.
_DRAWINGS |= {
    "join_inner": _FILL + '<path d="M16 9.07A8 8 0 0 1 16 22.93A8 8 0 0 1 16 9.07Z"/></g>' + _BOTH,
    "join_left": _FILL + _LEFT_CIRCLE + "</g>" + _BOTH,
    "join_right": _FILL + _RIGHT_CIRCLE + "</g>" + _BOTH,
    "join_full_outer": '<g fill="{blue}" stroke="none">' + _BOTH + "</g>" + _BOTH,
}


def operation_icon(name: str, ink: str, *, size: int = 28) -> QIcon:
    """The drawing *name* at *size* points, its lines in *ink*."""
    body = _DRAWINGS[name].replace("{blue}", ACCENT)
    document = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><g fill="none" stroke="{ink}" '
                f'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">{body}</g></svg>')
    pixmap = QPixmap(size * _RATIO, size * _RATIO)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(document.encode("utf-8"))).render(painter, QRectF(pixmap.rect()))
    painter.end()
    pixmap.setDevicePixelRatio(_RATIO)
    return QIcon(pixmap)
