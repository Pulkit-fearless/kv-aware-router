# kv-aware-router

A KV-cache-aware request router for LLM inference replicas, benchmarked live against
real llama.cpp servers on a laptop and in a calibrated simulator at 16 replicas.

**Headline:** routing requests to the replica that already holds their prefix cut prefill
compute by **56%** and p99 time-to-first-token by **~3x** live, and in simulation sustained
**~3x more traffic** than load-balancing policies at the same p99 latency SLO, on identical hardware.

![live](results/live_bench.png)
![sim](results/sim_sweep.png)

---

## Why this matters (first principles)

An LLM request has two phases:

| Phase | What it does | Bound by | Elastic? |
|---|---|---|---|
| **Prefill** | Reads the whole prompt, builds the KV cache, emits token 1 | compute (matrix x matrix) | **No**: a fixed tokens/s ceiling, bursts queue up and TTFT explodes |
| **Decode** | Emits one token at a time, re-reading the KV cache | memory bandwidth (matrix x vector) | Yes: continuous batching absorbs more requests |

The KV cache is the reusable output of prefill. If a replica already has the KV for the first
N tokens of a prompt, it skips them. On this repo's hardware a 1,500-token prompt took
**1.455 s** cold and **0.017 s** warm: an 85x difference from the cache alone.

Modern traffic is *agentic*: every tool call re-sends the whole conversation so far, plus the same
long system prompt shared by every session of that agent. Typically 90%+ of each prompt is a prefix
the fleet has already computed, **but only on the replica that computed it**. KV lives in one
replica's GPU memory.

So the router has two goals that pull against each other:

1. **Locality.** Send a request where its prefix is cached, to avoid redundant prefill.
2. **Balance.** Don't pile everything onto the warm replica, to avoid queueing.

> Analogy: a bank with several tellers, where each teller keeps the folders of customers they've
> already served. Round-robin sends you to whichever teller is next, and they start your paperwork
> from scratch. "Sticky" always sends you to *your* teller, even when 20 people are queued there
> and the next desk is empty. The right answer is *your teller, unless their line is much longer*.

Classical load balancers (random, round-robin, least-load) only optimise (2). That throws away the
cache, and with it effective prefill capacity: every cache miss is compute spent twice.

## What's here

```
src/kvrouter/
  prefix_index.py  router-side guess of each replica's cache: vLLM-style chained block hashes + LRU
  policies.py      random, round_robin, least_load_p2c, sticky, cache_aware ("sticky until saturated")
  router.py        Starlette HTTP proxy in front of llama-server replicas (SSE streaming pass-through)
  workload.py      seeded agentic sessions: shared system prompts, growing multi-turn context
  bench.py         live benchmark: cold replicas per policy, same sessions, records TTFT + llama.cpp cache_n
  sim.py           discrete-event simulator reusing the same policy code, calibrated from the live run
  report.py        tables + charts
tests/             prefix matching, LRU eviction invariants, policy decisions
```

### Design decisions

**Hash chains instead of storing prompts.** Each prompt is cut into 64-char blocks (about 16 tokens,
a PagedAttention block). Block *k*'s id is `blake2b(id[k-1] + text[k])`, so one hash identifies the
*entire* prefix up to that block. The router stores no prompt text (zero-data-retention friendly),
and prefix matching becomes a set lookup.

**LRU that evicts leaves before roots.** `insert` touches a chain tail-first, so a parent block is
always more recent than its children. Two consequences:
- Eviction trims conversations from the tail, keeping shared system prompts hot.
  (Evicting a root would orphan everything under it.)
- The cached set is *prefix-closed* ("block k cached" implies "every block before k cached"), so
  the longest match is found with a **binary search** (`O(log n)` lookups instead of `O(n)`).
  A randomised test checks this against a linear scan under heavy eviction.

