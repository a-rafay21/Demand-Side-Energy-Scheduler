"""Scheduling policies: each one picks a start slot for a single job."""

from abc import ABC, abstractmethod
from typing import Optional

from core.appliance_job import ApplianceJob
from core.capacity_calendar import CapacityCalendar
from core.constants import EPS, SLOT_HOURS, SLOTS_PER_DAY
from core.prefix_sums import PrefixSum


class SchedulingPolicy(ABC):
    """Abstract base class. A policy only chooses; the Scheduler commits."""

    name = "policy"

    @abstractmethod
    def choose_start(self, job: ApplianceJob, calendar: CapacityCalendar) -> Optional[int]:
        """Return a feasible start slot, or None if the job cannot be placed."""


class EarliestStartPolicy(SchedulingPolicy):
    """Earliest feasible start. With jobs taken in deadline order this is EDF.

    Time: O(T * d) per job (T = start candidates, d = duration).
    """

    name = "earliest"

    def choose_start(self, job, calendar):
        for start in job.candidate_starts():
            if calendar.can_fit(job, start):
                return start
        return None


class CostAwarePolicy(SchedulingPolicy):
    """Pick the feasible start with the lowest weighted score.

    score = cost_weight    * marginal grid cost of running the job there
          + peak_weight    * congestion (sum of (grid draw / grid limit)^2 in the window)
          + delay_weight   * slots of delay after the release time

    Marginal cost already credits solar: solar-covered load is free.
    The weights are the knobs different stakeholders can turn (cost vs peak vs
    waiting time).

    With use_prefix=True the per-slot terms are turned into prefix sums, so every
    candidate window is scored in O(1) and a job costs O(T) in total. With
    use_prefix=False each window is summed again (O(T * d)); this is the alternative
    design used in the complexity experiments.
    """

    name = "cost_aware"

    def __init__(self, cost_weight: float = 1.0, peak_weight: float = 0.01,
                 delay_weight: float = 0.0001, use_prefix: bool = True):
        self.cost_weight = cost_weight
        self.peak_weight = peak_weight
        self.delay_weight = delay_weight
        self.use_prefix = use_prefix

    def _slot_terms(self, job, calendar):
        prof = calendar.profile
        power = job.power_kw
        limit = calendar.grid_limit_kw
        cost = [0.0] * SLOTS_PER_DAY
        cong = [0.0] * SLOTS_PER_DAY
        bad = [0] * SLOTS_PER_DAY
        for t in range(job.earliest_start, job.deadline):
            if calendar.headroom_kw(t) + EPS < power:
                bad[t] = 1
            load = prof.essential_at(t) + calendar.committed_kw(t)
            before = max(0.0, load - prof.solar_at(t))
            after = max(0.0, load + power - prof.solar_at(t))
            cost[t] = (after - before) * SLOT_HOURS * prof.price_at(t)
            cong[t] = (after / limit) ** 2
        return cost, cong, bad

    def choose_start(self, job, calendar):
        cost, cong, bad = self._slot_terms(job, calendar)
        d = job.duration_slots
        if self.use_prefix:
            p_cost, p_cong, p_bad = PrefixSum(cost), PrefixSum(cong), PrefixSum(bad)
            def window(s):
                e = s + d
                return p_bad.range_sum(s, e), p_cost.range_sum(s, e), p_cong.range_sum(s, e)
        else:
            def window(s):
                e = s + d
                return (sum(bad[s:e]), sum(cost[s:e]), sum(cong[s:e]))

        best_start, best_score = None, None
        for s in job.candidate_starts():
            n_bad, w_cost, w_cong = window(s)
            if n_bad > 0.5:
                continue
            score = round(self.cost_weight * w_cost + self.peak_weight * w_cong
                          + self.delay_weight * (s - job.earliest_start), 9)
            if best_score is None or score < best_score:
                best_start, best_score = s, score
        return best_start
