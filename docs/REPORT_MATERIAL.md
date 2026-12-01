# Report material (facts, tables and results to build your report from)

> **This is not the report.** The course brief forbids AI-generated report text
> (General Instruction 2), requires every factual claim to be referenced, and says
> every member is assessed individually. This file only collects the **project facts
> and measured numbers** so you can write the report **in your own words**.
> You still need to: find and cite real references (IEEE style), write the prose,
> write the literature review, and fill the contribution table.

All numbers below come from `experiments/results/*.csv` (reproduce with the commands in
the README). Figures are in `docs/figures/`.

---

## 0. Brief requirement -> where it is in the project

| Requirement (brief section 6/7) | Where |
|---|---|
| Problem formulation table (KPIs, constraints, assumptions) | section 1 below |
| UML class diagram + sequence diagram | `docs/uml/*.puml` (render at plantuml.com or in VS Code PlantUML) |
| Data-structure justification table with Big-O | section 2 below |
| Naive baseline vs improved KPI table | section 3 below, `fig_compare_policies.png` |
| Measured runtime vs input size vs theory | `fig_runtime.png`, section 4 |
| Architecture + deployment diagram | `fig_architecture.png` |
| Load-test results (throughput, p95 vs users) | `fig_load_test*.png`, section 6 |
| Screenshots of the working frontend | **you must take these** (`streamlit run frontend/app.py`) |
| Trade-offs, limitations, stakeholder impact | section 8 |
| Core data structures written by the team | `core/min_heap.py`, `core/prefix_sums.py` (hand-written) |
| Dockerfile / compose / CI | `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml` |
| Sensors / edge device | `forecast/meter_simulator.py` + `POST /readings` |
| Individual contribution table + commit history | section 9 (**fill in**), use `git log` |
| At least two alternatives per key component | section 2 |

## 1. Problem formulation

| Item | Value |
|---|---|
| Horizon | 48 half-hour slots (one day) |
| Grid limit | 6 kW (grid draw after solar) |
| Solar | peak 8 kW, bell shaped 06:00-18:00 |
| Essential lighting | 1.0-1.5 kW, always reserved, never cut |
| Flexible jobs | 0.5-3 kW, 1-6 slots, release time + deadline, run uninterrupted |
| Tariff | two-tier: 0.12 off-peak, 0.30 peak (17:00-22:00) |
| Rule (hard) | grid draw = max(0, essential + flexible - solar) <= grid limit in every slot |
| Rule (hard) | job runs uninterrupted inside [release, deadline) |
| Unit rule | energy (kWh) = power (kW) x 0.5 h x slots |
| KPIs | cost, peak grid draw, % solar used, kWh over grid limit, missed deadlines, unmet jobs / kWh |
| Stakeholder knobs | cost_weight, peak_weight, delay_weight, safety margin |

## 2. Data-structure and algorithm choices

| Component | Alternatives considered | Chosen | Key operation cost |
|---|---|---|---|
| Job ordering | sort once with `sorted()`; sorted list with insertion; **min-heap** | hand-written `MinHeap` keyed by (deadline, release, name) | push/pop O(log n); whole batch O(n log n); supports adding jobs while replanning |
| Window scoring | re-sum every window; **prefix sums** | `PrefixSum` over per-slot cost / congestion / infeasible flags | build O(T); each window O(1); per job O(T) instead of O(T d) |
| Capacity tracking | array per slot; segment tree | plain array of committed kW (T = 48) | headroom O(1); commit O(d); a segment tree would only pay off for a much longer horizon |
| Placement | earliest start; cost-aware weighted score; exhaustive search | `CostAwarePolicy` (default), `EarliestStartPolicy`, `ExhaustivePolicy` (ground truth) | cost-aware O(T) per job; exhaustive exponential in n |
| Policy design | if/else in scheduler; **Strategy pattern** | abstract `SchedulingPolicy` | new policy = new subclass, scheduler unchanged |
| State changes | free mutation; **single writer** | only `Scheduler` calls `CapacityCalendar.commit()` | keeps capacity invariant testable |

