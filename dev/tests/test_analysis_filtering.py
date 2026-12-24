"""Filtering (app.analysis.filtering): IIR/FIR filters, analytic signal, detrend.

Every numeric test uses a signal whose answer is known: a filter isolating
one of two mixed tones is checked against the tone itself, an AM envelope
against its own modulation, an instantaneous frequency against the tone
that produced it, so a swapped argument or a wrong Nyquist scaling shows up
as a wrong number rather than a plausible-looking curve. No dialog, no Qt.
"""
from __future__ import annotations

import numpy as np
import pytest

from app.analysis import filtering as flt
from app.analysis.filtering import (
    analytic_signal,
    apply_detrend,
    apply_fir_filter,
    apply_iir_filter,
)
from app.analysis.sampling import sampling_frequency
from dev.tests._cases import check_all

FS = 200.0
T = np.arange(0.0, 10.0, 1.0 / FS)
LOW_TONE = np.sin(2 * np.pi * 2.0 * T)
HIGH_TONE = np.sin(2 * np.pi * 40.0 * T)
MIXED = LOW_TONE + HIGH_TONE
EDGE = slice(150, -150)  # away from the filters' settling transients


# ----------------------------------------------------------------------
# IIR
# ----------------------------------------------------------------------
def test_iir_lowpass_recovers_the_low_tone_from_a_mix() -> None:
    filtered = apply_iir_filter(
        MIXED, FS, family="butter", response="lowpass", order=4, cutoff=10.0
    )
    assert filtered[EDGE] == pytest.approx(LOW_TONE[EDGE], abs=0.05)


# ----------------------------------------------------------------------
# FIR
# ----------------------------------------------------------------------
def test_fir_lowpass_recovers_the_low_tone_from_a_mix() -> None:
    filtered = apply_fir_filter(
        MIXED, FS, numtaps=201, window="hamming", response="lowpass", cutoff=10.0
    )
    assert filtered[EDGE] == pytest.approx(LOW_TONE[EDGE], abs=0.05)


# ----------------------------------------------------------------------
# Analytic signal
# ----------------------------------------------------------------------
def test_the_envelope_of_an_am_signal_tracks_its_modulation() -> None:
    modulation = 1.0 + 0.5 * np.sin(2.0 * np.pi * 1.0 * T)
    carrier = np.sin(2.0 * np.pi * 20.0 * T)
    envelope = analytic_signal(modulation * carrier, FS, "envelope")
    assert np.corrcoef(envelope[EDGE], modulation[EDGE])[0, 1] > 0.99


# ----------------------------------------------------------------------
# Detrend
# ----------------------------------------------------------------------
def test_linear_detrend_removes_a_ramp() -> None:
    ramp = np.linspace(0.0, 5.0, T.size)
    residual = apply_detrend(ramp, "linear")
    assert np.std(residual) < 1e-6


# ----------------------------------------------------------------------
# More IIR / FIR
# ----------------------------------------------------------------------
_CASES_EVERY_IIR_FAMILY_ISOLATES_THE_LOW_TONE = [(case,) for case in list(flt.IIR_FAMILIES)]


def _every_iir_family_isolates_the_low_tone(family: str) -> None:
    filtered = apply_iir_filter(MIXED, FS, family=family, response="lowpass", order=5, cutoff=10.0,
                                ripple=0.5, atten=60.0)
    assert filtered[EDGE] == pytest.approx(LOW_TONE[EDGE], abs=0.1)


def test_every_iir_family_isolates_the_low_tone() -> None:
    check_all(_every_iir_family_isolates_the_low_tone, _CASES_EVERY_IIR_FAMILY_ISOLATES_THE_LOW_TONE)


def test_a_highpass_keeps_the_fast_tone_and_a_bandpass_only_its_band() -> None:
    high = apply_iir_filter(MIXED, FS, family="butter", response="highpass", order=4, cutoff=15.0)
    assert high[EDGE] == pytest.approx(HIGH_TONE[EDGE], abs=0.05)

    band = apply_iir_filter(MIXED, FS, family="butter", response="bandpass", order=4, cutoff=30.0, cutoff2=50.0)
    assert band[EDGE] == pytest.approx(HIGH_TONE[EDGE], abs=0.1)

    stop = apply_iir_filter(MIXED, FS, family="butter", response="bandstop", order=4, cutoff=30.0, cutoff2=50.0)
    assert stop[EDGE] == pytest.approx(LOW_TONE[EDGE], abs=0.1)


