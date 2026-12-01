"""Experiment 1: naive baseline vs earliest-deadline vs cost-aware, on 40 seeded days."""
from common import mean, plt, save_csv, save_fig, std

from core.generators import make_profile, random_jobs
from core.service import plan

POLICIES = ["baseline", "earliest", "cost_aware"]
KEYS = ["cost", "peak_grid_kw", "solar_use_pct", "overload_slots", "overload_kwh",
        "missed_deadlines", "unmet_jobs"]


def run(days=40, n_jobs=12, cloud=0.3):
    per_policy = {p: {k: [] for k in KEYS} for p in POLICIES}
    for seed in range(days):
        profile = make_profile(cloud, seed)
        jobs = random_jobs(n_jobs, seed)
        for p in POLICIES:
            r = plan(jobs, profile, p)
            d = r.metrics.as_dict()
            d["unmet_jobs"] = len(r.unmet)
            for k in KEYS:
                per_policy[p][k].append(d[k])
    rows = []
    for p in POLICIES:
        row = {"policy": p}
        for k in KEYS:
            row[k] = round(mean(per_policy[p][k]), 3)
            row[k + "_std"] = round(std(per_policy[p][k]), 3)
        rows.append(row)
    return rows, per_policy


if __name__ == "__main__":
    rows, per = run()
    save_csv("compare_policies.csv", rows)
    for r in rows:
        print({k: r[k] for k in ["policy"] + KEYS})

    fig, axes = plt.subplots(1, 4, figsize=(13, 3.2))
    for ax, (key, title) in zip(axes, [("cost", "Daily cost"), ("peak_grid_kw", "Peak grid draw (kW)"),
                                       ("solar_use_pct", "Solar used (%)"),
                                       ("overload_kwh", "Energy over grid limit (kWh)")]):
        vals = [mean(per[p][key]) for p in POLICIES]
        errs = [std(per[p][key]) for p in POLICIES]
        ax.bar(POLICIES, vals, yerr=errs, capsize=3, color=["#c0504d", "#4f81bd", "#2e8b57"])
        ax.set_title(title)
        ax.tick_params(axis="x", labelrotation=20)
    save_fig(fig, "fig_compare_policies.png")
