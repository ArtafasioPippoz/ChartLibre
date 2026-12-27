"""Discriminant analysis: which group a row belongs to, from continuous measures.

As JMP's Discriminant platform: each group of the response is a cloud of
points in the covariates' space, and a row goes to the group whose cloud it
most likely belongs to.

* Linear (LDA): the groups share one covariance - the pooled within-group
  one - so the boundaries between groups are planes.
* Quadratic (QDA): each group has its own covariance; the boundaries curve.

Priors are the groups' shares of the rows (proportional) or equal. The
canonical analysis - the directions that best separate the groups, as
eigenvectors of the between-group against the within-group spread - gives
the canonical plot and Wilks' lambda, the test that the groups differ at all.

Plain numpy and SciPy: the classifiers are a few lines each, and the numbers
are checked against scikit-learn's in dev/tests/test_discriminant.py.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from scipy import linalg, stats

from app.analysis.models import CONTINUOUS, NOMINAL, PORTABLE, Feature, SavedModel
from app.analysis.tuning import choose_neighbors, choose_svm

LINEAR = "linear"
QUADRATIC = "quadratic"
SVM = "svm"
KNN = "knn"
BAYES = "bayes"
METHODS: tuple[tuple[str, str], ...] = (
    (LINEAR, "Linear (common covariance)"), (QUADRATIC, "Quadratic (own covariance)"),
    (SVM, "Support vector machine"), (KNN, "Nearest neighbours"), (BAYES, "Naive Bayes"),
)
#: The methods fitted by scikit-learn on standardised measures.
LEARNED = (SVM, KNN, BAYES)
#: Folds of the cross-validated accuracy of a learned method, at most.
FOLDS = 5

PROPORTIONAL = "proportional"
EQUAL = "equal"
PRIORS: tuple[tuple[str, str], ...] = ((PROPORTIONAL, "Proportional to the groups"), (EQUAL, "Equal"))


@dataclass(slots=True)
class DiscriminantResult:
    response: str
    covariates: list[str]
    levels: list[Any]
    method: str
    summary: dict[str, Any]
    #: Canonical, Eigenvalue, Percent, Cum Percent, Canonical Corr.
    canonical: pd.DataFrame
    #: Covariate, then a standardized coefficient per canonical variable.
    coefficients: pd.DataFrame
    #: Level, Count, then each covariate's mean.
    means: pd.DataFrame
    #: Actual levels by predicted levels, on the rows with a response.
    confusion: pd.DataFrame
    #: Per row of the input frame (NaN where a covariate is missing).
    predicted: pd.Series
    probabilities: pd.DataFrame
    scores: pd.DataFrame
    notes: list[str] = field(default_factory=list)
    #: The classifier as a SavedModel (portable JSON for the discriminant, pickled for the learned methods).
    model: Any = None
    #: Each level against the others (Level, FPR, TPR) and the areas, on the fitted rows.
    roc: pd.DataFrame = field(default_factory=pd.DataFrame)
    auc: dict[str, float] = field(default_factory=dict)


def _ordered_levels(values: pd.Series) -> list[Any]:
    found = list(pd.unique(values))
    try:
        return sorted(found, key=float)
    except (TypeError, ValueError):
        return sorted(found, key=str)


def discriminant(
    frame: pd.DataFrame,
    response: str,
    covariates: list[str],
    *,
    method: str = LINEAR,
    priors: str = PROPORTIONAL,
    c: float = 1.0,
    gamma: float = 0.0,
    neighbors: int = 5,
    weights: str = "uniform",
    tune: bool = False,
) -> DiscriminantResult:
    """Fit on the rows with a response and every covariate; classify every row with the covariates.

    *gamma* 0 is one over the number of covariates. *tune* chooses C and gamma, or how many neighbours, by
    cross-validation - again inside every fold of the accuracy's own, so that it is not flattered by the choice.
    """
    if method not in (LINEAR, QUADRATIC, *LEARNED):
        raise ValueError(f"Unknown method {method!r}.")
    x_all = frame[covariates].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    complete = np.all(np.isfinite(x_all), axis=1)
    y_all = frame[response]
    fitted = complete & y_all.notna().to_numpy()
    levels = _ordered_levels(y_all[fitted])
    if len(levels) < 2:
        raise ValueError("The response needs at least two groups among the rows with every covariate.")
    codes = pd.Categorical(y_all[fitted], categories=levels).codes
    x = x_all[fitted]
    n, p = x.shape
    k = len(levels)
    counts = np.bincount(codes, minlength=k)
    if np.any(counts < 2):
        small = [str(level) for level, count in zip(levels, counts) if count < 2]
        raise ValueError(f"Every group needs at least two rows; {', '.join(small)} has fewer.")
    if method not in (KNN, BAYES, SVM) and n - k < p:
        raise ValueError(f"{p} covariates need more than {p + k - 1} rows; there are {n}.")

    means = np.vstack([x[codes == level].mean(axis=0) for level in range(k)])
    centred = x - means[codes]
    within = centred.T @ centred  # pooled within-group SSCP
    pooled = within / (n - k)
    prior = counts / n if priors == PROPORTIONAL else np.full(k, 1.0 / k)
    log_prior = np.log(prior)

    def scores_of(points: np.ndarray) -> np.ndarray:
        if method == LINEAR:
            weights = linalg.solve(pooled, means.T, assume_a="pos")  # p x k
            constant = -0.5 * np.sum(means.T * weights, axis=0) + log_prior
            return points @ weights + constant
        out = np.empty((points.shape[0], k))
        for level in range(k):
            members = x[codes == level]
            own = np.cov(members, rowvar=False).reshape(p, p)
            try:
                factor = linalg.cholesky(own, lower=True)
            except linalg.LinAlgError as error:
                raise ValueError(
                    f"Group {levels[level]} has too few rows, or collinear covariates, for a covariance of its "
                    "own: use Linear."
                ) from error
            z = linalg.solve_triangular(factor, (points - means[level]).T, lower=True)
            out[:, level] = -0.5 * np.sum(z * z, axis=0) - np.sum(np.log(np.diag(factor))) + log_prior[level]
        return out

    # Classify every row that has its covariates, with or without a response.
    settings = {"c": c, "gamma": gamma, "neighbors": neighbors, "weights": weights}
    tune = tune and method in (SVM, KNN)
    unseen = _cross_validate(method, prior, priors == EQUAL, x, codes, settings, tune)
    if tune:
        settings = _tuned(method, priors == EQUAL, x, codes, settings)
    if method in LEARNED:
        estimator = _estimator(method, prior, priors == EQUAL, counts, **settings)
        estimator.fit(x, codes)
        posterior = estimator.predict_proba(x_all[complete])
    else:
        discriminant_scores = scores_of(x_all[complete])
        shifted = np.exp(discriminant_scores - discriminant_scores.max(axis=1, keepdims=True))
        posterior = shifted / shifted.sum(axis=1, keepdims=True)
    chosen = np.asarray(levels, dtype=object)[np.argmax(posterior, axis=1)]
    predicted = pd.Series(np.nan, index=frame.index, dtype=object)
    predicted[complete] = chosen
    probabilities = pd.DataFrame(np.nan, index=frame.index, columns=[f"Prob({level})" for level in levels])
    probabilities.loc[complete, :] = posterior

    # The canonical analysis: B v = lambda W v.
    grand = x.mean(axis=0)
    between = ((means - grand).T * counts) @ (means - grand)
    if method in LEARNED and (n - k < p or np.linalg.matrix_rank(within) < p):
        within = within + np.eye(p) * max(float(np.trace(within)) / p, 1.0) * 1e-8
        pooled = within / max(n - k, 1)
    eigenvalues, vectors = linalg.eigh(between, within)
    order = np.argsort(eigenvalues)[::-1][: min(p, k - 1)]
    eigenvalues = np.clip(eigenvalues[order], 0.0, None)
    # Scaled so the scores have unit variance within the groups.
    vectors = vectors[:, order] * np.sqrt(n - k)
    for column in range(vectors.shape[1]):
        if vectors[np.argmax(np.abs(vectors[:, column])), column] < 0:
            vectors[:, column] *= -1.0
    names = [f"Canonical{number + 1}" for number in range(len(order))]
    share = eigenvalues / eigenvalues.sum() * 100.0 if eigenvalues.sum() > 0 else np.zeros_like(eigenvalues)
    canonical = pd.DataFrame({
        "Canonical": names,
        "Eigenvalue": eigenvalues,
        "Percent": share,
        "Cum Percent": np.cumsum(share),
        "Canonical Corr": np.sqrt(eigenvalues / (1.0 + eigenvalues)),
    })
    standardized = vectors * np.sqrt(np.diag(pooled))[:, None]
    coefficients = pd.DataFrame(standardized, columns=names)
    coefficients.insert(0, "Covariate", covariates)
    scores = pd.DataFrame(np.nan, index=frame.index, columns=names)
    scores.loc[complete, :] = (x_all[complete] - grand) @ vectors

    # Wilks' lambda, with Rao's F.
    wilks = float(np.prod(1.0 / (1.0 + eigenvalues)))
    df1 = p * (k - 1)
    denominator = p * p + (k - 1) ** 2 - 5
    s = np.sqrt((p * p * (k - 1) ** 2 - 4) / denominator) if denominator > 0 else 1.0
    m = n - 1 - (p + k) / 2.0
    df2 = m * s - df1 / 2.0 + 1.0
    root = wilks ** (1.0 / s)
    f_value = (1.0 - root) / root * df2 / df1 if root > 0 else np.inf
    if df2 <= 0 or n - k < p:  # more covariates than the rows can test
        wilks = f_value = p_value = np.nan
    else:
        p_value = float(stats.f.sf(f_value, df1, df2))

    actual = pd.Categorical(y_all[fitted], categories=levels)
    guessed = pd.Categorical(chosen[fitted[complete]], categories=levels)
    confusion = pd.crosstab(actual, guessed, dropna=False)
    confusion.index.name, confusion.columns.name = "Actual", "Predicted"
    wrong = int(np.sum(np.asarray(actual) != np.asarray(guessed)))

    class_means = pd.DataFrame(means, columns=covariates)
    class_means.insert(0, "Count", counts)
    class_means.insert(0, "Level", levels)
    summary = {
        "Rows": n,
        "Misclassified": wrong,
        "Misclassification rate": wrong / n,
        "Wilks' lambda": wilks,
        "Approx. F": float(f_value),
        "DF num": float(df1),
        "DF den": float(df2),
        "Prob > F": p_value,
    }
    if tune:
        chosen = ("c", "gamma") if method == SVM else ("neighbors",)
        titles = {"c": "Penalty C (chosen)", "gamma": "Gamma (chosen)", "neighbors": "Neighbours (chosen)"}
        summary.update({titles[key]: settings[key] for key in chosen})
    notes = []
    if unseen is not None:
        summary["Cross-validated accuracy"] = float(np.mean(unseen.argmax(axis=1) == codes))
        notes.append("The ROC curves and the cross-validated accuracy place each row by a fit that did not see it; "
                     "the misclassified rows are counted on the fitted ones, which flatters.")
    else:
        notes.append("A group is too small to cross-validate: the ROC curves are of the fitted rows, which flatters.")
    roc, auc = _roc(codes, posterior[fitted[complete]] if unseen is None else unseen, levels)
    unclassified = int(np.count_nonzero(~complete))
    if unclassified:
        notes.append(f"{unclassified} row(s) with a missing covariate are neither fitted nor classified.")
    own = ([np.cov(x[codes == level], rowvar=False).reshape(p, p) for level in range(k)]
           if method == QUADRATIC else [])
    numbers = {key: float(value) for key, value in summary.items()}
    kept: SavedModel
    if method in LEARNED:
        kept = ClassifierModel(response, covariates, levels, estimator, summary=numbers)
    else:
        kept = DiscriminantModel(response, covariates, levels, method, means, pooled, own, log_prior,
                                 summary=numbers)
    return DiscriminantResult(
        response=response, covariates=list(covariates), levels=levels, method=method, summary=summary,
        canonical=canonical, coefficients=coefficients, means=class_means, confusion=confusion,
        predicted=predicted, probabilities=probabilities, scores=scores, notes=notes, model=kept, roc=roc, auc=auc,
    )


def _estimator(method: str, prior: np.ndarray, equal: bool, counts: np.ndarray, *, c: float, gamma: float,
               neighbors: int, weights: str) -> Any:
    """The scikit-learn pipeline of a method, its measures standardised."""
    from sklearn.discriminant_analysis import (
        LinearDiscriminantAnalysis,
        QuadraticDiscriminantAnalysis,
    )
    from sklearn.naive_bayes import GaussianNB
    from sklearn.neighbors import KNeighborsClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC

    if method == LINEAR:
        inner = LinearDiscriminantAnalysis(priors=prior)
    elif method == QUADRATIC:
        inner = QuadraticDiscriminantAnalysis(priors=prior)
    elif method == SVM:
        from sklearn.calibration import CalibratedClassifierCV

        # Platt's probabilities, fitted by cross-validation.
        inner = CalibratedClassifierCV(SVC(C=c, gamma=gamma or "scale", class_weight="balanced" if equal else None),
                                       cv=max(2, min(FOLDS, int(counts.min()))), ensemble=False)
    elif method == KNN:
        rows = int(counts.sum())
        if neighbors > rows:
            raise ValueError(f"{neighbors} neighbours need at least as many rows; there are {rows}.")
        inner = KNeighborsClassifier(n_neighbors=neighbors, weights=weights)
    else:
        inner = GaussianNB(priors=prior)
    return make_pipeline(StandardScaler(), inner)


def _tuned(method: str, equal: bool, x: np.ndarray, codes: np.ndarray, settings: dict[str, Any]) -> dict[str, Any]:
    """*settings* with the ones cross-validation chooses on these rows."""
    if method == SVM:
        return {**settings, **choose_svm(x, codes, classes=True, balanced=equal)}
    return {**settings, "neighbors": choose_neighbors(x, codes, classes=True, weights=settings["weights"])}


def _cross_validate(method: str, prior: np.ndarray, equal: bool, x: np.ndarray, codes: np.ndarray,
                    settings: dict[str, Any], tune: bool = False) -> np.ndarray | None:
    """Each row's probabilities (rows, levels) by a fit that never saw it; None when a group is too small to split."""
    from sklearn.model_selection import StratifiedKFold

    folds = min(FOLDS, int(np.bincount(codes).min()))
    if folds < 2:
        return None
    unseen = np.full((len(codes), len(prior)), np.nan)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for train, test in StratifiedKFold(folds, shuffle=True, random_state=0).split(x, codes):
                counts = np.bincount(codes[train], minlength=len(prior))
                used = _tuned(method, equal, x[train], codes[train], settings) if tune else settings
                model = _estimator(method, prior, equal, counts, **used).fit(x[train], codes[train])
                unseen[test] = model.predict_proba(x[test])
    except (ValueError, np.linalg.LinAlgError):  # a fold too small for the method
        return None
    return unseen if np.isfinite(unseen).all() else None