def _gain_db(run, frequency: float) -> float:
    """The gain of *run* on a tone, in dB, away from the ends."""
    tone = np.sin(2 * np.pi * frequency * T)
    middle = slice(500, -500)
    return float(20 * np.log10(np.std(run(tone)[middle]) / np.std(tone[middle])))


def test_the_gain_at_the_cutoff_is_the_one_asked_for() -> None:
    """The IIR design runs twice: its ripple and attenuation came out doubled, and the FIR filter's gain squared."""
    def iir(family: str, order: int = 4):
        return lambda y: apply_iir_filter(y, FS, family=family, response="lowpass", order=order, cutoff=20.0,
                                          ripple=1.0, atten=40.0)

    def fir(y: np.ndarray) -> np.ndarray:
        return apply_fir_filter(y, FS, numtaps=101, window="hamming", response="lowpass", cutoff=20.0)

    half = 20 * np.log10(0.5)
    for run in (iir("butter"), iir("bessel"), iir("bessel", order=8), fir):
        assert _gain_db(run, 20.0) == pytest.approx(half, abs=0.1)
    assert _gain_db(iir("cheby1"), 20.0) == pytest.approx(-1.0, abs=0.05)
    assert _gain_db(iir("ellip"), 20.0) == pytest.approx(-1.0, abs=0.05)
    assert _gain_db(iir("cheby2"), 20.0) == pytest.approx(-40.0, abs=0.5)


def test_an_attenuation_under_the_ripple_is_refused() -> None:
    with pytest.raises(ValueError, match="higher than the ripple"):
        apply_iir_filter(MIXED, FS, family="ellip", response="lowpass", order=4, cutoff=10.0, ripple=5.0, atten=2.0)


def test_the_default_filters_run_on_a_short_series() -> None:
    """The dialog takes 8 points; 101 taps asked for 304, and a fourth-order IIR for 16."""
    short = MIXED[:8]
    fir = apply_fir_filter(short, FS, numtaps=101, window="hamming", response="lowpass", cutoff=20.0)
    assert fir.size == 8 and np.isfinite(fir).all()
    for response, second in (("lowpass", None), ("bandpass", 50.0)):
        iir = apply_iir_filter(short, FS, family="butter", response=response, order=4, cutoff=20.0, cutoff2=second)
        assert iir.size == 8 and np.isfinite(iir).all()


def test_a_fir_highpass_with_an_even_tap_count_still_passes_nyquist() -> None:
    """firwin refuses an even count for a filter that must pass Nyquist; one is added."""
    out = apply_fir_filter(MIXED, FS, numtaps=100, window="hamming", response="highpass", cutoff=15.0)
    assert out[EDGE] == pytest.approx(HIGH_TONE[EDGE], abs=0.1)


_CASES_A_CUTOFF_OUTSIDE_ZERO_AND_NYQUIST_IS_A_VALUE_ERROR = [(case,) for case in [0.0, -1.0, FS / 2.0, FS]]


def _a_cutoff_outside_zero_and_nyquist_is_a_value_error(cutoff: float) -> None:
    with pytest.raises(ValueError, match="Nyquist"):
        apply_iir_filter(MIXED, FS, family="butter", response="lowpass", order=2, cutoff=cutoff)
    with pytest.raises(ValueError, match="Nyquist"):
        apply_fir_filter(MIXED, FS, numtaps=51, window="hamming", response="lowpass", cutoff=cutoff)


def test_a_cutoff_outside_zero_and_nyquist_is_a_value_error() -> None:
    check_all(_a_cutoff_outside_zero_and_nyquist_is_a_value_error, _CASES_A_CUTOFF_OUTSIDE_ZERO_AND_NYQUIST_IS_A_VALUE_ERROR)


