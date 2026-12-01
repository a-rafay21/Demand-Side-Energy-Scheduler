"""Streamlit dashboard. Talks to the FastAPI backend only (no scheduling logic here).

Run:  streamlit run frontend/app.py        (API must be running: uvicorn api.main:app)

Everyone logs in first (or signs up as a new customer).
  Customer panel: the scheduler, and History with only their own saved runs.
  Admin panel:    all users, all saved runs, totals; admins can also use the scheduler.
"""
import os

import pandas as pd
import requests
import streamlit as st
# Use Figure objects, not pyplot: pyplot keeps global state that is shared between all
# users of the dashboard, so two people drawing charts at the same time can mix them up.
from matplotlib.figure import Figure

API_URL = os.environ.get("API_URL", "http://localhost:8000")
JOB_COLUMNS = ["name", "power_kw", "duration_slots", "release", "deadline"]

st.set_page_config(page_title="Demand-Side Energy Scheduler", layout="wide")


def slot_label(t: int) -> str:
    return f"{t // 2:02d}:{'30' if t % 2 else '00'}"


def logged_in_user():
    """{'username', 'role', ...} of whoever is logged in on this browser tab, or None."""
    return st.session_state.get("user")


def call(method: str, path: str, show_error: bool = True, **kwargs):
    """Call the API with the login token and show a readable error instead of a traceback."""
    headers = dict(kwargs.pop("headers", {}))
    if st.session_state.get("token"):
        headers["Authorization"] = f"Bearer {st.session_state['token']}"
    try:
        resp = requests.request(method, f"{API_URL}{path}", timeout=60, headers=headers, **kwargs)
    except requests.RequestException as exc:
        st.error(f"Cannot reach the API at {API_URL}. Start it with `uvicorn api.main:app`. ({exc})")
        return None
    if resp.status_code == 401 and st.session_state.get("token"):
        # session expired or logged out elsewhere: back to the login screen
        st.session_state.pop("token", None)
        st.session_state.pop("user", None)
        st.warning("Your session has ended. Please log in again.")
        st.rerun()
    if resp.status_code != 200:
        if show_error:
            is_json = resp.headers.get("content-type", "").startswith("application/json")
            detail = resp.json().get("detail", resp.text) if is_json else resp.text
            if isinstance(detail, list):        # pydantic validation errors
                detail = "; ".join(f"{'.'.join(map(str, d.get('loc', [])[1:]))}: {d.get('msg')}"
                                   for d in detail)
            st.error(f"{detail}" if resp.status_code in (401, 409, 422) else
                     f"API error {resp.status_code}: {detail}")
        return None
    return resp.json()


def start_session(res) -> None:
    if res:
        st.session_state["token"] = res["token"]
        st.session_state["user"] = res["user"]
        st.rerun()


def auth_screen() -> None:
    """Log in / Sign up page shown before anything else."""
    st.title("Demand-Side Energy Scheduler")
    _, mid, _ = st.columns([1, 1.4, 1])
    with mid:
        login_tab, signup_tab = st.tabs(["Log in", "Sign up"])
        with login_tab:
            with st.form("login"):
                user = st.text_input("Username")
                pw = st.text_input("Password", type="password")
                if st.form_submit_button("Log in", type="primary", width="stretch"):
                    if not user or not pw:
                        st.error("Enter your username and password.")
                    else:
                        start_session(call("POST", "/auth/login",
                                           json={"username": user.strip(), "password": pw}))
        with signup_tab:
            with st.form("signup"):
                user = st.text_input("Choose a username",
                                     help="3-32 characters: letters, digits and _ . @ -")
                pw = st.text_input("Password (at least 6 characters)", type="password")
                pw2 = st.text_input("Repeat password", type="password")
                if st.form_submit_button("Create account", type="primary", width="stretch"):
                    if pw != pw2:
                        st.error("The two passwords are different.")
                    else:
                        start_session(call("POST", "/auth/signup",
                                           json={"username": user.strip(), "password": pw}))
            st.caption("New accounts are customer accounts. An admin can promote a user to admin.")


def logout() -> None:
    call("POST", "/auth/logout", show_error=False)
    for key in ("token", "user", "manual_jobs"):
        st.session_state.pop(key, None)
    st.rerun()


