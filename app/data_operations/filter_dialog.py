"""Frequency-selective filtering and analytic-signal work (scipy.signal).

The gap between the two scipy.signal-based operations that already exist:
**Spectral Analysis** estimates a spectrum but never changes the series
itself, and **Smoothing** only ever lowpasses (one Butterworth model among
several denoising ones). This dialog is the frequency-domain complement:

* **IIR filter** - ``iirfilter`` -> ``sosfiltfilt``, zero-phase. Butterworth,
  Chebyshev I/II, Bessel or Elliptic; lowpass, highpass, bandpass or
  bandstop.
* **FIR filter** - ``firwin``, one centred pass: zero-phase, linear-phase
  design (no ringing on a step the way an IIR filter can have).
* **Analytic signal** - ``hilbert``: amplitude envelope, instantaneous
  phase, or instantaneous frequency. AM demodulation, phase-based work.
  Of one oscillation around zero: the offset or the trend goes first, and a
  carrier band can single one out.
* **Detrend** - remove a linear or constant trend before any of the above, or
  on its own.

How much a filter does is two settings: **Threshold**, the amplitude under
which a fast change counts as noise, and **Strength**, how much of the change
is made (the filters and Detrend).

fs (the sampling frequency) is derived from the median spacing of the
selected series' x role, exactly as the Spectral Analysis dialog does it -
including the same warning when the spacing is not uniform enough to trust.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np

from app import SVG
from app.analysis.filtering import (
    AUTO_CUTOFF1,
    AUTO_CUTOFF2,
    FIR_WINDOWS,
    IIR_FAMILIES,
    analytic_signal,
    apply_detrend,
    apply_fir_filter,
    apply_iir_filter,
    apply_strength,
    apply_threshold,
    resolve_center,
    resolve_cutoffs,
    two_cutoffs,
)
from app.plugin_api import reading_guide
from app.plugin_api.data_operations.dialog_base import (
    DataOperationDialogBase,
    OperationModel,
    generated_table_name,
)
from app.plugin_api.data_operations.parameter_spec import (
    ChoiceParam,
    FloatParam,
    IntParam,
)
from app.plugin_api.data_operations.results import XYResult
from app.utils.i18n import _

_SCIPY_DOCS = "https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.{}.html"


@dataclass(frozen=True, slots=True, kw_only=True)
class FilterModel(OperationModel):
    """What one of the four operations is, and what it asks the user for."""

    #: The scipy.signal function behind it, which is also its docs page.
    function: str
    #: Short name for the result series and table: "IIR", "FIR", ...
    tag: str
    #: Reads a sampling rate fs, rather than working sample by sample.
    needs_fs: bool = False
    #: Has a response shape: lowpass, highpass, bandpass or bandstop.
    has_response: bool = False

    @property
    def doc(self) -> tuple[str, str]:
        """(title, url) for the Docs link."""
        return f"scipy.signal.{self.function}", _SCIPY_DOCS.format(self.function)


FILTER_IIR = "IIR filter"
FILTER_FIR = "FIR filter"
FILTER_ANALYTIC = "Analytic signal (Hilbert)"
FILTER_DETREND = "Detrend"

#: The operations, in the order the Operation combo lists them.
FILTERS: dict[str, FilterModel] = {
    FILTER_IIR: FilterModel(function="iirfilter", tag="IIR", needs_fs=True, has_response=True),
    FILTER_FIR: FilterModel(function="firwin", tag="FIR", needs_fs=True, has_response=True),
    FILTER_ANALYTIC: FilterModel(function="hilbert", tag="Analytic", needs_fs=True),
    FILTER_DETREND: FilterModel(function="detrend", tag="Detrend"),
}

#: The labels; the key is iirfilter's ``btype`` (see app.analysis.filtering).
RESPONSE_LABELS: dict[str, str] = {
    "lowpass": _("Lowpass"),
    "highpass": _("Highpass"),
    "bandpass": _("Bandpass"),
    "bandstop": _("Bandstop"),
}

#: The labels; the key is iirfilter's ``ftype``.
IIR_FAMILY_LABELS: dict[str, str] = {
    "butter": _("Butterworth"),
    "cheby1": _("Chebyshev I"),
    "cheby2": _("Chebyshev II"),
    "bessel": _("Bessel"),
    "ellip": _("Elliptic"),
}

#: What the analytic signal gives back; the key is analytic_signal's ``output``.
ANALYTIC_LABELS: dict[str, str] = {
    "envelope": _("Amplitude envelope"),
    "phase": _("Instantaneous phase"),
    "frequency": _("Instantaneous frequency"),
}

#: The outputs in units of their own (radians, cycles per unit of x), not the signal's: never on its axis,
#: where a frequency of 20 flattens a signal of +-1.
OWN_UNIT_OUTPUTS = ("phase", "frequency")

#: What is taken out before the analytic signal; the key is analytic_signal's ``center``.
CENTER_LABELS: dict[str, str] = {
    "auto": _("Auto"),
    "constant": _("Mean"),
    "linear": _("Linear trend"),
    "none": _("Nothing"),
}

#: The key is apply_detrend's ``kind``.
DETREND_LABELS: dict[str, str] = {
    "linear": _("Linear"),
    "constant": _("Constant"),
}


def _choices(labels: dict[str, str]) -> tuple[tuple[str, str], ...]:
    return tuple((label, value) for value, label in labels.items())


_IIR = {"model": (FILTER_IIR,)}
_FIR = {"model": (FILTER_FIR,)}
_ANALYTIC = {"model": (FILTER_ANALYTIC,)}
_WITH_RESPONSE = {"model": tuple(name for name, spec in FILTERS.items() if spec.has_response)}

#: The settings, each shown for the operations (and the families, the responses) it applies to.
FILTER_PARAMS = (
    *DataOperationDialogBase.sampling_rate_params(
        {"model": tuple(name for name, spec in FILTERS.items() if spec.needs_fs)}),
    ChoiceParam("family", "Family", choices=_choices(IIR_FAMILY_LABELS), visible_for=_IIR,
                tooltip="The filter family. Butterworth is maximally flat; "
                        "Chebyshev/Elliptic trade ripple for a sharper roll-off."),
    ChoiceParam("response", "Response", choices=_choices(RESPONSE_LABELS), visible_for=_WITH_RESPONSE,
                tooltip="Which band the filter keeps."),
    IntParam("order", "Order", default_value=4, minimum=1, maximum=20, visible_for=_IIR,
             tooltip="Filter order. Higher is a sharper roll-off and more phase distortion before sosfiltfilt "
                     "cancels it."),
    IntParam("numtaps", "Taps", default_value=101, minimum=3, maximum=20001, visible_for=_FIR,
             tooltip="Number of FIR coefficients. More taps sharpen the transition band at the cost of needing "
                     "more samples."),
    ChoiceParam("window", "Window", choices=FIR_WINDOWS, visible_for=_FIR,
                tooltip="Taper applied to the FIR coefficients."),
    # 0 is "Auto": a fraction of fs, worked out when the filter runs. A fixed default (it was 1) is in the
    # units of x, and for a series dated in seconds fs is about 1e-5 - the default sat far above the
    # Nyquist frequency and Preview failed until the user found the box.
    FloatParam("cutoff1", "Cutoff", default_value=0.0, minimum=0.0, maximum=1e12, decimals=6, step=0.001,
               special_text="Auto", visible_for=_WITH_RESPONSE,
               tooltip=f"Cutoff frequency (same units as fs). Auto is {AUTO_CUTOFF1:g} of the sampling frequency."),
    FloatParam("cutoff2", "Second cutoff", default_value=0.0, minimum=0.0, maximum=1e12, decimals=6, step=0.001,
               special_text="Auto",
               visible_for={**_WITH_RESPONSE, "response": tuple(key for key in RESPONSE_LABELS if two_cutoffs(key))},
               tooltip=f"Second cutoff, for a bandpass/bandstop response. Auto is {AUTO_CUTOFF2:g} of the "
                       "sampling frequency."),
    FloatParam("ripple", "Ripple (dB)", default_value=1.0, minimum=0.001, maximum=20.0, decimals=3, step=0.1,
               visible_for={**_IIR, "family": tuple(key for key, terms in IIR_FAMILIES.items() if terms.ripple)},
               tooltip="Passband ripple, in dB (Chebyshev I / Elliptic)."),
    FloatParam("atten", "Attenuation (dB)", default_value=40.0, minimum=1.0, maximum=200.0, decimals=1, step=1.0,
               visible_for={**_IIR, "family": tuple(key for key, terms in IIR_FAMILIES.items() if terms.attenuation)},
               tooltip="Minimum stopband attenuation, in dB (Chebyshev II / Elliptic)."),
    ChoiceParam("analytic", "Output", choices=_choices(ANALYTIC_LABELS), visible_for=_ANALYTIC,
                tooltip="What to derive from the analytic signal."),
    ChoiceParam("center", "Remove first", choices=_choices(CENTER_LABELS), visible_for=_ANALYTIC,
                tooltip="What the signal oscillates around, taken out before anything is measured: with an offset "
                        "left in, the frequency reads as zero. Auto takes the trend line when there is one, else "
                        "the mean."),
    FloatParam("carrier_low", "Carrier from", default_value=0.0, minimum=0.0, maximum=1e12, decimals=6, step=0.001,
               special_text="No limit", visible_for=_ANALYTIC,
               tooltip="Lowest frequency kept before measuring (same units as fs). Amplitude, phase and frequency "
                       "are of one oscillation: with noise or several tones, set a band around the one you want."),
    FloatParam("carrier_high", "Carrier to", default_value=0.0, minimum=0.0, maximum=1e12, decimals=6, step=0.001,
               special_text="No limit", visible_for=_ANALYTIC,
               tooltip="Highest frequency kept before measuring (same units as fs)."),
    IntParam("average", "Average over", default_value=1, minimum=1, maximum=100001, odd_only=True, step=2,
             suffix=" samples", special_text="Auto", visible_for={**_ANALYTIC, "analytic": ("frequency",)},
             tooltip="Samples each frequency is averaged over. More is steadier with noise and blurs fast changes. "
                     "Auto is about one cycle."),
    FloatParam("faint", "Amplitude threshold", default_value=10.0, minimum=0.0, maximum=99.0, decimals=1, step=1.0,
               suffix=" %", special_text="None", visible_for={**_ANALYTIC, "analytic": OWN_UNIT_OUTPUTS},
               tooltip="Where the amplitude is under this share of its largest value, phase and frequency are only "
                       "noise: those points are left empty."),
    ChoiceParam("detrend", "Trend", choices=_choices(DETREND_LABELS), visible_for={"model": (FILTER_DETREND,)},
                tooltip="Linear removes a best-fit line; constant removes only the mean."),
    FloatParam("threshold", "Threshold", default_value=0.0, minimum=0.0, maximum=1e12, decimals=6, step=0.1,
               special_text="None", visible_for={**_WITH_RESPONSE, "response": ("lowpass", "highpass", "bandpass")},
               tooltip="An amplitude, in the units of y. Lowpass: only the fast changes smaller than this are taken "
                       "out, larger ones (edges, peaks) stay. Highpass, bandpass: only what is larger than this is "
                       "kept. None is the whole filter."),
    FloatParam("strength", "Strength", default_value=100.0, minimum=0.0, maximum=100.0, decimals=0, step=5.0,
               suffix=" %",
               visible_for={"model": tuple(name for name in FILTERS if name != FILTER_ANALYTIC)},
               tooltip="How much of the change is made: 100% is the whole filter, 50% goes halfway from the data "
                       "to it."),
)


@dataclass(slots=True)
class FilterResult(XYResult):
    """One filtered/derived series for one source series."""

    source_name: str
    result_name: str
    model: str
    x: np.ndarray
    y: np.ndarray
    metadata: dict[str, Any] = field(default_factory=dict)
    #: The settings it ran with, as keys rather than the report's words: how_to_read reads them.
    settings: dict[str, Any] = field(default_factory=dict)


# ----------------------------------------------------------------------
# The dialog
# ----------------------------------------------------------------------
class SeriesFilterDialog(DataOperationDialogBase):
    """Filter, detrend or demodulate a series (scipy.signal)."""

    #: Where the result goes: the Charts tab's "Draw on".
    DESTINATIONS = (DataOperationDialogBase.DEST_SAME_AXIS, DataOperationDialogBase.DEST_NEW_AXIS, DataOperationDialogBase.DEST_NEW_FIGURE)
    DEFAULT_DESTINATION = DataOperationDialogBase.DEST_SAME_AXIS

    Name: str = "Filtering"
    Description = "Filter, detrend or demodulate a series (scipy.signal)"

    MODELS = FILTERS
    MODEL_LABEL = "Operation"
    MODEL_TOOLTIP = "Choose the operation."
    PARAMS = FILTER_PARAMS

    INPUT_REQUIRES_SORTED_X = True
    INPUT_REQUIRES_UNIQUE_X = True
    INPUT_MINIMUM_POINTS = 8

    #: Computed on a worker thread: see DataOperationDialogBase.evaluate.
    RUN_IN_BACKGROUND = True

    Icon = SVG.FILTER
    Keywords: str = (
        "filtro filtraggio filter low-pass passa basso high-pass passa alto band-pass butterworth "
        "detrend trend demodulate scipy signal"
    )
    Goals: ClassVar[list[str]] = ["signal"]
    Category: str = "Signal Processing"
    Order: int = 81

    WINDOW_SIZE = (820, 660)
    SELECTS_ALL_SERIES = True

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def connect_operation_signals(self) -> None:
        super().connect_operation_signals()
        self.model_combo.currentIndexChanged.connect(self._sync_destinations)
        self._sync_destinations()

    def parameters_changed(self) -> None:
        self._sync_destinations()
        super().parameters_changed()

    def _sync_destinations(self, *_ignored: Any) -> None:
        """Phase and frequency on axes of their own (OWN_UNIT_OUTPUTS); the rest on the signal's axis too."""
        own_unit = (self.current_model() == FILTER_ANALYTIC
                    and self.parameter_values()["analytic"] in OWN_UNIT_OUTPUTS)
        self.offer_destinations((self.DEST_NEW_AXIS, self.DEST_NEW_FIGURE) if own_unit else self.DESTINATIONS,
                                default=self.DEST_NEW_AXIS if own_unit else self.DEFAULT_DESTINATION)

    # ------------------------------------------------------------------
    # Computation
    # ------------------------------------------------------------------

    def series_settings(self) -> tuple[str, dict[str, Any]]:
        """The model and every setting, read here so the run needs no widget; the choices' words for the report."""
        params = self.parameter_values()
        for key, labels in (("family", IIR_FAMILY_LABELS), ("response", RESPONSE_LABELS),
                            ("analytic", ANALYTIC_LABELS), ("detrend", DETREND_LABELS)):
            params[f"{key}_text"] = labels.get(str(params[key]), str(params[key]))
        return self.current_model(), params

    def read_series(self, row: Any, name: str) -> tuple[np.ndarray, np.ndarray, float]:
        """x, y and the sampling rate (1 for a model that does not use one)."""
        x_values, y_values = self.series_xy(row, name)
        fs = self.sampling_rate(x_values, name) if FILTERS[self.current_model()].needs_fs else 1.0
        return x_values, y_values, fs

    def compute_series(
        self, name: str, data: tuple[np.ndarray, np.ndarray, float], settings: tuple[str, dict[str, Any]]
    ) -> FilterResult:
        model, params = settings
        x_values, y_values, fs = data
        y_out, meta = _apply_model(model, x_values, y_values, fs, params)
        if y_out.size != x_values.size:
            raise ValueError(f"the result has {y_out.size} points but the series has {x_values.size}")
        return FilterResult(
            source_name=name,
            result_name=f"{name} - {FILTERS[model].tag}",
            model=model,
            x=x_values,
            y=y_out,
            metadata=meta,
            settings=dict(params),
        )

    # ------------------------------------------------------------------
    # Results
    # ------------------------------------------------------------------
    def result_table_name(self, axis_id: int, result: FilterResult) -> str:
        return generated_table_name(
            f"Filter_axis{axis_id}_{result.source_name}_{FILTERS[result.model].tag}",
            fallback="Filter_Result",
        )

    def how_to_read(self, results: Sequence[Any]) -> list[str]:
        """The filter's response and its cut-off; for the analytic signal, what its curve is a measure of."""
        if not results:
            return []
        result = results[0]
        meta = result.metadata
        if result.model == FILTER_ANALYTIC:
            values = np.asarray(result.y, dtype=float)
            lines = [reading_guide.analytic_signal(result.settings["analytic"], values),
                     reading_guide.faint_points(values, threshold=result.settings["faint"])]
        else:
            lines = [reading_guide.frequency_filter(str(meta.get("response") or result.model),
                                                    cutoff=meta.get("cutoff"))]
        return [line for line in lines if line]


