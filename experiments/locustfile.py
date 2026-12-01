"""Locust version of the load test.

    locust -f experiments/locustfile.py --host http://localhost:8000
    # then open http://localhost:8089, or run headless:
    locust -f experiments/locustfile.py --host http://localhost:8000 \
           --headless -u 50 -r 10 -t 30s
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from locust import HttpUser, between, task  # noqa: E402

from core.generators import random_jobs  # noqa: E402


class SchedulerUser(HttpUser):
    wait_time = between(0.1, 0.5)

    def on_start(self):
        jobs = random_jobs(12, seed=abs(hash(self)) % 1000)
        self.body = {"jobs": [{"name": j.name, "power_kw": j.power_kw, "duration_slots": j.duration_slots,
                               "release": j.release, "deadline": j.deadline} for j in jobs]}

    @task(5)
    def schedule(self):
        self.client.post("/schedule", json={**self.body, "policy": "cost_aware"})

    @task(2)
    def compare(self):
        self.client.post("/compare", json=self.body)

    @task(1)
    def simulate(self):
        self.client.post("/simulate", json={**self.body, "drop": 0.4})

    @task(1)
    def health(self):
        self.client.get("/health")