def admin_panel() -> None:
    """Admin view: totals, every user, every saved run."""
    me = logged_in_user()
    st.title("Admin panel")
    st.caption("You can see the data of all users.")

    stats = call("GET", "/admin/stats")
    if stats:
        c = st.columns(5)
        c[0].metric("Users", stats["users"])
        c[1].metric("Customers", stats["customers"])
        c[2].metric("Saved runs", stats["runs"])
        c[3].metric("Total cost of all runs", f"{stats['total_cost']:.2f}")
        c[4].metric("Meter readings", stats["meter_readings"])

    tab_runs, tab_users = st.tabs(["All runs (input and output)", "Users"])
    users = call("GET", "/admin/users") or []

    with tab_users:
        if users:
            st.dataframe(pd.DataFrame(users)[["id", "username", "role", "runs", "created"]],
                         width="stretch", hide_index=True)
            st.subheader("Change a user's role")
            c1, c2, c3 = st.columns([2, 1.2, 1])
            others = [u["username"] for u in users if u["username"] != me["username"]]
            who = c1.selectbox("User", others, index=None, placeholder="pick a user")
            role = c2.selectbox("New role", ["customer", "admin"])
            c3.write("")
            if c3.button("Save role", disabled=who is None):
                if call("PUT", f"/admin/users/{who}/role", json={"role": role}):
                    st.success(f"{who} is now {role}.")
                    st.rerun()

            st.subheader("Reset a user's password")
            st.caption("For a user who forgot their password. They are logged out and must use the new one. "
                       "To change your own password use 'Change my password' in the sidebar.")
            with st.form("reset_pw", clear_on_submit=True):
                r1, r2 = st.columns(2)
                target = r1.selectbox("User", others, index=None, placeholder="pick a user")
                new_pw = r2.text_input("New password (at least 6 characters)", type="password")
                if st.form_submit_button("Reset password"):
                    if target is None:
                        st.error("Pick a user.")
                    elif call("PUT", f"/admin/users/{target}/password", json={"password": new_pw}):
                        st.success(f"Password for {target} changed. Tell them the new password.")
        else:
            st.info("No users yet.")

    with tab_runs:
        names = ["(everyone)"] + sorted({u["username"] for u in users}) + ["anonymous"]
        pick = st.selectbox("Show runs of", names)
        params = {"limit": 500} if pick == "(everyone)" else {"limit": 500, "username": pick}
        runs = call("GET", "/admin/runs", params=params) or []
        if runs:
            df = pd.DataFrame(runs)
            st.download_button("Download this list as CSV", df.to_csv(index=False), "all_runs.csv")
            selected = runs_table(runs, key="admin_runs")
            if selected:
                show_run_details(selected)
        else:
            st.info("No saved runs.")


@st.cache_data(show_spinner=False)
def sample_jobs(api_url: str):
    try:
        return requests.get(f"{api_url}/sample", timeout=10).json()
    except requests.RequestException:
        return []


def load_chart(series: dict, schedule: dict, title: str, jobs: pd.DataFrame):
    """Stacked load per slot + solar + grid limit."""
    fig = Figure(figsize=(10, 3.6))
    ax = fig.subplots()
    x = list(range(48))
    bottom = list(series["essential_kw"])
    ax.bar(x, bottom, color="#7f7f7f", label="essential lighting")
    for _, job in jobs.iterrows():
        start = schedule.get(job["name"])
        if start is None:
            continue
        add = [job["power_kw"] if start <= t < start + int(job["duration_slots"]) else 0 for t in x]
        ax.bar(x, add, bottom=bottom, label=job["name"])
        bottom = [b + a for b, a in zip(bottom, add)]
    ax.plot(x, series["solar_kw"], color="#f2a900", lw=2, label="solar")
    ax.axhline(series["grid_limit_kw"], color="red", ls="--", label="grid limit (no solar)")
    ax.set_xticks(x[::4]); ax.set_xticklabels([slot_label(t) for t in x[::4]])
    ax.set_ylabel("kW"); ax.set_title(title); ax.legend(fontsize=7, ncol=4, loc="upper left")
    return fig


def grid_chart(named_series: dict):
    fig = Figure(figsize=(10, 3))
    ax = fig.subplots()
    for label, s in named_series.items():
        ax.plot(range(48), s["grid_draw_kw"], label=label)
    first = next(iter(named_series.values()))
    ax.axhline(first["grid_limit_kw"], color="red", ls="--", label="grid limit")
    ax.set_xticks(range(0, 48, 4)); ax.set_xticklabels([slot_label(t) for t in range(0, 48, 4)])
    ax.set_ylabel("grid draw (kW)"); ax.legend(fontsize=8)
    return fig