def _apply_model(
    model: str, x: np.ndarray, y: np.ndarray, fs: float, p: Mapping[str, Any]
) -> tuple[np.ndarray, dict[str, Any]]:
    """Filter *y* with *model* and the settings *p* (see SeriesFilterDialog.series_settings)."""
    if model == FILTER_ANALYTIC:
        return _analytic_model(x, y, fs, p)
    y_out, meta = _filter_model(model, x, y, fs, p)
    strength = float(p["strength"])
    if strength < 100.0:
        meta["strength"] = f"{strength:g} %"
    return apply_strength(y, y_out, strength / 100.0), meta


def _analytic_model(
    x: np.ndarray, y: np.ndarray, fs: float, p: Mapping[str, Any]
) -> tuple[np.ndarray, dict[str, Any]]:
    output, low, high = p["analytic"], float(p["carrier_low"]), float(p["carrier_high"])
    center = resolve_center(y, p["center"], x)
    # 1 is the spin box's Auto; analytic_signal's is 0.
    average = int(p["average"]) if int(p["average"]) > 1 else 0
    y_out = analytic_signal(y, fs, output, x=x, center=center, low=low, high=high, window=average,
                            threshold=float(p["faint"]) / 100.0)
    meta: dict[str, Any] = {"output": p["analytic_text"], "removed first": CENTER_LABELS[center], "fs": fs}
    if low > 0.0 or high > 0.0:
        meta["carrier"] = f"{low:g} - {high:g}" if high > 0.0 else f"> {low:g}"
    if output == "frequency":
        meta["average over"] = average or CENTER_LABELS["auto"]
    if output in OWN_UNIT_OUTPUTS:
        meta["amplitude threshold"] = f"{float(p['faint']):g} %"
    return y_out, meta


