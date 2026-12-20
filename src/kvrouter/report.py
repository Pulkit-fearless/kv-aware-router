"""Turn raw results into tables (results/summary.md) and charts (results/*.png)."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .policies import POLICIES  # noqa: E402

COLORS = {"random": "#9e9e9e", "round_robin": "#607d8b", "least_load_p2c": "#2196f3", "sticky": "#ff9800", "cache_aware": "#4caf50"}


def _pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def bench_summary(bench_dir: Path) -> list[dict]:
    rows = []
    for policy in POLICIES:
        path = bench_dir / f"{policy}.jsonl"
        if not path.exists():
            continue
        rs = [json.loads(line) for line in path.open()]
        ttft = [r["ttft"] for r in rs]
        cached, fresh = sum(r["cache_n"] for r in rs), sum(r["prompt_n"] for r in rs)
        share = Counter(r["replica"] for r in rs)
        rows.append({
            "policy": policy,
            "requests": len(rs),
            "hit_rate": cached / (cached + fresh),
            "prefill_tokens": fresh,
            "ttft_p50": _pct(ttft, 0.5),
            "ttft_p90": _pct(ttft, 0.9),
            "ttft_p99": _pct(ttft, 0.99),
            "makespan_s": max(r["t_send"] + r["e2e"] for r in rs),
            "replica_share": "/".join(str(share[k]) for k in sorted(share)),
            "ttfts": ttft,
        })
    return rows


def plot_bench(rows: list[dict], out: Path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.5))
    names = [r["policy"] for r in rows]
    colors = [COLORS[n] for n in names]

    axes[0].bar(names, [100 * r["hit_rate"] for r in rows], color=colors)
    axes[0].set_title("KV cache hit rate (llama.cpp cache_n)")
    axes[0].set_ylabel("% of prompt tokens reused")

    x = range(len(rows))
    axes[1].bar([i - 0.2 for i in x], [r["ttft_p50"] for r in rows], 0.4, color=colors, label="p50")
    axes[1].bar([i + 0.2 for i in x], [r["ttft_p99"] for r in rows], 0.4, color=colors, alpha=0.5, hatch="//", label="p99")
    axes[1].set_xticks(list(x), names)
    axes[1].set_title("Time to first token")
    axes[1].set_ylabel("seconds")
    axes[1].legend()

    for r in rows:
        t = sorted(r["ttfts"])
        axes[2].plot(t, [i / len(t) for i in range(len(t))], color=COLORS[r["policy"]], label=r["policy"], lw=2)
    axes[2].set_xscale("log")
    axes[2].set_title("TTFT CDF")
    axes[2].set_xlabel("seconds (log)")
    axes[2].legend()
    for ax in axes[:2]:
        ax.tick_params(axis="x", rotation=20)
    fig.suptitle("Live: 3 llama.cpp replicas (Qwen2.5-1.5B), identical agentic sessions per policy")
    fig.tight_layout()
    fig.savefig(out, dpi=130)


def plot_sim(csv_path: Path, out: Path) -> list[dict]:
    rows = list(csv.DictReader(csv_path.open()))
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.5))
    for policy in POLICIES:
        rs = sorted((r for r in rows if r["policy"] == policy), key=lambda r: float(r["rate"]))
        if not rs:
            continue
        rate = [float(r["rate"]) for r in rs]
        kw = dict(color=COLORS[policy], label=policy, lw=2, marker="o")
        axes[0].plot(rate, [float(r["ttft_p99"]) for r in rs], **kw)
        axes[1].plot(rate, [100 * float(r["hit_rate"]) for r in rs], **kw)
        axes[2].plot(rate, [float(r["load_imbalance"]) for r in rs], **kw)
    axes[0].set_yscale("log")
    axes[0].set_title("TTFT p99 vs load")
    axes[0].set_ylabel("seconds (log)")
    axes[1].set_title("KV cache hit rate")
    axes[1].set_ylabel("%")
    axes[2].set_title("Prefill load imbalance (max / mean)")
    for ax in axes:
        ax.set_xlabel("new sessions / s")
        ax.legend()
    r0 = rows[0]
    fig.suptitle(f"Simulated: {r0['n_replicas']} replicas, {r0['n_agents']} agent types, calibrated to the live run")
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    return rows


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results", default="results")
    a = p.parse_args()
    res = Path(a.results)
    md = []

    rows = bench_summary(res / "bench")
    if rows:
        plot_bench(rows, res / "live_bench.png")
        md += ["## Live benchmark", "", "| policy | requests | cache hit | prefill tokens | TTFT p50 | TTFT p90 | TTFT p99 | makespan | requests per replica |",
               "|---|---|---|---|---|---|---|---|---|"]
        md += [f"| {r['policy']} | {r['requests']} | {100 * r['hit_rate']:.0f}% | {r['prefill_tokens']:,} | {r['ttft_p50']:.2f}s | "
               f"{r['ttft_p90']:.2f}s | {r['ttft_p99']:.2f}s | {r['makespan_s']:.0f}s | {r['replica_share']} |" for r in rows]

    sweep = res / "sim" / "sweep.csv"
    if sweep.exists():
        srows = plot_sim(sweep, res / "sim_sweep.png")
        md += ["", "## Simulation sweep", "", "| policy | sessions/s | cache hit | TTFT p50 | TTFT p99 | imbalance | spills |", "|---|---|---|---|---|---|---|"]
        md += [f"| {r['policy']} | {r['rate']} | {100 * float(r['hit_rate']):.0f}% | {float(r['ttft_p50']):.2f}s | {float(r['ttft_p99']):.2f}s | "
               f"{float(r['load_imbalance']):.2f} | {r['spills']} |" for r in srows]

    (res / "summary.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
