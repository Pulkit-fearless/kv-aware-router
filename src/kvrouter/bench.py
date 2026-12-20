"""End-to-end benchmark: real llama-server replicas + router + replayed agentic sessions.

For every policy: start fresh replicas (cold caches, so every policy starts equal), start the
router, replay the *same* seeded sessions, and record per-request TTFT plus llama.cpp's own
cache accounting (`cache_n` = prompt tokens reused from KV cache, `prompt_n` = tokens prefilled).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from .policies import POLICIES
from .prefix_index import BLOCK_CHARS
from .workload import CHARS_PER_TOKEN, Workload

MODEL = "Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M"
# Qwen2.5-1.5B: 28 layers x 2 (K,V) x 2 KV heads (GQA) x 128 head_dim x 2 bytes (fp16)
KV_BYTES_PER_TOKEN = 28 * 2 * 2 * 128 * 2


def _wait_healthy(url: str, timeout_s: float = 300) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            if httpx.get(f"{url}/health", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise TimeoutError(f"{url} not healthy after {timeout_s}s")


def start_replicas(n: int, base_port: int, slots: int, ctx: int, cache_ram_mib: int, log_dir: Path,
                   extra_args: tuple[str, ...] = (), tag: str = "") -> list[subprocess.Popen]:
    """Start n llama-server replicas and wait until all are healthy; on failure, stop the ones started."""
    server = os.environ.get("LLAMA_SERVER") or shutil.which("llama-server")
    if not server:
        sys.exit("llama-server not found: put llama.cpp on PATH or set LLAMA_SERVER")
    procs: list[subprocess.Popen] = []
    try:
        for i in range(n):
            cmd = [server, "-hf", MODEL, "--port", str(base_port + i), "-np", str(slots), "-c", str(ctx),
                   "--cache-ram", str(cache_ram_mib), "--no-webui", *extra_args]
            with open(log_dir / f"{tag}{'-' if tag else ''}replica{i}.log", "w") as log:  # the child keeps its own fd
                procs.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT))
            if i == 0:  # let the first replica download the model, so the others don't race on the same file
                _wait_healthy(f"http://127.0.0.1:{base_port}")
        for i in range(1, n):
            _wait_healthy(f"http://127.0.0.1:{base_port + i}")
    except BaseException:
        stop(procs)
        raise
    return procs


def stop(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        p.terminate()
    for p in procs:
        try:
            p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


async def run_load(router_url: str, workload: Workload, rate: float, duration_s: float, n_predict: int) -> list[dict]:
    results: list[dict] = []
    arrivals = workload.arrivals(rate, duration_s)
    start = time.perf_counter()

    async with httpx.AsyncClient(timeout=None) as client:

        async def run_session(sid: int, t0: float) -> None:
            await asyncio.sleep(max(0.0, t0 - (time.perf_counter() - start)))
            s = workload.session(sid)
            while not s.done:
                t_send = time.perf_counter()
                ttft, text, timings = None, [], {}
                body = {"prompt": s.prompt(), "n_predict": n_predict, "stream": True, "cache_prompt": True, "temperature": 0}
                async with client.stream("POST", f"{router_url}/completion", json=body) as resp:
                    if resp.status_code != 200:  # fail loudly: a silently missing request would skew every metric
                        raise RuntimeError(f"session {sid} turn {s.turn}: HTTP {resp.status_code} {(await resp.aread())[:200]!r}")
                    replica = resp.headers.get("x-replica")
                    migrated = resp.headers.get("x-migrated") == "1"
                    spilled = resp.headers.get("x-spilled") == "1"
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        if ttft is None:
                            ttft = time.perf_counter() - t_send
                        d = json.loads(line[5:])
                        text.append(d.get("content") or "")
                        if d.get("stop"):
                            timings = d.get("timings", {})
                if ttft is None or not timings:
                    raise RuntimeError(f"session {sid} turn {s.turn}: stream ended without a final chunk")
                results.append({
                    "sid": sid, "agent": s.agent, "turn": s.turn, "replica": replica, "spilled": spilled, "migrated": migrated,
                    "t_send": t_send - start, "ttft": ttft, "e2e": time.perf_counter() - t_send,
                    "cache_n": timings.get("cache_n", 0), "prompt_n": timings.get("prompt_n", 0),
                    "prompt_ms": timings.get("prompt_ms", 0.0),
                })
                s.add_response("".join(text))
                if not s.done:
                    await asyncio.sleep(workload.think_time(s))

        await asyncio.gather(*(run_session(i, t) for i, t in enumerate(arrivals)))
    return results


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--policies", default=",".join(POLICIES))
    p.add_argument("--replicas", type=int, default=3)
    p.add_argument("--slots", type=int, default=4, help="concurrent sequences per replica (-np)")
    p.add_argument("--ctx", type=int, default=32768, help="total KV slots per replica, in tokens (-c)")
    p.add_argument("--cache-ram", type=int, default=256, help="host prompt-cache MiB per replica")
    p.add_argument("--rate", type=float, default=0.4, help="new sessions per second")
    p.add_argument("--duration", type=float, default=120, help="seconds during which sessions start")
    p.add_argument("--n-predict", type=int, default=32)
    p.add_argument("--overload-threshold", type=int, default=4)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default="results/bench")
    a = p.parse_args()

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    workload = Workload(seed=a.seed)
    capacity_tokens = a.ctx + a.cache_ram * 2**20 // KV_BYTES_PER_TOKEN
    capacity_blocks = int(capacity_tokens * CHARS_PER_TOKEN / BLOCK_CHARS)
    base_port, router_port = 8101, 8100
    backends = ",".join(f"http://127.0.0.1:{base_port + i}" for i in range(a.replicas))

    for policy in a.policies.split(","):
        print(f"== {policy}: starting {a.replicas} cold replicas", flush=True)
        slot_dir = tempfile.mkdtemp(prefix="kvslots-")  # shared by all replicas: KV migration goes through it
        replicas = start_replicas(a.replicas, base_port, a.slots, a.ctx, a.cache_ram, out, ("--slot-save-path", slot_dir), tag=policy)
        router = subprocess.Popen([sys.executable, "-m", "kvrouter.router", "--backends", backends, "--policy", policy,
                                   "--port", str(router_port), "--capacity-blocks", str(capacity_blocks),
                                   "--overload-threshold", str(a.overload_threshold), "--slot-dir", slot_dir])
        try:
            router_url = f"http://127.0.0.1:{router_port}"
            _wait_healthy(router_url)
            results = asyncio.run(run_load(router_url, workload, a.rate, a.duration, a.n_predict))
            stats = httpx.get(f"{router_url}/stats").json()
        finally:
            router.terminate()
            try:
                router.wait(timeout=15)
            except subprocess.TimeoutExpired:
                router.kill()
            stop(replicas)
        with open(out / f"{policy}.jsonl", "w") as f:
            for r in results:
                f.write(json.dumps(r) + "\n")
        (out / f"{policy}.stats.json").write_text(json.dumps(stats, indent=2))
        shutil.rmtree(slot_dir, ignore_errors=True)
        print(f"   {len(results)} requests, spills={stats['spills']}, migrations={stats['migrations']}", flush=True)

    (out / "config.json").write_text(json.dumps({**vars(a), "model": MODEL, "capacity_blocks": capacity_blocks}, indent=2))


if __name__ == "__main__":
    main()
