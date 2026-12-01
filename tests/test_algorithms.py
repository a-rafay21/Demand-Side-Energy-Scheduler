import random

import pytest

from core.appliance_job import ApplianceJob
from core.capacity_calendar import CapacityCalendar
from core.exhaustive import MAX_JOBS, ExhaustivePolicy
from core.generators import make_profile, random_jobs, sample_jobs
from core.min_heap import MinHeap
from core.policies import CostAwarePolicy, EarliestStartPolicy, SchedulingPolicy
from core.prefix_sums import PrefixSum
from core.replanning import estimate_profile, live_replan
from core.scheduler import Scheduler
from core.service import plan, make_policy
from forecast.meter_simulator import MeterSimulator


# ---------- MinHeap ----------
def test_heap_sorts_like_sorted():
    rng = random.Random(1)
    values = [rng.randint(0, 100) for _ in range(500)]
    heap = MinHeap()
    for v in values:
        heap.push(v, v)
    out = [heap.pop()[0] for _ in range(len(values))]
    assert out == sorted(values)


def test_heap_fifo_on_ties_and_empty_errors():
    heap = MinHeap()
    heap.push(1, "a")
    heap.push(1, "b")
    heap.push(0, "c")
    assert heap.peek() == (0, "c")
    assert [heap.pop()[1] for _ in range(3)] == ["c", "a", "b"]
    with pytest.raises(IndexError):
        heap.pop()
    with pytest.raises(IndexError):
        heap.peek()


# ---------- PrefixSum ----------
def test_prefix_sum_matches_direct_sum():
    vals = [random.Random(i).random() for i in range(48)]
    ps = PrefixSum(vals)
    for lo in range(0, 48, 5):
        for hi in range(lo, 49, 7):
            assert abs(ps.range_sum(lo, hi) - sum(vals[lo:hi])) < 1e-9
    with pytest.raises(IndexError):
        ps.range_sum(5, 100)


# ---------- policies / scheduler ----------
def test_abstract_policy_cannot_be_instantiated():
    with pytest.raises(TypeError):
        SchedulingPolicy()


@pytest.mark.parametrize("policy", ["earliest", "cost_aware"])
@pytest.mark.parametrize("seed", range(8))
def test_schedule_never_breaks_capacity_or_deadlines(policy, seed):
    profile = make_profile(cloud_noise=0.3, seed=seed)
    jobs = random_jobs(15, seed)
    result = plan(jobs, profile, policy)
    m = result.metrics
    assert m.overload_slots == 0
    assert m.missed_deadlines == []
    assert m.essential_shortfall_kwh == 0
    # every job is either placed or flagged
    assert len(result.schedule) + len(result.unmet) == len(jobs)
    for job in jobs:
        if job.name in result.schedule:
            s = result.schedule[job.name]
            assert job.release <= s <= job.latest_start


def test_cost_aware_beats_baseline_on_overload_and_not_worse_than_earliest():
    profile = make_profile()
    jobs = sample_jobs()
    base = plan(jobs, profile, "baseline").metrics
    smart = plan(jobs, profile, "cost_aware").metrics
    early = plan(jobs, profile, "earliest").metrics
    assert smart.overload_slots <= base.overload_slots
    assert smart.cost <= early.cost + 1e-9


def test_prefix_and_loop_versions_agree():
    for seed in range(5):
        profile = make_profile(cloud_noise=0.2, seed=seed)
        jobs = random_jobs(12, seed)
        a = plan(jobs, profile, "cost_aware", weights={"use_prefix": True}).schedule
        b = plan(jobs, profile, "cost_aware", weights={"use_prefix": False}).schedule
        assert a == b


def test_unmet_jobs_are_flagged_when_capacity_is_short():
    profile = make_profile(solar_peak_kw=0.0)
    jobs = [ApplianceJob(f"j{i}", 3.0, 4, 0, 4) for i in range(5)]   # 15 kW needed, 5 kW room
    result = plan(jobs, profile, "cost_aware")
    assert len(result.unmet) > 0
    assert result.unmet_energy_kwh > 0
    assert len(result.schedule) + len(result.unmet) == 5


def test_duplicate_names_rejected():
    profile = make_profile()
    cal = CapacityCalendar(profile)
    jobs = [ApplianceJob("x", 1.0, 1, 0, 5), ApplianceJob("x", 1.0, 1, 0, 5)]
    with pytest.raises(ValueError):
        Scheduler(cal, EarliestStartPolicy()).run(jobs)


