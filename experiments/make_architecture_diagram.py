"""Draws the system architecture / deployment diagram -> docs/figures/fig_architecture.png"""
from common import plt, save_fig
from matplotlib.patches import FancyBboxPatch


def box(ax, x, y, w, h, title, lines, color):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02", fc=color, ec="#333", lw=1.2))
    ax.text(x + w / 2, y + h - 0.35, title, ha="center", va="top", fontsize=9, weight="bold")
    ax.text(x + w / 2, y + h - 0.85, "\n".join(lines), ha="center", va="top", fontsize=7.5)


def arrow(ax, p, q, label=""):
    ax.annotate("", xy=q, xytext=p, arrowprops=dict(arrowstyle="->", lw=1.3, color="#222"))
    if label:
        ax.text((p[0] + q[0]) / 2, (p[1] + q[1]) / 2 + 0.15, label, ha="center", fontsize=7)


fig, ax = plt.subplots(figsize=(11, 6))
ax.set_xlim(0, 22); ax.set_ylim(0, 12); ax.axis("off"); ax.grid(False)

ax.add_patch(FancyBboxPatch((0.3, 0.3), 15.4, 11.2, boxstyle="round,pad=0.02", fc="#f7f7f7", ec="#888",
                            ls="--", lw=1))
ax.text(0.6, 11.2, "Docker Compose (one command: docker compose up --build)", fontsize=8, va="top",
        style="italic")

box(ax, 0.8, 6.2, 4.4, 3.6, "UI container :8501", ["Streamlit dashboard", "CSV upload, job editor,", "schedule + grid charts,",
                                                 "compare, simulate, history"], "#d9e8fb")
box(ax, 6.2, 6.2, 4.4, 3.6, "API container :8000", ["FastAPI (stateless)", "/schedule /compare /simulate",
                                                  "/replan /readings /forecast", "/validate /runs"], "#dff0d8")
box(ax, 11.4, 6.2, 4.0, 3.6, "core (Python package)", ["ApplianceJob, SupplyProfile,", "CapacityCalendar, Scheduler,",
                                                     "MinHeap, PrefixSum, policies,", "ExhaustivePolicy, CostReport"],
    "#fcf3cf")
box(ax, 6.2, 1.0, 4.4, 3.6, "Database", ["SQLite (WAL) via SQLAlchemy", "runs, meter_readings", "volume: api-data"],
    "#f5dcdc")
box(ax, 11.4, 1.0, 4.0, 3.6, "MLflow container :5000", ["tracking server", "solar forecast runs:", "params + MAE per run"],
    "#e8daef")
box(ax, 0.8, 1.0, 4.4, 3.6, "forecast package", ["seasonal-naive baseline", "GradientBoosting regressor", "MeterSimulator"],
    "#fdebd0")
box(ax, 17.0, 6.2, 4.4, 3.6, "Edge device", ["Meter gateway", "(MeterSimulator stands in;", "a real sensor posts the", "same JSON)"],
    "#d5f5e3")
box(ax, 17.0, 1.0, 4.4, 3.6, "CI (GitHub Actions)", ["pytest + coverage gate", "docker build of 3 images", "API smoke test on push"],
    "#eaeded")

arrow(ax, (5.2, 8.0), (6.2, 8.0), "HTTP/JSON")
arrow(ax, (10.6, 8.0), (11.4, 8.0), "calls")
arrow(ax, (8.4, 6.2), (8.4, 4.6), "SQL")
arrow(ax, (3.0, 4.6), (6.9, 6.2), "")
ax.plot([3.0, 3.0, 13.4], [1.0, 0.6, 0.6], color="#222", lw=1.3)
arrow(ax, (13.4, 0.6), (13.4, 1.0))
ax.text(8.4, 0.72, "python -m forecast.track logs training runs", ha="center", fontsize=7)
ax.plot([19.2, 19.2, 8.4], [9.8, 11.0, 11.0], color="#222", lw=1.3)
arrow(ax, (8.4, 11.0), (8.4, 9.8))
ax.text(13.8, 11.15, "POST /readings (meter data)", ha="center", fontsize=7)
ax.text(3.0, 4.9, "forecasts", fontsize=7)
save_fig(fig, "fig_architecture.png")
