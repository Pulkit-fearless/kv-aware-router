"""Discrete-event simulator: the same policies and prefix index, at a scale a laptop can't run live.

Replica model (deliberately simple):
- Prefill is *inelastic*: one FIFO server per replica, cost = uncached_tokens / prefill_tps.
  This is where routing matters: cached prefix tokens are free, queueing behind a hot replica is not.
- Decode is *elastic*: requests decode concurrently (continuous batching), output_tokens * tpot each.
- KV migration (cache_aware_migrate): the spilled-from replica's matching prefix is copied to the
  target at `migrate_gbps` before the target prefills the remainder.
- The router's prefix index is treated as the replica's true cache (perfect information).

Two drivers share that model:
- `sessions`: synthetic closed-loop agent sessions, calibrated to the live llama.cpp run.
- `trace`:    open-loop replay of Mooncake's production traces (Kimi, FAST'25), GPU-scale defaults.
"""

from __future__ import annotations

import argparse
import csv
import heapq
import itertools
import json
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from .policies import POLICIES, Replica, make_policy
from .prefix_index import BLOCK_CHARS, PrefixIndex, block_hashes
from .workload import CHARS_PER_TOKEN, Workload, _words, tenant_salt


@dataclass(frozen=True)
class FleetModel:
    n_replicas: int = 16
    # Measured on one uncontended replica (results/calibration.json, `kvrouter-calibrate`). Prefill uses the
    # later-turn rate (long cached prefix + new tokens); a cold whole-prompt prefill is ~15% faster.
    prefill_tps: float = 1808
    tpot_s: float = 0.00565
    capacity_tokens: int = 42_000  # per replica: KV slots + host prompt cache, as in the live run
    block_tokens: float = BLOCK_CHARS / CHARS_PER_TOKEN
    kv_bytes_per_token: int = 28_672  # Qwen2.5-1.5B fp16 KV (measured 28.7 KB/token)
    migrate_gbps: float = 10.0


class Fleet:
    """Simulated replicas behind a router; `admit` routes one request and returns its timing."""

    def __init__(self, model: FleetModel, policy_name: str, overload_threshold: int, seed: int, track_owner: bool = False):
        self.m = model
        self.owner: dict | None = {} if track_owner else None  # block hash -> label, for visualisation
        self.policy = make_policy(policy_name, overload_threshold, seed)
        cap = int(model.capacity_tokens / model.block_tokens)
        self.replicas = [Replica(name=f"r{i}", index=PrefixIndex(cap)) for i in range(model.n_replicas)]
        self.free_at = {r.name: 0.0 for r in self.replicas}
        self.busy = {r.name: 0.0 for r in self.replicas}
        self.ttfts: list[float] = []
        self.cached_tok = self.total_tok = 0.0
        self.migrations = 0

    def admit(self, now: float, hashes: list, input_tokens: float, label=None) -> tuple[Replica, float]:
        """Route a request arriving at `now`; returns (replica, time of first token)."""
        self._label(hashes, label)
        r = self.policy.choose(self.replicas, hashes)
        matched = r.index.match_blocks(hashes)
        transfer_s = 0.0
        src = self.policy.migrate_from
        if src is not None and (src_matched := src.index.match_blocks(hashes)) > matched:
            moved_tokens = (src_matched - matched) * self.m.block_tokens
            transfer_s = moved_tokens * self.m.kv_bytes_per_token * 8 / (self.m.migrate_gbps * 1e9)
            matched = src_matched
            self.migrations += 1
        cached = min(input_tokens, matched * self.m.block_tokens)
        r.index.insert(hashes)
        r.in_flight += 1
        r.routed += 1
        work = (input_tokens - cached) / self.m.prefill_tps
        start = max(now + transfer_s, self.free_at[r.name])
        self.free_at[r.name] = start + work
        self.busy[r.name] += work
        first_token_at = start + work + self.m.tpot_s
        self.ttfts.append(first_token_at - now)
        self.cached_tok += cached
        self.total_tok += input_tokens
        return r, first_token_at

    def complete(self, r: Replica, hashes: list, label=None) -> None:
        """A request finished: its prompt + generated tokens are now in r's KV cache."""
        self._label(hashes, label)
        r.in_flight -= 1
        r.index.insert(hashes)

    def _label(self, hashes: list, label) -> None:
        if self.owner is not None:
            for h in hashes:
                self.owner.setdefault(h, label)

    def summary(self) -> dict:
        t = sorted(self.ttfts)
        busy = sorted(self.busy.values())
        pct = lambda q: t[min(len(t) - 1, int(q * len(t)))]  # noqa: E731
        return {
            "requests": len(t),
            "hit_rate": self.cached_tok / self.total_tok,
            "ttft_p50": pct(0.50),
            "ttft_p90": pct(0.90),
            "ttft_p99": pct(0.99),
            "ttft_mean": sum(t) / len(t),
            # max/mean prefill work across replicas: 1.0 = perfectly balanced, higher = hot spot
            "load_imbalance": busy[-1] / (sum(busy) / len(busy)),
            "spills": getattr(self.policy, "spills", 0),
            "migrations": self.migrations,
        }


