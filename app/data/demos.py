"""The demo projects "Load demo" offers, and copying one out to open it.

The application lists the .dhub files in app/demo/ and copies one out to open it.
The files are built ahead of time, from the catalogue in dev/demo/catalogue.py
and the datasets under "user/Sample Files", by ``python -m dev.demo.build_demos``
- a developer's step that nothing an end user runs ever needs.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from app.data.sqlite_repo import SqliteRepo

#: The repository root: three levels above this file (app/data/demos.py).
REPO_ROOT: Path = Path(__file__).resolve().parents[2]

#: Where the built demo set lives, and where "Load demo" reads it from.
DEMO_DIR: Path = REPO_ROOT / "app" / "demo"

#: Where "Load demo" drops its working copy of a demo before opening it. A
#: folder of its own beside the application rather than the home directory:
#: the copies are throwaway (Load demo overwrites its own last copy in
#: place), and one predictable place to find - or delete - all of them at
#: once beats them scattered loose in ``~``. Not version-controlled.
PROJECTS_DIR: Path = REPO_ROOT / "user" / "projects"


#: DemoProject.info's last read of each built demo: path -> ((mtime_ns, size), information).
_INFO_CACHE: dict[Path, tuple[tuple[int, int], dict[str, str]]] = {}


#: A bibliographic reference: the citation, and optionally its DOI and a
#: link. The same shape the project's own ``references`` entry holds.
Reference = dict[str, str]


@dataclass(frozen=True, slots=True)
class DemoProject:
    """One demo file: what it is called, and what it contains.

    The file name is the documentation.  Someone with a dozen .dhub files in a
    folder should be able to open the one that answers their question without
    opening the other eleven, which means the name has to say both the
    subject and what it demonstrates.

    ``summary``, ``author`` and ``references`` are what the build writes into
    the project's own information (``__project_info__``: notes, author,
    references), along with its preview; once built, the Load demo dialog
    reads them back from the file through :meth:`info`, the way any project
    describes itself.
    """

    file_name: str
    summary: str
    figures: tuple[str, ...]
    #: "module:function" that writes this file itself, for a demo that is
    #: not a selection of figures - the Data Operations one runs the
    #: operations' dialogs. Empty: built from ``figures`` as usual.
    builder: str = ""
    #: The figure the preview pictures, by (part of) its name; the first
    #: figure when empty.
    preview: str = ""
    #: Where its data comes from.
    references: tuple[Reference, ...] = ()
    author: str = "ChartLibre"
    #: Its group in Load demo (DEMO_CATEGORIES).
    category: str = "Graph"
    #: Where the file is, when not in DEMO_DIR: an extension pack's demo/.
    folder: Path | None = None

    @property
    def path_name(self) -> str:
        """Return the file name with its extension."""
        return f"{self.file_name}.dhub"

    @property
    def source_path(self) -> Path:
        """Return where the pre-built copy of this project lives.

        Built by dev/demo/build_demos.py into :data:`DEMO_DIR`, not at
        the point this is read - see :func:`copy_demo_project`.
        """
        return (self.folder or DEMO_DIR) / self.path_name

    def info(self) -> dict[str, str]:
        """The built file's project information, read without opening it for
        writing; empty when it is not built or predates the information.

        Kept while the file is unchanged: the demo list reads every demo's
        description at each keystroke of its search."""
        from app.data.sqlite_repo import read_project_info

        path = self.source_path
        try:
            stat = path.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            stamp = None
        cached = _INFO_CACHE.get(path)
        if stamp is not None and cached is not None and cached[0] == stamp:
            return dict(cached[1])
        info = read_project_info(path)
        if stamp is not None:
            _INFO_CACHE[path] = (stamp, dict(info))
        return info

    @property
    def description(self) -> str:
        """What the demo is, as the built project's notes say."""
        return self.info().get("notes") or self.summary

    @property
    def preview_bytes(self) -> bytes | None:
        """The built project's preview picture: the one embedded in it, else the legacy file beside it."""
        from app.utils.project_preview import project_preview_bytes

        return project_preview_bytes(self.source_path, self.info().get("preview_path"))

    @property
    def preview_path(self) -> Path | None:
        """The picture the built project's ``preview_path`` names, if any."""
        entry = self.info().get("preview_path")
        if not entry:
            return None
        path = Path(entry) if Path(entry).is_absolute() else (self.folder or DEMO_DIR) / entry
        return path if path.is_file() else None


