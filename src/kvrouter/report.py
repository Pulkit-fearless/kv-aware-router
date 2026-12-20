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

COLORS = {"random": "#9e9e9e", "round_robin": "#607d8b", "least_load_p2c": "#2196f3", "sticky": "#ff9800",
          "cache_aware": "#4caf50", "cache_aware_migrate": "#1b5e20"}
STYLE = {"cache_aware_migrate": "--"}


METRICS = ["requests", "hit_rate", "ttft_p50", "ttft_p90", "ttft_p99", "ttft_mean", "load_imbalance", "spills", "migrations"]


def read_sim(path: Path) -> list[dict]:
    """Simulator rows, collapsed over seeds: each metric becomes its median across seeds."""
    groups: dict[tuple, list[dict]] = {}
    for r in csv.DictReader(path.open()):
        key = tuple((k, v) for k, v in r.items() if k not in METRICS and k != "seed")
        groups.setdefault(key, []).append(r)
    out = []
    for key, rs in groups.items():
        row = dict(key)
        for m in METRICS:
            xs = sorted(float(r[m]) for r in rs)
            row[m] = xs[len(xs) // 2]
        row["seeds"] = len(rs)
        out.append(row)
    return out


def _pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def _hit(rs: list[dict]) -> float:
    cached, fresh = sum(r["cache_n"] for r in rs), sum(r["prompt_n"] for r in rs)
    return cached / (cached + fresh) if cached + fresh else 0.0


def bench_summary(bench_dir: Path) -> list[dict]:
    rows = []
    for policy in POLICIES:
        path = bench_dir / f"{policy}.jsonl"
        if not path.exists():
            continue
        rs = [json.loads(line) for line in path.open()]
        spilled = [r for r in rs if r.get("spilled")]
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
            # Prefill speed while 3 replicas share one GPU (requests with >= 500 uncached tokens).
            "prefill_tps": sum(r["prompt_n"] for r in rs if r["prompt_n"] >= 500)
            / max(1e-9, sum(r["prompt_ms"] for r in rs if r["prompt_n"] >= 500)) * 1000,
            "spilled": len(spilled),
            "migrated": sum(bool(r.get("migrated")) for r in rs),
            "spilled_hit": _hit(spilled),
            "spilled_ttft_p50": _pct([r["ttft"] for r in spilled], 0.5) if spilled else float("nan"),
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
    rows = read_sim(csv_path)
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.5))
    for policy in POLICIES:
        rs = sorted((r for r in rows if r["policy"] == policy), key=lambda r: float(r["rate"]))
        if not rs:
            continue
        rate = [float(r["rate"]) for r in rs]
        kw = dict(color=COLORS[policy], label=policy, lw=2, marker="o", ls=STYLE.get(policy, "-"))
        axes[0].plot(rate, [float(r["ttft_p99"]) for r in rs], **kw)
        axes[1].plot(rate, [100 * float(r["hit_rate"]) for r in rs], **kw)
        axes[2].plot(rate, [float(r["load_imbalance"]) for r in rs], **kw)
    axes[0].set_yscale("log")
    axes[0].legend(loc="upper left", fontsize=8)
    axes[0].set_title("TTFT p99 vs load")
    axes[0].set_ylabel("seconds (log)")
    axes[1].set_title("KV cache hit rate")
    axes[1].set_ylabel("%")
    axes[2].set_title("Prefill load imbalance (max / mean)")
    for ax in axes:
        ax.set_xlabel("new sessions / s")
    axes[1].legend(fontsize=8)
    axes[2].legend(fontsize=8)
    r0 = rows[0]
    fig.suptitle(f"Simulated: {r0['n_replicas']} replicas, {r0['n_agents']} agent types, single-replica speeds from "
                 f"results/calibration.json, median of {r0['seeds']} seeds")
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    return rows


def ideal_hit_rate(trace: Path) -> float:
    """Hit rate with one infinitely large cache shared by everyone: the ceiling for any router."""
    seen: set = set()
    reused = total = 0
    for line in trace.open():
        r = json.loads(line)
        n = 0
        for h in r["hash_ids"]:
            if h not in seen:
                break
            n += 1
        reused += min(r["input_length"], n * 512)
        total += r["input_length"]
        seen.update(r["hash_ids"])
    return reused / total