def test_a_band_needs_a_second_cutoff_above_the_first() -> None:
    with pytest.raises(ValueError, match="second cutoff"):
        apply_iir_filter(MIXED, FS, family="butter", response="bandpass", order=2, cutoff=10.0)
    with pytest.raises(ValueError, match="higher than the first"):
        apply_iir_filter(MIXED, FS, family="butter", response="bandpass", order=2, cutoff=20.0, cutoff2=10.0)


# ----------------------------------------------------------------------
# Analytic signal
# ----------------------------------------------------------------------
def test_the_instantaneous_frequency_of_a_tone_is_the_tone() -> None:
    frequency = analytic_signal(np.sin(2 * np.pi * 20.0 * T), FS, "frequency")
    assert frequency.size == T.size
    assert frequency[EDGE] == pytest.approx(20.0, abs=0.2)


def test_the_unwrapped_phase_grows_by_two_pi_per_cycle() -> None:
    phase = analytic_signal(np.sin(2 * np.pi * 5.0 * T), FS, "phase")
    cycles = (phase[EDGE][-1] - phase[EDGE][0]) / (2 * np.pi)
    assert cycles == pytest.approx(5.0 * (T[EDGE][-1] - T[EDGE][0]), rel=0.01)


def test_an_offset_or_a_drift_does_not_change_the_frequency_or_the_envelope() -> None:
    """Left in, an offset of 5 read a 20 Hz tone as 0 Hz with an envelope of 5."""
    tone = np.sin(2 * np.pi * 20.0 * T)
    for signal in (tone, tone + 5.0, tone + T):
        assert analytic_signal(signal, FS, "frequency", x=T) == pytest.approx(20.0, abs=0.2)
        assert analytic_signal(signal, FS, "envelope", x=T) == pytest.approx(1.0, abs=0.03)


def test_auto_takes_out_the_line_only_of_a_series_that_has_one() -> None:
    few_cycles = np.sin(2 * np.pi * 0.2 * T)  # two of them: they have a slope of their own
    assert flt.resolve_center(few_cycles + 5.0, "auto", T) == "constant"
    assert flt.resolve_center(few_cycles + T, "auto", T) == "linear"
    assert flt.resolve_center(few_cycles + T, "constant", T) == "constant"
    assert flt.resolve_center(np.ones(20), "auto") == "constant"


def test_the_ends_are_as_good_as_the_middle() -> None:
    """hilbert joins the last sample to the first: a tone cut mid-cycle had an envelope of 0 at one end."""
    tone = np.sin(2 * np.pi * 20.03 * T)
    assert analytic_signal(tone, FS, "envelope") == pytest.approx(1.0, abs=0.01)
    chirp = np.sin(2 * np.pi * (5.0 * T + 1.5 * T**2))
    assert analytic_signal(chirp, FS, "frequency") == pytest.approx(5.0 + 3.0 * T, abs=0.5)


def test_a_carrier_band_finds_the_tone_in_noise() -> None:
    noisy = np.sin(2 * np.pi * 20.0 * T) + 0.3 * np.random.default_rng(0).normal(size=T.size)
    frequency = analytic_signal(noisy, FS, "frequency", low=15.0, high=25.0)
    assert np.median(np.abs(frequency - 20.0)) < 0.3
    assert frequency.min() > 15.0 and frequency.max() < 25.0
    one = analytic_signal(MIXED, FS, "frequency", low=30.0)
    assert one[EDGE] == pytest.approx(40.0, abs=0.2)


def test_phase_and_frequency_are_empty_where_the_signal_is_faint() -> None:
    burst = np.where((T > 3.0) & (T < 7.0), 1.0, 0.01) * np.sin(2 * np.pi * 20.0 * T)
    frequency = analytic_signal(burst, FS, "frequency", threshold=0.1)
    assert np.isnan(frequency[T < 2.5]).all() and np.isnan(frequency[T > 7.5]).all()
    assert frequency[(T > 3.5) & (T < 6.5)] == pytest.approx(20.0, abs=0.2)
    assert np.isfinite(analytic_signal(burst, FS, "envelope", threshold=0.1)).all()


