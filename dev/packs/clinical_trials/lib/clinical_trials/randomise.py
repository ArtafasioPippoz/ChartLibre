"""Randomisation lists: simple, or in permuted blocks, within each stratum.

The list is made by numpy's PCG64 generator from the seed alone: the same settings and seed give the same
list. In blocks, each stratum's size is rounded up to whole blocks, so every block is balanced.
"""
from __future__ import annotations

from collections.abc import Sequence
from itertools import product

import numpy as np
import pandas as pd

SIMPLE, BLOCKS, RANDOM_BLOCKS = "simple", "blocks", "random_blocks"


def parse_arms(text: str) -> tuple[list[str], list[int]]:
    """"Control, Treatment:2" -> names and the parts of the allocation ratio."""
    names, ratio = [], []
    for part in (piece.strip() for piece in text.split(",")):
        if not part:
            continue
        name, _sep, weight = part.partition(":")
        if weight.strip() and (not weight.strip().isdigit() or int(weight) < 1):
            raise ValueError(f"The ratio of {name.strip()!r} is not a whole number of at least 1.")
        names.append(name.strip())
        ratio.append(int(weight) if weight.strip() else 1)
    if len(names) < 2 or len(set(names)) != len(names) or not all(names):
        raise ValueError("Name at least two arms, all different.")
    return names, ratio


def parse_strata(text: str) -> dict[str, list[str]]:
    """"site: A, B; sex: F, M" -> {factor: levels}."""
    strata: dict[str, list[str]] = {}
    for part in (piece.strip() for piece in text.split(";")):
        if not part:
            continue
        factor, sep, levels = part.partition(":")
        found = [level.strip() for level in levels.split(",") if level.strip()]
        factor = factor.strip()
        if not sep or not factor or not found or factor in strata or factor.lower() in ("number", "block", "arm"):
            raise ValueError(f"Write each stratum once, as factor: level, level - not {part!r}.")
        strata[factor] = found
    return strata


def randomisation_list(arms: Sequence[str], ratio: Sequence[int], size: int, *, method: str = BLOCKS,
                       block_sizes: Sequence[int] = (4,), strata: dict[str, list[str]] | None = None,
                       seed: int = 0) -> pd.DataFrame:
    """Columns: number, one per stratum factor, block (not for simple randomisation), arm.

    *size* subjects per stratum. A block size is a multiple of the ratio's total.
    """
    if size < 1:
        raise ValueError("The number of subjects must be at least 1.")
    unit = [name for name, parts in zip(arms, ratio) for _ in range(parts)]
    sizes = list(block_sizes)[:1] if method == BLOCKS else list(block_sizes)
    if method != SIMPLE and (not sizes or any(found < len(unit) or found % len(unit) for found in sizes)):
        raise ValueError(f"Each block size must be a multiple of {len(unit)}, the total of the allocation ratio.")
    rng = np.random.default_rng(seed)
    strata = strata or {}
    rows: list[dict[str, object]] = []
    for levels in product(*strata.values()):
        stratum = dict(zip(strata, levels))
        if method == SIMPLE:
            picked = rng.choice(len(unit), size)
            rows += [{**stratum, "arm": unit[index]} for index in picked]
            continue
        made = block = 0
        while made < size:
            block += 1
            length = int(rng.choice(sizes)) if method == RANDOM_BLOCKS else sizes[0]
            content = rng.permutation(unit * (length // len(unit)))
            rows += [{**stratum, "block": block, "arm": str(name)} for name in content]
            made += length
    frame = pd.DataFrame(rows)
    frame.insert(0, "number", np.arange(1, len(frame) + 1))
    return frame[[*[name for name in ("number", *strata, "block", "arm") if name in frame.columns]]]
