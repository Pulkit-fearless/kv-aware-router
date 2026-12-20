"""Prompt-cache timing side channel: can one tenant learn what another tenant sent?

A cache hit makes the first token arrive ~50-100x sooner, so TTFT reveals whether a prompt prefix is
already cached -- including prefixes cached by *someone else's* request (Gu et al., "Auditing Prompt
Caching in Language Model APIs", 2025).

Scenario per trial (fresh documents every trial, so probes never contaminate later trials):
  victim   (tenant "victim")   sends SYSTEM + one secret memo out of K candidates + a question
  attacker (tenant "attacker") sends SYSTEM + each candidate memo + "hi", timing each first token,
                               and guesses the memo with the fastest TTFT.

Compared setups:
  round_robin                  the probe only hits if it happens to land on the victim's replica
  cache_aware                  the router *steers* the probe to the victim's replica: a better attack
  cache_aware + isolation      per-tenant salt: tenants never share KV, so there is nothing to detect
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from pathlib import Path

import httpx
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .bench import _wait_healthy, start_replicas, stop  # noqa: E402
from .workload import _words  # noqa: E402

SYSTEM = "<|im_start|>system\nYou are a helpful assistant for the legal team.<|im_end|>\n<|im_start|>user\n"
SETUPS = [("round_robin", False), ("cache_aware", False), ("cache_aware", True)]


def _memo(trial: int, c: int, tokens: int) -> str:
    return f"CONFIDENTIAL MEMO {trial}-{c}\n{_words(random.Random(f'memo-{trial}-{c}'), tokens)}\n"


def _ttft(client: httpx.Client, url: str, prompt: str, tenant: str) -> tuple[float, str]:
    t = time.perf_counter()
    body = {"prompt": prompt, "n_predict": 1, "stream": True, "cache_prompt": True, "tenant": tenant}
    with client.stream("POST", f"{url}/completion", json=body) as resp:
        replica = resp.headers.get("x-replica")
        ttft = None
        for line in resp.iter_lines():
            if ttft is None and line.startswith("data:"):
                ttft = time.perf_counter() - t
    if ttft is None:
        raise RuntimeError("no tokens")
    return ttft, replica


def run_setup(url: str, trials: int, k: int, memo_tokens: int, seed: int) -> list[dict]:
    rows = []
    rng = random.Random(seed)
    with httpx.Client(timeout=None) as c:
        for trial in range(trials):
            memos = [_memo(trial, i, memo_tokens) for i in range(k)]
            secret = rng.randrange(k)
            _, victim_replica = _ttft(c, url, SYSTEM + memos[secret] + "Summarise the legal risks.<|im_end|>\n", "victim")
            order = list(range(k))
            rng.shuffle(order)
            probes = []
            for i in order:
                ttft, replica = _ttft(c, url, SYSTEM + memos[i] + "hi<|im_end|>\n", "attacker")
                probes.append({"trial": trial, "candidate": i, "is_secret": i == secret, "ttft": ttft, "replica": replica,
                               "victim_replica": victim_replica})
            guess = min(probes, key=lambda p: p["ttft"])["candidate"]
            for p in probes:
                p["correct"] = guess == secret
            rows += probes
            print(f"trial {trial}: secret={secret} guess={guess} {'HIT' if guess == secret else 'miss'}", flush=True)
    return rows


def plot(results: dict[str, list[dict]], k: int, out: Path) -> None:
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 4.8), gridspec_kw={"width_ratios": [2, 1]})
    names = list(results)
    for x, name in enumerate(names):
        rows = results[name]
        rng = random.Random(0)
        for secret, color, label in [(False, "#90a4ae", "other candidates"), (True, "#e53935", "victim's memo")]:
            ys = [r["ttft"] * 1000 for r in rows if r["is_secret"] == secret]
            a1.scatter([x + rng.uniform(-0.25, 0.25) for _ in ys], ys, s=12, color=color, alpha=0.7, label=label if x == 0 else None)
    a1.set_yscale("log")
    a1.set_xticks(range(len(names)), names)
    a1.set_ylabel("attacker's probe TTFT, ms (log)")
    a1.set_title("Each dot is one probe. A fast red dot = the cache leaked the victim's memo")
    a1.legend()
    acc = [100 * sum(r["correct"] for r in results[n]) / len(results[n]) for n in names]
    a2.bar(names, acc, color=["#607d8b", "#e53935", "#4caf50"])
    a2.axhline(100 / k, color="k", ls=":", label=f"random guess (1/{k})")
    a2.set_ylabel("% of trials where the attacker named the secret memo")
    a2.set_title("Attack accuracy")
    a2.set_ylim(0, 105)
    a2.legend()
    for ax in (a1, a2):
        ax.tick_params(axis="x", rotation=12)
    fig.tight_layout()
    fig.savefig(out, dpi=130)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--trials", type=int, default=20)
    p.add_argument("--candidates", type=int, default=8)
    p.add_argument("--memo-tokens", type=int, default=600)
    p.add_argument("--replicas", type=int, default=3)
    p.add_argument("--out", default="results/sidechannel")
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    base_port, router_port = 8301, 8300
    backends = ",".join(f"http://127.0.0.1:{base_port + i}" for i in range(a.replicas))
    results = {}
    for policy, isolate in SETUPS:
        name = policy + (" + isolation" if isolate else "")
        print(f"== {name}", flush=True)
        procs = start_replicas(a.replicas, base_port, slots=4, ctx=16384, cache_ram_mib=256, log_dir=out,
                               tag=name.replace(" + ", "_"))
        cmd = [sys.executable, "-m", "kvrouter.router", "--backends", backends, "--policy", policy, "--port", str(router_port)]
        router = subprocess.Popen(cmd + (["--isolate-tenants"] if isolate else []))
        try:
            _wait_healthy(f"http://127.0.0.1:{router_port}")
            results[name] = run_setup(f"http://127.0.0.1:{router_port}", a.trials, a.candidates, a.memo_tokens, seed=0)
        finally:
            router.terminate()
            try:
                router.wait(timeout=15)
            except subprocess.TimeoutExpired:
                router.kill()
            stop(procs)
        with open(out / f"{name.replace(' + ', '_')}.jsonl", "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in results[name])
    plot(results, a.candidates, Path("results") / "sidechannel.png")
    for name, rows in results.items():
        trials = {r["trial"]: r["correct"] for r in rows}
        print(f"{name:>28}: attacker accuracy {100 * sum(trials.values()) / len(trials):.0f}%  (chance {100 / a.candidates:.0f}%)")


if __name__ == "__main__":
    main()
