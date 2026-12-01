"""FastAPI backend. Stateless: every request carries what it needs; results are only
written to the database for history, never read back to compute a schedule.

Run:  uvicorn api.main:app --reload
Docs: http://localhost:8000/docs
"""

import os

from typing import List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException

from api.db import ADMIN, ANONYMOUS, Database
from api.schemas import (Credentials, ForecastRequest, JobIn, PasswordChange, PasswordReset,
                         ReadingsIn, ReplanRequest, RoleIn, ScheduleRequest, SimulateRequest)
from core.appliance_job import ApplianceJob
from core.capacity_calendar import CapacityCalendar
from core.cost_report import CostReport
from core.generators import make_profile
from core.replanning import estimate_profile, live_replan
from core.scheduler import Scheduler
from core.service import POLICY_NAMES, make_policy, plan
from core.supply_profile import SupplyProfile
from forecast.meter_simulator import MeterSimulator

app = FastAPI(title="OODS Demand-Side Energy Scheduler", version="1.0.0")
_db = {"obj": None}


def _save_runs_enabled() -> bool:
    """Set SAVE_RUNS=0 to skip database writes (used to isolate DB cost in load tests)."""
    return os.environ.get("SAVE_RUNS", "1") != "0"


def save_run(kind: str, policy: str, request: dict, result: dict, user: str = ANONYMOUS):
    if not _save_runs_enabled():
        return None
    return get_db().save_run(kind, policy, request, result, user)


# ---------- login ----------
# The dashboard logs in and then sends  Authorization: Bearer <token>  with every call.
#   customer -> sees only their own saved runs
#   admin    -> sees everything (all users, all runs, totals)
# The scheduling endpoints also work without a token (used by load tests); those runs are
# saved as 'anonymous' and only an admin can see them.

def _token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="use 'Authorization: Bearer <token>'")
    return token.strip()


def optional_user(authorization: Optional[str] = Header(None)) -> Optional[dict]:
    """The logged-in user, or None if no token was sent. A wrong/expired token is an error."""
    token = _token(authorization)
    if token is None:
        return None
    user = get_db().user_for_token(token)
    if user is None:
        raise HTTPException(status_code=401, detail="session expired, please log in again")
    return user


def require_user(user: Optional[dict] = Depends(optional_user)) -> dict:
    if user is None:
        raise HTTPException(status_code=401, detail="please log in")
    return user


def require_admin(user: dict = Depends(require_user)) -> dict:
    if user["role"] != ADMIN:
        raise HTTPException(status_code=403, detail="admin only")
    return user


def owner(user: Optional[dict]) -> str:
    """Name a saved run is stored under."""
    return user["username"] if user else ANONYMOUS


def get_db() -> Database:
    if _db["obj"] is None:
        db = Database()
        # First admin account comes from the environment (see docker-compose.yml).
        admin_pw = os.environ.get("ADMIN_PASSWORD")
        if admin_pw:
            db.ensure_admin(os.environ.get("ADMIN_USERNAME", "admin"), admin_pw)
        _db["obj"] = db
    return _db["obj"]


def set_db(db: Database) -> None:
    """Used by tests to inject an in-memory database."""
    _db["obj"] = db


# ---------- helpers ----------
def to_jobs(items: List[JobIn]) -> List[ApplianceJob]:
    try:
        jobs = [ApplianceJob(**j.model_dump()) for j in items]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    names = [j.name for j in jobs]
    if len(set(names)) != len(names):
        raise HTTPException(status_code=422, detail="job names must be unique")
    return jobs