def plot_traces(sim_dir: Path, trace_dir: Path, out: Path) -> list[dict]:
    load = lambda name: read_sim(sim_dir / name)  # noqa: E731
    fig, axes = plt.subplots(1, 3, figsize=(17, 4.8))
    for ax, name, title in [(axes[0], "toolagent_trace", "tool & agent"), (axes[1], "conversation_trace", "conversation")]:
        rows = load(f"trace_{name}.csv")
        for policy in POLICIES:
            rs = sorted((r for r in rows if r["policy"] == policy), key=lambda r: int(r["n_replicas"]))
            if rs:
                ax.plot([int(r["n_replicas"]) for r in rs], [100 * float(r["hit_rate"]) for r in rs], color=COLORS[policy],
                        ls=STYLE.get(policy, "-"), marker="o", lw=2, label=policy)
        if (trace_dir / f"{name}.jsonl").exists():
            ax.axhline(100 * ideal_hit_rate(trace_dir / f"{name}.jsonl"), color="k", ls=":", label="ceiling: one infinite cache")
        ax.set_title(f"Mooncake {title} trace: KV hit rate")
        ax.set_xlabel("replicas (H100, 8B model)")
        ax.set_ylabel("% of input tokens reused")
        ax.legend(fontsize=8)
    rows4 = load("trace_toolagent_trace_4x.csv")
    for policy in POLICIES:
        rs = sorted((r for r in rows4 if r["policy"] == policy), key=lambda r: int(r["n_replicas"]))
        if rs:
            axes[2].plot([int(r["n_replicas"]) for r in rs], [float(r["ttft_p90"]) for r in rs], color=COLORS[policy],
                         ls=STYLE.get(policy, "-"), marker="o", lw=2, label=policy)
    axes[2].set_yscale("log")
    axes[2].set_title("tool & agent trace at 4x speed: TTFT p90")
    axes[2].set_xlabel("replicas (H100, 8B model)")
    axes[2].set_ylabel("seconds (log)")
    axes[2].legend(fontsize=8)
    fig.suptitle("Real traffic (Mooncake FAST'25 traces): N caches only add up when the router keeps prefixes apart")
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    return load("trace_toolagent_trace.csv") + load("trace_conversation_trace.csv") + rows4


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results", default="results")
    a = p.parse_args()
    res = Path(a.results)
    md = []

    rows = bench_summary(res / "bench")
    if rows:
        plot_bench(rows, res / "live_bench.png")
        md += ["## Live benchmark", "", "| policy | requests | cache hit | prefill tokens | prefill tok/s | TTFT p50 | TTFT p90 | TTFT p99 | makespan | requests per replica |",
               "|---|---|---|---|---|---|---|---|---|---|"]
        md += [f"| {r['policy']} | {r['requests']} | {100 * r['hit_rate']:.0f}% | {r['prefill_tokens']:,} | {r['prefill_tps']:,.0f} | {r['ttft_p50']:.2f}s | "
               f"{r['ttft_p90']:.2f}s | {r['ttft_p99']:.2f}s | {r['makespan_s']:.0f}s | {r['replica_share']} |" for r in rows]

    mig = bench_summary(res / "bench_migrate")
    if mig:
        md += ["", "## Live: migrate vs recompute on spill (overload threshold 1)", "",
               "| policy | cache hit | TTFT p50 | TTFT p90 | TTFT p99 | spilled | migrated | spilled: hit | spilled: TTFT p50 |",
               "|---|---|---|---|---|---|---|---|---|"]
        md += [f"| {r['policy']} | {100 * r['hit_rate']:.0f}% | {r['ttft_p50']:.2f}s | {r['ttft_p90']:.2f}s | {r['ttft_p99']:.2f}s | "
               f"{r['spilled']} | {r['migrated']} | {100 * r['spilled_hit']:.0f}% | {r['spilled_ttft_p50']:.2f}s |" for r in mig]

    th_dirs = sorted((res / "bench_threshold").glob("t*"), key=lambda d: int(d.name[1:])) if (res / "bench_threshold").exists() else []
    if th_dirs:
        md += ["", "## Live: cache_aware spill-threshold sweep", "",
               "| overload threshold | cache hit | TTFT p50 | TTFT p90 | TTFT p99 | spilled | requests per replica |", "|---|---|---|---|---|---|---|"]
        for d in th_dirs:
            for r in bench_summary(d):
                md.append(f"| {d.name[1:]} | {100 * r['hit_rate']:.0f}% | {r['ttft_p50']:.2f}s | {r['ttft_p90']:.2f}s | "
                          f"{r['ttft_p99']:.2f}s | {r['spilled']} | {r['replica_share']} |")

    side = res / "sidechannel"
    if side.exists():
        md += ["", "## Live: prompt-cache timing side channel", "",
               "| setup | attacker accuracy | victim-memo probe TTFT (median) | other probes TTFT (median) |", "|---|---|---|---|"]
        for f in sorted(side.glob("*.jsonl")):
            rs = [json.loads(line) for line in f.open()]
            trials = {r["trial"]: r["correct"] for r in rs}
            sec = [r["ttft"] for r in rs if r["is_secret"]]
            oth = [r["ttft"] for r in rs if not r["is_secret"]]
            md.append(f"| {f.stem.replace('_isolation', ' + isolation')} | {100 * sum(trials.values()) / len(trials):.0f}% "
                      f"({sum(trials.values())}/{len(trials)}) | {1000 * _pct(sec, 0.5):.0f} ms | {1000 * _pct(oth, 0.5):.0f} ms |")

    iso = res / "sim" / "isolation.csv"
    if iso.exists():
        rows_i = read_sim(iso)
        r0 = rows_i[0]
        md += ["", f"## Simulated: cost of per-tenant isolation ({r0['n_replicas']} replicas, {r0['n_agents']} agents, "
               f"{r0['rate']} sessions/s, median of {r0['seeds']} seeds)", "",
               "| tenants | shared: hit | shared: TTFT p99 | isolated: hit | isolated: TTFT p99 |", "|---|---|---|---|---|"]
        by = {(r["tenants"], r["isolate"]): r for r in rows_i}
        for t in sorted({r["tenants"] for r in rows_i}, key=int):
            sh, isd = by[(t, "False")], by[(t, "True")]
            md.append(f"| {t} | {100 * float(sh['hit_rate']):.0f}% | {float(sh['ttft_p99']):.2f}s | "
                      f"{100 * float(isd['hit_rate']):.0f}% | {float(isd['ttft_p99']):.2f}s |")

    sweep = res / "sim" / "sweep.csv"
    if sweep.exists():
        srows = plot_sim(sweep, res / "sim_sweep.png")
        md += ["", "## Simulation sweep", "", "| policy | sessions/s | cache hit | TTFT p50 | TTFT p99 | imbalance | spills |", "|---|---|---|---|---|---|---|"]
        md += [f"| {r['policy']} | {r['rate']} | {100 * float(r['hit_rate']):.0f}% | {float(r['ttft_p50']):.2f}s | {float(r['ttft_p99']):.2f}s | "
               f"{float(r['load_imbalance']):.2f} | {int(r['spills'])} |" for r in srows]

    if (res / "sim" / "trace_toolagent_trace.csv").exists():
        trows = plot_traces(res / "sim", Path("traces"), res / "mooncake.png")
        md += ["", "## Mooncake trace replay", "", "| trace | time scale | policy | replicas | cache hit | TTFT p50 | TTFT p99 | imbalance | migrations |",
               "|---|---|---|---|---|---|---|---|---|"]
        md += [f"| {r['trace']} | {r['time_scale']} | {r['policy']} | {r['n_replicas']} | {100 * float(r['hit_rate']):.0f}% | "
               f"{float(r['ttft_p50']):.2f}s | {float(r['ttft_p99']):.2f}s | {float(r['load_imbalance']):.2f} | {int(r['migrations'])} |" for r in trows]

    (res / "summary.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
