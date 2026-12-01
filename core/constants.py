"""Shared constants for the scheduler."""

SLOTS_PER_DAY = 48          # 48 half-hour slots
SLOT_HOURS = 0.5            # one slot = 30 minutes
GRID_LIMIT_KW = 6.0         # default grid connection cap
EPS = 1e-9                  # tolerance for float comparisons


def kw_to_kwh(power_kw: float, slots: int = 1) -> float:
    """Energy (kWh) used by a constant load of power_kw over a number of slots.

    Example: 2 kW for one slot -> 2 * 0.5 = 1 kWh.
    """
    return power_kw * SLOT_HOURS * slots