def _roc(codes: np.ndarray, posterior: np.ndarray, levels: list[Any]) -> tuple[pd.DataFrame, dict[str, float]]:
    """Each level against the others; with two levels one curve says it all."""
    from sklearn.metrics import roc_auc_score, roc_curve

    parts, areas = [], {}
    for code in (range(1) if len(levels) == 2 else range(len(levels))):
        truth = codes == code
        fpr, tpr, _thresholds = roc_curve(truth, posterior[:, code])
        name = str(levels[code])
        areas[name] = float(roc_auc_score(truth, posterior[:, code]))
        parts.append(pd.DataFrame({"Level": name, "FPR": fpr, "TPR": tpr}))
    return pd.concat(parts, ignore_index=True), areas


@SavedModel.register
class ClassifierModel(SavedModel):
    """A support vector machine, nearest neighbours or naive Bayes that can place new rows: the fitted
    scikit-learn pipeline. A pickled kind: kept in the project and run on a computer that trusts it."""

    KIND = "classifier"

    def __init__(self, response: str, covariates: list[str], levels: list[Any], estimator: Any, *,
                 summary: dict[str, float] | None = None, source_table: str = "") -> None:
        super().__init__(response, [Feature(name, CONTINUOUS) for name in covariates], response_kind=NOMINAL,
                         levels=[str(level) for level in levels], summary=summary, source_table=source_table)
        self.estimator = estimator

    def predict_matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        names = [f"Prob({level})" for level in self.levels]
        table = pd.DataFrame(index=frame.index, columns=["Prediction", *names])
        points = frame[[feature.name for feature in self.features]].to_numpy(float)
        complete = np.isfinite(points).all(axis=1)
        if complete.any():
            posterior = self.estimator.predict_proba(points[complete])
            table.loc[complete, names] = posterior
            table.loc[complete, "Prediction"] = np.asarray(self.levels, dtype=object)[posterior.argmax(axis=1)]
        return table.astype({name: float for name in names})