def to_profile(req) -> SupplyProfile:
    p = req.profile
    base = make_profile(p.cloud_noise, p.seed)
    try:
        return SupplyProfile(p.solar_kw or base.solar_kw, p.price_per_kwh or base.price_per_kwh,
                             p.essential_kw or base.essential_kw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


def check_policy(name: str) -> None:
    if name not in POLICY_NAMES:
        raise HTTPException(status_code=422, detail=f"policy must be one of {POLICY_NAMES}")


def result_dict(result, jobs) -> dict:
    return {
        "policy": result.policy,
        "schedule": result.schedule,
        "unmet": [{"name": u.job.name, "energy_kwh": u.energy_kwh, "reason": u.reason}
                  for u in result.unmet],
        "unmet_energy_kwh": result.unmet_energy_kwh,
        "metrics": result.metrics.as_dict(),
        "series": result.series,
    }


# ---------- endpoints ----------
@app.get("/health")
def health():
    return {"status": "ok", "policies": list(POLICY_NAMES)}


@app.post("/validate")
def validate(req: ScheduleRequest):
    """Check jobs and profile without scheduling."""
    jobs = to_jobs(req.jobs)
    to_profile(req)
    check_policy(req.policy)
    return {"valid": True, "jobs": len(jobs),
            "total_flexible_kwh": round(sum(j.energy_kwh for j in jobs), 3)}


@app.post("/schedule")
def schedule(req: ScheduleRequest, user: Optional[dict] = Depends(optional_user)):
    check_policy(req.policy)
    jobs, profile = to_jobs(req.jobs), to_profile(req)
    result = plan(jobs, profile, req.policy, req.grid_limit_kw, req.safety_margin_kw,
                  req.weights.model_dump())
    out = result_dict(result, jobs)
    out["run_id"] = save_run("schedule", req.policy, req.model_dump(), out, owner(user))
    return out


@app.post("/compare")
def compare(req: ScheduleRequest):
    """Run every policy on the same input and return the KPIs side by side."""
    jobs, profile = to_jobs(req.jobs), to_profile(req)
    out = {}
    for name in POLICY_NAMES:
        r = plan(jobs, profile, name, req.grid_limit_kw, req.safety_margin_kw,
                 req.weights.model_dump())
        out[name] = {**r.metrics.as_dict(), "unmet_jobs": len(r.unmet),
                     "unmet_energy_kwh": round(r.unmet_energy_kwh, 3)}
    return out


@app.post("/simulate")
def simulate(req: SimulateRequest, user: Optional[dict] = Depends(optional_user)):
    """Plan from the forecast, let the meter simulator produce the real supply, and
    compare the static plan with live replanning against that real supply."""
    check_policy(req.policy)
    if req.policy == "baseline":
        raise HTTPException(status_code=422, detail="simulate needs 'earliest' or 'cost_aware'")
    jobs, forecast = to_jobs(req.jobs), to_profile(req)
    sim = MeterSimulator(forecast, req.drop, req.noise_std, req.meter_seed)
    actual = sim.actual_profile()
    weights = req.weights.model_dump()

    static = plan(jobs, forecast, req.policy, req.grid_limit_kw, req.safety_margin_kw, weights)
    report = CostReport(actual, req.grid_limit_kw)
    static_actual = report.evaluate(jobs, static.schedule).as_dict()

    live = live_replan(jobs, forecast, actual, make_policy(req.policy, weights),
                       req.grid_limit_kw, req.safety_margin_kw, req.replan_step)
    live_actual = report.evaluate(jobs, live.schedule).as_dict()

    out = {
        "planned_on_forecast": static.metrics.as_dict(),
        "static_plan_on_actual": static_actual,
        "live_replan_on_actual": live_actual,
        "static_schedule": static.schedule,
        "live_schedule": live.schedule,
        "live_unmet": [{"name": u.job.name, "energy_kwh": u.energy_kwh, "reason": u.reason}
                       for u in live.unmet],
        "forecast_solar_kw": list(forecast.solar_kw),
        "actual_solar_kw": list(actual.solar_kw),
        "series_static": report.slot_series(jobs, static.schedule),
        "series_live": report.slot_series(jobs, live.schedule),
    }
    out["run_id"] = save_run("simulate", req.policy, req.model_dump(),
                                      {"metrics": live_actual, **out}, owner(user))
    return out


@app.post("/replan")
def replan(req: ReplanRequest, user: Optional[dict] = Depends(optional_user)):
    """Replan the jobs that have not started, given metered solar up to now_slot."""
    check_policy(req.policy)
    if req.policy == "baseline":
        raise HTTPException(status_code=422, detail="replan needs 'earliest' or 'cost_aware'")
    jobs, forecast = to_jobs(req.jobs), to_profile(req)
    try:
        actual = forecast.with_solar(req.actual_solar_kw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    unknown = set(req.current_schedule) - {j.name for j in jobs}
    if unknown:
        raise HTTPException(status_code=422, detail=f"unknown jobs in schedule: {sorted(unknown)}")
    scheduler = Scheduler(CapacityCalendar(forecast, req.grid_limit_kw, req.safety_margin_kw),
                          make_policy(req.policy, req.weights.model_dump()))
    scheduler.jobs = jobs
    scheduler.placed = dict(req.current_schedule)
    new = scheduler.replan(estimate_profile(forecast, actual, req.now_slot), req.now_slot)
    report = CostReport(actual, req.grid_limit_kw)
    out = {
        "schedule": new.schedule,
        "unmet": [{"name": u.job.name, "energy_kwh": u.energy_kwh, "reason": u.reason}
                  for u in new.unmet],
        "metrics": report.evaluate(jobs, new.schedule).as_dict(),
        "series": report.slot_series(jobs, new.schedule),
    }
    out["run_id"] = save_run("replan", req.policy, req.model_dump(), out, owner(user))
    return out


@app.post("/readings")
def readings(body: ReadingsIn):
    """Receive meter readings from an edge device (or the MeterSimulator)."""
    n = get_db().save_readings([r.model_dump() for r in body.readings])
    return {"stored": n, "total": get_db().count_readings()}


@app.post("/forecast")
def forecast(req: ForecastRequest):
    """Seasonal-naive and regression forecast of tomorrow's solar from synthetic history."""
    from forecast.forecaster import RegressionForecaster, generate_history, mae, seasonal_naive
    history = generate_history(req.days + 1, req.seed)
    past, truth = history[:-1], history[-1]
    naive = seasonal_naive(past)
    model = RegressionForecaster(n_estimators=40).fit(past)
    pred = model.predict(past)
    return {"actual_kw": truth, "seasonal_naive_kw": naive, "regression_kw": pred,
            "mae_seasonal_naive": round(mae(truth, naive), 4),
            "mae_regression": round(mae(truth, pred), 4)}


@app.get("/runs")
def runs(limit: int = 50, user: dict = Depends(require_user)):
    """Saved runs, newest first. A customer gets only their own runs; an admin gets
    everyone's (use /admin/runs to filter by user)."""
    return get_db().list_runs(limit, None if user["role"] == ADMIN else user["username"])


@app.get("/runs/{run_id}")
def run_detail(run_id: int, user: dict = Depends(require_user)):
    r = get_db().get_run(run_id, None if user["role"] == ADMIN else user["username"])
    if r is None:       # also for another customer's run: do not reveal that it exists
        raise HTTPException(status_code=404, detail="run not found")
    return r


@app.get("/runs/{run_id}/series")
def run_series(run_id: int, user: dict = Depends(require_user)):
    """Per-slot chart data for a saved run. The charts are not stored (they are large),
    so they are rebuilt here from the saved input and schedule. Nothing new is saved."""
    r = run_detail(run_id, user)
    req, res = r["request"], r["result"]
    if r["kind"] == "simulate":
        sreq = SimulateRequest(**req)
        jobs, forecast = to_jobs(sreq.jobs), to_profile(sreq)
        actual = MeterSimulator(forecast, sreq.drop, sreq.noise_std, sreq.meter_seed).actual_profile()
        report = CostReport(actual, sreq.grid_limit_kw)
        return {"static plan": report.slot_series(jobs, res["static_schedule"]),
                "live replan": report.slot_series(jobs, res["live_schedule"])}
    if r["kind"] == "replan":
        rreq = ReplanRequest(**req)
        profile = to_profile(rreq).with_solar(rreq.actual_solar_kw)
        return {"schedule": CostReport(profile, rreq.grid_limit_kw).slot_series(to_jobs(rreq.jobs),
                                                                                res["schedule"])}
    sreq = ScheduleRequest(**req)
    return {"schedule": CostReport(to_profile(sreq), sreq.grid_limit_kw).slot_series(
        to_jobs(sreq.jobs), res["schedule"])}


# ---------- sign up / log in ----------
@app.post("/auth/signup")
def signup(body: Credentials):
    """Create a customer account and log it in. Admin accounts cannot be made here."""
    if body.username.lower() == ANONYMOUS:
        raise HTTPException(status_code=422, detail="that username is reserved")
    try:
        user = get_db().create_user(body.username, body.password)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"token": get_db().create_session(user["id"]), "user": user}


@app.post("/auth/login")
def login(body: Credentials):
    user = get_db().authenticate(body.username, body.password)
    if user is None:
        raise HTTPException(status_code=401, detail="wrong username or password")
    return {"token": get_db().create_session(user["id"]), "user": user}


@app.get("/auth/me")
def me(user: dict = Depends(require_user)):
    return user


@app.post("/auth/logout")
def logout(authorization: Optional[str] = Header(None), user: dict = Depends(require_user)):
    get_db().delete_session(_token(authorization))
    return {"logged_out": True}


@app.post("/auth/change-password")
def change_password(body: PasswordChange, user: dict = Depends(require_user)):
    """Any logged-in user changes their own password (old password required).
    All their sessions end, so the dashboard logs in again with the new password."""
    if get_db().authenticate(user["username"], body.old_password) is None:
        raise HTTPException(status_code=422, detail="current password is wrong")
    get_db().set_password(user["username"], body.new_password)
    return {"changed": True}


# ---------- admin panel ----------
@app.get("/admin/stats")
def admin_stats(_: dict = Depends(require_admin)):
    return get_db().stats()


@app.get("/admin/users")
def admin_users(_: dict = Depends(require_admin)):
    return get_db().list_users()


@app.get("/admin/runs")
def admin_runs(limit: int = 200, username: Optional[str] = None,
               _: dict = Depends(require_admin)):
    """Every user's runs; pass ?username=... to see one user only."""
    return get_db().list_runs(limit, username)


@app.put("/admin/users/{username}/password")
def admin_reset_password(username: str, body: PasswordReset, _: dict = Depends(require_admin)):
    """Admin sets a new password for any user (e.g. a customer who forgot theirs)."""
    if not get_db().set_password(username, body.password):
        raise HTTPException(status_code=404, detail="user not found")
    return {"changed": True}


@app.put("/admin/users/{username}/role")
def admin_set_role(username: str, body: RoleIn, admin: dict = Depends(require_admin)):
    if username == admin["username"] and body.role != ADMIN:
        raise HTTPException(status_code=422, detail="you cannot remove your own admin role")
    user = get_db().set_role(username, body.role)
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    return user


@app.get("/sample")
def sample():
    """Example job list for the dashboard and for quick tests."""
    from core.generators import sample_jobs
    return [{"name": j.name, "power_kw": j.power_kw, "duration_slots": j.duration_slots,
             "release": j.release, "deadline": j.deadline, "interruptible": j.interruptible}
            for j in sample_jobs()]
