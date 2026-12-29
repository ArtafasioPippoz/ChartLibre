"""An installed ChartLibre brought to the folders this version reads, once, when it starts.

Until December 2026 the settings, the sample files, the styles and the templates were beside app/. An update adds or
replaces files and removes none, so what the user had there is still there: it is moved to where it is read now.
"""
from __future__ import annotations

import filecmp
import json
import os
import shutil
from pathlib import Path

from app.utils.config import forget_read_files
from app.utils.logger import applogger

#: (where it was, where it is), under the ChartLibre folder.
SETTINGS: tuple[str, str] = ("user.json", "user/user.json")
FOLDERS: tuple[tuple[str, str], ...] = (
    ("mplstyles", "app/mplstyles"),
    ("Templates", "app/templates"),
    ("Sample Files", "user/Sample Files"),
)


def bring_up_to_date(root: Path) -> list[str]:
    """Move what is still in the old places; the old names moved. A file that cannot be is left where it is."""
    moved = []
    old, new = (root / name for name in SETTINGS)
    if old.is_file():
        try:
            new.parent.mkdir(parents=True, exist_ok=True)
            if new.is_file():
                _join_settings(old, new)
            else:
                os.replace(old, new)
            forget_read_files()  # "no settings" may be remembered, and saving one would write over them all
            moved.append(old.name)
        except (OSError, ValueError):
            applogger.exception("Could not move %s to %s", old, new)
    for before, after in FOLDERS:
        if (root / before).is_dir() and _move_files(root / before, root / after):
            moved.append(before)
    if moved:
        applogger.info("Moved to the new folders: %s", ", ".join(moved))
    return moved


def _join_settings(old: Path, new: Path) -> None:
    """Both are there: a version that reads the old place ran after this one. Its settings win, no other is lost."""
    kept, later = (json.loads(path.read_text(encoding="utf-8")) for path in (new, old))
    whole = new.with_suffix(".tmp")
    whole.write_text(json.dumps({**kept, **later}, indent=2), encoding="utf-8")
    os.replace(whole, new)
    old.unlink()


def _move_files(old: Path, new: Path) -> bool:
    """*old*'s files into *new*, where they are not there; one that is there already and equal goes. A file that
    differs from the new one - a shipped file of the version before, or one the user changed - stays in *old*."""
    changed = False
    for path in sorted(old.rglob("*"), reverse=True):  # the files of a folder before the folder
        try:
            if path.is_dir() and not path.is_symlink():
                if not any(path.iterdir()):
                    path.rmdir()
                continue
            target = new / path.relative_to(old)
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(path, target)
            elif path.name == ".DS_Store" or filecmp.cmp(path, target, shallow=False):
                path.unlink()
            else:
                continue
            changed = True
        except OSError:
            applogger.exception("Could not move %s", path)
    try:
        old.rmdir()
    except OSError:
        pass  # not empty: what differs is still there
    return changed
