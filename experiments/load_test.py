"""Load test: throughput and 95th-percentile latency vs concurrent users.

Start the API first:   uvicorn api.main:app --port 8000
Then:                  python experiments/load_test.py [http://localhost:8000]

Each virtual user repeatedly POSTs /schedule with a random 12-job day (cost_aware).
For a Locust version of the same test see experiments/locustfile.py.
"""
import json
import os
import statistics
import sys
import threading
import time

from common import plt, save_csv, save_fig

import requests

from core.generators import random_jobs

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
USERS = (1, 2, 5, 10, 20, 40)
DURATION_S = 8


def payload(seed):
    jobs = [{"name": j.name, "power_kw": j.power_kw, "duration_slots": j.duration_slots,
             "release": j.release, "deadline": j.deadline} for j in random_jobs(12, seed)]
    return json.dumps({"jobs": jobs, "policy": "cost_aware",
                       "profile": {"cloud_noise": 0.3, "seed": seed}})


def worker(uid, stop_at, latencies, errors):
    session = requests.Session()
    n = 0
    while time.perf_counter() < stop_at:
        body = payload(uid * 1000 + n % 50)
        t0 = time.perf_counter()
        try:
            r = session.post(f"{BASE}/schedule", data=body,
                             headers={"Content-Type": "application/json"}, timeout=30)
            ok = r.status_code == 200
        except requests.RequestException:
            ok = False
        dt = time.perf_counter() - t0
        (latencies if ok else errors).append(dt)
        n += 1


def run_level(users):
    latencies, errors = [], []
    stop_at = time.perf_counter() + DURATION_S
    threads = [threading.Thread(target=worker, args=(u, stop_at, latencies, errors)) for u in range(users)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - t0
    lat = sorted(latencies)
    p95 = lat[int(0.95 * (len(lat) - 1))] if lat else float("nan")
    return {"users": users, "requests": len(lat), "errors": len(errors),
            "throughput_rps": round(len(lat) / elapsed, 2),
            "mean_ms": round(1000 * statistics.mean(lat), 1) if lat else float("nan"),
            "p95_ms": round(1000 * p95, 1)}


if __name__ == "__main__":
    requests.get(f"{BASE}/health", timeout=5).raise_for_status()
    rows = []
    for u in USERS:
        row = run_level(u)
        print(row)
        rows.append(row)
    TAG = os.environ.get("LOAD_TAG", "")
    save_csv(f"load_test{TAG}.csv", rows)
    fig, ax1 = plt.subplots(figsize=(6, 3.4))
    ax1.plot([r["users"] for r in rows], [r["throughput_rps"] for r in rows], "o-", color="#2e8b57")
    ax1.set_xlabel("concurrent users"); ax1.set_ylabel("throughput (req/s)", color="#2e8b57")
    ax2 = ax1.twinx()
    ax2.plot([r["users"] for r in rows], [r["p95_ms"] for r in rows], "s--", color="#c0504d")
    ax2.set_ylabel("p95 latency (ms)", color="#c0504d"); ax2.grid(False)
    ax1.set_title("POST /schedule load test")
    save_fig(fig, f"fig_load_test{TAG}.png")
