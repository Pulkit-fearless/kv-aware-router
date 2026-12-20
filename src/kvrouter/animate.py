"""Render results/routing.gif: round_robin vs cache_aware on the same simulated traffic, side by side.

Each frame shows, per replica, what its KV cache holds (coloured by agent type) and its prefill
backlog. Round-robin smears every agent across every replica, so caches overflow and requests
recompute. Cache-aware routing partitions the agents, so N small caches act like one big one.
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.animation import FuncAnimation, PillowWriter  # noqa: E402

from .sim import FleetModel, SessionSim, simulate  # noqa: E402

POLICIES = ["round_robin", "cache_aware"]


def record(policy: str, cfg: SessionSim, every_s: float) -> list[dict]:
    frames: list[dict] = []

    def observe(t, fleet):
        comp = []
        for r in fleet.replicas:
            c = Counter(fleet.owner.get(h) for h in r.index._blocks)
            comp.append([c.get(a, 0) for a in range(cfg.n_agents)])
        n = len(fleet.ttfts)
        frames.append({
            "t": t,
            "comp": comp,
            "backlog": [max(0.0, fleet.free_at[r.name] - t) for r in fleet.replicas],
            "hit": fleet.cached_tok / fleet.total_tok if fleet.total_tok else 0.0,
            "p50": sorted(fleet.ttfts)[n // 2] if n else 0.0,
            "capacity": fleet.replicas[0].index.capacity_blocks,
        })

    simulate(SessionSim(**{**cfg.__dict__, "policy": policy}), observer=observe, every_s=every_s)
    return frames


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--replicas", type=int, default=8)
    p.add_argument("--agents", type=int, default=8)
    p.add_argument("--rate", type=float, default=2.0)
    p.add_argument("--seconds", type=float, default=150)
    p.add_argument("--out", default="results/routing.gif")
    a = p.parse_args()

    cfg = SessionSim(rate=a.rate, n_agents=a.agents, duration_s=a.seconds, fleet=FleetModel(n_replicas=a.replicas))
    runs = {pol: record(pol, cfg, every_s=1.0) for pol in POLICIES}
    n_frames = min(len(f) for f in runs.values())
    n_frames = min(n_frames, int(a.seconds))
    colors = plt.get_cmap("tab10").colors[: a.agents]
    max_backlog = max(max(f["backlog"]) for fr in runs.values() for f in fr[:n_frames]) or 1

    fig, axes = plt.subplots(2, 2, figsize=(11, 6.2), gridspec_kw={"width_ratios": [3, 2]})
    xs = range(a.replicas)

    def draw(i):
        for row, pol in enumerate(POLICIES):
            f = runs[pol][i]
            ax_c, ax_b = axes[row]
            ax_c.clear()
            ax_b.clear()
            bottom = [0] * a.replicas
            for agent in range(a.agents):
                vals = [100 * f["comp"][r][agent] / f["capacity"] for r in xs]
                ax_c.bar(xs, vals, bottom=bottom, color=colors[agent], width=0.8)
                bottom = [b + v for b, v in zip(bottom, vals)]
            ax_c.set_ylim(0, 100)
            ax_c.set_xticks(list(xs), [f"r{r}" for r in xs])
            ax_c.set_ylabel("KV cache used (%)")
            ax_c.set_title(f"{pol}: what each replica caches (colour = agent type)", fontsize=10, loc="left")
            ax_b.bar(xs, f["backlog"], color="#e53935")
            ax_b.set_ylim(0, max_backlog * 1.05)
            ax_b.set_xticks(list(xs), [f"r{r}" for r in xs])
            ax_b.set_ylabel("prefill queue (s)")
            ax_b.set_title(f"hit rate {100 * f['hit']:.0f}%   ·   TTFT p50 {f['p50']:.2f}s", fontsize=10, loc="left")
        fig.suptitle(f"Same traffic, two routers  ·  t = {runs[POLICIES[0]][i]['t']:.0f}s  "
                     f"({a.replicas} replicas, {a.agents} agent types, {a.rate:g} new sessions/s)", fontsize=11)
        fig.tight_layout()

    anim = FuncAnimation(fig, draw, frames=n_frames, interval=100)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    anim.save(a.out, writer=PillowWriter(fps=10), dpi=72)
    print(f"wrote {a.out} ({n_frames} frames)")


if __name__ == "__main__":
    main()
