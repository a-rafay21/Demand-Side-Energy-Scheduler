"""Train the forecaster and log the run to MLflow.

Usage:  python -m forecast.track            (logs to ./mlflow.db, SQLite)
        MLFLOW_TRACKING_URI=http://mlflow:5000 python -m forecast.track
Then:   mlflow ui --backend-store-uri sqlite:///mlflow.db
"""

import os
from typing import Optional

from forecast.forecaster import evaluate_forecasters, generate_history

EXPERIMENT = "oods-solar-forecast"


def train_and_log(tracking_uri: Optional[str] = None, days: int = 120, seed: int = 0,
                  test_days: int = 20, **model_params) -> dict:
    """Train the model, log parameters and error to MLflow, return the scores."""
    import mlflow

    uri = tracking_uri or os.environ.get("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db")
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(EXPERIMENT)

    history = generate_history(days, seed)
    model, scores = evaluate_forecasters(history, test_days, **model_params)

    with mlflow.start_run():
        mlflow.log_params({"days": days, "seed": seed, "test_days": test_days, **model.params})
        mlflow.log_metrics(scores)
        mlflow.log_metric("improvement_pct",
                          100 * (1 - scores["mae_regression"] / scores["mae_seasonal_naive"]))
    return scores


if __name__ == "__main__":
    for n_est in (40, 80, 160):
        print(n_est, train_and_log(n_estimators=n_est))
