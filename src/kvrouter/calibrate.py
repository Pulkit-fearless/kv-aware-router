"""Measure the constants the simulator and docs rely on, on one uncontended llama-server replica.

Writes results/calibration.json with medians over several fresh prompts:
- chars_per_token:     workload text length / llama.cpp /tokenize count
- cold_prefill_tps:    a whole turn-0 agent prompt (~1.7k tokens), nothing cached
- incr_prefill_tps:    a later turn: long cached prefix, only the new tool result is prefilled
- tpot_ms:             decode time per output token
- ttft_cold_ms / ttft_warm_ms: the same 1.5k-token prompt sent twice
The simulator models one GPU per replica, so it uses these single-replica numbers; the live benchmark
runs 3 replicas on one GPU and is slower per replica (see report.py's contended prefill rate).
"""

from __future__ import annotations

import json
import statistics
import tempfile
import time
from pathlib import Path

import httpx

from .bench import start_replicas, stop
from .workload import Workload

URL = "http://127.0.0.1:8401"


def _complete(c: httpx.Client, prompt: str, n_predict: int, slot: int) -> tuple[dict, float]:
    t = time.perf_counter()
    first = None
    final: dict = {}
    body = {"prompt": prompt, "n_predict": n_predict, "stream": True, "cache_prompt": True, "temperature": 0, "id_slot": slot}
    with c.stream("POST", f"{URL}/completion", json=body) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line.startswith("data:"):
                first = first or time.perf_counter() - t
                d = json.loads(line[5:])
                if d.get("stop"):
                    final = d
    return final["timings"], first * 1000


def main() -> None:
    out = Path("results")
    w = Workload(seed=12345)  # different seed from the benchmark: fresh, uncached text
    med = statistics.median
    with tempfile.TemporaryDirectory() as logs:
        procs = start_replicas(1, 8401, slots=4, ctx=32768, cache_ram_mib=256, log_dir=Path(logs))
        try:
            with httpx.Client(timeout=None) as c:
                ratios, cold, incr, tpot, ttft_cold, ttft_warm = [], [], [], [], [], []
                for i in range(6):
                    s = w.session(1000 + i)
                    prompt = f"[calibration {i}]\n" + s.prompt()  # unique first block: guaranteed cold
                    n_tok = len(c.post(f"{URL}/tokenize", json={"content": prompt}).json()["tokens"])
                    ratios.append(len(prompt) / n_tok)
                    t, ms = _complete(c, prompt, 64, slot=0)
                    cold.append(t["prompt_n"] / t["prompt_ms"] * 1000)
                    tpot.append(t["predicted_ms"] / t["predicted_n"])
                    ttft_cold.append(ms)
                    _, ms = _complete(c, prompt, 1, slot=0)
                    ttft_warm.append(ms)
                    s.add_response("ok, calling the next tool")
                    t, _ = _complete(c, f"[calibration {i}]\n" + s.prompt(), 1, slot=0)
                    incr.append(t["prompt_n"] / t["prompt_ms"] * 1000)
        finally:
            stop(procs)
    result = {
        "model": "Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M",
        "chars_per_token": round(med(ratios), 2),
        "cold_prefill_tps": round(med(cold)),
        "incr_prefill_tps": round(med(incr)),
        "tpot_ms": round(med(tpot), 2),
        "ttft_cold_ms": round(med(ttft_cold)),
        "ttft_warm_ms": round(med(ttft_warm), 1),
        "samples": len(cold),
    }
    (out / "calibration.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
