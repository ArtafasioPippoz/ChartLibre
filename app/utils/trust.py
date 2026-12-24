"""What this computer was told to run: lists of fingerprints in user.json, one list for each kind of thing.

A project or a pack made elsewhere can hold code - functions, analysis functions, pickled models, plugins. Each kind
makes its own fingerprint, a hash of what it runs, and keeps its list under its own key; reading and adding to a list
is the same for all, and is here.
"""
from __future__ import annotations

from collections.abc import Iterable

from app.utils.config import get_value, set_value


def trusted(key: str) -> set[str]:
    """The fingerprints under *key*; none when user.json holds anything but a list there."""
    value = get_value(key, [])
    return {str(item) for item in value} if isinstance(value, list) else set()


def trust(key: str, fingerprints: Iterable[str]) -> None:
    """Add *fingerprints* to those under *key*; user.json is written only when one is new."""
    known = trusted(key)
    new = set(fingerprints) - known
    if new:
        set_value(key, sorted(known | new))
