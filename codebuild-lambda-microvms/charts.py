"""Charts from results/runs.jsonl, in a dark and a light version.

  python charts.py <out dir>          # writes <name>-dark.png and <name>-light.png

Only the 10-run matrix (tests named seq-<workload>, the real app included) is charted; the demo and the
concurrency bursts have their own tests in the file and are reported by bench.py.
"""
import json
import math
import statistics
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from bench import CONFIGS  # noqa: E402
from pricing import EC2_PER_MINUTE, microvm_base_per_second  # noqa: E402

RESULTS = Path(__file__).parent / "results" / "runs.jsonl"
LABEL = {
    "ec2-arm-s": "EC2 arm1.small (2 vCPU)",
    "ec2-arm-m": "EC2 arm1.medium (4 vCPU)",
    "ec2-x86-s": "EC2 general1.small x86 (2 vCPU)",
    "mvm-1": "MicroVM base 1 vCPU",
    "mvm-2": "MicroVM base 2 vCPU",
    "mvm-4": "MicroVM base 4 vCPU",
    "lambda-4gb": "Lambda Event Function 4 GB",
}
COLOR = {
    "ec2-arm-s": "#3987e5", "ec2-arm-m": "#1f5fae", "ec2-x86-s": "#7fb2f0",
    "mvm-1": "#f3c66b", "mvm-2": "#e8a838", "mvm-4": "#b97a12", "lambda-4gb": "#8a63d2",
}
ORDER = ["ec2-arm-s", "ec2-arm-m", "ec2-x86-s", "lambda-4gb", "mvm-1", "mvm-2", "mvm-4"]
THEMES = {
    "dark": {"fg": "#e6e6e6", "muted": "#9aa4b2", "grid": "#3a3f47"},
    "light": {"fg": "#1f2328", "muted": "#57606a", "grid": "#d0d7de"},
}


def rows():
    out = {}
    for line in RESULTS.read_text().splitlines():
        r = json.loads(line)
        if r["test"].startswith("seq-") and r["status"] == "SUCCEEDED":
            out.setdefault((r["workload"], r["config"]), []).append(r)
    return out


def med(xs):
    return statistics.median(xs) if xs else float("nan")


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def start_s(r):
    return (r["queued_s"] or 0) + (r["provisioning_s"] or 0)


def style(ax, t, title):
    ax.set_title(title, color=t["fg"], fontsize=11, loc="left", pad=10)
    ax.tick_params(colors=t["muted"], labelsize=8.5)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.grid(axis="x", color=t["grid"], linewidth=0.6)
    ax.set_axisbelow(True)
    ax.xaxis.label.set_color(t["muted"])
    ax.yaxis.label.set_color(t["muted"])


def save(fig, out, name, theme):
    fig.savefig(out / f"{name}-{theme}.png", dpi=360, transparent=True, bbox_inches="tight")
    plt.close(fig)


def chart_start(data, out, theme):
    t = THEMES[theme]
    configs = [c for c in ORDER if ("quick", c) in data]
    meds, p90s = [], []
    for c in configs:
        # the quick workload only: there, no two builds of mine at the 4 vCPU base ran at once
        xs = [start_s(r) for r in data.get(("quick", c), [])]
        meds.append(med(xs))
        p90s.append(pct(xs, 0.9))
    fig, ax = plt.subplots(figsize=(8, 3.6))
    y = range(len(configs))
    ax.barh(y, meds, color=[COLOR[c] for c in configs], height=0.6)
    ax.scatter(p90s, y, marker="|", s=160, color=t["fg"], zorder=3)
    for i, (m, p) in enumerate(zip(meds, p90s)):
        ax.text(max(m, p) + 0.3, i, f"{m:.0f} s (p90 {p:.0f} s)", va="center", color=t["fg"], fontsize=8.5)
    ax.set_yticks(list(y), [LABEL[c] for c in configs], color=t["fg"])
    ax.invert_yaxis()
    ax.set_xlabel("seconds from submit until the build starts (QUEUED + PROVISIONING)")
    ax.set_xlim(0, max(p90s) * 1.45)
    style(ax, t, "Start time: median, with the 90th percentile")
    save(fig, out, "start-time", theme)


def chart_cost(data, out, theme):
    t = THEMES[theme]
    workloads = ["quick", "docker", "compile"]
    names = {"quick": "Unit tests (Click)", "docker": "Docker image build", "compile": "Compile CPython"}
    cs = [c for c in ORDER if any(k[1] == c for k in data)]
    fig, axes = plt.subplots(1, 3, figsize=(8, 3.8), sharey=True)
    for ax, w in zip(axes, workloads):
        costs = [med([r["cost_usd"] for r in data[(w, c)]]) * 100 if (w, c) in data else None for c in cs]
        top = max(v for v in costs if v is not None)
        for i, (c, v) in enumerate(zip(cs, costs)):
            if v is None:
                ax.text(0, i, " not run", va="center", color=t["muted"], fontsize=7.5)
                continue
            ax.barh(i, v, color=COLOR[c], height=0.65)
            ax.text(v, i, f" {v:.2f}¢", va="center", color=t["fg"], fontsize=7.5)
        ax.set_xlim(0, top * 1.5)
        style(ax, t, names[w])
        ax.set_xlabel("cents per build (median)", fontsize=8)
    axes[0].set_yticks(range(len(cs)), [LABEL[c] for c in cs], color=t["fg"], fontsize=8)
    axes[0].invert_yaxis()
    fig.tight_layout(w_pad=1.0)
    save(fig, out, "cost-per-build", theme)


