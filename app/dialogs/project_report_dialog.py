"""Project report: the whole project as one HTML or PDF file.

The report is built by app/utils/project_report.py; this asks what to put in
it and writes it. HTML is one self-contained file, its pictures inside it -
SVG keeps them vector. The PDF is the same page laid out by Qt's own rich
text engine on A4 pages; that engine takes pictures as bitmaps only, so each
figure there is a text object of its own that paints the figure's SVG with
QSvgRenderer - on a QPdfWriter that stays vector, paths and text, sharp at
any zoom; the axes' clipping, which QtSvg ignores, is set on the painter
(app/utils/report_svg.py). A figure whose SVG cannot be read, or that uses
SVG filters, falls back to a 300-dpi PNG.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Collection
from pathlib import Path

from PySide6.QtCore import QByteArray, QMarginsF, QRectF, QSizeF, Qt, QUrl
from PySide6.QtGui import (
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPyTextObject,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTransform,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QSpinBox,
    QWidget,
)

from app.data.sqlite_repo import DatabaseError, SqliteRepo
from app.dialogs.two_panels_dialog_base import PanelDialog
from app.utils.logger import applogger
from app.styles.style import TitledCard, load_icon, stdSizeAndlayout
from app.utils.dialog_state import restore_dialog_state, save_dialog_state, stored_dialog_state
from app.utils.i18n import _
from app.utils.project_report import (
    REPORT_DPI,
    REPORT_MIN_SHARP_DPI,
    ProjectReport,
    build_project_report,
    figure_file_stem,
    render_figure_bytes,
    write_report_html,
)
from app.utils.messages import choose
from app.utils.startup import PROJECT_FILE_FILTER
from app.utils.report_svg import HEAVY_FIGURE_ELEMENTS, drawing_size, split_runs
from app.utils.report_svg import unsupported as svg_unsupported

_STATE_KEY = "project_report_dialog"
#: Stored beside the dialog's entries once they were saved with the sharp
#: defaults (SVG, 300 dpi): entries saved before - PNG at 150 dpi - are
#: raised to them once, then the user's own choice stands.
_SHARP_MARK = "sharp_pictures"

#: Points per millimetre, for the PDF page margins.
_MARGIN_MM = 15.0


#: The text object kind of a vector figure in the PDF's document, and the
#: properties of its character: the picture's name and its width in points.
_SVG_OBJECT = int(QTextFormat.ObjectTypes.UserObject.value) + 1
_SVG_NAME = int(QTextFormat.Property.UserProperty.value) + 1
_SVG_WIDTH = int(QTextFormat.Property.UserProperty.value) + 2


_NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def _transform(text: str) -> QTransform:
    """An SVG ``transform`` attribute as a QTransform (matplotlib writes translate, scale and matrix)."""
    result = QTransform()
    for name, arguments in re.findall(r"(\w+)\s*\(([^)]*)\)", text or ""):
        values = [float(value) for value in re.findall(_NUMBER, arguments)]
        if name == "translate" and values:
            step = QTransform.fromTranslate(values[0], values[1] if len(values) > 1 else 0.0)
        elif name == "scale" and values:
            step = QTransform.fromScale(values[0], values[1] if len(values) > 1 else values[0])
        elif name == "matrix" and len(values) == 6:
            step = QTransform(*values)
        else:
            continue
        result = step * result  # the later transform applies first, inside the earlier
    return result


def _svg_path(d: str) -> QPainterPath:
    """An SVG path's ``d`` as a QPainterPath: the absolute M, L, Q, C and Z matplotlib writes."""
    path = QPainterPath()
    tokens = re.findall(rf"[MLQCZmlqcz]|{_NUMBER}", d)
    command, index = "M", 0
    while index < len(tokens):
        if tokens[index].isalpha():
            command = tokens[index].upper()
            index += 1
            if command == "Z":
                path.closeSubpath()
            continue
        count = {"M": 2, "L": 2, "Q": 4, "C": 6}.get(command, 0)
        values = [float(value) for value in tokens[index:index + count]]
        index += count
        if len(values) < count or not count:
            break
        if command == "M":
            path.moveTo(*values)
            command = "L"
        elif command == "L":
            path.lineTo(*values)
        elif command == "Q":
            path.quadTo(*values)
        else:
            path.cubicTo(*values)
    return path


