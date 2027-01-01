"""A synthetic two-arm trial: no patient is real, every number is drawn from a seeded generator."""
from __future__ import annotations

import numpy as np
import pandas as pd

ARMS = ("Control", "Treatment")
VISITS = (0, 4, 8, 12, 24)
PER_ARM = 150
SEED = 20261231


def trial(seed: int = SEED) -> dict[str, pd.DataFrame]:
    """The tables subjects, visits, outcomes, adverse_events, liver_tests, tumours, follow_up and flow
    (the CONSORT counts)."""
    rng = np.random.default_rng(seed)
    n = 2 * PER_ARM
    arm = np.repeat(ARMS, PER_ARM)
    treated = arm == ARMS[1]
    ids = np.array([f"S{number:03d}" for number in range(1, n + 1)])
    subjects = pd.DataFrame({
        "subject": ids, "arm": arm, "site": rng.choice(["Centre A", "Centre B", "Centre C"], n),
        "age": np.round(rng.normal(62, 10, n)).astype(int), "sex": rng.choice(["F", "M"], n, p=[0.45, 0.55]),
        "bmi": np.round(rng.lognormal(np.log(26), 0.15, n), 1),
        "diabetes": rng.choice(["No", "Yes"], n, p=[0.78, 0.22]),
        "stage": rng.choice(["II", "III", "IV"], n, p=[0.3, 0.45, 0.25]),
    })
    subjects.loc[rng.choice(n, 7, replace=False), "bmi"] = np.nan

    # A symptom score that falls more under treatment; some subjects leave and have no later visit.
    start = rng.normal(50, 9, n)
    last = np.where(rng.random(n) < 0.12, rng.choice(VISITS[1:-1], n), VISITS[-1])
    visits = []
    for week in VISITS:
        fall = np.where(treated, 12.0, 5.0) * (1 - np.exp(-week / 8.0))
        score = start - fall + rng.normal(0, 4, n)
        here = last >= week
        visits.append(pd.DataFrame({"subject": ids[here], "arm": arm[here], "week": week,
                                    "score": np.round(score[here], 1)}))

    # Months to progression (status 1), death without it (2, a competing event) or censoring (0).
    progression = rng.exponential(np.where(treated, 22.0, 14.0))
    death = rng.exponential(60.0, n)
    censoring = rng.uniform(12.0, 36.0, n)
    time = np.minimum.reduce([progression, death, censoring])
    status = np.select([time == progression, time == death], [1, 2], 0)
    outcomes = pd.DataFrame({"subject": ids, "arm": arm, "months": np.round(time, 2), "status": status})

    terms = (("Gastrointestinal", "Nausea", 0.10, 0.22), ("Gastrointestinal", "Diarrhoea", 0.08, 0.12),
             ("Nervous system", "Headache", 0.14, 0.13), ("General", "Fatigue", 0.16, 0.24),
             ("Skin", "Rash", 0.03, 0.11), ("Investigations", "ALT increased", 0.03, 0.06))
    events = []
    for soc, term, control, active in terms:
        has = rng.random(n) < np.where(treated, active, control)
        events.append(pd.DataFrame({"subject": ids[has], "arm": arm[has], "system_organ_class": soc,
                                    "preferred_term": term, "grade": rng.choice([1, 2, 3], has.sum(),
                                                                                p=[0.6, 0.3, 0.1])}))

    labs = _liver_tests(ids, arm, np.random.default_rng(seed + 1))  # its own generator: the others stay as they were

    tumours, follow_up = _patients(outcomes, np.random.default_rng(seed + 2))

    flow = [("Assessed for eligibility", "", 362, ""), ("Assessed for eligibility", "", 41, "Criteria not met"),
            ("Assessed for eligibility", "", 21, "Declined to take part"), ("Randomised", "", n, "")]
    finished = {name: int((last[arm == name] == VISITS[-1]).sum()) for name in ARMS}
    for name in ARMS:
        flow += [("Allocated", name, PER_ARM, ""), ("Allocated", name, PER_ARM - finished[name], "Lost to follow-up"),
                 ("Followed up to week 24", name, finished[name], ""), ("Analysed", name, finished[name], "")]
    return {"subjects": subjects, "visits": pd.concat(visits, ignore_index=True), "outcomes": outcomes,
            "adverse_events": pd.concat(events, ignore_index=True),
            "liver_tests": labs, "tumours": tumours, "follow_up": follow_up,
            "flow": pd.DataFrame(flow, columns=["stage", "arm", "n", "reason"])}


def _liver_tests(ids: np.ndarray, arm: np.ndarray, rng: np.random.Generator) -> pd.DataFrame:
    """ALT, total bilirubin and alkaline phosphatase at each visit, as multiples of the upper limit of normal;
    a few subjects under treatment have an injury at week 8, two of them with the bilirubin of Hy's law."""
    n = ids.size
    usual = {name: rng.lognormal(np.log(typical), 0.3, n) for name, typical in
             (("alt", 0.6), ("bilirubin", 0.55), ("alp", 0.65))}
    treated = np.flatnonzero(arm == ARMS[1])
    injured = rng.choice(treated, 9, replace=False)
    frames = []
    for week in VISITS:
        values = {name: level * rng.lognormal(0, 0.15, n) for name, level in usual.items()}
        if week == 8:
            values["alt"][injured] = rng.uniform(3.5, 12.0, injured.size)
            values["bilirubin"][injured[:2]] = rng.uniform(2.5, 4.0, 2)
        frames.append(pd.DataFrame({"subject": ids, "arm": arm, "week": week,
                                    **{name: np.round(value, 2) for name, value in values.items()}}))
    return pd.concat(frames, ignore_index=True)


def _patients(outcomes: pd.DataFrame, rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame]:
    """For 20 subjects an arm, the tumour's change from baseline (%) every two months while they are followed,
    one visit in ten missed; and the bars and the events of their follow-up."""
    chosen = outcomes.groupby("arm", sort=False).head(20)
    tumours, follow_up = [], []
    for row in chosen.itertuples():
        follow_up.append((row.subject, row.arm, row.months, "", int(row.status == 0)))
        if row.status:
            follow_up.append((row.subject, row.arm, row.months, "Progression" if row.status == 1 else "Death", 0))
        deepest = rng.normal(-45.0 if row.arm == ARMS[1] else -10.0, 25.0)
        answered = False
        for month in np.arange(0.0, min(row.months, 12.0) + 1e-9, 2.0):
            if month and rng.random() < 0.1:
                continue
            change = deepest * (1 - np.exp(-month / 3.0)) + (0.25 * month**2 if row.status == 1 else 0.0)
            change = max(-100.0, change + rng.normal(0, 4)) if month else 0.0
            tumours.append((row.subject, row.arm, month, round(change, 1)))
            if change <= -30.0 and not answered:
                answered = True
                follow_up.append((row.subject, row.arm, month, "Response", 0))
    return (pd.DataFrame(tumours, columns=["subject", "arm", "month", "change"]),
            pd.DataFrame(follow_up, columns=["subject", "arm", "month", "event", "ongoing"]))