@SavedModel.register
class DiscriminantModel(SavedModel):
    """A linear or quadratic discriminant classifier that can place new rows: the groups' means, the pooled (or each
    group's own) covariance and the priors - plain numbers, kept as JSON, readable and safe anywhere."""

    KIND = "discriminant"
    FORM = PORTABLE

    def __init__(self, response: str, covariates: list[str], levels: list[Any], method: str, means: np.ndarray,
                 pooled: np.ndarray, own: list[np.ndarray], log_prior: np.ndarray, *,
                 summary: dict[str, float] | None = None, source_table: str = "") -> None:
        super().__init__(response, [Feature(name, CONTINUOUS) for name in covariates], response_kind=NOMINAL,
                         levels=[str(level) for level in levels], summary=summary, source_table=source_table)
        self.group_values = list(levels)
        self.method = method
        self.means = np.asarray(means, dtype=float)
        self.pooled = np.asarray(pooled, dtype=float)
        self.own = [np.asarray(matrix, dtype=float) for matrix in own]
        self.log_prior = np.asarray(log_prior, dtype=float)

    def _scores(self, points: np.ndarray) -> np.ndarray:
        k = len(self.group_values)
        if self.method == LINEAR:
            weights = linalg.solve(self.pooled, self.means.T, assume_a="pos")
            constant = -0.5 * np.sum(self.means.T * weights, axis=0) + self.log_prior
            return points @ weights + constant
        out = np.empty((points.shape[0], k))
        for level in range(k):
            factor = linalg.cholesky(self.own[level], lower=True)
            z = linalg.solve_triangular(factor, (points - self.means[level]).T, lower=True)
            out[:, level] = -0.5 * np.sum(z * z, axis=0) - np.sum(np.log(np.diag(factor))) + self.log_prior[level]
        return out

    def predict_matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        names = [f"Prob({level})" for level in self.levels]
        if frame.empty:
            return pd.DataFrame(columns=["Prediction", *names])
        points = frame[[feature.name for feature in self.features]].to_numpy(float)
        scores = self._scores(points)
        shifted = np.exp(scores - scores.max(axis=1, keepdims=True))
        posterior = shifted / shifted.sum(axis=1, keepdims=True)
        table = pd.DataFrame(posterior, index=frame.index, columns=names)
        table.insert(0, "Prediction", np.asarray(self.levels, dtype=object)[np.argmax(posterior, axis=1)])
        return table

    def state(self) -> dict[str, Any]:
        return {"method": self.method, "group_values": [value.item() if hasattr(value, "item") else value
                                                          for value in self.group_values],
                "means": self.means.tolist(), "pooled": self.pooled.tolist(),
                "own": [matrix.tolist() for matrix in self.own], "log_prior": self.log_prior.tolist()}

    @classmethod
    def from_state(cls, header: dict[str, Any], state: dict[str, Any]) -> DiscriminantModel:
        return cls(str(header["response"]), [feature["name"] for feature in header["features"]],
                   list(state["group_values"]), str(state["method"]), np.array(state["means"]),
                   np.array(state["pooled"]), [np.array(matrix) for matrix in state["own"]],
                   np.array(state["log_prior"]), summary=header.get("summary"),
                   source_table=str(header.get("source_table", "")))
