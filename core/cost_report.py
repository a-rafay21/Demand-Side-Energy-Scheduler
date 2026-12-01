from dataclasses import dataclass
from typing import Dict, List

from core.appliance_job import ApplianceJob
from core.constants import EPS, GRID_LIMIT_KW, SLOT_HOURS, SLOTS_PER_DAY
from core.supply_profile import SupplyProfile


@dataclass
class Metrics:
    cost: float               # money paid for grid energy (solar is free)
    grid_kwh: float           # energy bought from the grid
    solar_used_kwh: float     # solar energy actually consumed
    solar_total_kwh: float    # solar energy available
    peak_grid_kw: float       # highest grid draw in any slot
    overload_slots: int       # slots where grid draw exceeds the grid limit
    overload_kwh: float       # energy above the limit (unsafe / unmet demand)
    missed_jobs: List[str]    # jobs that were not placed
    missed_deadlines: List[str]  # placed jobs that finish after their deadline
    essential_shortfall_kwh: float = 0.0  # lighting energy that could not be served

    @property
    def solar_use_pct(self) -> float:
        if self.solar_total_kwh <= 0:
            return 0.0
        return 100.0 * self.solar_used_kwh / self.solar_total_kwh

    def as_dict(self) -> dict:
        return {
            "cost": round(self.cost, 3),
            "grid_kwh": round(self.grid_kwh, 3),
            "solar_used_kwh": round(self.solar_used_kwh, 3),
            "solar_use_pct": round(self.solar_use_pct, 1),
            "peak_grid_kw": round(self.peak_grid_kw, 3),
            "overload_slots": self.overload_slots,
            "overload_kwh": round(self.overload_kwh, 3),
            "missed_jobs": len(self.missed_jobs),
            "missed_deadlines": len(self.missed_deadlines),
            "essential_shortfall_kwh": round(self.essential_shortfall_kwh, 3),
        }


class CostReport:
    """Computes KPIs for a schedule: {job name: start slot}."""

    def __init__(self, profile: SupplyProfile, grid_limit_kw: float = GRID_LIMIT_KW):
        self.profile = profile
        self.grid_limit_kw = grid_limit_kw

    def load_series(self, jobs: List[ApplianceJob], schedule: Dict[str, int]) -> List[float]:
        """Total load (essential + flexible) in every slot."""
        load = [self.profile.essential_at(t) for t in range(SLOTS_PER_DAY)]
        for job in jobs:
            start = schedule.get(job.name)
            if start is None:
                continue
            for t in range(start, min(start + job.duration_slots, SLOTS_PER_DAY)):
                load[t] += job.power_kw
        return load

    def slot_series(self, jobs: List[ApplianceJob], schedule: Dict[str, int]) -> dict:
        """Per-slot arrays used by charts."""
        load = self.load_series(jobs, schedule)
        return {
            "solar_kw": list(self.profile.solar_kw),
            "price": list(self.profile.price_per_kwh),
            "essential_kw": list(self.profile.essential_kw),
            "load_kw": load,
            "grid_draw_kw": [max(0.0, load[t] - self.profile.solar_at(t))
                             for t in range(SLOTS_PER_DAY)],
            "grid_limit_kw": self.grid_limit_kw,
        }

    def evaluate(self, jobs: List[ApplianceJob], schedule: Dict[str, int]) -> Metrics:
        missed, late = [], []
        for job in jobs:
            start = schedule.get(job.name)
            if start is None:
                missed.append(job.name)
            elif start + job.duration_slots > job.deadline or start < job.release:
                late.append(job.name)
        load = self.load_series(jobs, schedule)

        cost = grid_kwh = solar_used = peak = overload_kwh = shortfall = 0.0
        overload_slots = 0
        for t in range(SLOTS_PER_DAY):
            solar = self.profile.solar_at(t)
            grid_kw = max(0.0, load[t] - solar)
            grid_kwh += grid_kw * SLOT_HOURS
            cost += grid_kw * SLOT_HOURS * self.profile.price_at(t)
            solar_used += min(load[t], solar) * SLOT_HOURS
            peak = max(peak, grid_kw)
            if grid_kw > self.grid_limit_kw + EPS:
                overload_slots += 1
                overload_kwh += (grid_kw - self.grid_limit_kw) * SLOT_HOURS
            essential_grid = max(0.0, self.profile.essential_at(t) - solar)
            if essential_grid > self.grid_limit_kw + EPS:
                shortfall += (essential_grid - self.grid_limit_kw) * SLOT_HOURS

        return Metrics(cost, grid_kwh, solar_used,
                       sum(self.profile.solar_kw) * SLOT_HOURS, peak,
                       overload_slots, overload_kwh, missed, late, shortfall)
