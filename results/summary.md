## Live benchmark

| policy | requests | cache hit | prefill tokens | prefill tok/s | TTFT p50 | TTFT p90 | TTFT p99 | makespan | requests per replica |
|---|---|---|---|---|---|---|---|---|---|
| random | 309 | 45% | 401,857 | 770 | 4.86s | 17.72s | 28.15s | 211s | 104/92/113 |
| round_robin | 309 | 54% | 341,242 | 739 | 3.87s | 17.92s | 22.22s | 198s | 103/103/103 |
| least_load_p2c | 309 | 56% | 325,617 | 705 | 4.27s | 10.69s | 15.30s | 191s | 102/102/105 |
| sticky | 309 | 88% | 90,795 | 1,395 | 0.22s | 0.47s | 1.63s | 121s | 128/104/77 |
| cache_aware | 309 | 87% | 92,999 | 1,507 | 0.22s | 0.47s | 1.31s | 122s | 128/104/77 |

## Live: migrate vs recompute on spill (overload threshold 1)

| policy | cache hit | TTFT p50 | TTFT p90 | TTFT p99 | spilled | migrated | spilled: hit | spilled: TTFT p50 |
|---|---|---|---|---|---|---|---|---|
| cache_aware | 80% | 0.33s | 1.61s | 3.69s | 43 | 0 | 51% | 1.04s |
| cache_aware_migrate | 87% | 0.23s | 0.73s | 1.72s | 35 | 29 | 81% | 0.43s |

## Live: cache_aware spill-threshold sweep

| overload threshold | cache hit | TTFT p50 | TTFT p90 | TTFT p99 | spilled | requests per replica |
|---|---|---|---|---|---|---|
| 1 | 80% | 0.37s | 2.00s | 3.97s | 45 | 102/103/104 |
| 2 | 87% | 0.24s | 0.58s | 2.09s | 4 | 117/102/90 |
| 4 | 88% | 0.21s | 0.45s | 1.14s | 0 | 128/104/77 |
| 8 | 88% | 0.22s | 0.48s | 1.18s | 0 | 128/104/77 |

## Live: prompt-cache timing side channel

| setup | attacker accuracy | victim-memo probe TTFT (median) | other probes TTFT (median) |
|---|---|---|---|
| cache_aware | 100% (20/20) | 14 ms | 283 ms |
| cache_aware + isolation | 20% (4/20) | 308 ms | 307 ms |
| round_robin | 40% (8/20) | 282 ms | 283 ms |

## Simulated: cost of per-tenant isolation (16 replicas, 8 agents, 12.0 sessions/s, median of 3 seeds)

| tenants | shared: hit | shared: TTFT p99 | isolated: hit | isolated: TTFT p99 |
|---|---|---|---|---|
| 1 | 89% | 1.35s | 89% | 1.36s |
| 2 | 89% | 1.35s | 89% | 1.57s |
| 4 | 89% | 1.35s | 88% | 1.89s |
| 8 | 89% | 1.35s | 83% | 5.53s |
| 16 | 89% | 1.35s | 81% | 14.32s |
| 32 | 89% | 1.35s | 79% | 22.60s |
| 64 | 89% | 1.35s | 77% | 30.18s |

## Simulation sweep

