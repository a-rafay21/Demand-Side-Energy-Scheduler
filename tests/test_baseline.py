from core.appliance_job import ApplianceJob
from core.baseline import cheapest_start, naive_baseline
from core.cost_report import CostReport
from core.generators import make_profile, random_jobs, sample_jobs, solar_curve


def test_solar_curve_shape():
    s = solar_curve()
    assert len(s) == 48
    assert s[0] == 0 and s[47] == 0
    assert max(s) <= 8.0
    assert s[24] > s[13]          # noon higher than early morning


def test_generators_are_seeded():
    assert solar_curve(cloud_noise=0.5, seed=1) == solar_curve(cloud_noise=0.5, seed=1)
    assert [j.power_kw for j in random_jobs(10, 3)] == [j.power_kw for j in random_jobs(10, 3)]


def test_cheapest_start_avoids_peak_tariff():
    profile = make_profile()
    job = ApplianceJob("j", 2.0, 4, release=30, deadline=48)
    start = cheapest_start(job, profile)
    window = range(start, start + job.duration_slots)
    assert all(profile.price_at(t) == 0.12 for t in window)   # fully off-peak
    assert start == 30            # tie with start 44, earliest wins


def test_baseline_meets_deadlines_but_can_overload():
    profile = make_profile()
    jobs = [ApplianceJob(f"j{i}", 3.0, 4, release=0, deadline=20) for i in range(4)]
    schedule = naive_baseline(jobs, profile)
    m = CostReport(profile).evaluate(jobs, schedule)
    assert m.missed_deadlines == []
    assert m.overload_slots > 0   # four 3 kW jobs at once exceed the 6 kW cap


def test_report_energy_accounting():
    profile = make_profile()
    job = ApplianceJob("j", 2.0, 2, release=0, deadline=10)
    m = CostReport(profile).evaluate([job], {"j": 0})
    # night: essential 1.0 kW + 2.0 kW for 2 slots, no solar -> only the job's extra energy
    base = CostReport(profile).evaluate([], {})
    assert round(m.grid_kwh - base.grid_kwh, 6) == 2.0     # 2 kW * 0.5 h * 2 slots
    assert m.missed_jobs == []


def test_unplaced_job_is_reported():
    profile = make_profile()
    job = ApplianceJob("j", 2.0, 2, 0, 10)
    m = CostReport(profile).evaluate([job], {})
    assert m.missed_jobs == ["j"]


def test_sample_jobs_valid():
    assert len(sample_jobs()) == 4
