import random
from typing import Dict, List, Optional

from core.appliance_job import ApplianceJob
from core.constants import SLOTS_PER_DAY
from core.cost_report import CostReport
from core.supply_profile import SupplyProfile


class MeterSimulator:
    """Stands in for a physical meter gateway (the edge device).

    Actual solar = forecast * (1 - drop) * (1 + seeded noise). `drop` models a
    systematic weather surprise (e.g. 0.4 = 40% less sun than forecast); `noise_std`
    adds slot-to-slot randomness. Seeded, so every run is reproducible.
    """

    def __init__(self, forecast: SupplyProfile, drop: float = 0.0, noise_std: float = 0.0,
                 seed: int = 0):
        if not 0.0 <= drop <= 1.0:
            raise ValueError("drop must be between 0 and 1")
        if noise_std < 0:
            raise ValueError("noise_std must not be negative")
        self.forecast = forecast
        rng = random.Random(seed)
        solar = []
        for v in forecast.solar_kw:
            factor = (1.0 - drop) * (1.0 + rng.gauss(0.0, noise_std))
            solar.append(round(max(0.0, v * factor), 4))
        self.actual = forecast.with_solar(solar)

    def actual_profile(self) -> SupplyProfile:
        return self.actual

    def usage_kw(self, jobs: List[ApplianceJob], schedule: Dict[str, int],
                 grid_limit_kw: float = 6.0) -> List[float]:
        """Metered load in every slot for a schedule."""
        return CostReport(self.actual, grid_limit_kw).load_series(jobs, schedule)

    def readings(self, jobs: Optional[List[ApplianceJob]] = None,
                 schedule: Optional[Dict[str, int]] = None, up_to_slot: int = SLOTS_PER_DAY):
        """Meter readings as a gateway would post them: one dict per slot."""
        usage = self.usage_kw(jobs or [], schedule or {})
        return [{"slot": t, "solar_kw": self.actual.solar_at(t), "usage_kw": usage[t]}
                for t in range(min(up_to_slot, SLOTS_PER_DAY))]

    def post_readings(self, api_url: str, up_to_slot: int = SLOTS_PER_DAY, **kw):
        """Send readings to the API (/readings). Needs the `requests` package."""
        import requests
        resp = requests.post(f"{api_url}/readings",
                             json={"readings": self.readings(up_to_slot=up_to_slot, **kw)},
                             timeout=10)
        resp.raise_for_status()
        return resp.json()
