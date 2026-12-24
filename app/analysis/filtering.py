"""Filtering: the arithmetic behind the Filtering data operation.

Zero-phase IIR and FIR filters, the analytic signal (envelope, phase,
instantaneous frequency) and detrending, over plain arrays - no Qt, no
repository, nothing logged. A problem with the request (a cutoff
above the Nyquist frequency, a missing second cutoff) is a ``ValueError``.

The gain is the one asked for, whichever filter runs: a Butterworth, a Bessel
and a FIR filter halve the amplitude at the cutoff; a Chebyshev or an elliptic
one has the ripple and the attenuation typed, not twice as much for having
been run forwards and backwards.
"""
from __future__ import annotations

from typing import NamedTuple

import numpy as np
from scipy.signal import bessel, firwin, hilbert, iirfilter, sosfiltfilt


class IirTerms(NamedTuple):
    """What one IIR family asks for besides an order and a cutoff."""

    #: Takes a passband ripple, iirfilter's ``rp``.
    ripple: bool = False
    #: Takes a stopband attenuation, iirfilter's ``rs``.
    attenuation: bool = False


#: The key is iirfilter's ``ftype``.
IIR_FAMILIES: dict[str, IirTerms] = {
    "butter": IirTerms(),
    "cheby1": IirTerms(ripple=True),
    "cheby2": IirTerms(attenuation=True),
    "bessel": IirTerms(),
    "ellip": IirTerms(ripple=True, attenuation=True),
}

#: How many cutoffs each response takes. The key goes straight to iirfilter's
#: ``btype`` and firwin's ``pass_zero``, which both accept these four strings.
RESPONSE_CUTOFFS: dict[str, int] = {
    "lowpass": 1,
    "highpass": 1,
    "bandpass": 2,
    "bandstop": 2,
}

FIR_WINDOWS = ("hamming", "hann", "blackman", "bartlett", "boxcar")

#: What "Auto" means for the cutoffs, as fractions of the sampling
#: frequency: a tenth of it, and - for a band - a quarter (Nyquist is a half).
AUTO_CUTOFF1: float = 0.1
AUTO_CUTOFF2: float = 0.25


def two_cutoffs(response: str) -> bool:
    """True for a band (bandpass, bandstop): it takes a second cutoff."""
    return RESPONSE_CUTOFFS.get(response) == 2


def resolve_cutoffs(
    cutoff: float, cutoff2: float, response: str, fs: float
) -> tuple[float, float | None]:
    """The cutoff(s) to filter with: the typed ones, or Auto's fractions of fs.

    0 means Auto. The second cutoff is None for a response that has one.
    """
    first = float(cutoff) or AUTO_CUTOFF1 * fs
    second = (float(cutoff2) or AUTO_CUTOFF2 * fs) if two_cutoffs(response) else None
    return first, second


def _band(response: str, cutoff: float, cutoff2: float | None, fs: float) -> float | list[float]:
    """The cutoff, or the two of a band, checked: what iirfilter and firwin take."""
    check_cutoff(cutoff, fs)
    if not two_cutoffs(response):
        return cutoff
    if cutoff2 is None:
        raise ValueError(f"{response} needs a second cutoff")
    check_cutoff(cutoff2, fs)
    if cutoff2 <= cutoff:
        raise ValueError("the second cutoff must be higher than the first")
    return [cutoff, cutoff2]


def check_cutoff(cutoff: float, fs: float) -> None:
    nyquist = fs / 2.0
    if not (0.0 < cutoff < nyquist):
        raise ValueError(
            f"a cutoff of {cutoff:g} must be between 0 and the Nyquist "
            f"frequency ({nyquist:g}, half of fs={fs:g})"
        )


def apply_iir_filter(
    y: np.ndarray, fs: float, *, family: str, response: str, order: int,
    cutoff: float, cutoff2: float | None = None,
    ripple: float | None = None, atten: float | None = None,
) -> np.ndarray:
    """Zero-phase IIR filter: ``iirfilter`` designs it, ``sosfiltfilt`` runs it.

    It runs twice, forwards and backwards, so every dB of the design counts
    twice: the ripple and the attenuation are halved to come out as typed.
    """
    wn = _band(response, cutoff, cutoff2, fs)
    spec = IIR_FAMILIES[family]
    rp = (float(ripple) if ripple is not None else 1.0) / 2.0 if spec.ripple else None
    rs = (float(atten) if atten is not None else 40.0) / 2.0 if spec.attenuation else None
    if rp is not None and rs is not None and rs <= rp:
        raise ValueError("the attenuation must be higher than the ripple")

    if family == "bessel":
        # Its default norm puts the cutoff where the phase is halfway: with a high order most of the
        # amplitude is already gone there. "mag" puts it where the other families have it.
        sos = bessel(order, wn, btype=response, output="sos", norm="mag", fs=fs)
    else:
        sos = iirfilter(order, wn, rp=rp, rs=rs, btype=response, ftype=family, output="sos", fs=fs)
    # sosfiltfilt's own padding, or as much of it as a short series has: it refuses one shorter than that.
    zeros_at_origin = min(int(np.sum(sos[:, 2] == 0.0)), int(np.sum(sos[:, 5] == 0.0)))
    padlen = min(3 * (2 * len(sos) + 1 - zeros_at_origin), y.size - 1)
    return np.asarray(sosfiltfilt(sos, y, padlen=padlen), dtype=float)