Overall scheduler time: O(n log n) for the heap + O(n T) for policy work, T = 48.
Memory: O(n + T).

## 3. Baseline vs improved (40 seeded days, 12 jobs/day, mean +- std)

Baseline = every job starts in its cheapest-price window, first come first served,
no capacity check (`core/baseline.py`).

| Policy | Cost | Peak grid kW | Solar used % | Slots over limit | kWh over limit | Missed deadlines | Unmet jobs |
|---|---|---|---|---|---|---|---|
| baseline | 6.52 +- 1.21 | 7.20 +- 2.68 | 56.5 +- 8.6 | 1.88 | 1.99 | 0 | 0 (but unsafe) |
| earliest | 7.28 +- 1.48 | 5.22 +- 0.72 | 57.0 +- 8.7 | 0 | 0 | 0 | 0.15 |
| cost_aware | **5.51 +- 1.23** | **4.68 +- 1.00** | **71.3 +- 12.1** | 0 | 0 | 0 | 0.30 |

Reading it: cost_aware is ~16% cheaper than the baseline, uses ~15 points more solar and
never exceeds the grid limit. The baseline "places" every job but breaks the grid limit
(1.9 overloaded slots per day on average, with a large spread: std 2.2), so its lower unmet
count is not a real advantage.

## 4. Complexity (measured vs theory)

* `fig_runtime.png` (a): scheduler runtime for n = 10 ... 2000 jobs follows the n log n
  reference line (cost_aware 2000 jobs: 0.083 s, earliest: 0.020 s).
* (b): own `MinHeap` follows n log n but is ~50x slower than built-in `sorted()` because
  `sorted()` is C code. We keep our heap because the brief requires it and because
  replanning needs incremental insertion.
* (c): isolated window-scoring benchmark (horizon 3000): prefix sums stay flat at ~0.55 ms
  while re-summing grows linearly with window length (0.88 ms at d = 5, 38.6 ms at d = 400).
  **Honest note:** on the real 48-slot day the two designs run at about the same speed
  (`runtime_prefix_real_policy.csv`), because T is tiny. The prefix-sum advantage is
  structural and only shows on long horizons.

## 5. Optimality of the greedy policy (60 random small cases per size)

| Jobs | Greedy = optimal | Mean cost above optimum | Worst case | Cases with more unmet jobs |
|---|---|---|---|---|
| 3 | 98.3% | 0.003% | 0.16% | 0 |
| 4 | 96.7% | 0.06% | 2.9% | 0 |
| 5 | 90.0% | 0.18% | 4.7% | 0 |
| 6 | 86.7% | 0.17% | 5.0% | 0 |

The gap grows slowly with n, so greedy is near-optimal on small cases. Exhaustive search
is limited to 8 jobs.

## 6. Load test (POST /schedule, 12 jobs, 8 s per level, API and clients on the same laptop)

| Users | Before DB fix: req/s / p95 ms | After DB fix: req/s / p95 ms | No DB writes: req/s / p95 ms |
|---|---|---|---|
| 1 | 89.7 / 10 | 171.6 / 5 | 169.2 / 6 |
| 5 | 113.9 / 135 | 212.2 / 45 | 356.4 / 14 |
| 10 | 38.5 / 2041 | 204.7 / 73 | 373.3 / 23 |
| 20 | 31.2 / 3668 | 252.3 / 146 | 381.1 / 44 |
| 40 | 35.9 / 3027 | 240.1 / 240 | 384.5 / 97 |

Finding: the first load test collapsed beyond 5 users even though the algorithm is fast.
Turning database writes off removed the problem, so the bottleneck was SQLite write
contention, not scheduling. Two changes (WAL mode + not storing the large chart arrays)
brought 40-user throughput from ~36 to ~240 req/s and p95 from ~3 s to ~240 ms. Zero
errors in all runs. Remaining limit: one process, one SQLite writer. Next steps would be
several Uvicorn workers and PostgreSQL.

## 7. Sensitivity and robustness

