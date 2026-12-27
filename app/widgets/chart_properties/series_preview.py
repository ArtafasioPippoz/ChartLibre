"""The preview in Series properties: a small picture of the series' line and markers together, drawn by Matplotlib
with the style the editors hold, as the chart type draws them - a line with its points, bars, or a box plot."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import numpy as np
from matplotlib import rcParams
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import is_color_like
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.patches import Rectangle
from matplotlib.transforms import IdentityTransform
from PySide6.QtGui import QImage, QPainter, QPaintEvent
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.plugin_api.charts import dashes, markers, picture_markers
from app.plugin_api.charts.kwarg_spec import DEFAULT
from app.utils.i18n import _
from app.utils.logger import applogger

#: How much larger than on the chart: a thin line's ends and corners can be told apart.
ENLARGED = 1.6
_DPI = 96.0


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class SeriesPreview(QWidget):
    """*read* gives the series' style as the editors hold it. ``kind`` is the chart's (SeriesPreview of its class):
    "line", "points" (the same, its Default a marker), "bars" or "box"; ``colour`` what the palette gives a series without one; ``options`` the axis' own."""

    def __init__(self, read: Callable[[], Mapping[str, Any]], parent: QWidget | None = None, *,
                 repo: Callable[[], Any] | None = None) -> None:
        super().__init__(parent)
        self._read = read
        self._repo = repo or (lambda: None)
        self.kind = "line"
        self.colour = ""
        self.options: Mapping[str, Any] = {}
        self.setObjectName("seriesPreview")
        self.setFixedHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(_("Preview of the series"))
        self.setToolTip(_("How the series is drawn, enlarged."))

    # -- what the style says
    def _line(self, style: Mapping[str, Any]) -> dict[str, Any] | None:
        """The keywords of the line; None for no line."""
        text = str(style.get("linestyle") or "").strip().lower()
        if text in ("", "none"):
            return None
        drawn = rcParams["lines.linestyle"] if text == DEFAULT else dashes.solid_unless_set(style["linestyle"])
        if str(drawn).strip().lower() in ("", "none"):
            return None
        width = _number(style.get("linewidth")) or float(rcParams["lines.linewidth"])
        return {"linestyle": drawn, "linewidth": width * ENLARGED, **dashes.line_ends(style)}

    def _points(self, style: Mapping[str, Any], face: str) -> dict[str, Any] | None:
        """The keywords of the markers; None for no markers. "marker" may be a picture's "image:<name>"."""
        raw = style.get("marker")
        text = str(raw or "").strip()
        if text.lower() in ("", "none"):
            return None
        usual = str(rcParams["lines.marker" if self.kind == "line" else "scatter.marker"])
        if text.lower() == DEFAULT and usual.strip().lower() in ("", "none"):
            return None  # the style's line has no markers
        size = _number(style.get("markersize")) or float(rcParams["lines.markersize"])
        fill = str(style.get("markercolor") or "")
        fill = fill if is_color_like(fill) else face
        found = {"marker": text if picture_markers.is_picture(text) else markers.drawn_or(text, usual),
                 "markersize": min(size * ENLARGED, 0.8 * self.height() * 72 / _DPI), "markerfacecolor": fill,
                 "markeredgecolor": fill, **markers.edge_of(style)}
        if "markeredgewidth" in found:
            found["markeredgewidth"] *= ENLARGED
        return found

    # -- drawing
    def _add_points(self, figure: Figure, xs: Any, ys: Any, points: dict[str, Any]) -> None:
        marker = points["marker"]
        if isinstance(marker, str) and picture_markers.is_picture(marker):
            with picture_markers.pictures_from(getattr(self._repo(), "get_image", None)):
                pixels = picture_markers.picture(marker, points["markersize"], figure.dpi, points["markerfacecolor"])
            if pixels is not None:
                zoom = points["markersize"] / 72 * figure.dpi / max(pixels.shape[:2]) * 72 / figure.dpi
                for x, y in zip(xs, ys):
                    figure.add_artist(AnnotationBbox(OffsetImage(pixels, zoom=zoom), (x, y), frameon=False, pad=0,
                                                     xycoords="figure pixels"))
            return
        figure.add_artist(Line2D(xs, ys, linestyle="none", transform=IdentityTransform(), zorder=3, **points))

    def _draw_line(self, figure: Figure, width: float, height: float, style: Mapping[str, Any], colour: str) -> None:
        line, points = self._line(style), self._points(style, colour)
        xs = np.linspace(0.08, 0.92, 7) * width
        ys = np.array([0.3, 0.3, 0.7, 0.7, 0.3, 0.3, 0.7]) * height  # flat and rising: the corners and the steps show
        if style.get("fill_shape"):
            figure.add_artist(Rectangle((xs[0], 0.3 * height), xs[-1] - xs[0], 0.4 * height, color=colour, alpha=0.3,
                                        linewidth=0, transform=IdentityTransform()))
        if line is not None:
            step = str(style.get("drawstyle") or "default")
            figure.add_artist(Line2D(xs, ys, color=colour, transform=IdentityTransform(), drawstyle=step, **line))
        if points is not None:
            every = max(1, int(_number(style.get("markevery")) or 1))
            self._add_points(figure, xs[::every], ys[::every], points)

    def _draw_bars(self, figure: Figure, width: float, height: float, style: Mapping[str, Any], colour: str) -> None:
        text = str(style.get("linestyle") or "").strip().lower()
        edge = str(self.options.get("edgecolor") or "")
        if not is_color_like(edge):
            edge = str(rcParams["patch.edgecolor"]) if rcParams["patch.force_edgecolor"] else "none"
        thick = _number(self.options.get("linewidth"))
        thick = float(rcParams["patch.linewidth"]) if thick is None else thick
        solid = text in ("", DEFAULT)
        looks = {"linestyle": "-" if solid else dashes.solid_unless_set(style["linestyle"]),
                 "linewidth": 0 if text == "none" else thick * ENLARGED}
        for place, share in enumerate((0.45, 0.8, 0.6)):
            figure.add_artist(Rectangle(((0.26 + 0.18 * place) * width, 0.08 * height), 0.12 * width, share * height,
                                        facecolor=colour, edgecolor=edge, transform=IdentityTransform(), **looks))

    def _draw_box(self, figure: Figure, width: float, height: float, style: Mapping[str, Any], colour: str) -> None:
        """A box plot lying down: the line is its outline, whiskers, caps and median; the markers its outliers."""
        middle, half = 0.5 * height, 0.27 * height
        text = str(style.get("linestyle") or "").strip().lower()
        looks = {"linestyle": "-" if text in ("", "none", DEFAULT) else dashes.solid_unless_set(style["linestyle"])}
        thick = _number(style.get("linewidth"))

        def width_of(part: str) -> float:
            return ENLARGED * (thick or float(rcParams[f"boxplot.{part}props.linewidth"]))

        def line(xs: Any, ys: Any, part: str) -> None:
            shade = rcParams[f"boxplot.{part}props.color"]
            figure.add_artist(Line2D(np.array(xs) * width, ys, color=shade, linewidth=width_of(part),
                                     transform=IdentityTransform(), zorder=2.5, **looks))

        figure.add_artist(Rectangle((0.34 * width, middle - half), 0.26 * width, 2 * half, facecolor=colour,
                                    edgecolor=rcParams["boxplot.boxprops.color"], linewidth=width_of("box"),
                                    transform=IdentityTransform(), **looks))
        line((0.45, 0.45), (middle - half, middle + half), "median")
        for inner, outer in ((0.34, 0.2), (0.6, 0.78)):
            line((inner, outer), (middle, middle), "whisker")
            line((outer, outer), (middle - half / 2, middle + half / 2), "cap")
        shown = str(style.get("marker") or DEFAULT)  # unset draws the style's
        flier = {"marker": rcParams["boxplot.flierprops.marker"], "markeredgecolor": rcParams[
            "boxplot.flierprops.markeredgecolor"], "markerfacecolor": rcParams["boxplot.flierprops.markerfacecolor"]}
        points = self._points({**style, "marker": shown, "markercolor": None}, "black")
        if points is not None:
            points["marker"] = markers.drawn_or(shown, flier["marker"])
            points["markerfacecolor"] = flier["markerfacecolor"]
            points["markeredgecolor"] = markers.edge_of(style).get("markeredgecolor", flier["markeredgecolor"])
            self._add_points(figure, np.array((0.1, 0.86, 0.92)) * width, np.full(3, middle), points)

    def image(self) -> QImage:
        """The preview as drawn now, at the screen's resolution."""
        ratio = self.devicePixelRatioF()
        width, height = max(40.0, self.width() * ratio), self.height() * ratio
        figure = Figure(figsize=(width / (_DPI * ratio), height / (_DPI * ratio)), dpi=_DPI * ratio)
        # The chart's own paper: a colour is judged on what it is drawn on.
        paper = str(rcParams["axes.facecolor"])
        figure.set_facecolor(paper if paper != "none" else str(rcParams["figure.facecolor"]))
        canvas = FigureCanvasAgg(figure)
        style = self._read()
        colour = str(style.get("color") or "")
        colour = colour if is_color_like(colour) else (self.colour or "C0")
        draw = {"bars": self._draw_bars, "box": self._draw_box}.get(self.kind, self._draw_line)
        try:
            draw(figure, width, height, style, colour)
            canvas.draw()
        except Exception:  # a pattern half typed: no preview, never a broken panel
            applogger.warning("The preview of the series could not be drawn", exc_info=True)
            return QImage()
        pixels = np.asarray(canvas.buffer_rgba())
        picture = QImage(pixels.tobytes(), pixels.shape[1], pixels.shape[0], 4 * pixels.shape[1],
                         QImage.Format.Format_RGBA8888).copy()
        picture.setDevicePixelRatio(ratio)
        return picture

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt override
        picture = self.image()
        if not picture.isNull():
            painter = QPainter(self)
            painter.drawImage(0, 0, picture)
            painter.end()
