# Optimized Demand-Side Energy Scheduler

OODS CEP, CS2021 Object Oriented Data Structures, Fall 2026 (own proposal).

Schedules flexible appliance jobs (water heating, EV charging, ...) for a community
centre with solar power and a capped grid connection, over 48 half-hour slots.
Essential lighting is always reserved. Goals: lower cost and peaks, maximize solar use,
meet every deadline, and flag unmet demand. Links to SDG 7 and SDG 12.

## Team (Section 3-A)

| Member | Roll No. | Role | Main folders |
|---|---|---|---|
| Umair Najeeb | 24k-6034 | Algorithms and core | `core/`, `experiments/`, `tests/` |
| Abdul Rafay | 24k-6006 | Backend, data and ML | `api/`, `forecast/`, `data/` |
| Mohib Ali | 24k-6098 | Frontend, DevOps, report | `frontend/`, `backend/`, `docs/`, Docker and CI files |

Everyone must understand the whole system, because the viva is graded per student.
Every member commits under their own name (the commit history is part of the grading).

## What is built

| Layer | What | Where |
|---|---|---|
| Domain model | `ApplianceJob`, `SupplyProfile`, `CapacityCalendar`, `CostReport` | `core/` |
| Data structures (hand-written) | `MinHeap`, `PrefixSum` | `core/min_heap.py`, `core/prefix_sums.py` |
| Algorithms | naive baseline, `EarliestStartPolicy`, `CostAwarePolicy`, `ExhaustivePolicy` (ground truth), `Scheduler` (EDF heap), live replanning | `core/` |
| Edge device | `MeterSimulator` (posts readings like a meter gateway) | `forecast/meter_simulator.py` |
| Forecast / MLOps | seasonal-naive baseline, gradient-boosting regressor, MLflow tracking | `forecast/` |
| Backend | FastAPI + SQLAlchemy/SQLite | `api/` |
| Frontend | Streamlit dashboard | `frontend/app.py` |
| DevOps | Dockerfiles, Compose, GitHub Actions CI | `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `.github/` |
| Evidence | experiments, plots, load test, UML, report material | `experiments/`, `docs/` |

## Quick start (local)

```bash
pip install -r requirements.txt

# 1. run the tests (69 tests, 97% coverage)
pytest --cov=core --cov=api --cov=forecast

# 2. start the API  ->  http://localhost:8000/docs
uvicorn api.main:app --port 8000

# 3. in another terminal, start the dashboard  ->  http://localhost:8501
streamlit run frontend/app.py
```

## Quick start (Docker)

```bash
docker compose up --build
# API http://localhost:8000/docs   Dashboard http://localhost:8501   MLflow http://localhost:5000
```

> The Docker files and the CI workflow were written but not built in the authoring
> environment (no Docker there). Run the command above once and push to GitHub to confirm.

## API

| Endpoint | Purpose |
|---|---|
| `GET /health` | liveness check |
| `POST /validate` | check jobs and profile without scheduling |
| `POST /schedule` | schedule with `baseline`, `earliest` or `cost_aware`; returns KPIs and chart data; flags unmet demand |
| `POST /compare` | all three policies side by side |
| `POST /simulate` | plan on forecast, simulate real supply, compare static plan vs live replanning |
| `POST /replan` | replan the unstarted jobs using metered solar so far |
| `POST /readings` | receive meter readings from an edge device |
| `POST /forecast` | seasonal-naive vs regression forecast |
| `GET /runs`, `GET /runs/{id}` | saved run history |
| `GET /sample` | example job list |

Example:

```bash
curl -s localhost:8000/sample > /tmp/jobs.json
curl -s -X POST localhost:8000/compare -H "Content-Type: application/json" \
     -d "{\"jobs\": $(cat /tmp/jobs.json)}"
```

Jobs CSV format for the dashboard: `name,power_kw,duration_slots,release,deadline`
(slots 0-47; the deadline is exclusive: a job fills slots `[start, start + duration)`).
See `data/sample_jobs.csv`.

## Reproduce every result

```bash
python experiments/exp_compare.py        # baseline vs earliest vs cost-aware
python experiments/exp_optimality.py     # greedy vs exhaustive
python experiments/exp_runtime.py        # runtime vs input size
python experiments/exp_sensitivity.py    # grid limit, load, weights, forecast error
python experiments/exp_forecast.py       # forecast quality vs schedule quality
python -m forecast.track                 # MLflow runs  (mlflow ui --backend-store-uri sqlite:///mlflow.db)
python experiments/make_architecture_diagram.py
# load test (API must be running):
python experiments/load_test.py          # or: locust -f experiments/locustfile.py
```

CSV results go to `experiments/results/`, figures to `docs/figures/`. All data is
seeded, so the numbers are reproducible. Tables and findings are summarised in
`docs/REPORT_MATERIAL.md`.

## Headline results (see the report material for all tables)

* cost_aware is ~16% cheaper than the naive baseline, uses 71% of solar (vs 56%), and never
  exceeds the grid limit; the baseline does.
* Greedy is within ~5% of the exhaustive optimum on small cases (optimal in 87-98%).
* Live replanning cuts over-limit energy from 0.77 to 0.04 kWh when solar is 80% below forecast.
* API handles ~240 req/s at 40 concurrent users (p95 240 ms) after fixing a SQLite bottleneck
  found by the load test.
* Known limits: cost_aware leaves more jobs unmet than earliest-start under heavy load; the
  regression forecaster is only slightly better than seasonal-naive on synthetic data.

## Rules we follow

- Core data structures (heap, prefix sums) are written by us, not taken from libraries.
- No AI-generated report text. AI is used only for grammar and rephrasing.
- Every factual claim in the report is cited in IEEE style.
- Commit often, with clear messages.

## Assumptions

30-minute slots (48 per day), 6 kW grid cap, 8 kW solar peak, 1-1.5 kW essential
lighting, 0.5-3 kW flexible appliances, two-tier off-peak/peak tariff.
A 2 kW load for one slot uses 1 kWh. Data is synthetic: results compare algorithms and
are not real utility bills.

## Folder structure

```
core/         domain classes, data structures, policies, scheduler, replanning
api/          FastAPI backend and database layer
frontend/     Streamlit dashboard (own Dockerfile + requirements)
backend/      backend Dockerfile + requirements (code in core/, api/, forecast/)
forecast/     forecasting, MLflow tracking, MeterSimulator
tests/        pytest suite
experiments/  experiments, load test, result CSVs
data/         sample input (the SQLite file is created here at runtime)
docs/         UML (.puml), figures, report material
```
