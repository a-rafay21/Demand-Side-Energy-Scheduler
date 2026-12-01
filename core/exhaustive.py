from typing import Dict, List, Tuple

from core.appliance_job import ApplianceJob
from core.capacity_calendar import CapacityCalendar
from core.constants import GRID_LIMIT_KW, SLOT_HOURS, SLOTS_PER_DAY
from core.supply_profile import SupplyProfile

MAX_JOBS = 8


class ExhaustivePolicy:
    """Brute-force optimal scheduler, used in tests and experiments only.

    Tries every start slot (or "leave unplaced") for every job with backtracking and
    keeps the schedule with the fewest unplaced jobs, then the lowest grid cost.
    Branches that are already worse than the best known result are pruned (the cost
    of a partial schedule never decreases when jobs are added).

    Time is exponential, O(S^n) for n jobs with S start options, so it is limited
    to MAX_JOBS jobs. It is the ground truth the greedy policies are compared against.
    """

    def solve(self, jobs: List[ApplianceJob], profile: SupplyProfile,
              grid_limit_kw: float = GRID_LIMIT_KW,
              safety_margin_kw: float = 0.0) -> Tuple[Dict[str, int], int, float]:
        """Return (schedule, number of unplaced jobs, grid cost)."""
        if len(jobs) > MAX_JOBS:
            raise ValueError(f"exhaustive search is limited to {MAX_JOBS} jobs")
        calendar = CapacityCalendar(profile, grid_limit_kw, safety_margin_kw)
        order = sorted(jobs, key=lambda j: (j.deadline, j.release, j.name))
        n = len(order)
        best = {"key": (n + 1, float("inf")), "schedule": {}}
        current: Dict[str, int] = {}

        def grid_cost() -> float:
            return sum(calendar.grid_draw_kw(t) * SLOT_HOURS * profile.price_at(t)
                       for t in range(SLOTS_PER_DAY))

        def dfs(i: int, unmet: int) -> None:
            key = (unmet, grid_cost())
            if key >= best["key"]:
                return
            if i == n:
                best["key"] = key
                best["schedule"] = dict(current)
                return
            job = order[i]
            for start in job.candidate_starts():
                if calendar.can_fit(job, start):
                    calendar.commit(job, start)
                    current[job.name] = start
                    dfs(i + 1, unmet)
                    del current[job.name]
                    calendar.release(job, start)
            dfs(i + 1, unmet + 1)

        dfs(0, 0)
        return best["schedule"], best["key"][0], best["key"][1]
