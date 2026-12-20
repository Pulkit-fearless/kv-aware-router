"""Is it cheaper to move a KV cache or to recompute it?

Measures, on real llama-server replicas and across prompt lengths:
- recompute: cold prefill time on replica A
- migrate:   save A's slot to disk + restore it into a slot on replica B (llama.cpp slot save/restore)
and checks that B then really reuses the restored KV (cache_n ~= prompt length).

First principles: both costs are linear in prompt length L:
    recompute = L / prefill_tps
    transfer  = L * kv_bytes_per_token / bandwidth
so moving wins iff  bandwidth > kv_bytes_per_token * prefill_tps, independent of L
(until attention's O(L^2) term makes long prefills even more expensive).
"""

from __future__ import annotations

import argparse
import csv
import random
import tempfile
import time
from pathlib import Path

import httpx
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .bench import start_replicas, stop  # noqa: E402
from .workload import _WORDS  # noqa: E402

NETWORKS_GBPS = {"10 GbE": 10, "100 Gb RDMA": 100, "400 Gb RDMA": 400}


def _post(client: httpx.Client, url: str, body: dict) -> tuple[dict, float]:
    t = time.perf_counter()
    r = client.post(url, json=body)
    r.raise_for_status()
    return r.json(), (time.perf_counter() - t) * 1000


def measure(lengths: list[int], reps: int, out_dir: Path) -> list[dict]:
    rows = []
    with tempfile.TemporaryDirectory() as slot_dir:
        # --cache-ram 0: no host-side prompt cache, so a "cold" prefill is genuinely cold.
        procs = start_replicas(2, 8201, slots=2, ctx=2 * (max(lengths) + 512), cache_ram_mib=0, log_dir=out_dir,
                               extra_args=("--slot-save-path", slot_dir))
        a, b = "http://127.0.0.1:8201", "http://127.0.0.1:8202"
        try:
            with httpx.Client(timeout=None) as c:
                for n in lengths:
                    for rep in range(reps):
                        rng = random.Random(f"{n}-{rep}")
                        prompt = " ".join(rng.choice(_WORDS) for _ in range(n))
                        cold, _ = _post(c, f"{a}/completion", {"prompt": prompt, "n_predict": 1, "id_slot": 0, "cache_prompt": True})
                        saved, _ = _post(c, f"{a}/slots/0?action=save", {"filename": "kv.bin"})
                        restored, _ = _post(c, f"{b}/slots/1?action=restore", {"filename": "kv.bin"})
                        warm, _ = _post(c, f"{b}/completion", {"prompt": prompt, "n_predict": 1, "id_slot": 1, "cache_prompt": True})
                        rows.append({
                            "words": n,
                            "tokens": cold["timings"]["prompt_n"],
                            "recompute_ms": cold["timings"]["prompt_ms"],
                            "save_ms": saved["timings"]["save_ms"],
                            "restore_ms": restored["timings"]["restore_ms"],
                            "kv_bytes": saved["n_written"],
                            "reused_on_b": warm["timings"]["cache_n"],
                            "residual_prefill_ms": warm["timings"]["prompt_ms"],
                        })
                        print(rows[-1], flush=True)
        finally:
            stop(procs)
    return rows


def plot(rows: list[dict], out: Path) -> None:
    by_n: dict[int, list[dict]] = {}
    for r in rows:
        by_n.setdefault(int(r["words"]), []).append(r)

    def med(n, f):
        xs = sorted(f(r) for r in by_n[n])
        return xs[len(xs) // 2]

    words = sorted(by_n)
    ns = [med(w, lambda r: int(r["tokens"])) for w in words]

    fig, ax = plt.subplots(figsize=(9, 5.5))
    ax.plot(ns, [med(w, lambda r: float(r["recompute_ms"])) for w in words], "o-", lw=2.5, color="#e53935", label="recompute (measured prefill)")
    ax.plot(ns, [med(w, lambda r: float(r["save_ms"]) + float(r["restore_ms"])) for w in words], "o-", lw=2.5, color="#43a047",
            label="migrate: save + restore, same host (measured)")
    for (name, gbps), style in zip(NETWORKS_GBPS.items(), [":", "--", "-."]):
        ax.plot(ns, [med(w, lambda r: float(r["kv_bytes"])) * 8 / (gbps * 1e9) * 1000 for w in words], style, color="#1e88e5",
                label=f"migrate over {name} (bytes / bandwidth)")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("prompt tokens")
    ax.set_ylabel("ms to make the prefix available on replica B (log)")
    bpt = med(words[-1], lambda r: float(r["kv_bytes"])) / ns[-1]
    tps = ns[-1] / med(words[-1], lambda r: float(r["recompute_ms"])) * 1000
    ax.set_title(f"Move the KV cache or recompute it?  ({bpt / 1024:.0f} KB/token, prefill {tps:,.0f} tok/s)\n"
                 f"moving wins iff bandwidth > {bpt * tps * 8 / 1e9:.2f} Gb/s on this setup")
    ax.legend(fontsize=9)
    ax.grid(alpha=0.3, which="both")
    fig.tight_layout()
    fig.savefig(out, dpi=130)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--lengths", default="256,512,1024,2048,4096,8192,12288")
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--out", default="results/migration")
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = measure([int(x) for x in a.lengths.split(",")], a.reps, out)
    with open(out / "transfer_vs_recompute.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    plot(rows, Path("results") / "migration.png")


if __name__ == "__main__":
    main()