#: The demo set: a subject each, under its category - no figure in two of them. (The complete project of every
#: figure was one more, every one of its figures already in another: build_demos --single still writes it.)
#: Load demo's groups, in its drop-down's order: how to start, then by what is done, the science packs' subjects,
#: and matplotlib's own examples.
DEMO_CATEGORIES: tuple[str, ...] = (
    "Getting Started", "Guided Analysis", "Graph", "Statistics", "Curves and Functions", "Signal and Time Series",
    "Quality and Process", "Scientific Packs", "Matplotlib Examples",
)


def demo_projects() -> tuple[DemoProject, ...]:
    """The demos Load demo offers: one for each built .dhub in DEMO_DIR and in the installed packs' demo/.

    The folders are the catalogue. Each file's name is its title, and its own
    information (notes, references, category, written by the build) says the
    rest. Ordered by DEMO_CATEGORIES, then by name.
    """
    from app.data.sqlite_repo import read_project_info
    from app.utils import packs

    projects: list[DemoProject] = []
    files = [(path, None) for path in DEMO_DIR.glob("*.dhub")]
    files += [(path, folder) for folder in packs.demo_folders() for path in folder.glob("*.dhub")]
    for path, folder in files:
        info = read_project_info(path)
        references = tuple(json.loads(info["references"])) if info.get("references") else ()
        projects.append(DemoProject(
            file_name=path.stem,
            summary=info.get("notes", ""),
            figures=(),
            references=references,
            author=info.get("author", "ChartLibre"),
            category=info.get("category") or "Graph",
            folder=folder,
        ))
    rank = {name: index for index, name in enumerate(DEMO_CATEGORIES)}
    return tuple(sorted(projects, key=lambda d: (rank.get(d.category, len(rank)), d.file_name.casefold())))


def copy_demo_project(demo: DemoProject, target: Path) -> Path:
    """Copy *demo*'s pre-built file to *target*, and return the path written.

    The application does not build a demo on the spot any more: several of
    the source datasets (four thousand drivers, three years of daily prices)
    are large enough that rebuilding one on every click would make "Create
    demo" feel like it had hung. Run ``python -m dev.demo.build_demos``
    once to populate :data:`DEMO_DIR`; after that, "Load demo" is just a
    file copy.

    *target* must not be open: close its repository first (see
    MainWindow._on_load_demo).
    """
    source = demo.source_path
    if not source.is_file():
        raise FileNotFoundError(
            f"Demo project not built: {source}. "
            "Run 'python -m dev.demo.build_demos' to build the demo set "
            f"into {DEMO_DIR}."
        )

    target = SqliteRepo.ensure_dhub_extension(Path(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    # The files beside the previous copy go with it. SQLite replays a
    # leftover -wal onto whatever file now has its name, so the edits made
    # to the last copy came back on top of the pristine one; and its undo
    # history would "restore" tables from a project that is no longer there.
    for path in (target, *project_side_files(target)):
        path.unlink(missing_ok=True)
    shutil.copy2(source, target)
    # Its preview goes with it, under the name the project's preview_path
    # gives it (the same stem, so the same name).
    preview = demo.preview_path
    if preview is not None:
        shutil.copy2(preview, target.parent / preview.name)
    return target


def project_side_files(project: Path) -> tuple[Path, ...]:
    """The files SQLite and the undo store keep beside *project*."""
    undo = project.with_name(project.name + ".undo.db")
    return tuple(
        base.with_name(base.name + suffix)
        for base in (project, undo)
        for suffix in ("-wal", "-shm")
    ) + (undo,)
