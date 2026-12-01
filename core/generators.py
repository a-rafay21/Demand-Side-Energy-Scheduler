"""Synthetic data generators (seeded, so every experiment is reproducible)."""

import math
import random
from typing import List

from core.appliance_job import ApplianceJob
from core.constants import SLOTS_PER_DAY
from core.supply_profile import SupplyProfile

SOLAR_PEAK_KW = 8.0
SUNRISE_SLOT = 12            # 06:00
SUNSET_SLOT = 36             # 18:00
PEAK_TARIFF_SLOTS = range(34, 44)   # 17:00 - 22:00
OFF_PEAK_PRICE = 0.12        # per kWh
PEAK_PRICE = 0.30            # per kWh


def solar_curve(peak_kw: float = SOLAR_PEAK_KW, cloud_noise: float = 0.0,
                seed: int = 0) -> List[float]:
    """Bell-shaped solar output between sunrise and sunset, optionally with cloud noise.

    cloud_noise is the maximum fraction of output lost in a slot (0 = clear sky).
    """
    rng = random.Random(seed)
    out = []
    for t in range(SLOTS_PER_DAY):
        if SUNRISE_SLOT <= t < SUNSET_SLOT:
            x = (t - SUNRISE_SLOT + 0.5) / (SUNSET_SLOT - SUNRISE_SLOT)
            value = peak_kw * math.sin(math.pi * x)
            value *= 1.0 - cloud_noise * rng.random()
        else:
            value = 0.0
        out.append(round(max(value, 0.0), 4))
    return out


def two_tier_price() -> List[float]:
    """Off-peak / peak tariff."""
    return [PEAK_PRICE if t in PEAK_TARIFF_SLOTS else OFF_PEAK_PRICE
            for t in range(SLOTS_PER_DAY)]


def essential_load() -> List[float]:
    """Lighting: 1.5 kW while the centre is open (06:00-22:00), 1.0 kW otherwise."""
    return [1.5 if 12 <= t < 44 else 1.0 for t in range(SLOTS_PER_DAY)]


def make_profile(cloud_noise: float = 0.0, seed: int = 0,
                 solar_peak_kw: float = SOLAR_PEAK_KW) -> SupplyProfile:
    return SupplyProfile(solar_curve(solar_peak_kw, cloud_noise, seed),
                         two_tier_price(), essential_load())


def random_jobs(n: int, seed: int = 0) -> List[ApplianceJob]:
    """n random flexible jobs: 0.5-3 kW, 1-6 slots, windows that always fit the job."""
    rng = random.Random(seed)
    jobs = []
    for i in range(n):
        duration = rng.randint(1, 6)
        power = round(rng.uniform(0.5, 3.0), 1)
        release = rng.randint(0, SLOTS_PER_DAY - duration - 1)
        slack = rng.randint(2, 20)
        deadline = min(SLOTS_PER_DAY, release + duration + slack)
        jobs.append(ApplianceJob(f"job{i + 1}", power, duration, release, deadline))
    return jobs


def sample_jobs() -> List[ApplianceJob]:
    """Small fixed example: a water heater, EV charger and a dishwasher-type load."""
    return [
        ApplianceJob("water_heater", 3.0, 4, release=0, deadline=16),
        ApplianceJob("ev_charger", 3.0, 8, release=2, deadline=30),
        ApplianceJob("laundry", 2.0, 3, release=10, deadline=40),
        ApplianceJob("kitchen_oven", 2.5, 2, release=14, deadline=36),
    ]