* **Grid limit** (`sens_grid_limit.csv`): unmet jobs fall from 1.0 per day at 4 kW to
  0.04 at 10 kW; cost is roughly flat above 6 kW.
* **Load** (`sens_load.csv`): both policies leave more jobs unmet as load grows; at 30 jobs
  cost_aware leaves 2.64 unmet vs 1.36 for earliest, but costs 10.5 vs 12.8.
* **Weights** (`sens_weights.csv`): raising `peak_weight` from 0 to 5 lowers peak grid
  draw from 5.02 to 4.26 kW and raises cost from 5.28 to 5.61 (a cost-vs-peak trade-off);
  weights 0.01 and 0.05 give identical schedules.
* **Forecast error** (`sens_forecast_error.csv`, 25 days): when real solar is 80% below
  forecast, a static plan puts 0.77 kWh over the grid limit; live replanning cuts it to
  0.04 kWh. A fixed safety margin also helps (2 kW margin: 0.39 kWh) but leaves 1.16 jobs
  unmet even with a perfect forecast. Replanning gets the protection without that cost.
* **Forecast model** (`forecast_impact.csv`, `mlflow.db`): the regression model reduced
  MAE by ~9% in the MLflow training runs (0.259-0.269 vs 0.287 for seasonal-naive), but in
  the 25-day scheduling test its MAE was about the same as seasonal-naive (0.279 vs 0.276
  kW) and neither caused overload. **The honest conclusion is that the model's advantage
  is small on this synthetic data.**

## 8. Trade-offs and limitations (be upfront about these)

1. **Cost vs completion.** cost_aware is cheaper but leaves more jobs unmet than
   earliest-start under heavy load (0.30 vs 0.15 jobs/day at 12 jobs; 2.64 vs 1.36 at 30).
   Placing early jobs in cheap/solar windows can fragment capacity for later, tighter jobs.
   Possible fix (future work): lookahead or a local-search repair step for unmet jobs.
2. **Greedy is not optimal** (up to ~5% above optimum on small cases).
3. **Synthetic data only.** Results compare algorithms; they are not real utility bills.
4. **Replanning cannot move running jobs**, so a sudden drop can still cause a small
   overload from jobs that already started.
5. **Interruptible jobs** exist as a field but are not scheduled in pieces (out of scope).
6. **Battery** model is not implemented (stretch goal in the proposal).
7. **Prefix sums** give no speed-up at T = 48; the benefit is only for longer horizons.
8. **Load test** ran client and server on one machine, one Uvicorn worker, SQLite.
9. **Docker files and CI were written but not built or run in this environment**
   (no Docker available). Run `docker compose up --build` and push to GitHub to verify.
10. Test coverage is 97% (not 100%): uncovered lines are mostly input-validation branches.

**Stakeholders:** operators get deterministic, seeded schedules; managers get lower cost
and higher solar use; users get all deadlines met or an explicit unmet-demand flag;
maintenance staff are served by uninterrupted runs and the grid-limit guarantee.
Essential lighting is never reduced to save money (safety).

## 9. Individual contribution table (fill this in, back it up with `git log`)

| Member | Roll no. | What you personally did | Commits |
|---|---|---|---|
| Umair Najeeb | 24k-6034 | | |
| Abdul Rafay | 24k-6006 | | |
| Mohib Ali | 24k-6098 | | |

## 10. Report section checklist (brief section 8)

- [ ] 0 Title page (title, option = own proposal, names, roll numbers, section 3-A)
- [ ] 1 Problem statement (>= 1 page)
- [ ] 2 SDG link (SDG 7 and 12 in the proposal; the brief names SDG 9 as primary: justify)
- [ ] 3 Literature review (>= 1 page, real IEEE references that you found and read)
- [ ] 4 Solution/method (>= 2 pages: two alternatives per component, why this one, architecture diagram, tools)
- [ ] 5 Results (>= 1 page: every table and plot above, numbered and captioned)
- [ ] 6 Conclusion and future work (>= half a page)
- [ ] 7 References (IEEE)
- [ ] Times New Roman 12 pt, 1.15 spacing, justified, numbered headings, PDF + repo link
