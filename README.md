# kv-aware-router

A KV-cache-aware request router for LLM inference replicas, studied four ways:

1. **Live:** a streaming HTTP router in front of real llama.cpp replicas on a laptop
2. **At scale:** a discrete-event simulator, calibrated from the live run, that shares the router's policy code
3. **Real traffic:** replay of Mooncake's production traces (Kimi, FAST'25)
4. **Adversarially:** a prompt-cache timing side channel that cache-aware routing makes *worse*, plus the fix

![routing](results/routing.gif)

*Same simulated traffic, two routers. Round-robin smears every agent across every replica (each cache holds
every colour), so caches overflow and prefill queues grow. Cache-aware routing partitions the agents, so N
small caches behave like one big one.*

## Findings

| | Result |
|---|---|
| **Live, 3 llama.cpp replicas** | cache-aware routing cut prefill compute by **74%**, median TTFT by **34×** (7.5 s → 0.22 s) and p99 by **14×** |
| **Simulated, 16 replicas** | at a 5 s p99 SLO: ~3 sessions/s with load balancing, ~10 with cache-aware routing, ~12 with KV migration: **~4× capacity on the same GPUs** |
| **Real traffic (Mooncake)** | N caches only add up when the router keeps prefixes apart: hit rate **36% → 49%** (agent trace) and **6% → 24%** (conversation trace) at 16 replicas, while round-robin stays flat. Pure "sticky" routing **collapses**: every conversation shares a first block, so all traffic lands on one replica |
| **Move vs recompute** | shipping a 12k-token KV cache between replicas took **0.1–0.2 s** vs **7.9 s** to recompute it. Live, migrating on spill made spilled requests **3.3× faster** |
| **Security** | prompt-cache timing lets one tenant tell which document another tenant sent. Cache-aware routing raises attack accuracy from **30% to 100%** (it steers the probe to the victim's cache). Per-tenant cache salting brings it to chance, at a **~8-point hit-rate cost** with 64 tenants |

---

## Why this matters (first principles)

An LLM request has two phases:

| Phase | What it does | Bound by | Elastic? |
|---|---|---|---|
| **Prefill** | Reads the whole prompt, builds the KV cache, emits token 1 | compute (matrix × matrix) | **No**: a fixed tokens/s ceiling, so bursts queue and TTFT explodes |
| **Decode** | Emits one token at a time, re-reading the KV cache | memory bandwidth (matrix × vector) | Yes: continuous batching absorbs more requests |

The KV cache is the reusable output of prefill. On this repo's hardware a 1,500-token prompt took **1.455 s**
cold and **0.017 s** warm: an 85× difference.

Agentic traffic re-sends the whole conversation every turn, behind a long system prompt shared by every session
of that agent. Most of each prompt has been computed before, **but only on the replica that computed it**:
KV lives in one replica's GPU memory. The router therefore has two goals that pull against each other:

1. **Locality.** Send a request where its prefix is cached, to avoid redundant prefill.
2. **Balance.** Don't pile everything onto the warm replica, to avoid queueing.

> Analogy: a bank whose tellers each keep the folders of customers they've served. Round-robin sends you to
> whichever teller is next, and they start your paperwork from scratch. "Sticky" always sends you to *your*
> teller, even with 20 people in their line. Cache-aware: *your teller, unless their line is much longer*.
> KV migration: *if their line is long, a runner carries your folder to a free teller*.

## How it works

```
src/kvrouter/
  prefix_index.py   router-side guess of each replica's cache: vLLM-style chained block hashes + LRU
  policies.py       random, round_robin, least_load_p2c, sticky, cache_aware, cache_aware_migrate
  router.py         Starlette proxy over llama-server: SSE streaming, KV migration, tenant isolation, /events
  dashboard.html    live view of the fleet (served at /dashboard)
  workload.py       seeded agentic sessions: shared system prompts, growing multi-turn context
  bench.py          live benchmark: cold replicas per policy, identical sessions, llama.cpp's own cache_n
  sim.py            discrete-event simulator: synthetic sessions, Mooncake traces, tenant-isolation cost
  migrate_bench.py  move-vs-recompute microbenchmark (llama.cpp slot save/restore)
  sidechannel.py    prompt-cache timing attack, three router setups
  animate.py        the GIF above
  report.py         results/summary.md + charts
tests/              prefix matching, eviction invariants, policy decisions, tenant salt
```

**Hash chains instead of prompts.** Prompts are cut into 64-char blocks (~16 tokens, a PagedAttention block).
Block *k*'s id is `blake2b(id[k-1] + text[k])`, so one hash names the *entire* prefix up to that block. The router
stores no prompt text, and Mooncake's traces use the same idea, which is why they drop straight in.

**LRU that evicts leaves before roots.** `insert` touches chains tail-first, so a parent is always more recently
used than its children. Eviction trims conversations from the end and keeps shared system prompts. It also makes
the cached set *prefix-closed*, so the longest match is a **binary search**. A randomised test checks this
against a linear scan under heavy eviction.

**`cache_aware` = sticky until saturated** (as in SGLang's router and llm-d):

```
best  = replica with the longest cached prefix     least = replica with the fewest requests in flight
if match(best) == 0:                         -> least     (cold prompt: just balance)
if load(best) - load(least) >= threshold:    -> least     ("spill"; with migration, best's KV is copied over first)
else                                         -> best
```

**KV migration** (`cache_aware_migrate`). The router remembers which llama.cpp slot holds each conversation
(from `id_slot` in responses). On a spill it calls `POST /slots/{id}?action=save` on the warm replica,
`?action=restore` into an idle slot on the target, and pins the request there with `id_slot`. If any step
fails it simply recomputes. That's safe because llama.cpp checks the restored tokens itself.

**Power of two choices** for least-load avoids herding onto one cold replica; **optimistic indexing** records a
prompt as cached when routed, so a burst sharing a prefix follows the first request instead of scattering.

## 1. Live: 3 llama.cpp replicas on an M4 Pro

![live](results/live_bench.png)

Qwen2.5-1.5B-Instruct Q4_K_M, 4 slots per replica, 256 MiB host prompt cache per replica (small on purpose: eviction
pressure, like a full GPU). 4 agent types with 1,500-token system prompts; sessions arrive at 0.4/s for 120 s, each
with 4–8 turns and a 250-token tool result per turn. Every policy gets **cold replicas and byte-identical sessions**.
The hit rate is llama.cpp's own `cache_n / (cache_n + prompt_n)`, not the router's estimate.

| policy | cache hit | prefill tokens | TTFT p50 | TTFT p90 | TTFT p99 | time to drain |
|---|---|---|---|---|---|---|
| random | 61% | 287,300 | 2.21s | 6.45s | 11.27s | 166s |
| round_robin | 53% | 342,306 | 7.48s | 16.60s | 18.23s | 215s |
| least_load_p2c | 50% | 368,279 | 6.84s | 16.11s | 22.49s | 219s |
| sticky | 88% | 89,456 | 0.21s | 0.47s | 1.30s | 121s |
| **cache_aware** | **88%** | **89,935** | **0.22s** | **0.45s** | **1.31s** | **121s** |

- Prefill is the bottleneck, so removing 74% of it turns an overloaded system (still draining 95 s after the last
  session started) into one that keeps up.
- Least-load has the *worst* hit rate: spreading load also scatters conversations.
- sticky = cache_aware here: no replica got 4 requests ahead of another, so nothing ever spilled.

### What the spill threshold should be

| overload threshold | cache hit | TTFT p50 | TTFT p99 | spills |
|---|---|---|---|---|
| 1 | 75% | 0.62s | 4.69s | 64 |
| 2 | 85% | 0.25s | 2.58s | 11 |
| 4 | 88% | 0.22s | 1.27s | 0 |
| 8 | 88% | 0.22s | 1.24s | 0 |

Spilling eagerly throws locality away. A request that would have waited ~0.2 s for a warm slot instead recomputes
seconds of prefill. The threshold should be about "how much queueing is worse than recomputing," which depends on
prefix length and prefill speed, not a fixed count. That's what migration changes:

### Live: migrate vs recompute on spill (threshold 1, so spills are frequent)

| policy | cache hit | TTFT p90 | TTFT p99 | spills | migrated | spilled requests: hit | spilled requests: TTFT p50 |
|---|---|---|---|---|---|---|---|
| cache_aware | 78% | 1.89s | 3.78s | 47 | 0 | 48% | 1.38s |
| **cache_aware_migrate** | **84%** | **1.06s** | **2.73s** | 51 | 43 | **78%** | **0.42s** |

Each migration (save + restore of a few thousand tokens of KV, plus HTTP) took ~270 ms on average. Spilled
requests keep most of their cache and get their first token 3.3× sooner.

## 2. Move the KV cache, or recompute it?

![migration](results/migration.png)

Both costs are linear in prompt length *L*: `recompute = L / prefill_tps` and `transfer = L × kv_bytes_per_token / bandwidth`.
So **moving wins whenever `bandwidth > kv_bytes_per_token × prefill_tps`**, for any *L*, and by more at long
context, where attention's O(L²) term makes prefill superlinear (measured here: 3× the tokens took 3.9× as long).

| setup | KV per token | prefill rate | break-even bandwidth |
|---|---|---|---|
| Qwen2.5-1.5B, M4 Pro (measured) | 28 KB | ~1.5k tok/s | **0.36 Gb/s** |
| Llama-3-8B, 1× H100 (estimate) | 128 KB | ~20k tok/s | ~21 Gb/s |
| Llama-3-70B, 8× H100 (estimate) | 320 KB | ~20k tok/s | ~52 Gb/s |

On datacenter GPUs prefill is fast, so migration needs real interconnect: 100–400 Gb/s RDMA clears these, 10 GbE
doesn't. That is the economics behind PD disaggregation and Mooncake's KV store. Grouped-query attention, MLA and
FP8 KV all shrink `kv_bytes_per_token`, which lowers the bar.

## 3. At scale: simulated 16 replicas

![sim](results/sim_sweep.png)

`sim.py` reuses `policies.py` and `prefix_index.py`. Prefill is one FIFO server per replica at 1,050 tok/s and
decode overlaps freely at 8 ms/token (both measured live). Migration moves KV at 10 Gb/s.

| sessions/s | round_robin p99 | least_load_p2c p99 | sticky p99 | cache_aware p99 | **cache_aware_migrate p99** |
|---|---|---|---|---|---|
| 1 | 3.2s | 3.5s | 1.1s | 0.8s | **0.7s** |
| 3 | 5.9s | 4.6s | 4.4s | 1.1s | **0.7s** |
| 4 | 36.5s | 18.2s | 36.0s | 0.8s | **0.7s** |
| 6 | 72.6s | 51.5s | 9.9s | 1.7s | **0.7s** |
| 10 | 137s | 116s | 57.0s | 4.8s | **1.2s** |
| 12 | 168s | 147s | 78.6s | 12.6s | **3.4s** |

- **Capacity at a 5 s p99 SLO:** ~3 sessions/s with load balancing, ~10 cache-aware, ~12 with migration (~4×).
- **Sticky is fragile:** ~90% hit rate like cache_aware, but its p99 jumps around (9 s → 4 s → 36 s → 5 s) depending
  on which hot agent types happen to share a replica.
- **cache_aware adapts on its own:** imbalance falls from 6.0 at low load to 1.0 at high load while the hit rate
  holds at ~89%. When idle it behaves like sticky; when busy, like least-load.

## 4. Real traffic: Mooncake production traces

![mooncake](results/mooncake.png)

[Mooncake's FAST'25 traces](https://github.com/kvcache-ai/Mooncake/tree/main/FAST25-release) are one hour of Kimi
traffic: 23.6k tool/agent and 12k conversation requests with arrival times, lengths and 512-token prefix block
hashes. Replayed open-loop on a simulated fleet of H100s serving an 8B GQA model (estimates: 20k tok/s prefill,
460k tokens of KV per GPU, 100 Gb/s migration).

- **The ceiling is low.** Even one infinite cache could reuse only 57% (agent) / 37% (conversation) of input tokens.
- **Round-robin stays flat** (36% / 6%) as you add GPUs, because every replica caches the same hot blocks.
  **Cache-aware climbs** (49% / 24% at 16 replicas) because each replica holds a different slice: aggregate cache
  capacity grows with N only if the router partitions prefixes.
- **Sticky collapses.** 100% of conversation requests start with the same block (a shared system prompt), so
  "always follow the cache" sends all traffic to one replica: p99 TTFT > 40 minutes. The overload threshold isn't
  a tuning nicety; it's what makes cache-aware routing safe on real traffic.
- **At 4× traffic** the compute savings become latency: p90 TTFT at 16 replicas is 1.42 s for cache-aware vs
  2.13 s for round-robin, roughly a third fewer GPUs for the same p90.
- Migration barely matters here: at this load cache-aware rarely spills.

## 5. Security: prompt caching is a timing side channel

![sidechannel](results/sidechannel.png)

A cache hit returns the first token ~20× sooner, and the cache is shared across tenants. So an attacker can ask
"is this prompt cached?" just by timing requests (Gu et al., *Auditing Prompt Caching in Language Model APIs*, 2025).

Experiment (live, 20 trials): a victim sends one of 8 confidential memos. The attacker sends each of the 8
candidates, times the first token, and guesses the fastest. Fresh memos every trial.

| setup | attacker names the victim's memo | victim's memo probe TTFT | other probes TTFT |
|---|---|---|---|
| round_robin | 30% (6/20) | 283 ms | 283 ms |
| **cache_aware** | **100% (20/20)** | **14 ms** | 282 ms |
| cache_aware + tenant isolation | 0% (0/20), i.e. chance | 300 ms | 294 ms |

- **Cache-aware routing amplifies the attack.** With round-robin the probe only hits if it happens to land on the
  victim's replica (~1/3). A cache-aware router *steers* it there: the router itself is the oracle.
- **Defence: per-tenant salt** (`--isolate-tenants`). The router prepends a tenant-specific tag, so different
  tenants never share a prefix. (llama.cpp has no `cache_salt`; vLLM mixes the salt into the block hash instead.)
- **The cost:** tenants can no longer share system prompts. Simulated at 4 sessions/s on 16 replicas:

| tenants | shared cache: hit | isolated: hit | isolated: TTFT p99 |
|---|---|---|---|
| 1 | 90% | 90% | 1.20s |
| 8 | 90% | 89% | 1.93s |
| 64 | 90% | 82% | 2.39s |

  (Shared-cache p99 is 0.80 s throughout.) At 64 tenants, 8 agents × 64 tenants × 1,500-token system prompts no
  longer fit in the fleet's cache.

## Live dashboard

![dashboard](results/dashboard.png)

`GET /dashboard` on the router: requests flying to replicas (coloured by how much prefix they reused, spills and
migrations highlighted), in-flight load, the router's view of each cache, and rolling hit rate and TTFT.

## Lessons from building it

- **Run benchmarks on AC power.** The first live run happened on battery: one short prefill was just as fast, but
  under sustained load the GPU was ~2.5× slower per token. Same ordering, much worse absolute numbers
  (round_robin p99 52 s vs cache_aware 17 s); that data is in `results/bench_battery/`.
- **Saturated queues are chaotic.** Changing `now + (x − now)` to `x` (a last-bit float difference) moved simulated
  p99s for *overloaded* policies by ±10%. Below saturation results were identical. Trust trends, not the third
  digit of an overloaded p99.
- **Long-lived SSE streams block graceful shutdown.** An open dashboard tab kept uvicorn from exiting, which hung
  the benchmark. Fixed with `timeout_graceful_shutdown`.

## Limitations

- **The router's cache view is a guess** (characters, not tokens; it never sees engine evictions). Production
  routers (llm-d, NVIDIA Dynamo, vLLM's router in `kv-aware` mode) subscribe to engine KV events instead.
- **Live replicas share one GPU**, so hot-spotting shows up as slot queueing rather than a starved GPU. The
  simulator models separate GPUs.
- **The load signal is the in-flight request count;** outstanding prefill tokens would be better.
- **The simulator is idealised:** FIFO prefill, no chunked prefill, no batching slowdown in decode, perfect cache
  knowledge, one seed per point. The datacenter numbers in sections 2 and 4 are estimates, not measurements.
- **The live experiments use one seed and 20 side-channel trials.**

## Next steps

- [ ] Cost-based routing: pick the replica minimising (queued prefill + uncached prefill + migration) time, with no threshold
- [ ] Feed real KV events or `/slots` data back into the index instead of guessing
- [ ] Prefill/decode disaggregation in the simulator
- [ ] A Rust router, and `sgl-router` / vllm-router as baselines in the same benchmark
- [ ] Replica join/leave: don't flood a new cold replica with uncached prefill

## Run it

Requires [uv](https://docs.astral.sh/uv/) and a [llama.cpp release](https://github.com/ggml-org/llama.cpp/releases)
(`llama-server` on `PATH`, or `LLAMA_SERVER=/path/to/llama-server`). Use AC power for live runs.

```bash
uv sync && uv run pytest
uv run kvrouter-bench --duration 120 --rate 0.4             # live, all policies (~25 min)
uv run kvrouter-bench --policies cache_aware,cache_aware_migrate --overload-threshold 1 --out results/bench_migrate
uv run kvrouter-migrate-bench                               # move vs recompute (~3 min)
uv run kvrouter-sidechannel                                 # timing attack (~6 min)
uv run kvrouter-sim sessions                                # simulator sweeps (seconds)
uv run kvrouter-sim isolation --policies cache_aware
./scripts/download_traces.sh && uv run kvrouter-sim trace --trace traces/toolagent_trace.jsonl
uv run kvrouter-sim trace --trace traces/toolagent_trace.jsonl --time-scale 4 --replicas 8,12,16,24,32 --out results/sim/trace_toolagent_trace_4x.csv
uv run python -m kvrouter.animate                           # results/routing.gif
uv run kvrouter-report                                      # results/summary.md + charts
```

Router by hand, with the dashboard:

```bash
llama-server -hf Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M --port 8101 -np 4 --slot-save-path /tmp/kv &
llama-server -hf Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M --port 8102 -np 4 --slot-save-path /tmp/kv &
uv run kvrouter --backends http://127.0.0.1:8101,http://127.0.0.1:8102 --policy cache_aware_migrate --slot-dir /tmp/kv
open http://127.0.0.1:8100/dashboard
curl -N localhost:8100/completion -d '{"prompt":"Hello","n_predict":16,"stream":true,"tenant":"alice"}'
```

## References

- Eric Zhang, [Inference Routing](https://ss.ekzhang.com/p/inference-routing)
- Qin et al., [Mooncake: A KVCache-centric Disaggregated Architecture for LLM Serving](https://github.com/kvcache-ai/Mooncake) (FAST'25), source of the traces (Apache-2.0)
- Gu et al., [Auditing Prompt Caching in Language Model APIs](https://arxiv.org/abs/2502.07776)
- llm-d, [Sticky until saturated: token-aware routing](https://llm-d.ai/blog/sticky-until-saturated-token-aware-routing)
- [SGLang router policies](https://docs.sglang.io/docs/advanced_features/dp_dpa_router_guide#load-balancing-policies) · [vLLM router](https://github.com/vllm-project/router) · [NVIDIA Dynamo](https://github.com/ai-dynamo/dynamo)
- Kwon et al., [PagedAttention / vLLM](https://arxiv.org/abs/2309.06180)
- Zhong et al., [DistServe](https://www.usenix.org/system/files/osdi24-zhong-yinmin.pdf): prefill/decode disaggregation
- Mitzenmacher, [The Power of Two Choices in Randomized Load Balancing](https://www.eecs.harvard.edu/~michaelm/postscripts/handbook2001.pdf)
