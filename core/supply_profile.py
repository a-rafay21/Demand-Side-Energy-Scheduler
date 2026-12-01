from typing import Sequence

from core.constants import SLOTS_PER_DAY, kw_to_kwh


class SupplyProfile:
    """Forecast arrays for one day: solar power, energy price and essential demand.

    solar_kw[t]      available solar power in slot t (kW)
    price_per_kwh[t] price of grid energy in slot t
    essential_kw[t]  non-negotiable load (lighting) in slot t (kW)
    """

    def __init__(self, solar_kw: Sequence[float], price_per_kwh: Sequence[float],
                 essential_kw: Sequence[float]):
        for label, arr in (("solar_kw", solar_kw), ("price_per_kwh", price_per_kwh),
                           ("essential_kw", essential_kw)):
            if len(arr) != SLOTS_PER_DAY:
                raise ValueError(f"{label} must have {SLOTS_PER_DAY} values, got {len(arr)}")
            if any(v < 0 for v in arr):
                raise ValueError(f"{label} must not contain negative values")
        self._solar = tuple(float(v) for v in solar_kw)
        self._price = tuple(float(v) for v in price_per_kwh)
        self._essential = tuple(float(v) for v in essential_kw)

    @property
    def solar_kw(self):
        return self._solar

    @property
    def price_per_kwh(self):
        return self._price

    @property
    def essential_kw(self):
        return self._essential

    def solar_at(self, slot: int) -> float:
        return self._solar[slot]

    def price_at(self, slot: int) -> float:
        return self._price[slot]

    def essential_at(self, slot: int) -> float:
        return self._essential[slot]

    def with_solar(self, new_solar: Sequence[float]) -> "SupplyProfile":
        """Copy of this profile with different solar values (e.g. actual supply)."""
        return SupplyProfile(new_solar, self._price, self._essential)

    def total_solar_kwh(self) -> float:
        return kw_to_kwh(sum(self._solar))

    def total_essential_kwh(self) -> float:
        return kw_to_kwh(sum(self._essential))