def show_metrics(m: dict):
    cols = st.columns(5)
    cols[0].metric("Cost", f"{m['cost']:.2f}")
    cols[1].metric("Peak grid draw", f"{m['peak_grid_kw']:.2f} kW")
    cols[2].metric("Solar used", f"{m['solar_use_pct']:.0f}%")
    cols[3].metric("Over grid limit", f"{m['overload_kwh']:.2f} kWh")
    cols[4].metric("Missed deadlines", m["missed_deadlines"])


# ---------------- saved runs: list + input/output details ----------------
RUN_COLUMNS = ["id", "created", "user", "kind", "policy", "jobs", "cost", "peak_grid_kw"]


def runs_table(runs: list, key: str):
    """Clickable list of saved runs. Returns the id of the clicked row, or None."""
    df = pd.DataFrame(runs)
    df["created"] = pd.to_datetime(df["created"]).dt.strftime("%Y-%m-%d %H:%M")
    df = df[[c for c in RUN_COLUMNS if c in df.columns]]
    st.caption("Click a row to see the input the user gave and the output they got.")
    event = st.dataframe(df, width="stretch", hide_index=True, on_select="rerun",
                         selection_mode="single-row", key=key)
    rows = event.selection.rows
    return int(df.iloc[rows[0]]["id"]) if rows else None


def jobs_input_table(jobs: list) -> pd.DataFrame:
    return pd.DataFrame([{
        "job": j["name"], "power_kw": j["power_kw"], "hours": j["duration_slots"] / 2,
        "can start from": slot_label(j["release"]),
        "must finish by": slot_label(j["deadline"]) if j["deadline"] < 48 else "24:00",
    } for j in jobs])


def schedule_output_table(schedule: dict, jobs: list) -> pd.DataFrame:
    by_name = {j["name"]: j for j in jobs}
    rows = []
    for name, start in sorted(schedule.items(), key=lambda kv: kv[1]):
        end = start + by_name[name]["duration_slots"] if name in by_name else start
        rows.append({"job": name, "starts": slot_label(start),
                     "ends": slot_label(end) if end < 48 else "24:00",
                     "power_kw": by_name.get(name, {}).get("power_kw")})
    return pd.DataFrame(rows)


def show_run_details(run_id: int) -> None:
    """Everything about one saved run: what was sent in, and what came out."""
    r = call("GET", f"/runs/{run_id}")
    if not r:
        return
    req, res = r["request"], r["result"]
    jobs = req.get("jobs", [])
    st.divider()
    st.subheader(f"Run {r['id']}  -  {r['kind']}  by  {r['user']}")

    # ---- INPUT ----
    st.markdown("#### Input (what the user entered)")
    w, prof = req.get("weights", {}), req.get("profile", {})
    settings = {"Policy": req.get("policy"), "Grid limit (kW)": req.get("grid_limit_kw"),
                "Safety margin (kW)": req.get("safety_margin_kw"),
                "Weight: cost": w.get("cost_weight"), "Weight: peak smoothing": w.get("peak_weight"),
                "Weight: waiting time": w.get("delay_weight"),
                "Forecast cloud noise": prof.get("cloud_noise"), "Seed": prof.get("seed")}
    if r["kind"] == "simulate":
        settings.update({"Real solar below forecast": req.get("drop"), "Meter noise": req.get("noise_std"),
                         "Replan every (slots)": req.get("replan_step")})
    if r["kind"] == "replan":
        settings["Replanned at"] = slot_label(req.get("now_slot", 0))
    c1, c2 = st.columns([1.6, 1])
    c1.markdown(f"**Jobs ({len(jobs)})**")
    c1.dataframe(jobs_input_table(jobs), hide_index=True, width="stretch")
    c2.markdown("**Settings**")
    c2.dataframe(pd.DataFrame({"setting": list(settings), "value": [str(v) for v in settings.values()]}),
                 hide_index=True, width="stretch")

    # ---- OUTPUT ----
    st.markdown("#### Output (what the scheduler returned)")
    series = call("GET", f"/runs/{run_id}/series", show_error=False) or {}
    jobs_df = pd.DataFrame(jobs, columns=JOB_COLUMNS)
    if r["kind"] == "simulate":
        st.markdown("**Results on the real (metered) solar**")
        st.dataframe(pd.DataFrame({"Static plan": res["static_plan_on_actual"],
                                   "Live replanning": res["live_replan_on_actual"],
                                   "Plan on forecast": res["planned_on_forecast"]}),
                     width="stretch")
        a, b = st.columns(2)
        a.markdown("**Static plan: start times**")
        a.dataframe(schedule_output_table(res["static_schedule"], jobs), hide_index=True, width="stretch")
        b.markdown("**Live replanning: start times**")
        b.dataframe(schedule_output_table(res["live_schedule"], jobs), hide_index=True, width="stretch")
        unmet = res.get("live_unmet", [])
        if series:
            st.pyplot(grid_chart(series))
    else:
        show_metrics(res["metrics"])
        st.markdown("**When each job runs**")
        st.dataframe(schedule_output_table(res["schedule"], jobs), hide_index=True, width="stretch")
        unmet = res.get("unmet", [])
        if series.get("schedule"):
            st.pyplot(load_chart(series["schedule"], res["schedule"], f"Run {r['id']}: load per slot", jobs_df))
    if unmet:
        st.warning(f"{len(unmet)} job(s) could not be scheduled:")
        st.dataframe(pd.DataFrame(unmet), hide_index=True)
    else:
        st.success("All jobs were scheduled.")
    st.download_button("Download this run (JSON)", pd.Series(r).to_json(indent=2),
                       f"run_{r['id']}.json", key=f"dl_run_{r['id']}")