def chart_time_cost(data, out, theme, workload, name, title, offsets, xlim=None, ylim=None):
    t = THEMES[theme]
    cs = [c for c in ORDER if (workload, c) in data]
    fig, ax = plt.subplots(figsize=(8, 4))
    xs_all, ys_all = [], []
    for c in cs:
        rs = data[(workload, c)]
        x = med([r["total_s"] - (r["queued_s"] or 0) for r in rs])
        y = med([r["cost_usd"] for r in rs]) * 100
        xs_all.append(x)
        ys_all.append(y)
        ax.scatter([x], [y], s=110, color=COLOR[c], zorder=3)
        dx, dy, ha = offsets.get(c, (10, 6, "left"))
        ax.annotate(LABEL[c], (x, y), textcoords="offset points", xytext=(dx, dy), ha=ha, color=t["fg"], fontsize=8.5)
    ax.set_xlabel("build time without the queue, seconds (median of 10)")
    ax.set_ylabel("cents per build (median)")
    ax.grid(axis="y", color=t["grid"], linewidth=0.6)
    ax.set_xlim(*(xlim or (0, max(xs_all) * 1.3)))
    ax.set_ylim(*(ylim or (0, max(ys_all) * 1.25)))
    style(ax, t, title)
    save(fig, out, name, theme)


def chart_compile(data, out, theme):
    chart_time_cost(data, out, theme, "compile", "compile-time-cost",
                    "Compiling CPython 3.13: time against cost (lower left is better)",
                    {"mvm-4": (-10, 10, "right"), "ec2-arm-m": (10, 10, "left"), "mvm-1": (10, -16, "left")},
                    (0, 175), (0, 1.7))


def chart_app(data, out, theme):
    if not any(w == "app" for w, _ in data):
        return
    chart_time_cost(data, out, theme, "app", "app-time-cost",
                    "Building Spring PetClinic: time against cost (lower left is better)",
                    {"ec2-arm-s": (-10, -4, "right"), "ec2-arm-m": (-10, 6, "right"), "mvm-1": (10, -14, "left"),
                     "mvm-2": (10, 4, "left"), "mvm-4": (-10, 6, "right")},
                    (0, 95), (0, 1.35))


def overheads(data):
    """Median seconds around the BUILD phase: EC2 from submit, MicroVM from provisioning."""
    out = {}
    for c in ["ec2-arm-s", "ec2-arm-m", "mvm-1", "mvm-2", "mvm-4"]:
        rs = [r for (w, cc), v in data.items() if cc == c and w == "quick" for r in v]
        key = "total_s" if c.startswith("ec2") else "from_provisioning_s"
        out[c] = med([r[key] - r["build_phase_s"] for r in rs])
    return out


def chart_breakeven(data, out, theme):
    t = THEMES[theme]
    ov = overheads(data)
    work = list(range(5, 601))
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for c in ["ec2-arm-s", "mvm-2", "ec2-arm-m", "mvm-4"]:   # two pairs of the same size
        _, _, compute, _, base_vcpu, base_gb, arch = CONFIGS[c]
        ys = []
        for w in work:
            secs = w + ov[c]
            if c.startswith("ec2"):
                ys.append(math.ceil(secs / 60) * EC2_PER_MINUTE[f"{compute}/{arch}"] * 100)
            else:
                ys.append(max(60, math.ceil(secs)) * microvm_base_per_second(base_vcpu, base_gb) * 100)
        ax.plot(work, ys, color=COLOR[c], linewidth=1.8, label=LABEL[c],
                drawstyle="steps-post" if c.startswith("ec2") else "default")
    ax.set_xlabel("seconds of build work (BUILD phase); MicroVM at its base, no burst")
    ax.set_ylabel("cents per build")
    ax.grid(axis="y", color=t["grid"], linewidth=0.6)
    ax.set_xlim(0, 600)
    ax.set_ylim(bottom=0)
    style(ax, t, "Same size, same work: cost by build length (measured overhead included)")
    ax.legend(frameon=False, labelcolor=t["fg"], fontsize=8, loc="upper left")
    save(fig, out, "break-even", theme)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "results/charts")
    out.mkdir(parents=True, exist_ok=True)
    data = rows()
    for theme in THEMES:
        chart_start(data, out, theme)
        chart_cost(data, out, theme)
        chart_compile(data, out, theme)
        chart_app(data, out, theme)
        chart_breakeven(data, out, theme)
    print("overhead seconds around BUILD:", {k: round(v, 1) for k, v in overheads(data).items()})
