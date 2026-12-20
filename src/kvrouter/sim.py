"""Discrete-event simulator: the same policies and prefix index, at a scale a laptop can't run live.

Replica model (deliberately simple, calibrated from the live llama.cpp run):
- Prefill is *inelastic*: one FIFO server per replica, cost = uncached_tokens / prefill_tps.
  This is where routing matters: cached prefix tokens are free, queueing behind a hot replica is not.
- Decode is *elastic*: requests decode concurrently (continuous batching), n_predict * tpot each.
- The router's prefix index is treated as the replica's true cache (perfect information).
"""

from __future__ import annotations

import argparse
import csv
import heapq
import itertools
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from .policies import POLICIES, Replica, make_policy
from .prefix_index import BLOCK_CHARS, PrefixIndex, block_hashes
from .workload import CHARS_PER_TOKEN, Workload, _words


@dataclass(frozen=True)
class SimConfig:
    policy: str = "cache_aware"
    rate: float = 2.0  # new sessions / s
    n_replicas: int = 16
    n_agents: int = 8
    duration_s: float = 300
    prefill_tps: float = 1050  # measured: llama-server, Qwen2.5-1.5B Q4_K_M, M4 Pro
    tpot_s: float = 0.008  # measured decode time per output token
    n_predict: int = 32
    capacity_tokens: int = 42_000  # per replica: KV slots + host prompt cache, as in the live run
    overload_threshold: int = 4
    seed: int = 0


def _pct(xs: list[float], q: float) -> float:
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def simulate(cfg: SimConfig) -> dict:
    workload = Workload(seed=cfg.seed, n_agents=cfg.n_agents)
    policy = make_policy(cfg.policy, cfg.overload_threshold, cfg.seed)
    capacity_blocks = int(cfg.capacity_tokens * CHARS_PER_TOKEN / BLOCK_CHARS)
    replicas = [Replica(name=f"r{i}", index=PrefixIndex(capacity_blocks)) for i in range(cfg.n_replicas)]
    prefill_free_at = {r.name: 0.0 for r in replicas}
    prefill_busy = {r.name: 0.0 for r in replicas}

    seq = itertools.count()
    events: list = []  # (time, seq, kind, session, replica, prompt)
    for sid, t in enumerate(workload.arrivals(cfg.rate, cfg.duration_s)):
        heapq.heappush(events, (t, next(seq), "arrive", workload.session(sid), None, None))

    ttfts: list[float] = []
    cached_tok = total_tok = 0.0
    while events:
        now, _, kind, s, replica, prompt = heapq.heappop(events)
        if kind == "arrive":
            prompt = s.prompt()
            hashes = block_hashes(prompt)
            replica = policy.choose(replicas, hashes)
            cached = replica.index.match_blocks(hashes) * BLOCK_CHARS / CHARS_PER_TOKEN
            total = len(prompt) / CHARS_PER_TOKEN
            replica.index.insert(hashes)
            replica.in_flight += 1
            replica.routed += 1
            work = (total - cached) / cfg.prefill_tps
            start = max(now, prefill_free_at[replica.name])
            prefill_free_at[replica.name] = start + work
            prefill_busy[replica.name] += work
            ttft = start + work + cfg.tpot_s - now
            ttfts.append(ttft)
            cached_tok += cached
            total_tok += total
            done_at = now + ttft + (cfg.n_predict - 1) * cfg.tpot_s
            heapq.heappush(events, (done_at, next(seq), "finish", s, replica, prompt))
        else:
            replica.in_flight -= 1
            response = _words(random.Random(f"{cfg.seed}-resp-{s.sid}-{s.turn}"), cfg.n_predict)
            replica.index.insert(block_hashes(prompt + response))
            s.add_response(response)
            if not s.done:
                heapq.heappush(events, (now + workload.think_time(s), next(seq), "arrive", s, None, None))

    ttfts.sort()
    busy = sorted(prefill_busy.values())
    return {
        **asdict(cfg),
        "requests": len(ttfts),
        "hit_rate": cached_tok / total_tok,
        "ttft_p50": _pct(ttfts, 0.50),
        "ttft_p90": _pct(ttfts, 0.90),
        "ttft_p99": _pct(ttfts, 0.99),
        "ttft_mean": sum(ttfts) / len(ttfts),
        # max/mean prefill work across replicas: 1.0 = perfectly balanced, higher = hot spot
        "load_imbalance": busy[-1] / (sum(busy) / len(busy)),
        "spills": getattr(policy, "spills", 0),
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--policies", default=",".join(POLICIES))
    p.add_argument("--rates", default="0.5,1,2,3,4,5,6")
    p.add_argument("--replicas", type=int, default=16)
    p.add_argument("--agents", type=int, default=8)
    p.add_argument("--duration", type=float, default=300)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--out", default="results/sim/sweep.csv")
    a = p.parse_args()

    cfgs = [
        SimConfig(policy=pol, rate=float(rate), n_replicas=a.replicas, n_agents=a.agents, duration_s=a.duration)
        for pol in a.policies.split(",")
        for rate in a.rates.split(",")
    ]
    with ProcessPoolExecutor(a.workers) as pool:
        rows = list(pool.map(simulate, cfgs))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(f"{r['policy']:>15} rate={r['rate']:<4} hit={r['hit_rate']:.2f} p50={r['ttft_p50']:.2f}s "
              f"p99={r['ttft_p99']:.2f}s imbalance={r['load_imbalance']:.2f} spills={r['spills']}")


if __name__ == "__main__":
    main()
