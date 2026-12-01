import pytest

from api.db import Database
from forecast.forecaster import (RegressionForecaster, evaluate_forecasters, generate_history,
                                 mae, seasonal_naive)


def test_history_shape_and_seed():
    h = generate_history(15, seed=2)
    assert len(h) == 15 and all(len(d) == 48 for d in h)
    assert h == generate_history(15, seed=2)
    assert all(v >= 0 for d in h for v in d)
    assert all(d[0] == 0 and d[47] == 0 for d in h)      # no night-time solar


def test_seasonal_naive_is_yesterday():
    h = generate_history(10)
    assert seasonal_naive(h) == h[-1]
    assert seasonal_naive(h, season=3) == h[-3]
    with pytest.raises(ValueError):
        seasonal_naive(h[:1], season=3)


def test_mae():
    assert mae([1, 2, 3], [1, 2, 3]) == 0
    assert mae([0, 0], [1, 3]) == 2


def test_regression_predicts_valid_profile_and_needs_fit():
    h = generate_history(30)
    model = RegressionForecaster(n_estimators=20)
    with pytest.raises(RuntimeError):
        model.predict(h)
    pred = model.fit(h).predict(h)
    assert len(pred) == 48 and all(v >= 0 for v in pred)
    assert pred[0] < 0.5 and max(pred) > 1.0      # dark at midnight, sun at noon


def test_evaluate_forecasters_returns_scores():
    _, scores = evaluate_forecasters(generate_history(40), test_days=5, n_estimators=20)
    assert scores["mae_seasonal_naive"] > 0 and scores["mae_regression"] > 0


def test_mlflow_run_is_logged(tmp_path):
    pytest.importorskip("mlflow")
    import mlflow
    from forecast.track import EXPERIMENT, train_and_log
    uri = f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}"
    scores = train_and_log(tracking_uri=uri, days=40, test_days=5, n_estimators=20)
    mlflow.set_tracking_uri(uri)
    runs = mlflow.search_runs(experiment_names=[EXPERIMENT])
    assert len(runs) == 1
    assert "metrics.mae_regression" in runs.columns
    assert abs(runs.iloc[0]["metrics.mae_regression"] - scores["mae_regression"]) < 1e-9


def test_database_roundtrip_and_series_not_stored(tmp_path):
    db = Database(f"sqlite:///{(tmp_path / 't.db').as_posix()}")
    rid = db.save_run("schedule", "cost_aware", {"a": 1},
                      {"metrics": {"cost": 2.5, "peak_grid_kw": 3.0}, "series": [1] * 48, "x": 1})
    assert db.get_run(rid)["result"] == {"metrics": {"cost": 2.5, "peak_grid_kw": 3.0}, "x": 1}
    assert db.list_runs()[0]["cost"] == 2.5
    assert db.get_run(999) is None
    assert db.save_readings([{"slot": 0, "solar_kw": 1.0, "usage_kw": 2.0}]) == 1
    assert db.count_readings() == 1
