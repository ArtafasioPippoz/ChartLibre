"""What a Fit Curve run was set up with: recorded with an applied fit, put back to make the same fit again.

The model is chosen in a tree and the parameters are typed in a table, neither one an entry the window
remembers (app.utils.dialog_state): they are kept here, in the operation's entries, under SETUP_ENTRY.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

import numpy as np
from PySide6.QtWidgets import QTableWidgetItem

from app.data_operations.fit_dialog.common import _FitJob

#: The name of the setup in a recorded operation's entries.
SETUP_ENTRY = "fit_setup"

#: The multi-peak builder's models are not in the tree: they are built from their name and ties.
_MULTI_PEAK = re.compile(r"multi (gaussian|lorentzian|pseudo-voigt) \((\d+)\)", re.IGNORECASE)


class FitSetup:
    """Mixin of SeriesFitDialog: choosing a model by name, and recording and restoring a fit's setup."""

    def _fit_options(self) -> dict[str, Any]:
        """Everything but the parameter table; keys rather than the combos' translated labels."""
        model = self._selected_model
        return {
            "model": str(model.get("name", "")),
            "stored": bool(model.get("_sympy_stored")),
            "multi_peak": ({key: model[key] for key in ("family", "count", "tie_width", "tie_eta")}
                           if model.get("_multi_peak") else None),
            "optimizer": self._optimizer_key(),
            "loss": self._loss_key(),
            "weights": self._weights_key(),
            "max_nfev": self._max_nfev_edit.text().strip(),
            "global": self._fit_is_global(),
            "shared": [bool(value) for value in getattr(self, "_shared", [])],
        }

    @staticmethod
    def _table_rows(p0: Any, lower: Any, upper: Any, fixed: Any) -> list[list[Any]]:
        """The parameter table as text that reads back exactly, "inf" included (JSON and Python code)."""
        return [[repr(float(a)), repr(float(b)), repr(float(c)), bool(d)]
                for a, b, c, d in zip(p0, lower, upper, fixed)]

    def _fit_snapshot(self) -> dict[str, Any]:
        return {**self._fit_options(), "table": self._table_rows(*self._collect_params_from_table())}

    def _remember_fit(self, job: _FitJob, params: np.ndarray) -> None:
        """A fit came back: where it started from, and the optimum it left in the table."""
        self._fit_start = (job.setup, np.asarray(params, dtype=float).copy())

    def _recorded_setup(self) -> dict[str, Any]:
        """The setup of what is drawn now.

        The table still holding the last fit's optimum, nothing else changed: the table that fit started
        from, to be fitted again. Anything else (typed values, no fit run): the table as it is, drawn
        without optimising, which is what OK did.
        """
        now = self._fit_snapshot()
        if self._fit_start is not None and self._fit_start[0] is not None:
            start, optimum = self._fit_start
            same_options = all(start[key] == now[key] for key in now if key != "table")
            if same_options and len(now["table"]) == len(start["table"]) == optimum.size:
                same_bounds = all(a[1:] == b[1:] for a, b in zip(now["table"], start["table"]))
                values = np.array([float(row[0]) for row in now["table"]])
                if same_bounds and np.allclose(values, optimum, rtol=1e-9, atol=1e-12, equal_nan=True):
                    return {**start, "optimise": True}
        return {**now, "optimise": False}

    def operation_inputs(self) -> dict[str, Any]:
        """The model and its setup too: without them a run again would fit the default model."""
        inputs = super().operation_inputs()  # type: ignore[misc]
        inputs["parameters"]["model"] = str(self._selected_model.get("name", ""))
        inputs["entries"][SETUP_ENTRY] = self._recorded_setup()
        return inputs

    def choose_model(self, name: str, setup: Mapping[str, Any] | None = None) -> None:
        """Select the model called *name* (empty: the setup's), and put a recorded *setup* back.

        A setup recorded for another model gives its optimiser settings only. ValueError for a name that is
        not a model, or a setup this window cannot take.
        """
        setup = dict(setup or {})
        name = str(name or setup.get("model") or "").strip()
        same = bool(setup) and str(setup.get("model", "")).lower() == name.lower()
        peaks = setup.get("multi_peak") if same else None
        named = _MULTI_PEAK.fullmatch(name)
        if peaks or (named and 1 <= int(named[2]) <= self._multi_count_spin.maximum()):
            if peaks:
                self._multi_tie_width.setChecked(bool(peaks["tie_width"]))
                self._multi_tie_eta.setChecked(bool(peaks["tie_eta"]))
            family = str(peaks["family"] if peaks else named[1])
            index = next(i for i in range(self._multi_family_combo.count())
                         if self._multi_family_combo.itemText(i).lower() == family.lower())
            self._multi_family_combo.setCurrentIndex(index)
            self._multi_count_spin.setValue(int(peaks["count"] if peaks else named[2]))
            self.on_multi_peak()
        elif name and not self.select_model(name, stored=bool(setup["stored"]) if same and "stored" in setup else None):
            raise ValueError(f"'{name}' is not one of Fit Curve's models.")
        if setup:
            self._restore_options(setup)
        if same and "table" in setup:
            self._restore_table(setup)

    def apply_settings(self, settings: Mapping[str, Any]) -> None:
        """Autofit's choice too: the series it read ("series"), and its model with the values found ("fit")."""
        super().apply_settings(settings)  # type: ignore[misc]
        if settings.get("series"):
            self.series_selector.select_series(str(settings["series"]))
        if settings.get("fit"):
            self.choose_model("", settings["fit"])

    def _restore_options(self, setup: Mapping[str, Any]) -> None:
        for key, combo in (("optimizer", self._combo_optimizer), ("loss", self._combo_loss),
                           ("weights", self._combo_weights)):
            if key not in setup:
                continue
            index = combo.findData(setup[key])
            if index < 0:
                raise ValueError(f"Fit Curve has no {key} '{setup[key]}'.")
            combo.setCurrentIndex(index)
        if "max_nfev" in setup:
            self._max_nfev_edit.setText(str(setup["max_nfev"]))

    def _restore_table(self, setup: Mapping[str, Any]) -> None:
        wanted = bool(setup.get("global", True))
        self._global_fit_wanted = wanted
        blocked = self._fit_mode_combo.blockSignals(True)
        self._fit_mode_combo.setCurrentIndex(0 if wanted else 1)
        self._fit_mode_combo.blockSignals(blocked)
        self._shared = [bool(value) for value in setup.get("shared", [])]
        self._relayout_params_table()
        rows = list(setup["table"])
        if len(rows) != self._params_table.rowCount():
            raise ValueError(f"The recorded fit has {len(rows)} parameter rows, this one "
                             f"{self._params_table.rowCount()}: not the same model or series.")
        for row, (initial, lower, upper, fixed) in enumerate(rows):
            for column, text in ((1, initial), (2, lower), (3, upper)):
                self._params_table.setItem(row, column, QTableWidgetItem(str(text)))
            self._get_fix_checkbox(row).setChecked(bool(fixed))
        self._replay_optimise = bool(setup.get("optimise", True))
        self.mark_results_stale()
