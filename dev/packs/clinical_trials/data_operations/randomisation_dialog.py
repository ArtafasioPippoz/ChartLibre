"""Randomisation list: which arm each subject gets, simple or in permuted blocks, stratified or not.

Reads no series and no table. OK writes the list as a table; the report says the seed, so the same list can be
made again. The arithmetic is clinical_trials.randomise.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

import pandas as pd

from app import SVG
from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, IntParam, TextParam
from app.plugin_api.data_operations.results import TableResult
from app.utils import report_html
from app.utils.i18n import _
from clinical_trials import randomise

METHODS = (("Permuted blocks", randomise.BLOCKS), ("Permuted blocks of random size", randomise.RANDOM_BLOCKS),
           ("Simple", randomise.SIMPLE))


@dataclass(slots=True)
class RandomisationResult(TableResult):
    result_name: str
    frame: pd.DataFrame
    settings: list[tuple[str, Any]]
    metadata: dict[str, Any] = field(default_factory=dict)
    source_name: str = "Randomisation"

    @property
    def model_name(self) -> str:
        return "Randomisation"

    def to_df(self) -> pd.DataFrame:
        return self.frame

    def preview(self, dialog: DataOperationDialogBase, axis_id: int) -> None:
        del dialog, axis_id  # the report shows the counts; the list is written by OK

    def apply(self, dialog: DataOperationDialogBase, axis_id: int) -> None:
        dialog.write_result_table(dialog.result_table_name(axis_id, self), self)


class RandomisationDialog(DataOperationDialogBase):
    DESTINATIONS = (DataOperationDialogBase.DEST_NEW_FIGURE,)
    DEFAULT_DESTINATION = DataOperationDialogBase.DEST_NEW_FIGURE
    Name = "Randomisation list"
    Description = "Which arm each subject of a trial gets: permuted blocks, stratified"
    Icon = SVG.STATISTICS
    Keywords: str = ("randomisation randomization randomizzazione blocks blocchi stratified stratificata "
                     "allocation clinical trial studio clinico")
    Goals: ClassVar[list[str]] = ["experiment"]
    Category = "Clinical trials"
    Order = 81
    WINDOW_SIZE = (760, 620)
    INPUT_MINIMUM_POINTS = 0
    SHOWS_SERIES_SELECTOR = False
    SHOW_DATA = False
    RESULT_TABLE_PREFIX = "Randomisation"
    RESULT_TABLE_VARIANT = None
    GENERATES = True

    PARAMS = (
        TextParam("arms", "Arms", tooltip="Their names, with the parts of an unequal allocation: "
                  "Control, Treatment:2.", default_value="Control, Treatment"),
        ChoiceParam("method", "Method", tooltip="Blocks keep the arms balanced all along the trial.",
                    choices=METHODS, default_value=randomise.BLOCKS),
        TextParam("blocks", "Block sizes", tooltip="One size, or several to draw from for blocks of random size. "
                  "Each a multiple of the ratio's total.", default_value="4",
                  visible_for={"method": (randomise.BLOCKS, randomise.RANDOM_BLOCKS)}),
        TextParam("strata", "Strata", tooltip="factor: level, level; factor: level, level. Each combination gets "
                  "a list of its own.", placeholder="optional, e.g. site: A, B; sex: F, M"),
        IntParam("size", "Subjects per stratum", tooltip="In blocks, rounded up to whole blocks.",
                 default_value=40, minimum=1, maximum=100_000),
        IntParam("seed", "Seed", tooltip="The same seed and settings give the same list.", default_value=1,
                 minimum=0, maximum=2_000_000_000),
    )

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.axis_series_panel.setVisible(False)
        self.mark_results_stale()

    def selected_series(self) -> list[Any]:
        return []

    def compute_results(self) -> Sequence[RandomisationResult]:
        values = self.parameter_values()
        names, ratio = randomise.parse_arms(str(values["arms"]))
        method, seed = str(values["method"]), int(values["seed"])
        pieces = [piece.strip() for piece in str(values["blocks"]).split(",") if piece.strip()]
        if method != randomise.SIMPLE and not all(piece.isdigit() for piece in pieces):
            raise ValueError("Block sizes are whole numbers, separated by commas.")
        blocks = [int(piece) for piece in pieces if piece.isdigit()]
        strata = randomise.parse_strata(str(values["strata"]))
        frame = randomise.randomisation_list(names, ratio, int(values["size"]), method=method, block_sizes=blocks,
                                             strata=strata, seed=seed)
        settings = [(_("Arms"), ", ".join(f"{name} ({parts})" for name, parts in zip(names, ratio))),
                    (_("Method"), _(next(label for label, key in METHODS if key == method))),
                    (_("Block sizes"), "-" if method == randomise.SIMPLE else
                     ", ".join(map(str, blocks[:1] if method == randomise.BLOCKS else blocks))),
                    (_("Strata"), str(values["strata"]) or "-"), (_("Subjects in the list"), len(frame)),
                    (_("Seed"), seed), (_("Generator"), "NumPy PCG64")]
        return [RandomisationResult(result_name=_("Randomisation list"), frame=frame, settings=settings)]

    def results_subtitle(self, results: Sequence[Any]) -> str:
        return ""

    def result_section(self, result: RandomisationResult) -> str:
        frame = result.frame
        factors = [name for name in frame.columns if name not in ("number", "block", "arm")]
        if factors:
            counts = frame.groupby([*factors, "arm"], sort=False).size().unstack("arm", fill_value=0).reset_index()
        else:
            counts = frame["arm"].value_counts().rename_axis("arm").reset_index(name="n")
        return (report_html.section(_("Settings"), report_html.summary_table(result.settings))
                + report_html.section(_("Subjects per arm"), report_html.frame_table(counts, _)))

    def how_to_read(self, results: Sequence[Any]) -> list[str]:
        return [_("Keep the list away from who enrols the subjects: knowing the next arm, or the block size, "
                  "lets the choice of subjects be steered.")]
