"""Our fits against the values other programs publish for well-known data sets.

lung.csv, Rossi.csv and sleepstudy.csv come from GPL and LGPL R packages, so they are not in the repository and their
tests skip. To run them, put the copies of vincentarelbundock.github.io/Rdatasets (csv/survival/cancer.csv,
csv/carData/Rossi.csv, csv/lme4/sleepstudy.csv) in Sample Files/downloaded under those names; do not commit them.
The reference values are R's: coxph (Efron ties), lme4's lmer (REML) and metafor's rma (DL).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.analysis import linear_model as lm
from app.analysis.cox import fit_cox
from app.analysis.meta import meta_analysis

SAMPLES = Path(__file__).resolve().parents[2] / "user" / "Sample Files"


def _read(name: str) -> pd.DataFrame:
    path = SAMPLES / name
    if not path.is_file():
        pytest.skip(f"{name} is not in this checkout")
    return pd.read_csv(path)


def _cox(frame: pd.DataFrame, time: str, event: str, names: tuple[str, ...]) -> dict[str, float]:
    report = fit_cox(frame, time, event, [(name, False) for name in names], [(name,) for name in names])
    return dict(zip(report.estimates["Term"], report.estimates["Estimate"]))


def test_cox_on_the_lung_data_gives_r_coxph_coefficients() -> None:
    frame = _read("downloaded/lung.csv").dropna(subset=["ph.ecog"])
    frame["event"] = frame["status"] - 1
    found = _cox(frame, "time", "event", ("age", "sex", "ph.ecog"))
    assert found == pytest.approx({"age": 0.011067, "sex": -0.552612, "ph.ecog": 0.463728}, abs=1e-5)


def test_cox_on_the_rossi_data_gives_the_published_coefficients() -> None:
    frame = _read("downloaded/Rossi.csv")
    for name, yes in (("fin", "yes"), ("wexp", "yes"), ("paro", "yes"), ("race", "black"), ("mar", "married")):
        frame[name] = (frame[name] == yes).astype(int)
    found = _cox(frame, "week", "arrest", ("fin", "age", "race", "wexp", "mar", "paro", "prio"))
    assert found == pytest.approx({"fin": -0.37942, "age": -0.05744, "race": 0.31390, "wexp": -0.14980,
                                   "mar": -0.43370, "paro": -0.08487, "prio": 0.09150}, abs=1e-4)


def _sleep(slope: str = "") -> lm.ResponseFit:
    frame = _read("downloaded/sleepstudy.csv")
    # low=-1, high=1: the coded factor is the number of days itself, as lme4 takes it.
    spec = lm.ModelSpec([lm.Factor("Days", low=-1.0, high=1.0)], ["Reaction"], [("Days",)], personality="mixed",
                        group="Subject", slope=slope)
    return lm.fit_models(frame, spec)[0]


def test_a_random_intercept_on_sleepstudy_gives_lme4s_values() -> None:
    fit = _sleep()
    assert list(fit.estimates["Estimate"]) == pytest.approx([251.4051, 10.4673], abs=1e-3)
    variance = dict(zip(fit.components["Component"], fit.components["Variance"]))
    assert variance["Intercept"] == pytest.approx(1378.18, rel=1e-3)
    assert variance["Residual"] == pytest.approx(960.46, rel=1e-3)


def test_a_random_slope_on_sleepstudy_gives_lme4s_values() -> None:
    fit = _sleep("Days")
    assert list(fit.estimates["Estimate"]) == pytest.approx([251.405, 10.467], abs=1e-2)
    variance = dict(zip(fit.components["Component"], fit.components["Variance"]))
    assert variance["Intercept"] == pytest.approx(612.1, rel=5e-3)
    assert variance["Slope"] == pytest.approx(35.07, rel=5e-3)
    assert variance["Residual"] == pytest.approx(654.94, rel=5e-3)


def test_the_bcg_meta_analysis_gives_metafors_values() -> None:
    frame = _read("medicine/forest_bcg_trials.csv")
    frame = frame[frame["summary"] == 0]
    se = (np.log(frame["upper"]) - np.log(frame["lower"])) / (2 * 1.959964)
    report = meta_analysis(np.log(frame["risk_ratio"]), se, frame["trial"])
    random = report.pooled.iloc[1]
    assert random["Estimate"] == pytest.approx(-0.7141, abs=1e-4)
    assert (random["Upper 95%"] - random["Lower 95%"]) / (2 * 1.959964) == pytest.approx(0.1787, abs=1e-4)
    assert report.heterogeneity["tau2"] == pytest.approx(0.3088, abs=1e-4)
    assert report.heterogeneity["I2"] == pytest.approx(0.9212, abs=1e-4)
