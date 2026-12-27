"""Choosing a learned method's settings by cross-validation: penalty and width of a support vector machine,
number of nearest neighbours. Used by Regression and by Discriminant."""
from __future__ import annotations

import warnings
from typing import Any

import numpy as np

#: Folds of the choice, at most.
FOLDS = 5
#: A support vector machine's time grows with the square of the rows: the choice is made on this many at most.
SVM_ROWS = 600
KNN_ROWS = 20_000
#: Tried in this order, the smoother first: of two that do as well the first is kept.
PENALTIES = (0.1, 1.0, 10.0, 100.0)
WIDTHS = (0.1, 1.0, 10.0, 100.0)
NEIGHBORS = (200, 100, 50, 30, 20, 15, 11, 7, 5, 3, 1)


def _search(estimator: Any, grid: dict[str, list[Any]], x: np.ndarray, y: np.ndarray, *, classes: bool,
            balanced: bool, most: int) -> dict[str, Any]:
    from sklearn.model_selection import GridSearchCV, KFold, StratifiedKFold, train_test_split

    if len(y) > most:
        x, _x, y, _y = train_test_split(x, y, train_size=most, random_state=0, stratify=y if classes else None)
    folds = min(FOLDS, int(np.unique(y, return_counts=True)[1].min()) if classes else len(y) // 2)
    if folds < 2:
        raise ValueError("too few rows to choose the settings by cross-validation: set them by hand")
    splitter = (StratifiedKFold if classes else KFold)(folds, shuffle=True, random_state=0)
    scoring = ("balanced_accuracy" if balanced else "accuracy") if classes else "neg_mean_squared_error"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return dict(GridSearchCV(estimator, grid, scoring=scoring, cv=splitter, refit=False).fit(x, y).best_params_)


def choose_svm(x: np.ndarray, y: np.ndarray, *, classes: bool, tube: float = 0.1,
               balanced: bool = False) -> dict[str, float]:
    """The penalty ``c`` and the kernel's ``gamma`` of the least cross-validated error, on standardised values.
    Gamma is tried around the library's own (one over the number of columns)."""
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC, SVR

    if classes:
        machine: Any = SVC(class_weight="balanced" if balanced else None)
    else:
        machine = SVR(epsilon=tube)
        spread = float(np.std(y))
        y = (y - float(np.mean(y))) / (spread or 1.0)
    name = "svc" if classes else "svr"
    grid = {f"{name}__C": list(PENALTIES), f"{name}__gamma": [width / x.shape[1] for width in WIDTHS]}
    found = _search(make_pipeline(StandardScaler(), machine), grid, x, y, classes=classes, balanced=balanced,
                    most=SVM_ROWS)
    return {"c": float(found[f"{name}__C"]), "gamma": float(found[f"{name}__gamma"])}


def choose_neighbors(x: np.ndarray, y: np.ndarray, *, classes: bool, weights: str = "uniform",
                     balanced: bool = False) -> int:
    """How many nearest neighbours give the least cross-validated error, on standardised values."""
    from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    # Every fold's fit has at least half of the rows.
    tried = [count for count in NEIGHBORS if count <= max(1, min(len(y), KNN_ROWS) // 2)]
    method = (KNeighborsClassifier if classes else KNeighborsRegressor)(weights=weights)
    found = _search(Pipeline([("scale", StandardScaler()), ("knn", method)]), {"knn__n_neighbors": tried}, x, y,
                    classes=classes, balanced=balanced, most=KNN_ROWS)
    return int(found["knn__n_neighbors"])
