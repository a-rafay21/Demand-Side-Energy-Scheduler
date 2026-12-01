import pytest

from core.appliance_job import ApplianceJob
from core.capacity_calendar import CapacityCalendar
from core.constants import SLOTS_PER_DAY, kw_to_kwh
from core.supply_profile import SupplyProfile


def make_profile(solar=0.0, price=1.0, essential=1.0):
    return SupplyProfile([solar] * SLOTS_PER_DAY, [price] * SLOTS_PER_DAY,
                         [essential] * SLOTS_PER_DAY)


def test_kw_to_kwh():
    assert kw_to_kwh(2.0, 1) == 1.0       # 2 kW for one 30-min slot = 1 kWh
    assert kw_to_kwh(3.0, 4) == 6.0


def test_job_energy_and_window():
    job = ApplianceJob("ev", 3.0, 4, release=10, deadline=20)
    assert job.energy_kwh == 6.0
    assert job.latest_start == 16
    assert list(job.candidate_starts()) == list(range(10, 17))


def test_job_validation():
    with pytest.raises(ValueError):
        ApplianceJob("bad", -1, 2, 0, 10)
    with pytest.raises(ValueError):
        ApplianceJob("bad", 1, 5, 0, 3)      # window shorter than duration
    with pytest.raises(ValueError):
        ApplianceJob("bad", 1, 2, 0, 49)     # deadline past end of day


def test_profile_validation():
    with pytest.raises(ValueError):
        SupplyProfile([0] * 10, [1] * 48, [1] * 48)
    with pytest.raises(ValueError):
        SupplyProfile([-1] + [0] * 47, [1] * 48, [1] * 48)


def test_calendar_headroom_and_commit():
    cal = CapacityCalendar(make_profile(solar=0, essential=1.0), grid_limit_kw=6.0)
    assert cal.headroom_kw(0) == 5.0
    job = ApplianceJob("heater", 3.0, 2, 0, 10)
    cal.commit(job, 0)
    assert cal.headroom_kw(0) == 2.0
    assert cal.headroom_kw(2) == 5.0


def test_calendar_rejects_overload():
    cal = CapacityCalendar(make_profile(solar=0, essential=1.0), grid_limit_kw=6.0)
    cal.commit(ApplianceJob("a", 3.0, 2, 0, 10), 0)
    big = ApplianceJob("b", 3.0, 2, 0, 10)
    assert not cal.can_fit(big, 0)       # 1 + 3 + 3 = 7 kW > 6 kW
    assert cal.can_fit(big, 2)
    with pytest.raises(ValueError):
        cal.commit(big, 0)


def test_solar_raises_headroom():
    cal = CapacityCalendar(make_profile(solar=4.0, essential=1.0), grid_limit_kw=6.0)
    assert cal.headroom_kw(0) == 9.0
    assert cal.grid_draw_kw(0) == 0.0    # solar covers the lighting


def test_release_undoes_commit():
    cal = CapacityCalendar(make_profile())
    job = ApplianceJob("x", 2.0, 3, 0, 10)
    cal.commit(job, 1)
    cal.release(job, 1)
    assert all(cal.committed_kw(t) == 0 for t in range(SLOTS_PER_DAY))
