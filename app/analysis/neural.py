"""Neural, as JMP's: a network of one or two hidden layers predicting a response from several factors.

A continuous Y gives a regression network, a nominal Y a classification one (scikit-learn's MLPRegressor and
MLPClassifier). A network wants its inputs on one scale: a continuous X is standardized by the training rows'
mean and standard deviation, a nominal one is a column of 0 and 1 per level, and a continuous Y is standardized
too and put back in its own units.

The network is judged on rows it did not see: a validation column, a share drawn at random, or k folds. With
early stopping it is trained a pass at a time while the validation rows say it still predicts better, and the
best pass is kept.

No Qt here: the analysis window runs this on a worker thread.
"""
from __future__ import annotations

import math
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from app.analysis import explain
from app.analysis.models import CONTINUOUS, NOMINAL, PICKLED, Feature, SavedModel
from app.utils.coercion import column_of, to_numbers
from app.utils.config import get_constant

TRAINING = "Training"
VALIDATION = "Validation"
HOLDOUT, KFOLD, NO_VALIDATION = "holdout", "kfold", "none"
ACTIVATIONS: tuple[tuple[str, str], ...] = (("tanh", "TanH"), ("relu", "ReLU"), ("logistic", "Logistic"),
                                            ("identity", "Linear"))
#: Passes without a better validation score after which early stopping gives up.
PATIENCE = get_constant("neural_patience", 50)
#: The profile is drawn for at most this many factors, the most important first.
PROFILE_FACTORS = get_constant("neural_profile_factors", 6)
#: A network past this is not a desktop analysis of a table.
MAX_NODES = 500


@dataclass(slots=True)
class NeuralSpec:
    """What to fit and how."""

    response: str
    factors: list[str]
    #: Column name -> CONTINUOUS or NOMINAL; the response's decides the network.
    kinds: dict[str, str]
    #: Nodes of each hidden layer.
    layers: tuple[int, ...] = (3,)
    activation: str = "tanh"
    #: L2 penalty on the weights.
    penalty: float = 0.001
    iterations: int = 1000
    validation: str = HOLDOUT
    validation_fraction: float = 0.25
    folds: int = 5
    #: A column saying which rows validate (0/1, or Training/Validation); it wins over *validation*.
    validation_column: str | None = None
    early_stopping: bool = False
    seed: int = 1


@dataclass(slots=True)
class NeuralResult:
    response: str
    kind: str
    factors: list[str]
    layers: tuple[int, ...]
    summary: dict[str, float]
    #: Per row of the frame given (its index): prediction, Training/Validation.
    predicted: pd.Series
    role: pd.Series
    #: Iteration, then the training loss, or R²/misclassification of training and validation with early stopping.
    history: pd.DataFrame
    #: Permutation importance: Column, Importance, Std, Rows.
    importance: pd.DataFrame
    #: The profile: Factor, Value, Label, Predicted (the average prediction as the factor varies).
    profile: pd.DataFrame
    probabilities: pd.DataFrame | None = None
    #: Actual by predicted, on the training rows and on the validation ones.
    confusion: pd.DataFrame | None = None
    confusion_validation: pd.DataFrame | None = None
    levels: list[str] = field(default_factory=list)
    roc: pd.DataFrame = field(default_factory=pd.DataFrame)
    auc: dict[str, float] = field(default_factory=dict)
    note: str = ""
    model: Any = None


def parse_layers(text: Any) -> tuple[int, ...]:
    """"8, 4" -> (8, 4): the nodes of each hidden layer."""
    parts = [part for part in str(text).replace(";", ",").replace(" ", ",").split(",") if part]
    try:
        layers = tuple(int(part) for part in parts)
    except ValueError:
        layers = ()
    if not layers or min(layers) < 1 or sum(layers) > MAX_NODES:
        raise ValueError(f"Hidden layers are numbers of nodes, such as 3 or 8, 4 (at most {MAX_NODES} in all).")
    return layers


@dataclass
class _Encoding:
    """How the factors' values become the network's inputs. A row is the factors' numbers, a nominal one as
    its level's code; the network reads them standardized or as a column of 0 and 1 per level."""

    kinds: list[str]
    levels: list[list[str]]
    centre: list[float]
    scale: list[float]

    def raw(self, frame: pd.DataFrame, names: list[str]) -> np.ndarray:
        columns = []
        for name, kind, levels in zip(names, self.kinds, self.levels):
            if kind == NOMINAL:
                codes = {level: index for index, level in enumerate(levels)}
                columns.append(frame[name].astype(str).map(codes).to_numpy(dtype=float))
            else:
                columns.append(to_numbers(column_of(frame, name)).to_numpy(dtype=float))
        return np.column_stack(columns)

    def inputs(self, raw: np.ndarray) -> np.ndarray:
        columns = []
        for index, kind in enumerate(self.kinds):
            values = raw[:, index]
            if kind == NOMINAL:
                columns.extend((values == code).astype(float) for code in range(len(self.levels[index])))
            else:
                columns.append((values - self.centre[index]) / self.scale[index])
        return np.column_stack(columns)


