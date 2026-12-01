"""Solar forecasting: a seasonal-naive baseline and a regression model.

Both predict tomorrow's 48 solar values from past days only.
"""

import math
import random
from typing import List, Sequence

from core.constants import SLOTS_PER_DAY
from core.generators import solar_curve


def generate_history(days: int = 120, seed: int = 0, peak_kw: float = 8.0) -> List[List[float]]:
    """Synthetic solar history. Each day has a weather level that drifts day to day
    (so yesterday carries information about today) plus slot noise."""
    rng = random.Random(seed)
    clear = solar_curve(peak_kw)
    weather = 0.7
    history = []
    for _ in range(days):
        weather = min(1.0, max(0.15, 0.7 * weather + 0.3 * rng.random() + rng.gauss(0, 0.08)))
        history.append([round(max(0.0, v * weather * (1 + rng.gauss(0, 0.05))), 4)
                        for v in clear])
    return history


def seasonal_naive(history: Sequence[Sequence[float]], season: int = 1) -> List[float]:
    """Forecast = the value `season` days ago (default: yesterday)."""
    if len(history) < season:
        raise ValueError("not enough history")
    return list(history[-season])


def mae(actual: Sequence[float], predicted: Sequence[float]) -> float:
    return sum(abs(a - p) for a, p in zip(actual, predicted)) / len(actual)


def _features(history: Sequence[Sequence[float]], clear: Sequence[float], slot: int):
    """Features for predicting `slot` of the day after the last day in history."""
    y1, y2 = history[-1], history[-2]
    clear_total = sum(clear) or 1.0
    r1 = sum(y1) / clear_total
    r2 = sum(y2) / clear_total
    return [math.sin(2 * math.pi * slot / SLOTS_PER_DAY),
            math.cos(2 * math.pi * slot / SLOTS_PER_DAY),
            clear[slot], y1[slot], r1, r2, clear[slot] * r1]


class RegressionForecaster:
    """Gradient-boosted regressor on slot, clear-sky value and the last two days' weather."""

    def __init__(self, n_estimators: int = 80, max_depth: int = 3, learning_rate: float = 0.1,
                 seed: int = 0):
        self.params = {"n_estimators": n_estimators, "max_depth": max_depth,
                       "learning_rate": learning_rate, "seed": seed}
        self.clear = solar_curve()
        self.model = None

    def fit(self, history: Sequence[Sequence[float]]) -> "RegressionForecaster":
        from sklearn.ensemble import GradientBoostingRegressor
        X, y = [], []
        for d in range(2, len(history)):
            past = history[:d]
            for t in range(SLOTS_PER_DAY):
                X.append(_features(past, self.clear, t))
                y.append(history[d][t])
        self.model = GradientBoostingRegressor(
            n_estimators=self.params["n_estimators"], max_depth=self.params["max_depth"],
            learning_rate=self.params["learning_rate"], random_state=self.params["seed"])
        self.model.fit(X, y)
        return self

    def predict(self, history: Sequence[Sequence[float]]) -> List[float]:
        if self.model is None:
            raise RuntimeError("call fit() first")
        X = [_features(history, self.clear, t) for t in range(SLOTS_PER_DAY)]
        return [round(max(0.0, float(v)), 4) for v in self.model.predict(X)]


def evaluate_forecasters(history: Sequence[Sequence[float]], test_days: int = 20,
                         **model_params):
    """Train on the early days, test on the last `test_days`. Returns (model, scores)."""
    train, n = history[:-test_days], len(history)
    model = RegressionForecaster(**model_params).fit(train)
    naive_err, model_err = [], []
    for d in range(n - test_days, n):
        past, actual = history[:d], history[d]
        naive_err.append(mae(actual, seasonal_naive(past)))
        model_err.append(mae(actual, model.predict(past)))
    return model, {"mae_seasonal_naive": sum(naive_err) / test_days,
                   "mae_regression": sum(model_err) / test_days}
