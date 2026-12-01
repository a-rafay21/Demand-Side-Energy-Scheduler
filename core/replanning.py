from typing import List

from core.appliance_job import ApplianceJob
from core.capacity_calendar import CapacityCalendar
from core.constants import GRID_LIMIT_KW, SLOTS_PER_DAY
from core.policies import SchedulingPolicy
from core.scheduler import Scheduler
from core.supply_profile import SupplyProfile


def estimate_profile(forecast: SupplyProfile, actual: SupplyProfile,
                     now_slot: int) -> SupplyProfile:
    """What the scheduler believes at now_slot.

    Past slots use the metered actual solar. Future slots use the forecast scaled
    by how far the meter has been off so far (it cannot see the future).
    """
    past_forecast = sum(forecast.solar_kw[:now_slot])
    past_actual = sum(actual.solar_kw[:now_slot])
    ratio = past_actual / past_forecast if past_forecast > 1e-9 else 1.0
    ratio = min(max(ratio, 0.0), 2.0)
    solar = list(actual.solar_kw[:now_slot]) + [v * ratio for v in forecast.solar_kw[now_slot:]]
    return forecast.with_solar(solar)


def live_replan(jobs: List[ApplianceJob], forecast: SupplyProfile, actual: SupplyProfile,
                policy: SchedulingPolicy, grid_limit_kw: float = GRID_LIMIT_KW,
                safety_margin_kw: float = 0.0, step: int = 4) -> Scheduler:
    """Plan from the forecast, then replan every `step` slots as meter data arrives."""
    scheduler = Scheduler(CapacityCalendar(forecast, grid_limit_kw, safety_margin_kw),
                          policy).run(jobs)
    for now in range(step, SLOTS_PER_DAY, step):
        scheduler = scheduler.replan(estimate_profile(forecast, actual, now), now)
    return scheduler
