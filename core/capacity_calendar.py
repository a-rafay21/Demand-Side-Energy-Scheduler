from core.appliance_job import ApplianceJob
from core.constants import EPS, GRID_LIMIT_KW, SLOTS_PER_DAY
from core.supply_profile import SupplyProfile


class CapacityCalendar:
    """Tracks committed load per slot against the grid limit.

    Rule: grid draw in a slot = max(0, essential + committed - solar) must stay
    <= grid_limit_kw. So the room left for flexible jobs in a slot is
        headroom = grid_limit + solar - essential - committed.
    Essential lighting is reserved first and is never cut.

    Only the Scheduler should change this object, through commit().
    """

    def __init__(self, profile: SupplyProfile, grid_limit_kw: float = GRID_LIMIT_KW,
                 safety_margin_kw: float = 0.0):
        if grid_limit_kw <= 0:
            raise ValueError("grid_limit_kw must be positive")
        if safety_margin_kw < 0:
            raise ValueError("safety_margin_kw must not be negative")
        self.profile = profile
        self.grid_limit_kw = grid_limit_kw
        self.safety_margin_kw = safety_margin_kw
        self._committed = [0.0] * SLOTS_PER_DAY

    def committed_kw(self, slot: int) -> float:
        return self._committed[slot]

    def headroom_kw(self, slot: int) -> float:
        """Power still available for new flexible load in this slot."""
        return (self.grid_limit_kw - self.safety_margin_kw
                + self.profile.solar_at(slot)
                - self.profile.essential_at(slot)
                - self._committed[slot])

    def grid_draw_kw(self, slot: int) -> float:
        """Power taken from the grid in this slot (after solar)."""
        load = self.profile.essential_at(slot) + self._committed[slot]
        return max(0.0, load - self.profile.solar_at(slot))

    def can_fit(self, job: ApplianceJob, start: int) -> bool:
        """True if the job can run uninterrupted from `start` without breaking any rule."""
        if start < job.earliest_start or start > job.latest_start:
            return False
        return all(self.headroom_kw(t) + EPS >= job.power_kw
                   for t in range(start, start + job.duration_slots))

    def commit(self, job: ApplianceJob, start: int, force: bool = False) -> None:
        """Reserve capacity for the job. Raises ValueError if it does not fit.

        force=True skips the check. It is used when replanning, for jobs that
        already started and cannot be moved even if the real supply turned out lower.
        """
        if not force and not self.can_fit(job, start):
            raise ValueError(f"{job.name} does not fit at slot {start}")
        for t in range(start, start + job.duration_slots):
            self._committed[t] += job.power_kw

    def release(self, job: ApplianceJob, start: int) -> None:
        """Undo a commit (used when replanning jobs that have not started)."""
        for t in range(start, start + job.duration_slots):
            self._committed[t] = max(0.0, self._committed[t] - job.power_kw)

    def reset(self) -> None:
        self._committed = [0.0] * SLOTS_PER_DAY