# ---------------- login gate ----------------
if logged_in_user() is None:
    auth_screen()
    st.stop()

me = logged_in_user()
st.sidebar.markdown(f"Logged in as **{me['username']}**  \n`{me['role']}`")
if st.sidebar.button("Log out"):
    logout()
with st.sidebar.expander("Change my password"):
    with st.form("change_pw", clear_on_submit=True):
        old_pw = st.text_input("Current password", type="password")
        new_pw = st.text_input("New password (at least 6 characters)", type="password")
        new_pw2 = st.text_input("Repeat new password", type="password")
        if st.form_submit_button("Change password"):
            if new_pw != new_pw2:
                st.error("The two new passwords are different.")
            elif call("POST", "/auth/change-password",
                      json={"old_password": old_pw, "new_password": new_pw}):
                # the API ended all sessions of this user: log straight back in
                res = call("POST", "/auth/login", json={"username": me["username"], "password": new_pw})
                if res:
                    st.session_state["token"] = res["token"]
                st.success("Password changed.")

if me["role"] == "admin":
    page = st.sidebar.radio("Panel", ["Admin panel", "Scheduler"])
    if page == "Admin panel":
        admin_panel()
        st.stop()

# ---------------- customer panel (scheduler) ----------------
st.sidebar.divider()
st.sidebar.title("Settings")
policy = st.sidebar.selectbox("Policy", ["cost_aware", "earliest", "baseline"],
                              help="baseline = naive 'start at cheapest slot', ignores capacity")
grid_limit = st.sidebar.slider("Grid limit (kW)", 2.0, 12.0, 6.0, 0.5)
margin = st.sidebar.slider("Safety margin (kW)", 0.0, 3.0, 0.0, 0.5,
                           help="Headroom kept free to absorb forecast errors")
st.sidebar.subheader("Stakeholder weights")
cost_w = st.sidebar.slider("Cost", 0.0, 2.0, 1.0, 0.1)
peak_w = st.sidebar.slider("Peak smoothing", 0.0, 2.0, 0.01, 0.01)
delay_w = st.sidebar.slider("Waiting time", 0.0, 0.1, 0.0001, 0.0001, format="%.4f")
st.sidebar.subheader("Weather")
cloud = st.sidebar.slider("Forecast cloud noise", 0.0, 1.0, 0.0, 0.05)
seed = st.sidebar.number_input("Seed", 0, 9999, 0)

# ---------------- jobs ----------------
st.title("Demand-Side Energy Scheduler")
st.caption("Community centre: solar + capped grid + flexible appliance jobs over 48 half-hour slots. "
           "Essential lighting is always reserved.")