def _filter_model(
    model: str, x: np.ndarray, y: np.ndarray, fs: float, p: Mapping[str, Any]
) -> tuple[np.ndarray, dict[str, Any]]:
    """The filters and Detrend at full strength."""
    if model == FILTER_DETREND:
        return apply_detrend(y, p["detrend"], x), {"trend": p["detrend_text"]}
    response, threshold = p["response"], float(p["threshold"])
    cutoff, cutoff2 = resolve_cutoffs(p["cutoff1"], p["cutoff2"], response, fs)
    if model == FILTER_IIR:
        family = p["family"]
        y_out = apply_iir_filter(
            y, fs, family=family, response=response, order=p["order"],
            cutoff=cutoff, cutoff2=cutoff2,
            ripple=p["ripple"] if IIR_FAMILIES[family].ripple else None,
            atten=p["atten"] if IIR_FAMILIES[family].attenuation else None,
        )
        meta = {"family": p["family_text"], "response": p["response_text"], "order": p["order"]}
    else:
        y_out = apply_fir_filter(
            y, fs, numtaps=p["numtaps"], window=p["window"], response=response,
            cutoff=cutoff, cutoff2=cutoff2,
        )
        meta = {"response": p["response_text"], "taps": p["numtaps"], "window": p["window"]}
    meta["cutoff"] = cutoff if cutoff2 is None else f"{cutoff:g} - {cutoff2:g}"
    meta["fs"] = fs
    if threshold > 0.0 and response != "bandstop":
        meta["threshold"] = threshold
    return apply_threshold(y, y_out, response, threshold), meta