class _VectorFigure:
    """One figure's SVG, cut into runs QtSvg can paint (app/utils/report_svg.py), each with its clip."""

    def __init__(self, svg: bytes) -> None:
        self.runs: list[tuple[QSvgRenderer, QPainterPath | None]] = []
        for run in split_runs(svg):
            renderer = QSvgRenderer(QByteArray(run.svg))
            if not renderer.isValid():
                raise ValueError("unreadable SVG")
            clip = None
            if run.clip is not None:
                clip = QPainterPath()
                if run.clip.rect is not None:
                    clip.addRect(QRectF(*run.clip.rect))
                else:
                    clip = _svg_path(run.clip.path)
                clip = _transform(run.clip.transform).map(clip)
            self.runs.append((renderer, clip))
        self.view = self.runs[0][0].viewBoxF() if self.runs else QRectF()
        if self.view.isEmpty():
            raise ValueError("SVG without a size")

    def paint(self, painter: QPainter, rect: QRectF) -> None:
        to_rect = QTransform.fromTranslate(rect.x(), rect.y())
        to_rect.scale(rect.width() / self.view.width(), rect.height() / self.view.height())
        to_rect.translate(-self.view.x(), -self.view.y())
        for renderer, clip in self.runs:
            painter.save()
            if clip is not None:
                painter.setClipPath(to_rect.map(clip), Qt.ClipOperation.IntersectClip)
            renderer.render(painter, rect)
            painter.restore()


class _SvgFigure(QPyTextObject):
    """Lays out and paints the figures' SVG in a QTextDocument: vector on any painter."""

    def __init__(self, figures: dict[str, _VectorFigure]) -> None:
        super().__init__()
        self._figures = figures

    def intrinsicSize(self, _document: QTextDocument, _position: int, text_format: QTextFormat) -> QSizeF:
        view = self._figures[str(text_format.property(_SVG_NAME))].view
        width = float(text_format.doubleProperty(_SVG_WIDTH))
        return QSizeF(width, width * view.height() / view.width())

    def drawObject(self, painter: QPainter, rect: QRectF, _document: QTextDocument, _position: int,
                   text_format: QTextFormat) -> None:
        self._figures[str(text_format.property(_SVG_NAME))].paint(painter, rect)


def _vector_figures(document: QTextDocument, renderers: dict[str, _VectorFigure]) -> int:
    """Put a vector figure object in place of every picture of *document* named in
    *renderers*, at the width the picture had - no wider than the page's text,
    the figure's own proportions. Returns how many were put in.

    The object is one character on its line: a line never splits across pages,
    so neither does the figure.
    """
    available = document.pageSize().width() - 2 * document.documentMargin()
    found: list[tuple[int, int, str, float]] = []
    block = document.begin()
    while block.isValid():
        iterator = block.begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            if fragment.isValid() and fragment.charFormat().isImageFormat():
                image = fragment.charFormat().toImageFormat()
                if image.name() in renderers:
                    width = image.width() if image.width() > 0 else available
                    found.append((fragment.position(), fragment.length(), image.name(), min(width, available)))
            iterator += 1
        block = block.next()
    cursor = QTextCursor(document)
    for position, length, name, width in reversed(found):  # from the end: earlier positions stay put
        cursor.setPosition(position)
        cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
        text_format = QTextCharFormat()
        text_format.setObjectType(_SVG_OBJECT)
        text_format.setProperty(_SVG_NAME, name)
        text_format.setProperty(_SVG_WIDTH, float(width))
        cursor.insertText(chr(0xFFFC), text_format)
    return len(found)


