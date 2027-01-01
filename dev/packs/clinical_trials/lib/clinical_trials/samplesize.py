"""Sample size of trials: non-inferiority, equivalence, and survival.

The normal approximations of Chow, Shao and Wang, Sample Size Calculations in Clinical Research, and
Schoenfeld's number of events (Biometrics 39, 1983). alpha is one-sided for non-inferiority and for each of
equivalence's two tests. Differences are treatment minus control, a higher value the better one. The
allocation is treatment subjects per control subject.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from scipy import stats

NON_INFERIORITY, EQUIVALENCE, SURVIVAL = "non_inferiority", "equivalence", "survival"
MEANS, PROPORTIONS = "means", "proportions"


@dataclass(frozen=True, slots=True)
class SampleSize:
    control: int
    treatment: int
    #: With the dropouts to enrol for.
    control_enrolled: int
    treatment_enrolled: int
    #: Events needed, for a survival study.
    events: int | None = None
    event_probability: float | None = None

    @property
    def total(self) -> int:
        return self.control + self.treatment

    @property
    def total_enrolled(self) -> int:
        return self.control_enrolled + self.treatment_enrolled


def _z(p: float) -> float:
    return float(stats.norm.ppf(p))


def _checked(alpha: float, power: float, allocation: float, dropout: float) -> None:
    if not 0 < alpha < 0.5 or not 0 < power < 1:
        raise ValueError("Alpha is between 0 and 0.5, the power between 0 and 1.")
    if allocation <= 0 or not 0 <= dropout < 1:
        raise ValueError("The allocation is above 0, the dropout from 0 to less than 1.")


def _sized(control: float, allocation: float, dropout: float, **extra: object) -> SampleSize:
    n_control, n_treatment = math.ceil(control - 1e-9), math.ceil(allocation * control - 1e-9)
    return SampleSize(n_control, n_treatment, math.ceil(n_control / (1 - dropout) - 1e-9),
                      math.ceil(n_treatment / (1 - dropout) - 1e-9), **extra)  # pyright: ignore[reportArgumentType]


def _margin_z(design: str, difference: float, margin: float, alpha: float, power: float) -> tuple[float, float]:
    """(z_alpha + z_beta, the distance from the margin)."""
    if margin <= 0:
        raise ValueError("The margin is above 0.")
    if design == NON_INFERIORITY:
        distance = margin + difference
        beta_z = _z(power)
    else:
        distance = margin - abs(difference)
        beta_z = _z(power) if difference else _z(1 - (1 - power) / 2)
    if distance <= 0:
        raise ValueError("The expected difference is already beyond the margin: no number of subjects shows it.")
    return _z(1 - alpha) + beta_z, distance


def means(design: str, *, difference: float, sd: float, margin: float, alpha: float = 0.025, power: float = 0.8,
          allocation: float = 1.0, dropout: float = 0.0) -> SampleSize:
    _checked(alpha, power, allocation, dropout)
    if sd <= 0:
        raise ValueError("The standard deviation is above 0.")
    z, distance = _margin_z(design, difference, margin, alpha, power)
    return _sized(z**2 * sd**2 * (1 + 1 / allocation) / distance**2, allocation, dropout)


def proportions(design: str, *, treatment: float, control: float, margin: float, alpha: float = 0.025,
                power: float = 0.8, allocation: float = 1.0, dropout: float = 0.0) -> SampleSize:
    _checked(alpha, power, allocation, dropout)
    if not 0 < treatment < 1 or not 0 < control < 1:
        raise ValueError("A proportion is between 0 and 1.")
    z, distance = _margin_z(design, treatment - control, margin, alpha, power)
    variance = treatment * (1 - treatment) / allocation + control * (1 - control)
    return _sized(z**2 * variance / distance**2, allocation, dropout)


def survival(*, hazard_ratio: float, control_median: float, accrual: float, follow_up: float, alpha: float = 0.05,
             power: float = 0.8, two_sided: bool = True, allocation: float = 1.0, dropout: float = 0.0) -> SampleSize:
    """Exponential times, subjects entering evenly over *accrual*, then followed for *follow_up* more."""
    _checked(alpha, power, allocation, dropout)
    if hazard_ratio <= 0 or hazard_ratio == 1:
        raise ValueError("The hazard ratio is above 0 and not 1.")
    if control_median <= 0 or accrual < 0 or follow_up < 0 or accrual + follow_up <= 0:
        raise ValueError("Give the control's median time, and an accrual or a follow-up above 0.")
    share = allocation / (1 + allocation)
    z = _z(1 - alpha / (2 if two_sided else 1)) + _z(power)
    events = z**2 / (share * (1 - share) * math.log(hazard_ratio) ** 2)

    def probability(rate: float) -> float:
        if accrual == 0:
            return 1 - math.exp(-rate * follow_up)
        return 1 - (math.exp(-rate * follow_up) - math.exp(-rate * (follow_up + accrual))) / (rate * accrual)

    control_rate = math.log(2) / control_median
    mean = (1 - share) * probability(control_rate) + share * probability(control_rate * hazard_ratio)
    subjects = events / mean
    return _sized(subjects * (1 - share), allocation, dropout, events=math.ceil(events - 1e-9),
                  event_probability=mean)
