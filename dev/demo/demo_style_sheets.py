"""The "Matplotlib - Style sheets" demo: one chart, drawn in every style sheet ChartLibre knows.

The same penguin scatter plot appears once in ChartLibre's own style, once for each style
file under mplstyles/ (the applications' looks, the journals' and the others), and once for
each of matplotlib's built-in style sheets, one figure per style. Each figure keeps its style
in its own options, so the difference is the style and nothing else.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

import matplotlib

from app.data.demos import REPO_ROOT
from app.data.sqlite_repo import SqliteRepo
from app.dialogs.edit_mpl_styles_dialog import _sanitize_mplstyle_text
from app.utils.logger import applogger
from dev.demo import build_demos as bd

#: The demo's file name, without its extension; also its name in Load demo.
DEMO_NAME: str = "Matplotlib - Style sheets"

#: The style files of the application, under mplstyles/ (ChartLibreDefault is drawn first, as ChartLibre).
MPLSTYLES_DIR: Path = REPO_ROOT / "app" / "mplstyles"

#: matplotlib's built-in style sheets drawn after those, in the order their figures appear.
STYLE_SHEETS: tuple[str, ...] = (
    "classic",
    "bmh",
    "ggplot",
    "fivethirtyeight",
    "seaborn-v0_8-whitegrid",
    "dark_background",
    "Solarize_Light2",
    "tableau-colorblind10",
)


def _sanitized(path: Path) -> str:
    return _sanitize_mplstyle_text(path.read_text(encoding="utf-8"))


def _style_sheets() -> list[tuple[str, str]]:
    """(label, style text) for every style the demo draws, in the order its figures appear."""
    styles = [("ChartLibre", bd.demo_style())]
    for path in sorted(MPLSTYLES_DIR.rglob("*.mplstyle")):
        if path.name == "ChartLibreDefault.mplstyle":
            continue
        styles.append((path.relative_to(MPLSTYLES_DIR).with_suffix("").as_posix(), _sanitized(path)))
    builtin = Path(matplotlib.get_data_path()) / "stylelib"
    for name in STYLE_SHEETS:
        styles.append((name, _sanitized(builtin / f"{name}.mplstyle")))
    return styles


def build_style_sheets_demo(directory: Path) -> Path:
    """Write the style-sheet demo into *directory* and return its path."""
    path = SqliteRepo.ensure_dhub_extension(Path(directory) / f"{DEMO_NAME}.dhub")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()

    # The penguin scatter plot of the Palmer penguins, as the Series styles demo builds it.
    base = next(spec for spec in bd._figure_specs() if spec.key == "penguin_scatter")

    repo = SqliteRepo(db_path=path)
    repo.import_dataframe(bd.TABLE_SOURCES["penguins"](), table_name="penguins", normalize_columns=False)

    for label, text in _style_sheets():
        spec = dataclasses.replace(
            base,
            name=f"Penguins - {label}",
            title=f"Bill length against bill depth - {label} style",
        )
        bd._create_figure(repo, spec, style=text)

    report = repo.optimize_db()
    applogger.info("Demo project check: %s", report.summary())
    repo.close()
    return path