def write_report_pdf(
    report: ProjectReport, path: Path | str, *, png_fallback: Callable[[str], bytes | None] | None = None,
    raster: Collection[str] = (),
) -> Path:
    """Lay *report* out on A4 pages and write it as a PDF.

    SVG pictures go in vector; one whose SVG cannot be read or drawn, or
    named in *raster*, is drawn from ``png_fallback(name)``, a PNG of the
    same figure, when given.
    """
    target = Path(path)
    if target.suffix.lower() != ".pdf":
        target = target.with_name(target.name + ".pdf")
    writer = QPdfWriter(str(target))
    writer.setResolution(300)
    writer.setTitle(report.title)
    writer.setCreator("ChartLibre")
    writer.setPageLayout(QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
        QMarginsF(_MARGIN_MM, _MARGIN_MM, _MARGIN_MM, _MARGIN_MM), QPageLayout.Unit.Millimeter,
    ))
    document = QTextDocument()
    figures: dict[str, _VectorFigure] = {}
    for name, data in report.images.items():
        if name.endswith(".svg"):
            try:
                if name in raster:
                    raise ValueError("PNG asked for it")
                if svg_unsupported(data):
                    raise ValueError("it uses SVG filters (Gouraud shading)")
                figures[name] = _VectorFigure(data)
                continue
            except (ValueError, ET.ParseError) as exc:
                applogger.warning("Report PDF: %s drawn as PNG - %s", name, exc)
            data = (png_fallback(name) if png_fallback is not None else None) or b""
        image = QImage.fromData(data)
        if not image.isNull():
            document.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), image)
    # A page does not scroll: a table wider than it was cut at its right edge. Let its words wrap here;
    # a number has no space to break at.
    document.setHtml(report.html.replace("white-space:nowrap;", "white-space:normal;"))
    # The page's own width in points, so the HTML's 620-pixel pictures fit it.
    page = writer.pageLayout().paintRect(QPageLayout.Unit.Point)
    document.setPageSize(QSizeF(page.width(), page.height()))
    handler = _SvgFigure(figures)
    document.documentLayout().registerHandler(_SVG_OBJECT, handler)
    _vector_figures(document, figures)
    document.print_(writer)
    return target


