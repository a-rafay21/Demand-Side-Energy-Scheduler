"""Experiment 4: sensitivity (grid limit, load, weights) and forecast-error robustness."""
from common import mean, plt, save_csv, save_fig

from core.cost_report import CostReport
from core.generators import make_profile, random_jobs
from core.policies import CostAwarePolicy
from core.replanning import live_replan
from core.service import plan
from forecast.meter_simulator import MeterSimulator

DAYS = 25


def sweep_grid_limit(limits=(4, 5, 6, 8, 10)):
    rows = []
    for lim in limits:
        cost, unmet, peak = [], [], []
        for seed in range(DAYS):
            r = plan(random_jobs(12, seed), make_profile(0.3, seed), "cost_aware", grid_limit_kw=lim)
            cost.append(r.metrics.cost); unmet.append(len(r.unmet)); peak.append(r.metrics.peak_grid_kw)
        rows.append({"grid_limit_kw": lim, "cost": mean(cost), "unmet_jobs": mean(unmet), "peak_grid_kw": mean(peak)})
    return rows


def sweep_load(counts=(6, 10, 14, 18, 24, 30)):
    rows = []
    for n in counts:
        row = {"jobs": n}
        for p in ("earliest", "cost_aware"):
            u, c = [], []
            for seed in range(DAYS):
                r = plan(random_jobs(n, seed), make_profile(0.3, seed), p)
                u.append(len(r.unmet)); c.append(r.metrics.cost)
            row[p + "_unmet"] = mean(u); row[p + "_cost"] = mean(c)
        rows.append(row)
    return rows


def sweep_weights(peak_weights=(0.0, 0.01, 0.05, 0.2, 1.0, 5.0)):
    rows = []
    for pw in peak_weights:
        cost, peak, wait = [], [], []
        for seed in range(DAYS):
            jobs = random_jobs(12, seed)
            r = plan(jobs, make_profile(0.3, seed), "cost_aware", weights={"peak_weight": pw})
            cost.append(r.metrics.cost); peak.append(r.metrics.peak_grid_kw)
            wait.append(mean([r.schedule[j.name] - j.release for j in jobs if j.name in r.schedule]))
        rows.append({"peak_weight": pw, "cost": mean(cost), "peak_grid_kw": mean(peak), "mean_delay_slots": mean(wait)})
    return rows


def forecast_error(drops=(0.0, 0.2, 0.4, 0.6, 0.8), margins=(0.0, 1.0, 2.0)):
    rows = []
    for drop in drops:
        row = {"solar_drop": drop}
        for label, margin, live in (("static", 0.0, False), ("static_margin1", 1.0, False),
                                    ("static_margin2", 2.0, False), ("live_replan", 0.0, True)):
            over, cost, unmet = [], [], []
            for seed in range(DAYS):
                forecast = make_profile(0.1, seed)
                jobs = random_jobs(14, seed)
                actual = MeterSimulator(forecast, drop, 0.05, seed).actual_profile()
                if live:
                    s = live_replan(jobs, forecast, actual, CostAwarePolicy(), safety_margin_kw=margin)
                    sched, n_unmet = s.schedule, len(s.unmet)
                else:
                    r = plan(jobs, forecast, "cost_aware", safety_margin_kw=margin)
                    sched, n_unmet = r.schedule, len(r.unmet)
                m = CostReport(actual).evaluate(jobs, sched)
                over.append(m.overload_kwh); cost.append(m.cost); unmet.append(n_unmet)
            row[label + "_overload_kwh"] = mean(over)
            row[label + "_cost"] = mean(cost)
            row[label + "_unmet"] = mean(unmet)
        rows.append(row)
    return rows


if __name__ == "__main__":
    g, l, w, f = sweep_grid_limit(), sweep_load(), sweep_weights(), forecast_error()
    for name, rows in (("sens_grid_limit", g), ("sens_load", l), ("sens_weights", w), ("sens_forecast_error", f)):
        save_csv(name + ".csv", [{k: round(v, 4) for k, v in r.items()} for r in rows])

    fig, axes = plt.subplots(1, 4, figsize=(15, 3.4))
    ax = axes[0]
    ax.plot([r["grid_limit_kw"] for r in g], [r["unmet_jobs"] for r in g], "o-", color="#c0504d")
    ax.set_xlabel("grid limit (kW)"); ax.set_ylabel("unmet jobs per day"); ax.set_title("(a) Grid limit")
    ax = axes[1]
    ax.plot([r["jobs"] for r in l], [r["earliest_unmet"] for r in l], "o-", label="earliest")
    ax.plot([r["jobs"] for r in l], [r["cost_aware_unmet"] for r in l], "s-", label="cost_aware")
    ax.set_xlabel("jobs per day"); ax.set_ylabel("unmet jobs"); ax.set_title("(b) Load"); ax.legend()
    ax = axes[2]
    ax.plot([r["cost"] for r in w], [r["peak_grid_kw"] for r in w], "o-", color="#2e8b57")
    for r in w:
        ax.annotate(str(r["peak_weight"]), (r["cost"], r["peak_grid_kw"]), fontsize=7)
    ax.set_xlabel("daily cost"); ax.set_ylabel("peak grid kW"); ax.set_title("(c) Cost vs peak (peak_weight)")
    ax = axes[3]
    for label in ("static", "static_margin1", "static_margin2", "live_replan"):
        ax.plot([r["solar_drop"] for r in f], [r[label + "_overload_kwh"] for r in f], "o-", label=label)
    ax.set_xlabel("solar shortfall vs forecast"); ax.set_ylabel("kWh over grid limit")
    ax.set_title("(d) Forecast error"); ax.legend(fontsize=7)
    save_fig(fig, "fig_sensitivity.png")
    for r in f:
        print({k: round(v, 3) for k, v in r.items()})