| policy | sessions/s | cache hit | TTFT p50 | TTFT p99 | imbalance | spills |
|---|---|---|---|---|---|---|
| random | 1.0 | 62% | 0.54s | 2.17s | 1.14 | 0 |
| random | 2.0 | 64% | 0.55s | 2.75s | 1.10 | 0 |
| random | 4.0 | 65% | 0.91s | 4.33s | 1.07 | 0 |
| random | 6.0 | 65% | 3.03s | 19.96s | 1.09 | 0 |
| random | 8.0 | 64% | 11.59s | 46.11s | 1.07 | 0 |
| random | 10.0 | 64% | 23.32s | 71.79s | 1.05 | 0 |
| random | 12.0 | 64% | 34.94s | 81.84s | 1.05 | 0 |
| random | 14.0 | 64% | 46.05s | 112.07s | 1.05 | 0 |
| random | 16.0 | 64% | 59.26s | 135.22s | 1.04 | 0 |
| random | 18.0 | 64% | 71.43s | 145.38s | 1.04 | 0 |
| random | 20.0 | 64% | 82.10s | 161.88s | 1.03 | 0 |
| random | 24.0 | 64% | 107.76s | 204.25s | 1.03 | 0 |
| round_robin | 1.0 | 61% | 0.48s | 1.56s | 1.11 | 0 |
| round_robin | 2.0 | 64% | 0.39s | 1.56s | 1.07 | 0 |
| round_robin | 4.0 | 65% | 0.55s | 2.37s | 1.06 | 0 |
| round_robin | 6.0 | 65% | 2.16s | 12.11s | 1.06 | 0 |
| round_robin | 8.0 | 64% | 12.69s | 37.26s | 1.03 | 0 |
| round_robin | 10.0 | 64% | 24.84s | 66.10s | 1.04 | 0 |
| round_robin | 12.0 | 64% | 35.47s | 76.18s | 1.02 | 0 |
| round_robin | 14.0 | 64% | 47.64s | 95.72s | 1.02 | 0 |
| round_robin | 16.0 | 64% | 60.82s | 115.61s | 1.03 | 0 |
| round_robin | 18.0 | 64% | 72.76s | 133.01s | 1.02 | 0 |
| round_robin | 20.0 | 64% | 82.81s | 154.99s | 1.02 | 0 |
| round_robin | 24.0 | 64% | 109.23s | 191.17s | 1.01 | 0 |
| least_load_p2c | 1.0 | 62% | 0.48s | 1.72s | 1.15 | 0 |
| least_load_p2c | 2.0 | 64% | 0.49s | 1.82s | 1.09 | 0 |
| least_load_p2c | 4.0 | 65% | 0.63s | 2.26s | 1.04 | 0 |
| least_load_p2c | 6.0 | 66% | 1.75s | 4.53s | 1.02 | 0 |
| least_load_p2c | 8.0 | 64% | 13.86s | 28.58s | 1.01 | 0 |
| least_load_p2c | 10.0 | 64% | 26.40s | 47.84s | 1.01 | 0 |
| least_load_p2c | 12.0 | 64% | 36.84s | 67.23s | 1.00 | 0 |
| least_load_p2c | 14.0 | 64% | 48.10s | 84.72s | 1.00 | 0 |
| least_load_p2c | 16.0 | 64% | 61.33s | 104.71s | 1.00 | 0 |
| least_load_p2c | 18.0 | 64% | 72.46s | 123.64s | 1.00 | 0 |
| least_load_p2c | 20.0 | 64% | 82.54s | 139.76s | 1.00 | 0 |
| least_load_p2c | 24.0 | 64% | 108.54s | 182.28s | 1.00 | 0 |
| sticky | 1.0 | 90% | 0.16s | 0.31s | 3.52 | 0 |
| sticky | 2.0 | 90% | 0.16s | 0.38s | 2.34 | 0 |
| sticky | 4.0 | 90% | 0.16s | 0.57s | 2.30 | 0 |
| sticky | 6.0 | 90% | 0.19s | 1.04s | 2.20 | 0 |
| sticky | 8.0 | 90% | 0.36s | 1.97s | 2.15 | 0 |
| sticky | 10.0 | 90% | 2.13s | 7.48s | 2.12 | 0 |
| sticky | 12.0 | 90% | 8.02s | 19.36s | 2.10 | 0 |
| sticky | 14.0 | 90% | 15.44s | 31.77s | 2.10 | 0 |
| sticky | 16.0 | 90% | 24.20s | 45.74s | 2.10 | 0 |
| sticky | 18.0 | 90% | 32.00s | 57.59s | 2.09 | 0 |
| sticky | 20.0 | 90% | 39.55s | 67.58s | 2.08 | 0 |
| sticky | 24.0 | 90% | 57.66s | 96.53s | 2.12 | 0 |
| cache_aware | 1.0 | 90% | 0.16s | 0.31s | 3.52 | 0 |
| cache_aware | 2.0 | 90% | 0.16s | 0.35s | 2.12 | 4 |
| cache_aware | 4.0 | 90% | 0.16s | 0.39s | 1.58 | 14 |
| cache_aware | 6.0 | 90% | 0.16s | 0.40s | 1.36 | 24 |
| cache_aware | 8.0 | 90% | 0.16s | 0.51s | 1.24 | 55 |
| cache_aware | 10.0 | 89% | 0.16s | 0.94s | 1.07 | 144 |
| cache_aware | 12.0 | 89% | 0.16s | 1.35s | 1.04 | 317 |
| cache_aware | 14.0 | 89% | 0.22s | 1.64s | 1.02 | 665 |
| cache_aware | 16.0 | 88% | 0.38s | 2.03s | 1.01 | 1218 |
| cache_aware | 18.0 | 88% | 2.64s | 5.48s | 1.01 | 1354 |
| cache_aware | 20.0 | 88% | 5.97s | 11.33s | 1.01 | 1505 |
| cache_aware | 24.0 | 88% | 15.13s | 28.85s | 1.01 | 1961 |
| cache_aware_migrate | 1.0 | 90% | 0.16s | 0.31s | 3.52 | 0 |
| cache_aware_migrate | 2.0 | 90% | 0.16s | 0.34s | 2.14 | 4 |
| cache_aware_migrate | 4.0 | 90% | 0.16s | 0.36s | 1.74 | 13 |
| cache_aware_migrate | 6.0 | 90% | 0.16s | 0.38s | 1.41 | 27 |
| cache_aware_migrate | 8.0 | 90% | 0.16s | 0.40s | 1.21 | 63 |
| cache_aware_migrate | 10.0 | 90% | 0.16s | 0.42s | 1.10 | 125 |
| cache_aware_migrate | 12.0 | 90% | 0.16s | 0.44s | 1.07 | 236 |
| cache_aware_migrate | 14.0 | 90% | 0.17s | 0.51s | 1.03 | 448 |
| cache_aware_migrate | 16.0 | 90% | 0.21s | 0.57s | 1.01 | 723 |
| cache_aware_migrate | 18.0 | 90% | 0.28s | 0.70s | 1.01 | 1038 |
| cache_aware_migrate | 20.0 | 90% | 0.55s | 1.27s | 1.01 | 1255 |
| cache_aware_migrate | 24.0 | 90% | 8.01s | 15.26s | 1.00 | 1601 |