class ProjectReportDialog(PanelDialog):
    """Ask what the report holds and in which format, then write it.

    With *figure_id*, the report of that one chart - its picture and notes -
    which is the chart menu's "Export report": the same dialog and writer,
    without the project's tables and history.
    """

    def __init__(self, repo: SqliteRepo, parent: QWidget | None = None, *, figure_id: int | None = None,
                 untitled: bool = False) -> None:
        super().__init__(parent, title=_("Export report") if figure_id is not None else _("Export project"),
                         icon=load_icon("save"))
        self._repo = repo
        self._figure_id = figure_id
        self.written: Path | None = None
        #: The project itself asked for (.dhub): where, and whether to go on in the copy. The window writes it.
        self.project_copy: tuple[Path, bool] | None = None
        root = self.body_layout
        # Titled frames as in the rest of the application: the title above
        # its box, not inside it.
        report = TitledCard(self, _("Report") if figure_id is not None else _("Export"), "projectReportCard")
        form = self._form = QFormLayout()
        stdSizeAndlayout(form)
        report.card.layout().addLayout(form)

        self._format_combo = QComboBox(report.card)
        self._format_combo.addItem(_("HTML - one file, opens in any browser"), "html")
        self._format_combo.addItem(_("PDF - A4 pages"), "pdf")
        if figure_id is None:
            self._format_combo.addItem(_("Excel - the tables' data, a sheet each"), "xlsx")
            self._format_combo.addItem(_("ChartLibre project - a copy of everything"), "dhub")
        form.addRow(_("Format"), self._format_combo)

        self._image_combo = QComboBox(report.card)
        self._image_combo.addItem(_("SVG - sharp at any zoom"), "svg")
        self._image_combo.addItem(_("PNG"), "png")
        self._image_combo.setToolTip(_("SVG keeps the figures vector, sharp at any zoom; PNG draws them at the resolution below - lighter for figures with very many points."))
        form.addRow(_("Pictures"), self._image_combo)

        self._dpi_spin = QSpinBox(report.card)
        self._dpi_spin.setRange(72, 600)
        self._dpi_spin.setSingleStep(25)
        self._dpi_spin.setValue(REPORT_DPI)
        self._dpi_spin.setSuffix(" dpi")
        self._dpi_spin.setToolTip(_("The resolution of PNG pictures."))
        form.addRow(_("Resolution"), self._dpi_spin)

        self._status = QLabel(
            _("The chart is drawn again, with its notes.") if figure_id is not None
            else _("Every figure is drawn again, with its notes."),
            report.card,
        )
        self._status.setProperty("muted", True)
        self._status.setWordWrap(True)
        report.card.layout().addWidget(self._status)
        root.addWidget(report, 0)

        contents = TitledCard(self, _("Contents"), "projectReportContentsCard")
        self._tables_check = QCheckBox(_("The tables, their size and notes"), contents.card)
        self._tables_check.setChecked(True)
        self._history_check = QCheckBox(_("The operation history"), contents.card)
        self._history_check.setChecked(True)
        self._queries_check = QCheckBox(_("The results of the saved queries"), contents.card)
        self._queries_check.setChecked(True)
        self._generated_check = QCheckBox(_("The tables written by the analyses"), contents.card)
        # An untitled project gets its name this way: the copy is the project then.
        self._open_copy_check = QCheckBox(_("Go on working in the copy"), contents.card)
        self._open_copy_check.setChecked(untitled)
        #: What each format lets one choose.
        self._choices = {"html": (self._tables_check, self._history_check),
                         "pdf": (self._tables_check, self._history_check),
                         "xlsx": (self._queries_check, self._generated_check), "dhub": (self._open_copy_check,)}
        for check in (self._tables_check, self._history_check, self._queries_check, self._generated_check,
                      self._open_copy_check):
            contents.card.layout().addWidget(check)
        root.addWidget(contents, 0)
        # One chart: its picture and notes; the project's tables and history
        # are not about it.
        contents.setVisible(figure_id is None)
        root.addStretch(1)

        self.add_action("save", self._export,
                        presentation=(load_icon("save"), _("Export…"), _("Choose where to save the file")))
        self.add_action("close", self.reject)

        restore_dialog_state(self, _STATE_KEY)
        if self._format_combo.currentIndex() < 0:  # the whole project's last format is not one of a chart's
            self._format_combo.setCurrentIndex(0)
        self._open_copy_check.setChecked(untitled)  # each time anew: a copy is not always to work in
        if stored_dialog_state(_STATE_KEY) and not stored_dialog_state(_STATE_KEY).get(_SHARP_MARK):
            # Saved with the old soft defaults: vector pictures, and PNG no softer than 200 dpi.
            self._image_combo.setCurrentIndex(self._image_combo.findData("svg"))
            if self._dpi_spin.value() < REPORT_MIN_SHARP_DPI:
                self._dpi_spin.setValue(REPORT_DPI)
        self._format_combo.currentIndexChanged.connect(self._refresh)
        self._image_combo.currentIndexChanged.connect(self._refresh)
        self._refresh()

    def _refresh(self, *_args: object) -> None:
        self._dpi_spin.setEnabled(self._image_combo.currentData() == "png")
        if self._figure_id is not None:
            return
        kind = str(self._format_combo.currentData() or "html")
        for field in (self._image_combo, self._dpi_spin):
            self._form.setRowVisible(field, kind in ("html", "pdf"))
        shown = self._choices[kind]
        for checks in self._choices.values():
            for check in checks:
                check.setVisible(check in shown)
        self._status.setText({
            "xlsx": _("Only the data, without charts: hidden rows too, formulas and formats not."),
            "dhub": _("The tables, the charts and the history, to open in ChartLibre again."),
        }.get(kind, _("Every figure is drawn again, with its notes.")))

    def _heavy_figures(self, report: ProjectReport) -> list[str]:
        """The report's SVG pictures with very many points, which would make a heavy vector PDF."""
        return [name for name, data in report.images.items()
                if name.endswith(".svg") and drawing_size(data) > HEAVY_FIGURE_ELEMENTS]

    def _figure_title(self, picture: str) -> str:
        match = re.fullmatch(r"figure-(\d+)\.\w+", picture)
        return (self._repo.get_figure_title(int(match.group(1))) if match else None) or picture

    def _png_of(self, picture: str) -> bytes | None:
        """The PNG of the figure a report picture (``figure-<id>.svg``) shows, at the dialog's resolution."""
        match = re.fullmatch(r"figure-(\d+)\.\w+", picture)
        if match is None:
            return None
        return render_figure_bytes(self._repo, int(match.group(1)), image_format="png", dpi=self._dpi_spin.value())

    def _export_data(self, kind: str, stem: str) -> None:
        """The project's data as a workbook, written here; or the project itself, which the window copies."""
        path, _filter = QFileDialog.getSaveFileName(
            self, _("Export project"), f"{stem}.{kind}",
            _("Excel workbook (*.xlsx)") if kind == "xlsx" else PROJECT_FILE_FILTER)
        if not path:
            return
        if kind == "dhub":
            target = SqliteRepo.ensure_dhub_extension(Path(path))
            if self._repo.db_path is not None and target.resolve() == Path(self._repo.db_path).resolve():
                self._status.setText(_("This is the project that is open: choose another name."))
                return
            self.project_copy = target, self._open_copy_check.isChecked()
        else:
            from app.utils.excel_export import exported_sources, write_tables_workbook

            names = exported_sources(self._repo, queries=self._queries_check.isChecked(),
                                     generated=self._generated_check.isChecked())
            if not names:
                self._status.setText(_("There are no tables to export."))
                return
            self._status.setText(_("Writing the tables…"))
            self._status.repaint()
            try:
                self.written = write_tables_workbook(self._repo, Path(path), names)
            except (OSError, ValueError, DatabaseError) as exc:
                applogger.exception("Excel export failed")
                self._status.setText(_("Could not write the file: {reason}").format(reason=exc))
                return
            applogger.info("Tables exported: %s (%d sheets)", self.written, len(names))
        save_dialog_state(self, _STATE_KEY, {_SHARP_MARK: True})
        self.accept()

    def _export(self) -> None:
        kind = str(self._format_combo.currentData() or "html")
        stem = Path(str(self._repo.db_path)).stem if self._repo.db_path else "report"
        if self._figure_id is not None:
            stem = figure_file_stem(self._repo, self._figure_id)
        if kind in ("xlsx", "dhub"):
            self._export_data(kind, stem)
            return
        file_filter = _("HTML page (*.html)") if kind == "html" else _("PDF Document (*.pdf)")
        path, _filter = QFileDialog.getSaveFileName(self, _("Project report"), f"{stem}.{kind}", file_filter)
        if not path:
            return
        # Said in the dialog rather than with a wait cursor: setOverrideCursor
        # crashed the application on macOS 27 (Qt builds that cursor from an
        # image, and CoreGraphics refused the image).
        self._status.setText(_("Drawing every figure and writing the report…"))
        self._status.repaint()
        try:
            report = build_project_report(
                self._repo,
                image_format=str(self._image_combo.currentData() or "svg"),
                dpi=self._dpi_spin.value(),
                include_tables=self._figure_id is None and self._tables_check.isChecked(),
                include_history=self._figure_id is None and self._history_check.isChecked(),
                figure_ids=None if self._figure_id is None else [self._figure_id],
            )
            raster: list[str] = []
            heavy = self._heavy_figures(report) if kind == "pdf" else []
            if heavy:
                answer = choose(self, "report.heavy_vector_figures",
                                [_("Use PNG for these figures"), _("Keep them vector")],
                                figures="\n".join(f"- {self._figure_title(name)}" for name in heavy),
                                limit=f"{HEAVY_FIGURE_ELEMENTS:,}")
                if answer is None:
                    self._status.setText(_("Export cancelled."))
                    return
                raster = heavy if answer == 0 else []
            self.written = (write_report_html(report, path) if kind == "html"
                            else write_report_pdf(report, path, png_fallback=self._png_of, raster=raster))
        except (OSError, ValueError, DatabaseError) as exc:
            applogger.exception("Project report failed")
            self._status.setText(_("Could not write the report: {reason}").format(reason=exc))
            return
        for name, reason in report.failures:
            applogger.warning("Report: figure %r could not be drawn - %s", name, reason)
        applogger.info("Project report written: %s (%d figures)", self.written, len(report.images))
        save_dialog_state(self, _STATE_KEY, {_SHARP_MARK: True})
        self.accept()
