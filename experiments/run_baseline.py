"""Run the naive baseline on several seeded days and print its KPIs.

Usage (from the project root):  python experiments/run_baseline.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.baseline import naive_baseline
from core.cost_report import CostReport
from core.generators import make_profile, random_jobs


def main(n_jobs: int = 8, days: int = 10):
    rows = []
    for seed in range(days):
        profile = make_profile(cloud_noise=0.3, seed=seed)
        jobs = random_jobs(n_jobs, seed=seed)
        schedule = naive_baseline(jobs, profile)
        rows.append(CostReport(profile).evaluate(jobs, schedule).as_dict())

    print(f"Naive baseline, {n_jobs} jobs/day, {days} seeded days")
    keys = list(rows[0].keys())
    print("day  " + "  ".join(f"{k:>14}" for k in keys))
    for i, r in enumerate(rows):
        print(f"{i:>3}  " + "  ".join(f"{r[k]:>14}" for k in keys))
    print("avg  " + "  ".join(f"{sum(r[k] for r in rows) / len(rows):>14.3f}" for k in keys))


if __name__ == "__main__":
    main()