def apply_fir_filter(
    y: np.ndarray, fs: float, *, numtaps: int, window: str, response: str,
    cutoff: float, cutoff2: float | None = None,
) -> np.ndarray:
    """Zero-phase FIR filter: ``firwin`` designs it, one centred pass runs it.

    The coefficients are symmetric, so centring them on each sample is already
    zero-phase. A second, backward pass would only square the gain, and needs a
    series three times as long as the filter.
    """
    wn = _band(response, cutoff, cutoff2, fs)
    # Odd, to have a middle sample to centre on (and firwin asks it of a filter that passes Nyquist).
    taps = int(numtaps) | 1
    pass_zero = response in ("lowpass", "bandstop")
    coefficients = firwin(taps, wn, window=window, pass_zero=pass_zero, fs=fs)
    padded = np.pad(y, taps // 2, mode="reflect", reflect_type="odd")
    return np.asarray(np.convolve(padded, coefficients, mode="valid"), dtype=float)


# ----------------------------------------------------------------------
# How much of the filter to apply
# ----------------------------------------------------------------------
def keep_above(part: np.ndarray, threshold: float) -> np.ndarray:
    """*part*, an oscillation around zero, only where its amplitude is above *threshold*.

    The amplitude is the envelope, not the sample: a threshold on the samples
    would cut a notch at every zero crossing of a tone well above it. The gain
    goes from 0 at the threshold to 1 far above it, so nothing jumps.
    """
    amplitude = np.abs(_analytic(part))
    gain = 1.0 - np.square(threshold / np.maximum(amplitude, threshold))
    return part * gain


def apply_threshold(y: np.ndarray, filtered: np.ndarray, response: str, threshold: float) -> np.ndarray:
    """*filtered* with a *threshold* (in y's units) on its fast part.

    A lowpass takes out only the fast changes smaller than the threshold: an
    edge or a peak above it stays. A highpass or a bandpass gives back only what
    is larger than it. A bandstop takes none. 0 is no threshold: the whole filter.
    """
    if threshold <= 0.0:
        return filtered
    if response == "lowpass":
        return filtered + keep_above(y - filtered, threshold)
    if response in ("highpass", "bandpass"):
        return keep_above(filtered, threshold)
    return filtered


def apply_strength(y: np.ndarray, filtered: np.ndarray, strength: float) -> np.ndarray:
    """How much of the change from *y* to *filtered* is made: 0 none of it, 1 all of it."""
    return filtered if strength >= 1.0 else y + max(0.0, strength) * (filtered - y)


# ----------------------------------------------------------------------
# Analytic signal
# ----------------------------------------------------------------------
#: The linear prediction that carries a series past its ends: its order, the samples it is fitted on, and
#: how far it goes.
_PREDICT_ORDER = 32
_PREDICT_FROM = 200
_PREDICT_LENGTH = 500


def _continuation(y: np.ndarray, length: int) -> np.ndarray:
    """*length* more samples after the end of *y*, predicted from its last ones and faded to zero."""
    tail = y[-_PREDICT_FROM:]
    order = min(_PREDICT_ORDER, tail.size // 3)
    windows = np.lib.stride_tricks.sliding_window_view(tail, order + 1)
    weights = np.linalg.lstsq(windows[:, :-1], windows[:, -1], rcond=1e-6)[0]
    limit = 1.5 * float(np.max(np.abs(tail)))
    values = np.concatenate([tail[-order:], np.zeros(length)])
    for index in range(order, values.size):
        # Clipped: the prediction of a series that is not an oscillation can grow without end.
        values[index] = np.clip(weights @ values[index - order:index], -limit, limit)
    fade = 0.5 * (1.0 + np.cos(np.pi * np.arange(1, length + 1) / length))
    return values[order:] * fade


def _analytic(y: np.ndarray) -> np.ndarray:
    """The analytic signal of *y*, an oscillation around zero.

    ``hilbert`` takes the series as one period of an endless one: where the last
    sample does not run into the first, the step between them spoils both ends.
    The series is carried on past them instead.
    """
    if y.size < 6:
        return np.asarray(hilbert(y), dtype=np.complex128)
    length = min(_PREDICT_LENGTH, y.size)
    before, after = _continuation(y[::-1], length)[::-1], _continuation(y, length)
    extended = np.asarray(hilbert(np.concatenate([before, y, after])), dtype=np.complex128)
    return extended[length:-length]


def _carrier(y: np.ndarray, fs: float, low: float, high: float) -> np.ndarray:
    """Only the band from *low* to *high* of *y* (0: no limit on that side)."""
    if low <= 0.0 and high <= 0.0:
        return y
    if low > 0.0 and high > 0.0:
        response, cutoff, cutoff2 = "bandpass", low, high
    else:
        response, cutoff, cutoff2 = ("highpass", low, None) if low > 0.0 else ("lowpass", high, None)
    return apply_iir_filter(y, fs, family="butter", response=response, order=4, cutoff=cutoff, cutoff2=cutoff2)


def _instantaneous_frequency(analytic: np.ndarray, fs: float, window: int) -> np.ndarray:
    """The rate the phase turns at each sample, over *window* samples around it (0: about one cycle).

    The steps from a sample to the next are added up as complex numbers before
    their angle is taken: each weighs as much as the signal is strong there, so
    noise in a faint stretch cannot throw the frequency far off, or below zero.
    """
    steps = analytic[1:] * np.conj(analytic[:-1])
    if window <= 0:
        cycles_per_sample = abs(float(np.angle(np.sum(steps)))) / (2.0 * np.pi)
        longest = max(3, analytic.size // 10)
        window = min(longest, round(1.0 / cycles_per_sample)) if cycles_per_sample > 0.0 else longest
    half = max(1, window // 2)
    total = np.concatenate([[0.0], np.cumsum(steps)])
    index = np.arange(analytic.size)
    around = total[np.minimum(index + half, steps.size)] - total[np.maximum(index - half, 0)]
    return np.angle(around) / (2.0 * np.pi) * fs


#: Auto takes the trend line out when it is more than this share of the variation: under it the line is
#: mostly the oscillation's own (two cycles of a sine have one, at 0.15), and the mean is the better centre.
_TREND_SHARE = 0.25


def resolve_center(y: np.ndarray, center: str, x: np.ndarray | None = None) -> str:
    """What to take out before the analytic signal: the one asked for, or for ``auto`` the one *y* needs."""
    if center != "auto":
        return center
    variation = float(np.var(y))
    left = float(np.var(apply_detrend(y, "linear", x)))
    return "linear" if variation - left > _TREND_SHARE * variation else "constant"


def analytic_signal(
    y: np.ndarray, fs: float, output: str, *, x: np.ndarray | None = None, center: str = "auto",
    low: float = 0.0, high: float = 0.0, window: int = 0, threshold: float = 0.0,
) -> np.ndarray:
    """Envelope, unwrapped phase, or instantaneous frequency of ``y``.

    All three are of an oscillation around zero, so what *y* oscillates around
    is taken out first: its mean, its ``linear`` trend, or nothing (see resolve_center).
    With an offset left in, the signal never turns around zero and its frequency
    reads as none. *low* and *high* keep one band of it, *window* is the samples
    the frequency is averaged over (0: about one cycle).

    *threshold* is a fraction of the largest envelope: where the signal is
    fainter it has no phase to speak of, and phase and frequency are NaN.
    """
    if output not in ("envelope", "phase", "frequency"):
        raise ValueError(f"unsupported analytic output: {output}")
    center = resolve_center(y, center, x)
    centred = y if center == "none" else apply_detrend(y, center, x)
    analytic = _analytic(_carrier(centred, fs, low, high))
    envelope = np.abs(analytic)
    if output == "envelope":
        return envelope

    if output == "phase":
        values = np.unwrap(np.angle(analytic))
    else:
        values = _instantaneous_frequency(analytic, fs, window)
    return np.where(envelope >= threshold * np.max(envelope), values, np.nan)


def apply_detrend(y: np.ndarray, kind: str, x: np.ndarray | None = None) -> np.ndarray:
    """Remove the best-fit line over *x* (over the sample index without one), or the mean."""
    if kind == "constant":
        return np.asarray(y - np.mean(y), dtype=float)
    if kind != "linear":
        raise ValueError(f"unsupported detrend type: {kind}")
    position = np.arange(y.size, dtype=float) if x is None else np.asarray(x, dtype=float)
    line = np.polynomial.Polynomial.fit(position, y, 1)
    return np.asarray(y - line(position), dtype=float)
