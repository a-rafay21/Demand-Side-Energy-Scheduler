from dataclasses import dataclass, replace
from typing import Dict, List, Optional

from core.appliance_job import ApplianceJob
from core.capacity_calendar import CapacityCalendar
from core.min_heap import MinHeap
from core.policies import SchedulingPolicy
from core.supply_profile import SupplyProfile


@dataclass
class UnmetJob:
    job: ApplianceJob
    reason: str

    @property
    def energy_kwh(self) -> float:
        return self.job.energy_kwh


def _shift_release(job: ApplianceJob, now_slot: int) -> Optional[ApplianceJob]:
    """Copy of the job that cannot start before now_slot, or None if too late."""
    if job.release >= now_slot:
        return job
    if now_slot + job.duration_slots > job.deadline:
        return None
    return replace(job, release=now_slot)


class Scheduler:
    """Places jobs in deadline order (earliest deadline first) using a policy.

    Owns a MinHeap keyed by (deadline, release, name), so jobs come out in
    deterministic EDF order: O(n log n) for n jobs, plus the policy cost per job.
    Jobs that cannot be placed are recorded in `unmet` (never silently dropped).
    """

    def __init__(self, calendar: CapacityCalendar, policy: SchedulingPolicy):
        self.calendar = calendar
        self.policy = policy
        self.jobs: List[ApplianceJob] = []
        self.placed: Dict[str, int] = {}
        self.unmet: List[UnmetJob] = []

    @property
    def profile(self) -> SupplyProfile:
        return self.calendar.profile

    @property
    def schedule(self) -> Dict[str, int]:
        return dict(self.placed)

    @property
    def unmet_energy_kwh(self) -> float:
        return sum(u.energy_kwh for u in self.unmet)

    def run(self, jobs: List[ApplianceJob]) -> "Scheduler":
        names = [j.name for j in jobs]
        if len(set(names)) != len(names):
            raise ValueError("job names must be unique")
        self.jobs = list(jobs)
        self._place_all(self.jobs)
        return self

    def _place_all(self, jobs: List[ApplianceJob]) -> None:
        heap = MinHeap()
        for job in jobs:
            heap.push((job.deadline, job.release, job.name), job)
        while not heap.is_empty():
            _, job = heap.pop()
            self._place(job, job)

    def _place(self, job: ApplianceJob, original: ApplianceJob) -> None:
        start = self.policy.choose_start(job, self.calendar)
        if start is None:
            self.unmet.append(UnmetJob(original, "no feasible slot within capacity and deadline"))
            return
        self.calendar.commit(job, start)
        self.placed[original.name] = start

    def replan(self, new_profile: SupplyProfile, now_slot: int) -> "Scheduler":
        """Return a new Scheduler for the rest of the day, using updated supply.

        Jobs that already started (start < now_slot) are fixed. Everything else is
        placed again, but not before now_slot.
        """
        calendar = CapacityCalendar(new_profile, self.calendar.grid_limit_kw,
                                    self.calendar.safety_margin_kw)
        nxt = Scheduler(calendar, self.policy)
        nxt.jobs = list(self.jobs)

        pending: List[ApplianceJob] = []
        for job in self.jobs:
            start = self.placed.get(job.name)
            if start is not None and start < now_slot:
                calendar.commit(job, start, force=True)
                nxt.placed[job.name] = start
            else:
                pending.append(job)

        heap = MinHeap()
        for job in pending:
            heap.push((job.deadline, job.release, job.name), job)
        while not heap.is_empty():
            _, job = heap.pop()
            shifted = _shift_release(job, now_slot)
            if shifted is None:
                nxt.unmet.append(UnmetJob(job, "deadline passed before it could start"))
            else:
                nxt._place(shifted, job)
        return nxt