@dataclass(frozen=True)
class SessionSim:
    policy: str = "cache_aware"
    rate: float = 2.0  # new sessions / s
    n_agents: int = 8
    duration_s: float = 300
    n_predict: int = 32
    overload_threshold: int = 4
    tenants: int = 1  # sessions are spread round-robin over this many tenants
    isolate: bool = False  # per-tenant salt: no KV sharing across tenants (side-channel defence)
    seed: int = 0
    fleet: FleetModel = FleetModel()


def simulate(cfg: SessionSim, observer=None, every_s: float = 1.0) -> dict:
    """Closed loop: each session's next turn is sent after the previous response + think time.

    observer(t, fleet), if given, is called every `every_s` of simulated time (used for the animation).
    """
    workload = Workload(seed=cfg.seed, n_agents=cfg.n_agents)
    fleet = Fleet(cfg.fleet, cfg.policy, cfg.overload_threshold, cfg.seed, track_owner=observer is not None)
    next_tick = 0.0
    seq = itertools.count()
    events: list = []  # (time, seq, kind, session, replica, prompt)
    for sid, t in enumerate(workload.arrivals(cfg.rate, cfg.duration_s)):
        heapq.heappush(events, (t, next(seq), "arrive", workload.session(sid), None, None))

    while events:
        now, _, kind, s, replica, prompt = heapq.heappop(events)
        while observer is not None and next_tick <= now:
            observer(next_tick, fleet)
            next_tick += every_s
        if kind == "arrive":
            prompt = (tenant_salt(str(s.sid % cfg.tenants)) if cfg.isolate else "") + s.prompt()
            replica, first_token_at = fleet.admit(now, block_hashes(prompt), len(prompt) / CHARS_PER_TOKEN, s.agent)
            done_at = first_token_at + (cfg.n_predict - 1) * cfg.fleet.tpot_s
            heapq.heappush(events, (done_at, next(seq), "finish", s, replica, prompt))
        else:
            response = _words(random.Random(f"{cfg.seed}-resp-{s.sid}-{s.turn}"), cfg.n_predict)
            fleet.complete(replica, block_hashes(prompt + response), s.agent)
            s.add_response(response)
            if not s.done:
                heapq.heappush(events, (now + workload.think_time(s), next(seq), "arrive", s, None, None))

    flat = {k: v for k, v in asdict(cfg).items() if k != "fleet"}
    return {**flat, "n_replicas": cfg.fleet.n_replicas, **fleet.summary()}


# GPU-scale fleet for the Mooncake traces: an 8B-class GQA model (Llama-3-8B shapes) per H100.
H100_8B = FleetModel(
    prefill_tps=20_000,  # ~16 GFLOP/token at ~35% MFU of 990 TFLOPS bf16
    tpot_s=0.015,
    capacity_tokens=460_000,  # ~60 GB of HBM left for KV after weights and activations
    block_tokens=512,  # Mooncake's hash block size
    kv_bytes_per_token=131_072,  # 32 layers x 8 KV heads x 128 dim x 2 (K,V) x 2 bytes
    migrate_gbps=100,  # RDMA NIC
)


@dataclass(frozen=True)
class TraceSim:
    trace: str = "traces/toolagent_trace.jsonl"
    policy: str = "cache_aware"
    overload_threshold: int = 4
    time_scale: float = 1.0  # >1 replays the trace faster (more load)
    seed: int = 0
    fleet: FleetModel = H100_8B