def test_unknown_policy():
    with pytest.raises(ValueError):
        make_policy("nope")


def test_weights_change_behaviour():
    profile = make_profile()
    job = ApplianceJob("j", 2.0, 2, 0, 48)
    cheap = plan([job], profile, "cost_aware", weights={"peak_weight": 0.0, "delay_weight": 0.0})
    assert cheap.metrics.cost <= plan([job], profile, "earliest").metrics.cost + 1e-9


# ---------- exhaustive ----------
@pytest.mark.parametrize("seed", range(6))
def test_greedy_is_never_better_than_exhaustive(seed):
    profile = make_profile(cloud_noise=0.2, seed=seed)
    rng = random.Random(seed)
    jobs = []
    for i in range(4):
        d = rng.randint(1, 3)
        r = rng.randint(10, 30)
        jobs.append(ApplianceJob(f"j{i}", round(rng.uniform(1, 3), 1), d, r, r + d + rng.randint(1, 4)))
    _, opt_unmet, opt_cost = ExhaustivePolicy().solve(jobs, profile)
    greedy = plan(jobs, profile, "cost_aware")
    assert len(greedy.unmet) >= opt_unmet
    if len(greedy.unmet) == opt_unmet:
        assert greedy.metrics.cost >= opt_cost - 1e-9


def test_exhaustive_limit():
    with pytest.raises(ValueError):
        ExhaustivePolicy().solve(random_jobs(MAX_JOBS + 1), make_profile())


# ---------- replanning ----------
def test_replan_keeps_started_jobs_and_respects_now():
    profile = make_profile()
    jobs = sample_jobs()
    sched = Scheduler(CapacityCalendar(profile), CostAwarePolicy()).run(jobs)
    now = 20
    nxt = sched.replan(profile, now)
    for job in jobs:
        old = sched.placed.get(job.name)
        if old is not None and old < now:
            assert nxt.placed[job.name] == old
        elif job.name in nxt.placed:
            assert nxt.placed[job.name] >= now


def test_replan_flags_jobs_whose_deadline_passed():
    profile = make_profile()
    job = ApplianceJob("late", 1.0, 3, 0, 10)
    sched = Scheduler(CapacityCalendar(profile), EarliestStartPolicy())
    sched.jobs = [job]            # never placed
    nxt = sched.replan(profile, 9)
    assert [u.job.name for u in nxt.unmet] == ["late"]


def test_estimate_profile_scales_future_by_observed_ratio():
    forecast = make_profile()
    actual = forecast.with_solar([v * 0.5 for v in forecast.solar_kw])
    est = estimate_profile(forecast, actual, 24)
    assert abs(est.solar_at(30) - forecast.solar_at(30) * 0.5) < 1e-6
    assert est.solar_at(5) == actual.solar_at(5)


def test_live_replan_reduces_overload_after_a_cloudy_surprise():
    forecast = make_profile()
    wins = 0
    for seed in range(10):
        jobs = random_jobs(14, seed)
        sim = MeterSimulator(forecast, drop=0.6, noise_std=0.05, seed=seed)
        static = plan(jobs, forecast, "cost_aware")
        from core.cost_report import CostReport
        static_over = CostReport(sim.actual_profile()).evaluate(jobs, static.schedule).overload_kwh
        live = live_replan(jobs, forecast, sim.actual_profile(), CostAwarePolicy())
        live_over = CostReport(sim.actual_profile()).evaluate(jobs, live.schedule).overload_kwh
        assert live_over <= static_over + 1e-9
        wins += live_over < static_over
    assert wins >= 1


# ---------- meter simulator ----------
def test_meter_simulator_is_seeded_and_bounded():
    f = make_profile()
    a = MeterSimulator(f, drop=0.2, noise_std=0.1, seed=4).actual_profile().solar_kw
    b = MeterSimulator(f, drop=0.2, noise_std=0.1, seed=4).actual_profile().solar_kw
    assert a == b
    assert all(x >= 0 for x in a)
    assert sum(a) < sum(f.solar_kw)
    with pytest.raises(ValueError):
        MeterSimulator(f, drop=2)


def test_meter_readings_shape():
    f = make_profile()
    sim = MeterSimulator(f)
    r = sim.readings(up_to_slot=10)
    assert len(r) == 10 and set(r[0]) == {"slot", "solar_kw", "usage_kw"}