st.subheader("Jobs")
source = st.radio("How do you want to add jobs?", ["Enter manually", "Upload CSV"], horizontal=True,
                  help="No CSV file? Choose 'Enter manually' and add your appliances one by one.")

if source == "Upload CSV":
    template = pd.DataFrame(columns=JOB_COLUMNS).to_csv(index=False)
    st.download_button("Download empty CSV template", template, "jobs_template.csv")
    upload = st.file_uploader("Upload jobs CSV (name, power_kw, duration_slots, release, deadline)", type="csv")
    if upload is not None:
        jobs_df = pd.read_csv(upload)
        missing = [c for c in JOB_COLUMNS if c not in jobs_df.columns]
        if missing:
            st.error(f"CSV is missing columns: {missing}")
            st.stop()
        jobs_df = jobs_df[JOB_COLUMNS]
    else:
        st.info("Upload a CSV file, or switch to 'Enter manually'.")
        jobs_df = pd.DataFrame(columns=JOB_COLUMNS)
    jobs_df = st.data_editor(jobs_df, num_rows="dynamic", width="stretch", key="jobs_csv")
else:
    manual = st.session_state.setdefault("manual_jobs", [])

    with st.form("add_job", clear_on_submit=True):
        st.markdown("**Add a job** (1 slot = 30 minutes, day runs 00:00 to 24:00)")
        c1, c2, c3 = st.columns(3)
        name = c1.text_input("Appliance / job name", placeholder="e.g. water_heater")
        power = c2.number_input("Power (kW)", min_value=0.1, max_value=20.0, value=2.0, step=0.1)
        hours = c3.number_input("Runs for (hours)", min_value=0.5, max_value=24.0, value=1.0, step=0.5)
        c4, c5 = st.columns(2)
        release = c4.selectbox("Can start from", range(48), format_func=slot_label, index=0)
        deadline = c5.selectbox("Must finish by", range(1, 49), format_func=slot_label, index=47)
        added = st.form_submit_button("Add job", type="primary")

    if added:
        name = name.strip()
        duration = int(round(hours * 2))
        if not name:
            st.error("Please enter a job name.")
        elif any(j["name"] == name for j in manual):
            st.error(f"A job called '{name}' already exists. Use a different name.")
        elif release + duration > deadline:
            st.error(f"'{name}' needs {hours:g} h but the window {slot_label(release)} to "
                     f"{slot_label(deadline)} is too short.")
        else:
            manual.append({"name": name, "power_kw": float(power), "duration_slots": duration,
                           "release": int(release), "deadline": int(deadline)})
            st.success(f"Added '{name}'.")

    b1, b2, b3 = st.columns(3)
    if b1.button("Fill with sample jobs"):
        manual[:] = [{c: j[c] for c in JOB_COLUMNS} for j in sample_jobs(API_URL)]
    if b2.button("Clear all jobs", disabled=not manual):
        manual.clear()

    if manual:
        view = pd.DataFrame([{**j, "window": f"{slot_label(j['release'])} to {slot_label(j['deadline'])}",
                              "hours": j["duration_slots"] / 2} for j in manual])
        st.dataframe(view[["name", "power_kw", "hours", "window", "duration_slots", "release", "deadline"]],
                     width="stretch", hide_index=True)
        to_remove = st.multiselect("Remove jobs", [j["name"] for j in manual])
        if st.button("Remove selected", disabled=not to_remove):
            manual[:] = [j for j in manual if j["name"] not in to_remove]
            st.rerun()
        b3.download_button("Save these jobs as CSV", pd.DataFrame(manual)[JOB_COLUMNS].to_csv(index=False),
                           "my_jobs.csv")
    else:
        st.info("No jobs yet. Add one with the form above, or click 'Fill with sample jobs'.")
    jobs_df = pd.DataFrame(manual, columns=JOB_COLUMNS)

jobs_df = jobs_df.dropna()
job_list = [{"name": str(r["name"]), "power_kw": float(r["power_kw"]),
             "duration_slots": int(r["duration_slots"]), "release": int(r["release"]),
             "deadline": int(r["deadline"])} for _, r in jobs_df.iterrows()]

body = {"jobs": job_list, "policy": policy, "grid_limit_kw": grid_limit, "safety_margin_kw": margin,
        "weights": {"cost_weight": cost_w, "peak_weight": peak_w, "delay_weight": delay_w},
        "profile": {"cloud_noise": cloud, "seed": int(seed)}}



