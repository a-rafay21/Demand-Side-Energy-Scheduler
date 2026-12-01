"""High-level helpers shared by the API, the dashboard and the experiments."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from core.appliance_job import ApplianceJob
from core.baseline import naive_baseline
from core.capacity_calendar import CapacityCalendar
from core.constants import GRID_LIMIT_KW
from core.cost_report import CostReport, Metrics
from core.policies import CostAwarePolicy, EarliestStartPolicy, SchedulingPolicy
from core.scheduler import Scheduler, UnmetJob
from core.supply_profile import SupplyProfile

POLICY_NAMES = ("baseline", "earliest", "cost_aware")


def make_policy(name: str, weights: Optional[dict] = None) -> SchedulingPolicy:
    weights = weights or {}
    if name == "earliest":
        return EarliestStartPolicy()
    if name == "cost_aware":
        return CostAwarePolicy(**weights)
    raise ValueError(f"unknown policy '{name}' (choose from {POLICY_NAMES})")


@dataclass
class PlanResult:
    policy: str
    schedule: Dict[str, int]
    unmet: List[UnmetJob]
    metrics: Metrics
    series: dict
    scheduler: Optional[Scheduler] = field(default=None, repr=False)

    @property
    def unmet_energy_kwh(self) -> float:
        return sum(u.energy_kwh for u in self.unmet)


def plan(jobs: List[ApplianceJob], profile: SupplyProfile, policy: str = "cost_aware",
         grid_limit_kw: float = GRID_LIMIT_KW, safety_margin_kw: float = 0.0,
         weights: Optional[dict] = None) -> PlanResult:
    """Schedule jobs with the named policy and evaluate the result."""
    report = CostReport(profile, grid_limit_kw)
    if policy == "baseline":
        schedule = naive_baseline(jobs, profile)
        return PlanResult("baseline", schedule, [], report.evaluate(jobs, schedule),
                          report.slot_series(jobs, schedule))
    calendar = CapacityCalendar(profile, grid_limit_kw, safety_margin_kw)
    scheduler = Scheduler(calendar, make_policy(policy, weights)).run(jobs)
    schedule = scheduler.schedule
    return PlanResult(policy, schedule, scheduler.unmet, report.evaluate(jobs, schedule),
                      report.slot_series(jobs, schedule), scheduler)
