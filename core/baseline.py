from typing import Dict, List

from core.appliance_job import ApplianceJob
from core.supply_profile import SupplyProfile


def cheapest_start(job: ApplianceJob, profile: SupplyProfile) -> int:
    """Start slot with the lowest total tariff over the job's run (ties -> earliest).

    Looks only at price. It ignores solar, grid capacity and other jobs.
    """
    best_start, best_price = None, None
    for start in job.candidate_starts():
        total = sum(profile.price_at(t) for t in range(start, start + job.duration_slots))
        if best_price is None or total < best_price - 1e-12:
            best_start, best_price = start, total
    return best_start


def naive_baseline(jobs: List[ApplianceJob], profile: SupplyProfile) -> Dict[str, int]:
    """Naive baseline: every job starts in its cheapest window, first come first served.

    No capacity check, so jobs that all prefer the same cheap window pile up and
    can push the grid draw over its limit. Deadlines are always met.
    """
    return {job.name: cheapest_start(job, profile) for job in jobs}
