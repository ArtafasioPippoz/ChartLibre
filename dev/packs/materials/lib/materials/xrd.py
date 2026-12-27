"""X-ray diffraction: 2theta, d and q; crystallite size and strain; cell parameters; K-alpha2 stripping."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

#: (K-alpha1, K-alpha2) in angstrom.
ANODES: dict[str, tuple[float, float]] = {
    "Cu": (1.540598, 1.544426),
    "Co": (1.788965, 1.792850),
    "Mo": (0.709300, 0.713590),
    "Cr": (2.289700, 2.293606),
    "Fe": (1.936042, 1.939980),
    "Ag": (0.559408, 0.563798),
}
KINDS = ("2theta", "d", "q")
SYSTEMS = ("cubic", "tetragonal", "hexagonal")


def convert(values: np.ndarray, kind: str, wavelength: float) -> dict[str, np.ndarray]:
    """*values* of *kind* ("2theta" degrees, "d" angstrom, "q" 1/angstrom) as all three."""
    values = np.asarray(values, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        if kind == "2theta":
            d = wavelength / (2.0 * np.sin(np.radians(values) / 2.0))
        elif kind == "d":
            d = values.copy()
        else:
            d = 2.0 * np.pi / values
        d = np.where(d > 0, d, np.nan)
        sine = wavelength / (2.0 * d)
        two_theta = np.degrees(2.0 * np.arcsin(np.where(sine <= 1.0, sine, np.nan)))
        return {"2theta": two_theta, "d": d, "q": 2.0 * np.pi / d}


def _widths(fwhm: np.ndarray, instrument: float | np.ndarray) -> np.ndarray:
    """The sample's own width in radians: the instrument's (one, or one a peak) taken off in quadrature."""
    square = np.asarray(fwhm, dtype=float) ** 2 - np.asarray(instrument, dtype=float) ** 2
    if np.any(square <= 0):
        raise ValueError("Every peak width must be larger than the instrumental width.")
    return np.radians(np.sqrt(square))


def scherrer(two_theta: np.ndarray, fwhm: np.ndarray, wavelength: float, *, shape: float = 0.9,
             instrument: float | np.ndarray = 0.0) -> np.ndarray:
    """The crystallite size of each peak in angstrom; widths in degrees of 2theta."""
    theta = np.radians(np.asarray(two_theta, dtype=float) / 2.0)
    return shape * wavelength / (_widths(fwhm, instrument) * np.cos(theta))


@dataclass(frozen=True)
class WilliamsonHall:
    size: float          # angstrom; nan when the intercept is not positive
    size_error: float
    strain: float
    strain_error: float
    r_squared: float
    x: np.ndarray        # 4 sin(theta)
    y: np.ndarray        # beta cos(theta)
    slope: float
    intercept: float


def williamson_hall(two_theta: np.ndarray, fwhm: np.ndarray, wavelength: float, *, shape: float = 0.9,
                    instrument: float | np.ndarray = 0.0) -> WilliamsonHall:
    """beta cos(theta) = K lambda / D + 4 strain sin(theta), by least squares."""
    theta = np.radians(np.asarray(two_theta, dtype=float) / 2.0)
    x = 4.0 * np.sin(theta)
    y = _widths(fwhm, instrument) * np.cos(theta)
    if np.unique(x).size < 3:
        raise ValueError("Williamson-Hall needs at least three peaks at different angles.")
    (slope, intercept), covariance = np.polyfit(x, y, 1, cov=True)
    residual = y - (slope * x + intercept)
    total = float(np.sum((y - y.mean()) ** 2))
    size = shape * wavelength / intercept if intercept > 0 else float("nan")
    size_error = size * float(np.sqrt(covariance[1, 1])) / intercept if intercept > 0 else float("nan")
    return WilliamsonHall(size, size_error, float(slope), float(np.sqrt(covariance[0, 0])),
                          1.0 - float(np.sum(residual ** 2)) / total if total > 0 else 1.0, x, y,
                          float(slope), float(intercept))


@dataclass(frozen=True)
class Cell:
    system: str
    a: float
    c: float
    a_error: float
    c_error: float
    calculated: np.ndarray   # 2theta from the refined cell


def cell_parameters(two_theta: np.ndarray, h: np.ndarray, k: np.ndarray, l: np.ndarray, wavelength: float,
                    system: str = "cubic") -> Cell:
    """a (and c) from indexed peaks: 1/d² is linear in 1/a² and 1/c²."""
    h, k, l = (np.asarray(v, dtype=float) for v in (h, k, l))
    inverse = 1.0 / convert(two_theta, "2theta", wavelength)["d"] ** 2
    if system == "cubic":
        design = (h ** 2 + k ** 2 + l ** 2)[:, None]
    elif system == "tetragonal":
        design = np.column_stack((h ** 2 + k ** 2, l ** 2))
    else:
        design = np.column_stack((4.0 / 3.0 * (h ** 2 + h * k + k ** 2), l ** 2))
    if len(inverse) < design.shape[1] or np.linalg.matrix_rank(design) < design.shape[1]:
        raise ValueError("The indexed peaks do not determine every cell parameter.")
    solution = np.linalg.lstsq(design, inverse, rcond=None)[0]
    if np.any(solution <= 0):
        raise ValueError("The indices do not fit these angles: a cell parameter comes out imaginary.")
    residual = inverse - design @ solution
    spare = len(inverse) - design.shape[1]
    variance = float(residual @ residual) / spare if spare else float("nan")
    errors = np.sqrt(np.diag(np.linalg.inv(design.T @ design)) * variance)
    lengths = 1.0 / np.sqrt(solution)
    length_errors = 0.5 * lengths * errors / solution
    a, a_error = float(lengths[0]), float(length_errors[0])
    c, c_error = (a, a_error) if system == "cubic" else (float(lengths[1]), float(length_errors[1]))
    calculated = convert(1.0 / np.sqrt(design @ solution), "d", wavelength)["2theta"]
    return Cell(system, a, c, a_error, c_error, calculated)


def strip_kalpha2(two_theta: np.ndarray, intensity: np.ndarray, anode: str = "Cu",
                  ratio: float = 0.5) -> np.ndarray:
    """Rachinger's correction: the K-alpha1 pattern. *two_theta* must increase."""
    two_theta = np.asarray(two_theta, dtype=float)
    measured = np.asarray(intensity, dtype=float)
    if np.any(np.diff(two_theta) <= 0):
        raise ValueError("The angles must increase, without repeats.")
    k1, k2 = ANODES[anode]
    theta = np.radians(two_theta / 2.0)
    shifted = two_theta - 2.0 * np.degrees((k2 - k1) / k1 * np.tan(theta))
    stripped = measured.copy()
    # Below the first angle the pattern is taken as flat: K-alpha1 = measured / (1 + ratio).
    before = measured[0] / (1.0 + ratio)
    stripped[0] = before
    for i in range(1, len(stripped)):
        # What K-alpha2 adds here is *ratio* times the K-alpha1 intensity at a smaller angle, already found;
        # with a step coarser than the shift, that angle lies before this very point, still unknown.
        part = (shifted[i] - two_theta[i - 1]) / (two_theta[i] - two_theta[i - 1])
        if part > 0:
            stripped[i] = (measured[i] - ratio * (1.0 - part) * stripped[i - 1]) / (1.0 + ratio * part)
        else:
            stripped[i] = measured[i] - ratio * np.interp(shifted[i], two_theta[:i], stripped[:i], left=before)
    return stripped
