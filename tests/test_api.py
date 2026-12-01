import pytest
from fastapi.testclient import TestClient

from api.db import Database
from api.main import app, set_db


@pytest.fixture()
def client():
    set_db(Database("sqlite:///:memory:"))
    with TestClient(app) as c:
        yield c


def jobs_payload(client):
    return client.get("/sample").json()


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_validate_ok_and_bad(client):
    jobs = jobs_payload(client)
    assert client.post("/validate", json={"jobs": jobs}).json()["valid"] is True
    bad = [{"name": "x", "power_kw": 1, "duration_slots": 10, "release": 0, "deadline": 5}]
    assert client.post("/validate", json={"jobs": bad}).status_code == 422
    dup = jobs + jobs[:1]
    assert client.post("/validate", json={"jobs": dup}).status_code == 422
    assert client.post("/validate", json={"jobs": jobs, "policy": "magic"}).status_code == 422


def signup(client, name, password="secret123"):
    r = client.post("/auth/signup", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def make_admin(client, name="boss", password="adminpass"):
    from api.main import get_db
    get_db().create_user(name, password, role="admin")
    r = client.post("/auth/login", json={"username": name, "password": password})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_schedule_returns_metrics_and_is_saved(client):
    auth = signup(client, "ali")
    r = client.post("/schedule", json={"jobs": jobs_payload(client), "policy": "cost_aware"},
                    headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["metrics"]["overload_slots"] == 0
    assert len(body["series"]["load_kw"]) == 48
    runs = client.get("/runs", headers=auth).json()
    assert runs and runs[0]["id"] == body["run_id"] and runs[0]["user"] == "ali"
    detail = client.get(f"/runs/{body['run_id']}", headers=auth).json()
    assert detail["kind"] == "schedule"
    assert client.get("/runs/9999", headers=auth).status_code == 404


def test_signup_login_logout(client):
    auth = signup(client, "sara")
    assert client.get("/auth/me", headers=auth).json()["role"] == "customer"
    assert client.post("/auth/signup", json={"username": "sara", "password": "other123"}).status_code == 409
    assert client.post("/auth/signup", json={"username": "x", "password": "secret123"}).status_code == 422
    assert client.post("/auth/signup", json={"username": "bob", "password": "123"}).status_code == 422
    assert client.post("/auth/login", json={"username": "sara", "password": "wrong!!"}).status_code == 401
    ok = client.post("/auth/login", json={"username": "sara", "password": "secret123"})
    assert ok.status_code == 200 and ok.json()["user"]["username"] == "sara"
    assert client.post("/auth/logout", headers=auth).status_code == 200
    assert client.get("/auth/me", headers=auth).status_code == 401
    assert client.get("/runs").status_code == 401
    assert client.get("/runs", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_run_series_rebuilds_charts_for_owner_and_admin(client):
    jobs = jobs_payload(client)
    ali, sara, admin = signup(client, "ali"), signup(client, "sara"), make_admin(client)
    sched = client.post("/schedule", json={"jobs": jobs}, headers=ali).json()
    sim = client.post("/simulate", json={"jobs": jobs, "drop": 0.5}, headers=ali).json()
    rep = client.post("/replan", json={"jobs": jobs, "now_slot": 20,
                                       "current_schedule": sim["static_schedule"],
                                       "actual_solar_kw": sim["actual_solar_kw"]}, headers=ali).json()

    s = client.get(f"/runs/{sched['run_id']}/series", headers=admin).json()
    assert s["schedule"] == sched["series"]                     # same as the original output
    s = client.get(f"/runs/{sim['run_id']}/series", headers=ali).json()
    assert s["static plan"] == sim["series_static"] and s["live replan"] == sim["series_live"]
    s = client.get(f"/runs/{rep['run_id']}/series", headers=ali).json()
    assert s["schedule"] == rep["series"]
    assert client.get(f"/runs/{sched['run_id']}/series", headers=sara).status_code == 404
    listed = client.get("/runs", headers=ali).json()
    assert all(r["jobs"] == len(jobs) for r in listed)


def test_change_and_reset_password(client):
    ali, admin = signup(client, "ali"), make_admin(client)
    bad = client.post("/auth/change-password", json={"old_password": "nope!!", "new_password": "newpass1"},
                      headers=ali)
    assert bad.status_code == 422
    ok = client.post("/auth/change-password", json={"old_password": "secret123", "new_password": "newpass1"},
                     headers=ali)
    assert ok.status_code == 200
    assert client.get("/auth/me", headers=ali).status_code == 401          # logged out
    assert client.post("/auth/login", json={"username": "ali", "password": "secret123"}).status_code == 401
    assert client.post("/auth/login", json={"username": "ali", "password": "newpass1"}).status_code == 200

    assert client.put("/admin/users/ali/password", json={"password": "reset99"},
                      headers=signup(client, "sara")).status_code == 403
    assert client.put("/admin/users/ali/password", json={"password": "reset99"}, headers=admin).status_code == 200
    assert client.post("/auth/login", json={"username": "ali", "password": "reset99"}).status_code == 200
    assert client.put("/admin/users/ghost/password", json={"password": "reset99"},
                      headers=admin).status_code == 404


def test_reset_password_command(tmp_path, monkeypatch):
    from api.db import Database
    from api.reset_password import main
    url = f"sqlite:///{(tmp_path / 'r.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    Database(url).create_user("admin", "oldpass1", role="admin")
    assert main(["x", "admin", "brandnew1"]) == 0
    assert Database(url).authenticate("admin", "brandnew1") is not None
    assert main(["x", "nobody", "brandnew1"]) == 1


def test_customer_sees_only_own_runs_admin_sees_all(client):
    jobs = jobs_payload(client)
    ali, sara, admin = signup(client, "ali"), signup(client, "sara"), make_admin(client)
    a = client.post("/schedule", json={"jobs": jobs}, headers=ali).json()["run_id"]
    b = client.post("/schedule", json={"jobs": jobs}, headers=sara).json()["run_id"]
    anon = client.post("/schedule", json={"jobs": jobs}).json()["run_id"]

    assert [r["id"] for r in client.get("/runs", headers=ali).json()] == [a]
    assert [r["id"] for r in client.get("/runs", headers=sara).json()] == [b]
    assert client.get(f"/runs/{a}", headers=sara).status_code == 404
    for path in ("/admin/stats", "/admin/users", "/admin/runs"):
        assert client.get(path, headers=ali).status_code == 403

    assert {r["id"] for r in client.get("/runs", headers=admin).json()} == {a, b, anon}
    assert client.get(f"/runs/{a}", headers=admin).status_code == 200
    only_sara = client.get("/admin/runs?username=sara", headers=admin).json()
    assert [r["id"] for r in only_sara] == [b]
    users = {u["username"]: u for u in client.get("/admin/users", headers=admin).json()}
    assert users["ali"]["runs"] == 1 and users["boss"]["role"] == "admin"
    stats = client.get("/admin/stats", headers=admin).json()
    assert stats["users"] == 3 and stats["runs"] == 3 and stats["admins"] == 1

    r = client.put("/admin/users/ali/role", json={"role": "admin"}, headers=admin)
    assert r.status_code == 200 and r.json()["role"] == "admin"
    assert client.get("/admin/stats", headers=ali).status_code == 200
    assert client.put("/admin/users/boss/role", json={"role": "customer"},
                      headers=admin).status_code == 422


def test_schedule_flags_unmet_demand(client):
    jobs = [{"name": f"j{i}", "power_kw": 3, "duration_slots": 4, "release": 0, "deadline": 4}
            for i in range(5)]
    body = client.post("/schedule", json={"jobs": jobs,
                                          "profile": {"solar_kw": [0.0] * 48}}).json()
    assert body["unmet"] and body["unmet_energy_kwh"] > 0


def test_compare_has_all_policies(client):
    body = client.post("/compare", json={"jobs": jobs_payload(client)}).json()
    assert set(body) == {"baseline", "earliest", "cost_aware"}


def test_simulate_and_replan(client):
    jobs = jobs_payload(client)
    body = client.post("/simulate", json={"jobs": jobs, "drop": 0.5}).json()
    assert body["live_replan_on_actual"]["overload_kwh"] <= \
        body["static_plan_on_actual"]["overload_kwh"] + 1e-9
    r = client.post("/replan", json={"jobs": jobs, "now_slot": 20,
                                     "current_schedule": body["static_schedule"],
                                     "actual_solar_kw": body["actual_solar_kw"]})
    assert r.status_code == 200 and "schedule" in r.json()
    bad = client.post("/replan", json={"jobs": jobs, "now_slot": 20,
                                       "current_schedule": {"ghost": 3},
                                       "actual_solar_kw": body["actual_solar_kw"]})
    assert bad.status_code == 422
    assert client.post("/simulate", json={"jobs": jobs, "policy": "baseline"}).status_code == 422


def test_readings_stored(client):
    payload = {"readings": [{"slot": 0, "solar_kw": 0, "usage_kw": 1.0},
                            {"slot": 1, "solar_kw": 0, "usage_kw": 1.0}]}
    assert client.post("/readings", json=payload).json() == {"stored": 2, "total": 2}
    assert client.post("/readings", json={"readings": [{"slot": 99, "solar_kw": 0,
                                                         "usage_kw": 0}]}).status_code == 422


def test_forecast_endpoint(client):
    body = client.post("/forecast", json={"days": 20}).json()
    assert len(body["regression_kw"]) == 48 and body["mae_regression"] >= 0