**`cache_aware` = sticky until saturated** (the approach used by SGLang's router and llm-d):

```
best      = replica with the longest cached prefix   (ties: lower load)
least     = replica with the fewest requests in flight
if match(best) == 0:                          -> least            (cold prompt: just balance)
if load(best) - load(least) >= threshold:     -> least            ("spill": locality isn't worth the queue)
else                                          -> best
```

**Power of two choices** for least-load: picking the global minimum makes every router herd onto
the same cold replica. Sampling two replicas keeps almost all of the balancing with no herd.

**Optimistic indexing.** The router records the prompt as cached at routing time, not completion
time. A burst of requests sharing a prefix therefore follows the first one instead of scattering
while it's still prefilling. Generated tokens are added on completion, because the next turn sends
them back.

## Results

### Live: 3 llama.cpp replicas on an M4 Pro

Setup: Qwen2.5-1.5B-Instruct Q4_K_M, 4 slots per replica, 256 MiB host prompt cache per replica
(deliberately small to create eviction pressure, like a full GPU). 4 agent types with 1,500-token
system prompts. Sessions arrive at 0.4/s for 120 s, each with 4–8 turns and a 250-token tool result per
turn. Every policy gets **cold replicas and byte-identical sessions**. The cache hit rate is llama.cpp's own
accounting (`cache_n / (cache_n + prompt_n)`), not the router's estimate.

| policy | cache hit | prefill tokens | TTFT p50 | TTFT p90 | TTFT p99 | time to drain |
|---|---|---|---|---|---|---|
| random | 52% | 354,467 | 8.69s | 41.27s | 48.32s | 315s |
| round_robin | 50% | 369,878 | 12.67s | 40.86s | 51.69s | 342s |
| least_load_p2c | 44% | 410,187 | 23.56s | 36.15s | 45.80s | 349s |
| sticky | 76% | 173,322 | 1.26s | 12.11s | 16.98s | 181s |
| **cache_aware** | **78%** | **162,729** | 3.06s | **8.30s** | 17.45s | **170s** |

- Cache-aware routing **removed 56% of prefill compute**. Since prefill is the bottleneck, the same
  hardware drained the same workload in **half the time**.
- Least-load had the *worst* hit rate. Actively spreading load also actively scatters conversations.
- Even the "dumb" policies reach ~50% hit rate, because 4 shared system prompts fit on every replica.
  The loss is in the per-session history.
- This load level saturates the Mac for every policy, which is why all p99s are high. The *relative* gap is the result.

### Simulated: 16 replicas, 8 agent types

`sim.py` reuses the same `policies.py` and `prefix_index.py`. Prefill runs one request at a time
per replica at 1,050 tok/s and decode overlaps freely at 8 ms/token, both measured live.
Sweeping the session arrival rate:

| sessions/s | round_robin p99 | least_load_p2c p99 | sticky p99 | **cache_aware p99** |
|---|---|---|---|---|
| 1 | 3.0s | 3.5s | 1.1s | **0.8s** |
| 3 | 5.1s | 4.6s | 4.4s | **1.1s** |
| 4 | 31.4s | 18.2s | 36.0s | **0.8s** |
| 6 | 67.2s | 50.6s | 9.9s | **1.7s** |
| 10 | 133s | 118s | 57.0s | **4.8s** |

(Full table in [`results/summary.md`](results/summary.md).)

- **Capacity:** with a 5 s p99 TTFT SLO, load-balancing policies top out around 3 sessions/s and
  cache_aware handles about 10. That's **~3x the capacity on the same GPUs**, purely from routing.
- **Sticky is fragile.** Same ~90% hit rate as cache_aware, but its imbalance is 2–6x and its p99 jumps
  around with load (9s → 4s → 36s → 5s). Whether two hot agent types land on the same replica is luck.
- **cache_aware adapts on its own:** imbalance falls from 6.0 at low load to 1.0 at high load, while the
  hit rate stays at ~89%. When idle it behaves like sticky (locality is free). When busy it behaves like
  least-load (queueing costs more than recompute).

## Limitations (what I'd say in a design review)

- **The router's cache view is a guess.** It counts characters, not tokens, and it never sees the engine evict.
  Production routers (llm-d, NVIDIA Dynamo) subscribe to the engines' KV events to stay accurate.
- **Live replicas share one GPU.** On the Mac, hot-spotting mostly shows up as slot queueing rather
  than a starved GPU, which is why sticky ≈ cache_aware live. The simulator separates the replicas properly.
- **The load signal is in-flight request count.** Outstanding *prefill tokens* would be a better signal,
  because a 100K-token request is not one unit of load.
- **The simulator is idealised:** FIFO prefill, no chunked prefill, decode doesn't slow down under batching,
  perfect cache knowledge, one seed per point.

## Next steps

- [ ] Feed real KV-event or `/slots` data back into the index instead of guessing
- [ ] Token-weighted load signal, and an SLO-aware spill threshold instead of a fixed `4`
- [ ] Multiple router instances: measure herding and how stale shared state hurts
- [ ] Prefill/decode disaggregation: cache-aware for prefill, least-load for decode
- [ ] Replica join/leave: don't hit a new cold replica with a wave of uncached prefill

## Run it

Requires [uv](https://docs.astral.sh/uv/) and a [llama.cpp release](https://github.com/ggml-org/llama.cpp/releases)
(`llama-server` on `PATH`, or `LLAMA_SERVER=/path/to/llama-server`).

```bash
uv sync
uv run pytest                                   # unit tests
uv run kvrouter-bench --duration 120 --rate 0.4 # live: ~30 min, starts/stops replicas itself
uv run kvrouter-sim                             # simulator sweep: ~15 s
uv run kvrouter-report                          # results/summary.md + charts
```

Run the router by hand in front of your own replicas:

```bash
llama-server -hf Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M --port 8101 -np 4 &
llama-server -hf Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M --port 8102 -np 4 &
uv run kvrouter --backends http://127.0.0.1:8101,http://127.0.0.1:8102 --policy cache_aware
curl -N localhost:8100/completion -d '{"prompt":"Hello","n_predict":16,"stream":true}'
curl localhost:8100/stats
```

## References

- Eric Zhang, [Inference Routing](https://ss.ekzhang.com/p/inference-routing): local routing, KV cache systems, PD disaggregation
- llm-d, [Sticky until saturated: token-aware routing](https://llm-d.ai/blog/sticky-until-saturated-token-aware-routing)
- [SGLang router load-balancing policies](https://docs.sglang.io/docs/advanced_features/dp_dpa_router_guide#load-balancing-policies)
- Kwon et al., [PagedAttention / vLLM](https://arxiv.org/abs/2309.06180): block-based KV cache and prefix caching
- Mitzenmacher, [The Power of Two Choices in Randomized Load Balancing](https://www.eecs.harvard.edu/~michaelm/postscripts/handbook2001.pdf)
- NVIDIA, [Mastering LLM Techniques: Inference Optimization](https://developer.nvidia.com/blog/mastering-llm-techniques-inference-optimization/)
