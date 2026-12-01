"""Experiment 3: measured runtime vs input size, compared with the theory.

(a) Scheduler time vs number of jobs n: expected O(n log n) heap + O(n * T) policy work.
(b) Own MinHeap vs Python sorted(): both O(n log n).
(c) Prefix sums vs re-summing each window, as the job duration d grows:
    prefix O(T) per job (flat), loop O(T * d) per job (grows with d).
"""
import math
import random
import time

from common import mean, plt, save_csv, save_fig

from core.appliance_job import ApplianceJob
from core.capacity_calendar import CapacityCalendar
from core.generators import make_profile, random_jobs
from core.min_heap import MinHeap
from core.policies import CostAwarePolicy, EarliestStartPolicy
from core.scheduler import Scheduler


def timed(fn, repeat=3):
    best = float("inf")
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - t0)
    return best


def exp_scheduler(sizes=(10, 20, 50, 100, 200, 500, 1000, 2000)):
    profile = make_profile()
    rows = []
    for n in sizes:
        jobs = random_jobs(n, seed=1)
        row = {"n": n}
        for name, policy in (("cost_aware", CostAwarePolicy()), ("earliest", EarliestStartPolicy())):
            # huge grid limit so every job fits and the policy always does full work
            row[name + "_s"] = timed(lambda: Scheduler(CapacityCalendar(profile, 1e6), policy).run(jobs))
        rows.append(row)
    return rows


def exp_heap(sizes=(1000, 5000, 20000, 50000, 100000)):
    rows = []
    for n in sizes:
        rng = random.Random(0)
        vals = [rng.random() for _ in range(n)]

        def heap_sort():
            h = MinHeap()
            for v in vals:
                h.push(v, v)
            while not h.is_empty():
                h.pop()
        rows.append({"n": n, "own_heap_s": timed(heap_sort, 2), "sorted_s": timed(lambda: sorted(vals), 2)})
    return rows


def exp_prefix(durations=(1, 2, 4, 8, 12, 16, 20, 24)):
    profile = make_profile()
    rows = []
    for d in durations:
        job = ApplianceJob("j", 1.0, d, 0, 48)
        cal = CapacityCalendar(profile, 1e6)
        row = {"duration": d}
        for name, use in (("prefix", True), ("loop", False)):
            policy = CostAwarePolicy(use_prefix=use)
            row[name + "_s"] = timed(lambda: [policy.choose_start(job, cal) for _ in range(200)]) / 200
        rows.append(row)
    return rows


def exp_window_scoring(horizon=3000, durations=(5, 25, 50, 100, 200, 400)):
    """Isolated structure benchmark: score every window of length d on a long horizon.

    The real day has only 48 slots, where both approaches are equally fast. This test
    uses a long horizon so the O(T) vs O(T * d) difference is visible.
    """
    from core.prefix_sums import PrefixSum
    rng = random.Random(0)
    values = [rng.random() for _ in range(horizon)]
    rows = []
    for d in durations:
        starts = range(horizon - d + 1)

        def with_prefix():
            ps = PrefixSum(values)
            return [ps.range_sum(s, s + d) for s in starts]

        def with_loop():
            out = []
            for s in starts:
                total = 0.0
                for k in range(d):
                    total += values[s + k]
                out.append(total)
            return out
        rows.append({"duration": d, "prefix_s": timed(with_prefix, 2), "loop_s": timed(with_loop, 2)})
    return rows


if __name__ == "__main__":
    a, b, c, e = exp_scheduler(), exp_heap(), exp_prefix(), exp_window_scoring()
    save_csv("runtime_scheduler.csv", a)
    save_csv("runtime_heap.csv", b)
    save_csv("runtime_prefix_real_policy.csv", c)
    save_csv("runtime_prefix_window_benchmark.csv", e)

    fig, axes = plt.subplots(1, 3, figsize=(14, 3.6))
    ax = axes[0]
    ns = [r["n"] for r in a]
    for key, color in (("cost_aware_s", "#2e8b57"), ("earliest_s", "#4f81bd")):
        ax.loglog(ns, [r[key] for r in a], "o-", color=color, label=key[:-2])
    k = a[-1]["cost_aware_s"] / (ns[-1] * math.log2(ns[-1]))
    ax.loglog(ns, [k * n * math.log2(n) for n in ns], "k--", label="c * n log n")
    ax.set_xlabel("jobs n"); ax.set_ylabel("seconds"); ax.set_title("(a) Scheduler runtime"); ax.legend()

    ax = axes[1]
    ns = [r["n"] for r in b]
    ax.loglog(ns, [r["own_heap_s"] for r in b], "o-", label="own MinHeap")
    ax.loglog(ns, [r["sorted_s"] for r in b], "s-", label="sorted()")
    k = b[-1]["own_heap_s"] / (ns[-1] * math.log2(ns[-1]))
    ax.loglog(ns, [k * n * math.log2(n) for n in ns], "k--", label="c * n log n")
    ax.set_xlabel("items n"); ax.set_title("(b) Heap vs sort"); ax.legend()

    ax = axes[2]
    ds = [r["duration"] for r in e]
    ax.plot(ds, [r["prefix_s"] * 1e3 for r in e], "o-", color="#2e8b57", label="prefix sums")
    ax.plot(ds, [r["loop_s"] * 1e3 for r in e], "s-", color="#c0504d", label="re-sum each window")
    ax.set_xlabel("window length d (slots), horizon = 3000"); ax.set_ylabel("milliseconds")
    ax.set_title("(c) Scoring all windows"); ax.legend()
    save_fig(fig, "fig_runtime.png")

    for r in a:
        print(r)