def test_an_unknown_output_is_refused() -> None:
    with pytest.raises(ValueError, match="unsupported analytic output"):
        analytic_signal(MIXED, FS, "amplitude")


# ----------------------------------------------------------------------
# Threshold and strength
# ----------------------------------------------------------------------
def test_a_lowpass_threshold_takes_the_noise_and_leaves_the_peak() -> None:
    noisy = LOW_TONE + 0.1 * np.random.default_rng(0).normal(size=T.size)
    noisy[1000:1010] += 5.0
    low = apply_iir_filter(noisy, FS, family="butter", response="lowpass", order=4, cutoff=5.0)
    out = flt.apply_threshold(noisy, low, "lowpass", 0.6)
    assert low[1000:1010].max() < 0.6 * noisy[1000:1010].max()
    assert out[1000:1010].max() == pytest.approx(noisy[1000:1010].max(), rel=0.05)
    assert np.std((out - LOW_TONE)[150:700]) < 0.05
    assert flt.apply_threshold(noisy, low, "lowpass", 0.0) == pytest.approx(low)


def test_a_highpass_threshold_silences_a_faint_tone_and_keeps_a_strong_one() -> None:
    loud = flt.apply_threshold(HIGH_TONE, HIGH_TONE, "highpass", 0.1)
    assert loud == pytest.approx(HIGH_TONE, abs=0.02)  # no notch at the zero crossings
    assert flt.apply_threshold(HIGH_TONE, 0.05 * HIGH_TONE, "bandpass", 0.1) == pytest.approx(0.0, abs=1e-6)
    assert flt.apply_threshold(MIXED, LOW_TONE, "bandstop", 0.5) is LOW_TONE


def test_strength_goes_from_the_data_to_the_filter() -> None:
    assert flt.apply_strength(MIXED, LOW_TONE, 1.0) == pytest.approx(LOW_TONE)
    assert flt.apply_strength(MIXED, LOW_TONE, 0.5) == pytest.approx(LOW_TONE + 0.5 * HIGH_TONE)
    assert flt.apply_strength(MIXED, LOW_TONE, 0.0) == pytest.approx(MIXED)


def test_a_line_is_removed_over_x_and_not_over_the_rows() -> None:
    uneven = np.array([0.0, 1.0, 2.0, 10.0, 11.0, 30.0, 31.0, 50.0])
    assert apply_detrend(3.0 * uneven + 2.0, "linear", uneven) == pytest.approx(0.0, abs=1e-9)
    assert np.abs(apply_detrend(3.0 * uneven + 2.0, "linear")).max() > 1.0


def test_the_constant_detrend_removes_the_mean_and_an_unknown_kind_is_refused() -> None:
    assert np.mean(apply_detrend(np.array([3.0, 4.0, 5.0, 6.0]), "constant")) == pytest.approx(0.0)
    with pytest.raises(ValueError, match="unsupported detrend type"):
        apply_detrend(np.arange(5.0), "quadratic")


# ----------------------------------------------------------------------
# Cutoffs and sampling
# ----------------------------------------------------------------------
def test_auto_cutoffs_are_fractions_of_fs_and_typed_ones_are_kept() -> None:
    assert flt.resolve_cutoffs(0.0, 0.0, "lowpass", 100.0) == (10.0, None)
    assert flt.resolve_cutoffs(0.0, 0.0, "bandpass", 100.0) == (10.0, 25.0)
    assert flt.resolve_cutoffs(7.0, 0.0, "bandstop", 100.0) == (7.0, 25.0)
    assert flt.resolve_cutoffs(7.0, 30.0, "highpass", 100.0) == (7.0, None)  # no second cutoff to keep


def test_only_the_two_bands_take_a_second_cutoff() -> None:
    assert [name for name in flt.RESPONSE_CUTOFFS if flt.two_cutoffs(name)] == ["bandpass", "bandstop"]


def test_the_sampling_frequency_is_shared_with_spectral_analysis() -> None:
    from app.analysis import spectral

    assert spectral.sampling_frequency is sampling_frequency
    assert sampling_frequency(np.arange(0.0, 1.0, 0.01))[0] == pytest.approx(100.0)