@dataclass
class _Network:
    """A fitted network with what turns a row of factors into its prediction."""

    estimator: Any
    encoding: _Encoding
    nominal: bool
    y_centre: float = 0.0
    y_scale: float = 1.0

    def predict(self, raw: np.ndarray) -> np.ndarray:
        out = self.estimator.predict(self.encoding.inputs(raw))
        return out.astype(str) if self.nominal else out * self.y_scale + self.y_centre

    def probabilities(self, raw: np.ndarray) -> np.ndarray:
        return self.estimator.predict_proba(self.encoding.inputs(raw))

    @property
    def classes(self) -> list[str]:
        return [str(c) for c in self.estimator.classes_]


def _spread(values: np.ndarray) -> tuple[float, float]:
    centre, scale = float(np.mean(values)), float(np.std(values))
    return centre, scale if scale > 0 else 1.0


def _encoding(raw_kinds: list[str], levels: list[list[str]], raw: np.ndarray, train: np.ndarray) -> _Encoding:
    spreads = [(0.0, 1.0) if kind == NOMINAL else _spread(raw[train, i]) for i, kind in enumerate(raw_kinds)]
    return _Encoding(raw_kinds, levels, [c for c, _s in spreads], [s for _c, s in spreads])


def _score(network: _Network, raw: np.ndarray, y: np.ndarray) -> float:
    """R², or the share misclassified."""
    if len(y) == 0:
        return math.nan
    predicted = network.predict(raw)
    if network.nominal:
        return float(np.mean(predicted != y))
    return explain.r_squared(y, predicted)


def _fit(spec: NeuralSpec, levels: list[list[str]], raw: np.ndarray, y: np.ndarray, train: np.ndarray,
         valid: np.ndarray, nominal: bool, stop: bool) -> tuple[_Network, list[tuple], bool]:
    """A network fitted to the training rows; its history, and whether it ran out of passes still improving."""
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.neural_network import MLPClassifier, MLPRegressor

    encoding = _encoding([spec.kinds.get(n, CONTINUOUS) for n in spec.factors], levels, raw, train)
    x = encoding.inputs(raw[train])
    centre, scale = (0.0, 1.0) if nominal else _spread(y[train])
    target = y[train] if nominal else (y[train] - centre) / scale
    common = {"hidden_layer_sizes": spec.layers, "activation": spec.activation, "alpha": float(spec.penalty),
              "random_state": int(spec.seed)}
    kind = MLPClassifier if nominal else MLPRegressor
    if not stop:
        # lbfgs: the solver that does well on tables of thousands of rows, with no learning rate to choose.
        estimator = kind(solver="lbfgs", max_iter=int(spec.iterations), **common)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ConvergenceWarning)
            estimator.fit(x, target)
        unfinished = any(issubclass(item.category, ConvergenceWarning) for item in caught)
        return _Network(estimator, encoding, nominal, centre, scale), [], unfinished

    estimator = kind(solver="adam", learning_rate_init=0.01, batch_size=min(64, len(x)), **common)
    network = _Network(estimator, encoding, nominal, centre, scale)
    extra = {"classes": np.unique(y)} if nominal else {}
    best_loss, best, waited, history = math.inf, None, 0, []
    for epoch in range(1, int(spec.iterations) + 1):
        estimator.partial_fit(x, target, **extra)
        extra = {}
        # What validation is judged by: the log-likelihood lost, or the squared error.
        if nominal:
            proba = network.probabilities(raw[valid])
            index = {c: i for i, c in enumerate(network.classes)}
            picked = proba[np.arange(valid.sum()), [index[v] for v in y[valid]]]
            loss = -float(np.mean(np.log(np.clip(picked, 1e-12, 1))))
        else:
            loss = float(np.mean((network.predict(raw[valid]) - y[valid]) ** 2))
        history.append((epoch, _score(network, raw[train], y[train]), _score(network, raw[valid], y[valid])))
        if loss < best_loss - 1e-9:
            best_loss, waited = loss, 0
            best = ([w.copy() for w in estimator.coefs_], [b.copy() for b in estimator.intercepts_])
        else:
            waited += 1
            if waited >= PATIENCE:
                break
    if best is not None:
        estimator.coefs_, estimator.intercepts_ = best
    return network, history, waited < PATIENCE