def simulate_trace(cfg: TraceSim) -> dict:
    """Open loop: requests arrive at the trace's timestamps regardless of how fast we serve them."""
    fleet = Fleet(cfg.fleet, cfg.policy, cfg.overload_threshold, cfg.seed)
    finishes: list = []  # (time, seq, replica)
    seq = itertools.count()
    with open(cfg.trace) as f:
        for line in f:
            req = json.loads(line)
            now = req["timestamp"] / 1000 / cfg.time_scale
            while finishes and finishes[0][0] <= now:
                heapq.heappop(finishes)[2].in_flight -= 1
            replica, first_token_at = fleet.admit(now, req["hash_ids"], req["input_length"])
            done_at = first_token_at + (req["output_length"] - 1) * cfg.fleet.tpot_s
            heapq.heappush(finishes, (done_at, next(seq), replica))
    flat = {k: v for k, v in asdict(cfg).items() if k != "fleet"}
    return {**flat, "trace": Path(cfg.trace).stem, "n_replicas": cfg.fleet.n_replicas, **fleet.summary()}


def _write(rows: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sessions", help="synthetic sessions, sweep arrival rate")
    s.add_argument("--rates", default="1,2,4,6,8,10,12,14,16,18,20,24")
    s.add_argument("--replicas", type=int, default=16)
    s.add_argument("--agents", type=int, default=8)
    s.add_argument("--duration", type=float, default=300)
    s.add_argument("--out", default="results/sim/sweep.csv")
    i = sub.add_parser("isolation", help="cost of per-tenant cache isolation, sweep tenant count")
    i.add_argument("--tenants", default="1,2,4,8,16,32,64")
    i.add_argument("--rate", type=float, default=12.0)
    i.add_argument("--replicas", type=int, default=16)
    i.add_argument("--agents", type=int, default=8)
    i.add_argument("--duration", type=float, default=300)
    i.add_argument("--out", default="results/sim/isolation.csv")
    t = sub.add_parser("trace", help="Mooncake trace replay, sweep replica count")
    t.add_argument("--trace", default="traces/toolagent_trace.jsonl")
    t.add_argument("--replicas", default="2,3,4,6,8,12,16")
    t.add_argument("--time-scale", type=float, default=1.0)
    t.add_argument("--out", default=None)
    for sp in (s, i, t):
        sp.add_argument("--policies", default=",".join(POLICIES))
        sp.add_argument("--workers", type=int, default=6)
        sp.add_argument("--seeds", default="0,1,2", help="one run per seed; report.py takes the median")
    a = p.parse_args()

    if a.cmd == "sessions":
        fn = simulate
        cfgs = [SessionSim(policy=pol, rate=float(r), n_agents=a.agents, duration_s=a.duration,
                           fleet=FleetModel(n_replicas=a.replicas), seed=int(sd))
                for pol in a.policies.split(",") for r in a.rates.split(",") for sd in a.seeds.split(",")]
        out = Path(a.out)
    elif a.cmd == "isolation":
        fn = simulate
        cfgs = [SessionSim(policy=pol, rate=a.rate, n_agents=a.agents, duration_s=a.duration, tenants=int(n), isolate=iso,
                           fleet=FleetModel(n_replicas=a.replicas), seed=int(sd))
                for pol in a.policies.split(",") for iso in (False, True) for n in a.tenants.split(",")
                for sd in a.seeds.split(",")]
        out = Path(a.out)
    else:
        fn = simulate_trace
        cfgs = [TraceSim(trace=a.trace, policy=pol, time_scale=a.time_scale,
                         fleet=FleetModel(**{**asdict(H100_8B), "n_replicas": int(n)}), seed=int(sd))
                for pol in a.policies.split(",") for n in a.replicas.split(",") for sd in a.seeds.split(",")]
        out = Path(a.out or f"results/sim/trace_{Path(a.trace).stem}.csv")

    with ProcessPoolExecutor(a.workers) as pool:
        rows = list(pool.map(fn, cfgs))
    _write(rows, out)
    for r in rows:
        x = {"sessions": f"rate={r.get('rate')}", "isolation": f"tenants={r.get('tenants')} isolate={r.get('isolate')}"}.get(
            a.cmd, f"replicas={r['n_replicas']}")
        print(f"{r['policy']:>20} {x} seed={r['seed']} hit={r['hit_rate']:.2f} p50={r['ttft_p50']:.2f}s p99={r['ttft_p99']:.2f}s "
              f"imbalance={r['load_imbalance']:.2f} spills={r['spills']} migrations={r['migrations']}")


if __name__ == "__main__":
    main()
