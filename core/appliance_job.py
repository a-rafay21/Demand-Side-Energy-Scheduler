from dataclasses import dataclass

from core.constants import SLOTS_PER_DAY, kw_to_kwh


@dataclass(frozen=True)
class ApplianceJob:
    """One flexible job (e.g. water heating, EV charging).

    The job needs `power_kw` for `duration_slots` consecutive slots. It may start
    at slot `release` or later and must finish by slot `deadline`, where the
    deadline is exclusive: the job occupies slots [start, start + duration) and
    start + duration <= deadline.
    """

    name: str
    power_kw: float
    duration_slots: int
    release: int
    deadline: int
    interruptible: bool = False

    def __post_init__(self):
        if not self.name:
            raise ValueError("job name must not be empty")
        if self.power_kw <= 0:
            raise ValueError(f"{self.name}: power_kw must be positive")
        if self.duration_slots < 1:
            raise ValueError(f"{self.name}: duration_slots must be at least 1")
        if not (0 <= self.release < SLOTS_PER_DAY):
            raise ValueError(f"{self.name}: release must be in [0, {SLOTS_PER_DAY - 1}]")
        if not (0 < self.deadline <= SLOTS_PER_DAY):
            raise ValueError(f"{self.name}: deadline must be in [1, {SLOTS_PER_DAY}]")
        if self.release + self.duration_slots > self.deadline:
            raise ValueError(f"{self.name}: window too short for the job duration")

    @property
    def energy_kwh(self) -> float:
        return kw_to_kwh(self.power_kw, self.duration_slots)

    @property
    def earliest_start(self) -> int:
        return self.release

    @property
    def latest_start(self) -> int:
        return self.deadline - self.duration_slots

    def candidate_starts(self):
        """All start slots that respect the release time and the deadline."""
        return range(self.earliest_start, self.latest_start + 1)