def need_jobs() -> bool:
    if not job_list:
        st.warning("Add at least one job first (enter it manually or upload a CSV).")
    return bool(job_list)


tab_sched, tab_cmp, tab_sim, tab_fc, tab_hist = st.tabs(
    ["Schedule", "Compare policies", "Forecast error & replanning", "Solar forecast", "My history"])

with tab_sched:
    if st.button("Schedule", type="primary") and need_jobs():
        res = call("POST", "/schedule", json=body)
        if res:
            show_metrics(res["metrics"])
            if res["unmet"]:
                st.warning(f"Unmet demand: {len(res['unmet'])} job(s), "
                           f"{res['unmet_energy_kwh']:.2f} kWh could not be scheduled.")
                st.dataframe(pd.DataFrame(res["unmet"]), width="stretch")
            else:
                st.success("All jobs scheduled within capacity and deadlines.")
            st.pyplot(load_chart(res["series"], res["schedule"], "Load per slot", jobs_df))
            table = pd.DataFrame([{"job": n, "start": slot_label(s), "start_slot": s}
                                  for n, s in res["schedule"].items()])
            st.dataframe(table, width="stretch")
            st.download_button("Download schedule CSV", table.to_csv(index=False), "schedule.csv")

with tab_cmp:
    if st.button("Compare baseline / earliest / cost_aware") and need_jobs():
        res = call("POST", "/compare", json=body)
        if res:
            st.dataframe(pd.DataFrame(res).T, width="stretch")

with tab_sim:
    c1, c2, c3 = st.columns(3)
    drop = c1.slider("Real solar below forecast", 0.0, 1.0, 0.4, 0.05)
    noise = c2.slider("Meter noise", 0.0, 0.5, 0.05, 0.01)
    step = c3.slider("Replan every (slots)", 1, 12, 4)
    if st.button("Simulate meter and replan") and need_jobs():
        if policy == "baseline":
            st.warning("Pick 'earliest' or 'cost_aware' for simulation.")
        else:
            res = call("POST", "/simulate", json={**body, "drop": drop, "noise_std": noise,
                                                  "replan_step": step})
            if res:
                a, b = st.columns(2)
                a.subheader("Static plan on real supply"); a.json(res["static_plan_on_actual"])
                b.subheader("Live replanning on real supply"); b.json(res["live_replan_on_actual"])
                if res["live_unmet"]:
                    st.warning(f"Replanning left {len(res['live_unmet'])} job(s) unmet "
                               f"({sum(u['energy_kwh'] for u in res['live_unmet']):.2f} kWh).")
                fig = Figure(figsize=(10, 2.8))
                ax = fig.subplots()
                ax.plot(res["forecast_solar_kw"], label="forecast"); ax.plot(res["actual_solar_kw"], label="actual (meter)")
                ax.set_ylabel("solar kW"); ax.legend()
                st.pyplot(fig)
                st.pyplot(grid_chart({"static plan": res["series_static"], "live replan": res["series_live"]}))

with tab_fc:
    days = st.slider("Days of synthetic history", 20, 200, 60)
    if st.button("Forecast tomorrow"):
        res = call("POST", "/forecast", json={"days": days, "seed": int(seed)})
        if res:
            st.write(f"MAE seasonal-naive: **{res['mae_seasonal_naive']}** kW, "
                     f"regression: **{res['mae_regression']}** kW")
            fig = Figure(figsize=(10, 3))
            ax = fig.subplots()
            ax.plot(res["actual_kw"], label="actual"); ax.plot(res["seasonal_naive_kw"], label="seasonal-naive")
            ax.plot(res["regression_kw"], label="regression"); ax.set_ylabel("solar kW"); ax.legend()
            st.pyplot(fig)

with tab_hist:
    if me["role"] == "admin":
        st.caption("You are an admin: this shows every user's runs. Use the Admin panel to filter.")
    else:
        st.caption(f"Your saved runs only (**{me['username']}**). Other customers cannot see them.")
    st.button("Refresh")
    runs = call("GET", "/runs")
    if runs is not None:
        if runs:
            selected = runs_table(runs, key="my_runs")
            if selected:
                show_run_details(selected)
        else:
            st.info("No saved runs yet. Press Schedule or Simulate to create one.")
