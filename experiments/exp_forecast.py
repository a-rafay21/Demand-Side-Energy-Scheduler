"""Experiment 5: does a better solar forecast give a better schedule?

Plan with (a) seasonal-naive, (b) regression, (c) perfect forecast; evaluate every plan
against the true solar of that day.
"""
from common import mean, plt, save_csv, save_fig

from core.cost_report import CostReport
from core.generators import essential_load, random_jobs, two_tier_price
from core.service import plan
from core.supply_profile import SupplyProfile
from forecast.forecaster import RegressionForecaster, generate_history, mae, seasonal_naive

TEST_DAYS = 25


def run():
    history = generate_history(120 + TEST_DAYS, seed=3)
    train = history[:120]
    model = RegressionForecaster(n_estimators=60).fit(train)
    price, essential = two_tier_price(), essential_load()
    rows = {"seasonal_naive": [], "regression": [], "perfect": []}
    errs = {"seasonal_naive": [], "regression": []}
    for i in range(TEST_DAYS):
        d = 120 + i
        past, truth = history[:d], history[d]
        true_profile = SupplyProfile(truth, price, essential)
        preds = {"seasonal_naive": seasonal_naive(past), "regression": model.predict(past), "perfect": truth}
        jobs = random_jobs(14, seed=i)
        for name, solar in preds.items():
            if name in errs:
                errs[name].append(mae(truth, solar))
            r = plan(jobs, SupplyProfile(solar, price, essential), "cost_aware")
            m = CostReport(true_profile).evaluate(jobs, r.schedule)
            rows[name].append((m.overload_kwh, m.cost, m.peak_grid_kw))
    out = []
    for name, vals in rows.items():
        out.append({"forecast": name, "solar_mae_kw": round(mean(errs[name]), 4) if name in errs else 0.0,
                    "overload_kwh": round(mean(v[0] for v in vals), 4),
                    "cost": round(mean(v[1] for v in vals), 4),
                    "peak_grid_kw": round(mean(v[2] for v in vals), 4)})
    return out


if __name__ == "__main__":
    rows = run()
    save_csv("forecast_impact.csv", rows)
    for r in rows:
        print(r)
    fig, axes = plt.subplots(1, 3, figsize=(10, 3))
    for ax, key, title in zip(axes, ("solar_mae_kw", "overload_kwh", "cost"),
                              ("Forecast error (MAE, kW)", "Energy over grid limit (kWh)", "Daily cost")):
        ax.bar([r["forecast"] for r in rows], [r[key] for r in rows], color=["#c0504d", "#4f81bd", "#2e8b57"])
        ax.set_title(title); ax.tick_params(axis="x", labelrotation=20)
    save_fig(fig, "fig_forecast_impact.png")