## Mooncake trace replay

| trace | time scale | policy | replicas | cache hit | TTFT p50 | TTFT p99 | imbalance | migrations |
|---|---|---|---|---|---|---|---|---|
| toolagent_trace | 1.0 | random | 2 | 35% | 7.10s | 33.30s | 1.03 | 0 |
| toolagent_trace | 1.0 | random | 3 | 36% | 1.23s | 10.31s | 1.02 | 0 |
| toolagent_trace | 1.0 | random | 4 | 36% | 0.74s | 7.39s | 1.03 | 0 |
| toolagent_trace | 1.0 | random | 6 | 36% | 0.42s | 5.80s | 1.04 | 0 |
| toolagent_trace | 1.0 | random | 8 | 36% | 0.28s | 5.18s | 1.08 | 0 |
| toolagent_trace | 1.0 | random | 12 | 36% | 0.18s | 4.59s | 1.09 | 0 |
| toolagent_trace | 1.0 | random | 16 | 36% | 0.13s | 4.24s | 1.12 | 0 |
| toolagent_trace | 1.0 | round_robin | 2 | 35% | 6.25s | 38.85s | 1.02 | 0 |
| toolagent_trace | 1.0 | round_robin | 3 | 35% | 1.09s | 8.05s | 1.02 | 0 |
| toolagent_trace | 1.0 | round_robin | 4 | 36% | 0.64s | 6.91s | 1.06 | 0 |
| toolagent_trace | 1.0 | round_robin | 6 | 36% | 0.32s | 4.90s | 1.03 | 0 |
| toolagent_trace | 1.0 | round_robin | 8 | 36% | 0.20s | 4.41s | 1.08 | 0 |
| toolagent_trace | 1.0 | round_robin | 12 | 36% | 0.11s | 3.78s | 1.10 | 0 |
| toolagent_trace | 1.0 | round_robin | 16 | 36% | 0.08s | 3.41s | 1.13 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 2 | 35% | 4.54s | 17.60s | 1.00 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 3 | 35% | 1.06s | 7.94s | 1.02 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 4 | 36% | 0.65s | 6.31s | 1.02 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 6 | 36% | 0.36s | 5.29s | 1.03 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 8 | 36% | 0.24s | 4.73s | 1.04 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 12 | 36% | 0.14s | 4.09s | 1.06 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 16 | 36% | 0.10s | 3.87s | 1.10 | 0 |
| toolagent_trace | 1.0 | sticky | 2 | 35% | 0.50s | 2599.76s | 1.88 | 0 |
| toolagent_trace | 1.0 | sticky | 3 | 35% | 0.34s | 2599.76s | 2.82 | 0 |
| toolagent_trace | 1.0 | sticky | 4 | 35% | 0.34s | 2599.76s | 3.76 | 0 |
| toolagent_trace | 1.0 | sticky | 6 | 35% | 0.34s | 2599.76s | 5.64 | 0 |
| toolagent_trace | 1.0 | sticky | 8 | 35% | 0.34s | 2599.76s | 7.51 | 0 |
| toolagent_trace | 1.0 | sticky | 12 | 35% | 0.34s | 2599.76s | 11.27 | 0 |
| toolagent_trace | 1.0 | sticky | 16 | 35% | 0.34s | 2599.76s | 15.03 | 0 |
| toolagent_trace | 1.0 | cache_aware | 2 | 36% | 4.31s | 16.35s | 1.00 | 0 |
| toolagent_trace | 1.0 | cache_aware | 3 | 36% | 1.04s | 7.87s | 1.01 | 0 |
| toolagent_trace | 1.0 | cache_aware | 4 | 37% | 0.62s | 6.21s | 1.05 | 0 |
| toolagent_trace | 1.0 | cache_aware | 6 | 41% | 0.32s | 5.02s | 1.24 | 0 |
| toolagent_trace | 1.0 | cache_aware | 8 | 44% | 0.19s | 4.49s | 1.25 | 0 |
| toolagent_trace | 1.0 | cache_aware | 12 | 47% | 0.11s | 3.75s | 1.23 | 0 |
| toolagent_trace | 1.0 | cache_aware | 16 | 49% | 0.08s | 3.42s | 1.36 | 0 |
| toolagent_trace | 1.0 | cache_aware_migrate | 2 | 36% | 4.32s | 16.87s | 1.00 | 16 |
| toolagent_trace | 1.0 | cache_aware_migrate | 3 | 36% | 1.04s | 7.80s | 1.01 | 16 |
| toolagent_trace | 1.0 | cache_aware_migrate | 4 | 38% | 0.62s | 6.16s | 1.05 | 24 |
| toolagent_trace | 1.0 | cache_aware_migrate | 6 | 41% | 0.31s | 5.00s | 1.18 | 29 |
| toolagent_trace | 1.0 | cache_aware_migrate | 8 | 44% | 0.18s | 4.48s | 1.21 | 28 |
| toolagent_trace | 1.0 | cache_aware_migrate | 12 | 47% | 0.11s | 3.77s | 1.23 | 27 |
| toolagent_trace | 1.0 | cache_aware_migrate | 16 | 49% | 0.08s | 3.35s | 1.36 | 29 |
| conversation_trace | 1.0 | random | 2 | 5% | 14.76s | 49.83s | 1.00 | 0 |
| conversation_trace | 1.0 | random | 3 | 5% | 1.71s | 11.84s | 1.03 | 0 |
| conversation_trace | 1.0 | random | 4 | 5% | 1.12s | 8.47s | 1.01 | 0 |
| conversation_trace | 1.0 | random | 6 | 6% | 0.77s | 6.19s | 1.03 | 0 |
| conversation_trace | 1.0 | random | 8 | 6% | 0.63s | 5.95s | 1.04 | 0 |
| conversation_trace | 1.0 | random | 12 | 6% | 0.51s | 5.52s | 1.06 | 0 |
| conversation_trace | 1.0 | random | 16 | 6% | 0.47s | 4.99s | 1.13 | 0 |
| conversation_trace | 1.0 | round_robin | 2 | 5% | 13.34s | 55.14s | 1.01 | 0 |
| conversation_trace | 1.0 | round_robin | 3 | 5% | 1.42s | 10.80s | 1.03 | 0 |
| conversation_trace | 1.0 | round_robin | 4 | 5% | 0.91s | 6.55s | 1.02 | 0 |
| conversation_trace | 1.0 | round_robin | 6 | 6% | 0.59s | 5.52s | 1.04 | 0 |
| conversation_trace | 1.0 | round_robin | 8 | 6% | 0.46s | 4.98s | 1.04 | 0 |
| conversation_trace | 1.0 | round_robin | 12 | 6% | 0.36s | 4.38s | 1.05 | 0 |
| conversation_trace | 1.0 | round_robin | 16 | 6% | 0.33s | 4.26s | 1.13 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 2 | 5% | 8.44s | 37.61s | 1.00 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 3 | 5% | 1.51s | 9.27s | 1.02 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 4 | 5% | 1.01s | 7.08s | 1.02 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 6 | 6% | 0.70s | 5.98s | 1.03 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 8 | 6% | 0.57s | 5.60s | 1.04 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 12 | 6% | 0.46s | 4.99s | 1.06 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 16 | 6% | 0.42s | 4.84s | 1.09 | 0 |
| conversation_trace | 1.0 | sticky | 2 | 4% | 1795.97s | 3343.86s | 2.00 | 0 |
| conversation_trace | 1.0 | sticky | 3 | 4% | 1795.97s | 3343.86s | 3.00 | 0 |
| conversation_trace | 1.0 | sticky | 4 | 4% | 1795.97s | 3343.86s | 4.00 | 0 |
| conversation_trace | 1.0 | sticky | 6 | 4% | 1795.97s | 3343.86s | 6.00 | 0 |
| conversation_trace | 1.0 | sticky | 8 | 4% | 1795.97s | 3343.86s | 8.00 | 0 |
| conversation_trace | 1.0 | sticky | 12 | 4% | 1795.97s | 3343.86s | 12.00 | 0 |
| conversation_trace | 1.0 | sticky | 16 | 4% | 1795.97s | 3343.86s | 16.00 | 0 |
| conversation_trace | 1.0 | cache_aware | 2 | 5% | 7.85s | 36.55s | 1.01 | 0 |
| conversation_trace | 1.0 | cache_aware | 3 | 6% | 1.48s | 9.02s | 1.02 | 0 |
| conversation_trace | 1.0 | cache_aware | 4 | 8% | 0.97s | 7.12s | 1.02 | 0 |
| conversation_trace | 1.0 | cache_aware | 6 | 13% | 0.63s | 5.77s | 1.03 | 0 |
| conversation_trace | 1.0 | cache_aware | 8 | 16% | 0.47s | 5.12s | 1.05 | 0 |
| conversation_trace | 1.0 | cache_aware | 12 | 21% | 0.34s | 4.76s | 1.09 | 0 |
| conversation_trace | 1.0 | cache_aware | 16 | 25% | 0.28s | 4.60s | 1.20 | 0 |
| conversation_trace | 1.0 | cache_aware_migrate | 2 | 5% | 7.81s | 37.09s | 1.00 | 8 |
| conversation_trace | 1.0 | cache_aware_migrate | 3 | 6% | 1.48s | 9.10s | 1.01 | 6 |
| conversation_trace | 1.0 | cache_aware_migrate | 4 | 8% | 0.97s | 7.12s | 1.02 | 12 |
| conversation_trace | 1.0 | cache_aware_migrate | 6 | 13% | 0.63s | 5.82s | 1.05 | 12 |
| conversation_trace | 1.0 | cache_aware_migrate | 8 | 17% | 0.47s | 5.29s | 1.07 | 15 |
| conversation_trace | 1.0 | cache_aware_migrate | 12 | 22% | 0.34s | 4.73s | 1.09 | 17 |
| conversation_trace | 1.0 | cache_aware_migrate | 16 | 25% | 0.28s | 4.50s | 1.18 | 18 |
| toolagent_trace | 4.0 | random | 8 | 36% | 5.56s | 25.33s | 1.08 | 0 |
| toolagent_trace | 4.0 | random | 12 | 36% | 0.74s | 8.38s | 1.09 | 0 |
| toolagent_trace | 4.0 | random | 16 | 36% | 0.39s | 6.44s | 1.12 | 0 |
| toolagent_trace | 4.0 | random | 24 | 36% | 0.19s | 5.08s | 1.18 | 0 |
| toolagent_trace | 4.0 | random | 32 | 36% | 0.12s | 4.61s | 1.17 | 0 |
| toolagent_trace | 4.0 | round_robin | 8 | 36% | 4.38s | 41.75s | 1.08 | 0 |
| toolagent_trace | 4.0 | round_robin | 12 | 36% | 0.53s | 6.89s | 1.10 | 0 |
| toolagent_trace | 4.0 | round_robin | 16 | 36% | 0.23s | 5.57s | 1.13 | 0 |
| toolagent_trace | 4.0 | round_robin | 24 | 36% | 0.09s | 4.42s | 1.11 | 0 |
| toolagent_trace | 4.0 | round_robin | 32 | 36% | 0.07s | 3.93s | 1.21 | 0 |
| toolagent_trace | 4.0 | least_load_p2c | 8 | 36% | 1.92s | 9.81s | 1.02 | 0 |
| toolagent_trace | 4.0 | least_load_p2c | 12 | 36% | 0.47s | 5.83s | 1.05 | 0 |
| toolagent_trace | 4.0 | least_load_p2c | 16 | 36% | 0.26s | 5.30s | 1.08 | 0 |
| toolagent_trace | 4.0 | least_load_p2c | 24 | 36% | 0.13s | 4.52s | 1.14 | 0 |
| toolagent_trace | 4.0 | least_load_p2c | 32 | 36% | 0.10s | 3.96s | 1.09 | 0 |
| toolagent_trace | 4.0 | sticky | 8 | 35% | 0.35s | 5195.73s | 7.51 | 0 |
| toolagent_trace | 4.0 | sticky | 12 | 35% | 0.35s | 5195.73s | 11.27 | 0 |
| toolagent_trace | 4.0 | sticky | 16 | 35% | 0.35s | 5195.73s | 15.03 | 0 |
| toolagent_trace | 4.0 | sticky | 24 | 35% | 0.35s | 5195.73s | 22.54 | 0 |
| toolagent_trace | 4.0 | sticky | 32 | 35% | 0.35s | 5195.73s | 30.06 | 0 |
| toolagent_trace | 4.0 | cache_aware | 8 | 43% | 0.97s | 7.24s | 1.04 | 0 |
| toolagent_trace | 4.0 | cache_aware | 12 | 47% | 0.26s | 5.35s | 1.11 | 0 |
| toolagent_trace | 4.0 | cache_aware | 16 | 50% | 0.13s | 4.58s | 1.10 | 0 |
| toolagent_trace | 4.0 | cache_aware | 24 | 53% | 0.08s | 3.83s | 1.17 | 0 |
| toolagent_trace | 4.0 | cache_aware | 32 | 55% | 0.07s | 3.45s | 1.21 | 0 |
| toolagent_trace | 4.0 | cache_aware_migrate | 8 | 44% | 0.89s | 7.52s | 1.07 | 192 |
| toolagent_trace | 4.0 | cache_aware_migrate | 12 | 48% | 0.25s | 5.31s | 1.09 | 158 |
| toolagent_trace | 4.0 | cache_aware_migrate | 16 | 50% | 0.13s | 4.54s | 1.12 | 115 |
| toolagent_trace | 4.0 | cache_aware_migrate | 24 | 53% | 0.08s | 3.87s | 1.13 | 103 |
| toolagent_trace | 4.0 | cache_aware_migrate | 32 | 55% | 0.07s | 3.47s | 1.18 | 93 |