def _validation_mask(frame: pd.DataFrame, spec: NeuralSpec, rng: np.random.Generator) -> np.ndarray:
    if spec.validation_column:
        text = frame[spec.validation_column].astype(str).str.strip().str.lower()
        return text.isin({"1", "1.0", "true", "validation", "valid", "v"}).to_numpy()
    if spec.validation == HOLDOUT and spec.validation_fraction > 0:
        valid = np.zeros(len(frame), dtype=bool)
        valid[rng.permutation(len(frame))[:int(round(len(frame) * spec.validation_fraction))]] = True
        return valid
    return np.zeros(len(frame), dtype=bool)


def neural(frame: pd.DataFrame, spec: NeuralSpec) -> NeuralResult:
    """Fit the network of *spec* on *frame*'s complete rows and report it."""
    if not spec.factors:
        raise ValueError("Choose at least one X factor.")
    nominal = spec.kinds.get(spec.response) == NOMINAL
    used = [spec.response, *spec.factors] + ([spec.validation_column] if spec.validation_column else [])
    data = frame[used].copy()
    for name in [spec.response, *spec.factors]:
        if spec.kinds.get(name) != NOMINAL:
            data[name] = to_numbers(column_of(data, name)).replace([np.inf, -np.inf], np.nan)
    complete = data.dropna(subset=[spec.response, *spec.factors])
    dropped = len(data) - len(complete)
    if len(complete) < 8:
        raise ValueError(f"Too few complete rows ({len(complete)}) for a network.")

    rng = np.random.default_rng(spec.seed)
    valid = _validation_mask(complete, spec, rng)
    train = ~valid
    if not train.any():
        raise ValueError("No training rows: every row is marked for validation.")
    levels = [sorted(set(complete[n].astype(str))) if spec.kinds.get(n) == NOMINAL else [] for n in spec.factors]
    encoding = _Encoding([spec.kinds.get(n, CONTINUOUS) for n in spec.factors], levels, [], [])
    raw = encoding.raw(complete, spec.factors)
    if nominal:
        y = complete[spec.response].astype(str).to_numpy()
        response_levels = sorted(set(y))
        if len(set(y[train])) < 2:
            raise ValueError("The training rows have only one level of the response.")
        unseen = valid & ~np.isin(y, y[train])
        valid = valid & ~unseen  # a level never trained on cannot be judged
    else:
        response_levels = []
        y = complete[spec.response].to_numpy(dtype=float)

    notes = []
    stop = spec.early_stopping and valid.any()
    if spec.early_stopping and not valid.any():
        notes.append("Early stopping needs validation rows (a holdout or a validation column); it was not used.")
    network, history_rows, unfinished = _fit(spec, levels, raw, y, train, valid, nominal, stop)
    if unfinished:
        notes.append(f"The fit was still improving after {spec.iterations} iterations; raise the limit to go on.")
    if dropped:
        notes.append(f"{dropped} rows with a missing value were left out.")

    role = pd.Series(np.where(valid, VALIDATION, TRAINING), index=complete.index, name="Role")
    predicted = pd.Series(network.predict(raw), index=complete.index)
    summary: dict[str, float] = {"Rows (training)": float(train.sum()), "Rows (validation)": float(valid.sum())}
    probabilities = confusion = confusion_validation = None
    parts = [("training", train)] + ([("validation", valid)] if valid.any() else [])
    if nominal:
        proba = network.probabilities(raw)
        classes = network.classes
        probabilities = pd.DataFrame(proba, index=complete.index, columns=[f"Prob({c})" for c in classes])
        index = {c: i for i, c in enumerate(classes)}
        shares = pd.Series(y[train]).value_counts(normalize=True)
        for label, rows in parts:
            summary[f"Misclassification ({label})"] = float(np.mean(predicted.to_numpy()[rows] != y[rows]))
            picked = np.clip(proba[rows][np.arange(rows.sum()), [index[v] for v in y[rows]]], 1e-12, 1)
            null = -float(np.sum(np.log(shares.reindex(y[rows]).to_numpy())))
            summary[f"Entropy R² ({label})"] = 1.0 - (-float(np.sum(np.log(picked)))) / null if null > 0 else math.nan
        confusion = explain.confusion(y[train], proba[train], classes)
        if valid.any():
            confusion_validation = explain.confusion(y[valid], proba[valid], classes)
    else:
        for label, rows in parts:
            residual = y[rows] - predicted.to_numpy()[rows]
            summary[f"R² ({label})"] = explain.r_squared(y[rows], predicted.to_numpy()[rows])
            summary[f"RMSE ({label})"] = float(np.sqrt(np.mean(residual**2)))

    if spec.validation == KFOLD and not spec.validation_column:
        folds = min(max(2, int(spec.folds)), len(complete))
        fold = rng.permutation(len(complete)) % folds
        scores = []
        for number in range(folds):
            held = fold == number
            if nominal and len(set(y[~held])) < 2:
                continue
            part, _rows, _unfinished = _fit(spec, levels, raw, y, ~held, held, nominal, False)
            known = held & np.isin(y, y[~held]) if nominal else held
            scores.append(_score(part, raw[known], y[known]))
        measure = "Misclassification" if nominal else "R²"
        summary[f"{measure} ({folds}-fold)"] = float(np.nanmean(scores)) if scores else math.nan

    measure = "Misclassification" if nominal else "R²"
    if stop:
        history = pd.DataFrame(history_rows, columns=["Iteration", f"{measure} (training)", f"{measure} (validation)"])
    else:
        loss = getattr(network.estimator, "loss_", math.nan)
        history = pd.DataFrame([(int(network.estimator.n_iter_), float(loss))], columns=["Iteration", "Loss"])
    summary["Iterations"] = float(history["Iteration"].iloc[-1])

    judged = valid if valid.any() else train
    if nominal:
        score: Callable[[np.ndarray, np.ndarray], float] = explain.accuracy
        first = network.classes.index(response_levels[0])

        def profiled(matrix: np.ndarray) -> np.ndarray:
            return network.probabilities(matrix)[:, first]
    else:
        score, profiled = explain.r_squared, network.predict
    mean, std = explain.permutation_importance(network.predict, raw[judged], y[judged], score)
    importance = pd.DataFrame({
        "Column": spec.factors, "Importance": mean, "Std": std, "Rows": VALIDATION if valid.any() else TRAINING,
    }).sort_values("Importance", ascending=False, kind="stable").reset_index(drop=True)
    profiles = []
    for name in importance["Column"][:PROFILE_FACTORS]:
        column = spec.factors.index(name)
        grid = explain.grid_for(raw[train, column])
        values = explain.partial_dependence(profiled, raw[train], column, grid)
        labels = ([levels[column][int(code)] for code in grid] if levels[column]
                  else [f"{value:.4g}" for value in grid])
        profiles.append(pd.DataFrame({"Factor": name, "Value": grid, "Label": labels, "Predicted": values}))

    result = NeuralResult(
        response=spec.response, kind=NOMINAL if nominal else CONTINUOUS, factors=list(spec.factors),
        layers=spec.layers, summary=summary, predicted=predicted, role=role, history=history,
        importance=importance, profile=pd.concat(profiles, ignore_index=True), probabilities=probabilities,
        confusion=confusion, confusion_validation=confusion_validation, levels=response_levels,
        note=" ".join(notes),
    )
    if nominal:
        result.roc, result.auc = explain.roc(y[judged], network.probabilities(raw[judged]), network.classes)
        which = "validation" if valid.any() else "training"
        for level, area in result.auc.items():
            summary[f"AUC {level} ({which})"] = area
    features = [Feature(name, NOMINAL if spec.kinds.get(name) == NOMINAL else CONTINUOUS, list(levels[i]))
                for i, name in enumerate(spec.factors)]
    result.model = NeuralModel(spec.response, features, network, response_kind=result.kind,
                               levels=response_levels, summary=dict(summary))
    return result


@SavedModel.register
class NeuralModel(SavedModel):
    """A network kept for later: the estimator with its standardizing and coding. A pickled kind."""

    KIND = "neural"
    FORM = PICKLED

    def __init__(self, response: str, features: list[Feature], network: _Network, *, response_kind: str,
                 levels: list[str], summary: dict[str, Any], source_table: str = "") -> None:
        super().__init__(response, features, response_kind=response_kind, levels=levels, summary=summary,
                         source_table=source_table)
        self.network = network

    def predict_matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        columns = ["Prediction"]
        if frame.empty:
            return pd.DataFrame(columns=columns)
        raw = self.network.encoding.raw(frame, [f.name for f in self.features])
        table = pd.DataFrame({"Prediction": self.network.predict(raw)}, index=frame.index)
        if self.response_kind == NOMINAL:
            proba = self.network.probabilities(raw)
            for index, level in enumerate(self.network.classes):
                table[f"Prob({level})"] = proba[:, index]
        return table
