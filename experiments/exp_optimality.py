"""Experiment 2: how far is the greedy cost-aware policy from the exhaustive optimum?"""
import random

from common import mean, plt, save_csv, save_fig

from core.appliance_job import ApplianceJob
from core.exhaustive import ExhaustivePolicy
from core.generators import make_profile
from core.service import plan


def small_case(seed, n_jobs):
    rng = random.Random(seed)
    jobs = []
    for i in range(n_jobs):
        d = rng.randint(1, 4)
        r = rng.randint(8, 34)
        jobs.append(ApplianceJob(f"j{i}", round(rng.uniform(0.5, 3.0), 1), d, r,
                                 min(48, r + d + rng.randint(1, 5))))
    return make_profile(0.3, seed), jobs


def run(cases=60, sizes=(3, 4, 5, 6)):
    rows = []
    for n in sizes:
        gaps, optimal, unmet_worse = [], 0, 0
        for seed in range(cases):
            profile, jobs = small_case(seed, n)
            _, opt_unmet, opt_cost = ExhaustivePolicy().solve(jobs, profile)
            g = plan(jobs, profile, "cost_aware")
            if len(g.unmet) > opt_unmet:
                unmet_worse += 1
                continue
            gap = 100 * (g.metrics.cost - opt_cost) / opt_cost
            gaps.append(gap)
            optimal += gap < 1e-6
        rows.append({"jobs": n, "cases": cases, "greedy_optimal_pct": round(100 * optimal / cases, 1),
                     "mean_cost_gap_pct": round(mean(gaps), 3), "max_cost_gap_pct": round(max(gaps), 3),
                     "cases_with_more_unmet": unmet_worse})
    return rows


if __name__ == "__main__":
    rows = run()
    save_csv("optimality_gap.csv", rows)
    for r in rows:
        print(r)
    fig, ax = plt.subplots(figsize=(5, 3.2))
    ax.bar([str(r["jobs"]) for r in rows], [r["mean_cost_gap_pct"] for r in rows], color="#4f81bd",
           label="mean")
    ax.plot([str(r["jobs"]) for r in rows], [r["max_cost_gap_pct"] for r in rows], "o-", color="#c0504d",
            label="max")
    ax.set_xlabel("number of jobs")
    ax.set_ylabel("cost above optimum (%)")
    ax.set_title("Greedy vs exhaustive")
    ax.legend()
    save_fig(fig, "fig_optimality_gap.png")
