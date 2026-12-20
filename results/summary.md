## Live benchmark

| policy | requests | cache hit | prefill tokens | TTFT p50 | TTFT p90 | TTFT p99 | makespan | requests per replica |
|---|---|---|---|---|---|---|---|---|
| random | 309 | 61% | 287,300 | 2.21s | 6.45s | 11.27s | 166s | 104/92/113 |
| round_robin | 309 | 53% | 342,306 | 7.48s | 16.60s | 18.23s | 215s | 103/103/103 |
| least_load_p2c | 309 | 50% | 368,279 | 6.84s | 16.11s | 22.49s | 219s | 95/109/105 |
| sticky | 309 | 88% | 89,456 | 0.21s | 0.47s | 1.30s | 121s | 77/128/104 |
| cache_aware | 309 | 88% | 89,935 | 0.22s | 0.45s | 1.31s | 121s | 77/128/104 |

## Live: migrate vs recompute on spill (overload threshold 1)

| policy | cache hit | TTFT p50 | TTFT p90 | TTFT p99 | spilled | migrated | spilled: hit | spilled: TTFT p50 |
|---|---|---|---|---|---|---|---|---|
| cache_aware | 78% | 0.36s | 1.89s | 3.78s | 47 | 0 | 48% | 1.38s |
| cache_aware_migrate | 84% | 0.28s | 1.06s | 2.73s | 51 | 43 | 78% | 0.42s |

## Live: cache_aware spill-threshold sweep

| overload threshold | cache hit | TTFT p50 | TTFT p90 | TTFT p99 | spilled | requests per replica |
|---|---|---|---|---|---|---|
| 1 | 75% | 0.62s | 2.81s | 4.69s | 64 | 114/108/87 |
| 2 | 85% | 0.25s | 0.85s | 2.58s | 11 | 126/79/104 |
| 4 | 88% | 0.22s | 0.46s | 1.27s | 0 | 77/128/104 |
| 8 | 88% | 0.22s | 0.45s | 1.24s | 0 | 77/128/104 |

## Live: prompt-cache timing side channel

| setup | attacker accuracy | victim-memo probe TTFT (median) | other probes TTFT (median) |
|---|---|---|---|
| cache_aware | 100% (20/20) | 14 ms | 282 ms |
| cache_aware + isolation | 0% (0/20) | 300 ms | 294 ms |
| round_robin | 30% (6/20) | 283 ms | 283 ms |

## Simulated: cost of per-tenant isolation (16 replicas, 8 agents, 4 sessions/s)

| tenants | shared: hit | shared: TTFT p99 | isolated: hit | isolated: TTFT p99 |
|---|---|---|---|---|
| 1 | 90% | 0.80s | 90% | 1.20s |
| 2 | 90% | 0.80s | 89% | 1.55s |
| 4 | 90% | 0.80s | 89% | 1.81s |
| 8 | 90% | 0.80s | 89% | 1.93s |
| 16 | 90% | 0.80s | 88% | 2.00s |
| 32 | 90% | 0.80s | 85% | 1.98s |
| 64 | 90% | 0.80s | 82% | 2.39s |

## Simulation sweep

| policy | sessions/s | cache hit | TTFT p50 | TTFT p99 | imbalance | spills |
|---|---|---|---|---|---|---|
| random | 0.5 | 58% | 0.94s | 3.87s | 1.14 | 0 |
| random | 1.0 | 62% | 0.95s | 5.15s | 1.23 | 0 |
| random | 2.0 | 64% | 1.38s | 6.76s | 1.19 | 0 |
| random | 3.0 | 65% | 2.23s | 11.84s | 1.05 | 0 |
| random | 4.0 | 64% | 7.37s | 41.40s | 1.07 | 0 |
| random | 5.0 | 64% | 16.78s | 60.77s | 1.08 | 0 |
| random | 6.0 | 64% | 26.87s | 74.52s | 1.09 | 0 |
| random | 8.0 | 64% | 46.23s | 111.33s | 1.06 | 0 |
| random | 10.0 | 64% | 66.67s | 160.64s | 1.04 | 0 |
| random | 12.0 | 64% | 84.57s | 172.36s | 1.05 | 0 |
| round_robin | 0.5 | 57% | 0.94s | 2.95s | 1.07 | 0 |
| round_robin | 1.0 | 62% | 0.82s | 3.22s | 1.12 | 0 |
| round_robin | 2.0 | 64% | 0.94s | 3.55s | 1.04 | 0 |
| round_robin | 3.0 | 65% | 1.40s | 5.93s | 1.06 | 0 |
| round_robin | 4.0 | 64% | 7.93s | 36.49s | 1.07 | 0 |
| round_robin | 5.0 | 64% | 15.84s | 52.92s | 1.05 | 0 |
| round_robin | 6.0 | 64% | 25.04s | 72.63s | 1.06 | 0 |
| round_robin | 8.0 | 64% | 47.25s | 91.39s | 1.02 | 0 |
| round_robin | 10.0 | 64% | 69.88s | 137.15s | 1.03 | 0 |
| round_robin | 12.0 | 64% | 86.63s | 167.75s | 1.04 | 0 |
| least_load_p2c | 0.5 | 58% | 0.85s | 3.13s | 1.20 | 0 |
| least_load_p2c | 1.0 | 62% | 0.84s | 3.52s | 1.17 | 0 |
| least_load_p2c | 2.0 | 64% | 0.96s | 3.90s | 1.08 | 0 |
| least_load_p2c | 3.0 | 65% | 1.42s | 4.64s | 1.06 | 0 |
| least_load_p2c | 4.0 | 65% | 8.46s | 18.20s | 1.01 | 0 |
| least_load_p2c | 5.0 | 64% | 18.46s | 36.65s | 1.01 | 0 |
| least_load_p2c | 6.0 | 64% | 27.15s | 51.47s | 1.01 | 0 |
| least_load_p2c | 8.0 | 64% | 45.38s | 80.96s | 1.01 | 0 |
| least_load_p2c | 10.0 | 64% | 69.72s | 116.47s | 1.01 | 0 |
| least_load_p2c | 12.0 | 64% | 87.37s | 147.08s | 1.01 | 0 |
| sticky | 0.5 | 89% | 0.27s | 0.97s | 6.04 | 0 |
| sticky | 1.0 | 90% | 0.27s | 1.09s | 5.70 | 0 |
| sticky | 2.0 | 90% | 0.67s | 9.02s | 6.00 | 0 |
| sticky | 3.0 | 90% | 0.34s | 4.42s | 4.13 | 0 |
| sticky | 4.0 | 90% | 0.64s | 35.97s | 4.27 | 0 |
| sticky | 5.0 | 90% | 0.85s | 4.96s | 2.21 | 0 |
| sticky | 6.0 | 90% | 2.56s | 9.85s | 2.18 | 0 |
| sticky | 8.0 | 90% | 13.02s | 32.27s | 2.23 | 0 |
| sticky | 10.0 | 90% | 29.50s | 56.96s | 2.18 | 0 |
| sticky | 12.0 | 90% | 41.63s | 78.63s | 2.18 | 0 |
| cache_aware | 0.5 | 89% | 0.27s | 0.97s | 6.04 | 0 |
| cache_aware | 1.0 | 90% | 0.27s | 0.80s | 4.34 | 3 |
| cache_aware | 2.0 | 89% | 0.27s | 1.19s | 3.03 | 16 |
| cache_aware | 3.0 | 90% | 0.27s | 1.10s | 2.39 | 26 |
| cache_aware | 4.0 | 90% | 0.27s | 0.80s | 1.83 | 25 |
| cache_aware | 5.0 | 90% | 0.27s | 1.13s | 1.33 | 35 |
| cache_aware | 6.0 | 89% | 0.27s | 1.68s | 1.28 | 69 |
| cache_aware | 8.0 | 89% | 0.31s | 2.41s | 1.14 | 168 |
| cache_aware | 10.0 | 89% | 1.16s | 4.82s | 1.02 | 448 |
| cache_aware | 12.0 | 89% | 5.76s | 12.64s | 1.01 | 590 |
| cache_aware_migrate | 0.5 | 89% | 0.27s | 0.97s | 6.04 | 0 |
| cache_aware_migrate | 1.0 | 90% | 0.27s | 0.72s | 4.36 | 3 |
| cache_aware_migrate | 2.0 | 90% | 0.27s | 0.76s | 3.14 | 21 |
| cache_aware_migrate | 3.0 | 90% | 0.27s | 0.74s | 2.64 | 30 |
| cache_aware_migrate | 4.0 | 90% | 0.27s | 0.72s | 1.74 | 41 |
| cache_aware_migrate | 5.0 | 90% | 0.27s | 0.74s | 1.53 | 47 |
| cache_aware_migrate | 6.0 | 90% | 0.27s | 0.74s | 1.29 | 61 |
| cache_aware_migrate | 8.0 | 90% | 0.28s | 0.80s | 1.19 | 154 |
| cache_aware_migrate | 10.0 | 90% | 0.44s | 1.16s | 1.07 | 373 |
| cache_aware_migrate | 12.0 | 90% | 1.16s | 3.42s | 1.01 | 538 |

## Mooncake trace replay

| trace | time scale | policy | replicas | cache hit | TTFT p50 | TTFT p99 | imbalance | migrations |
|---|---|---|---|---|---|---|---|---|
| toolagent_trace | 1.0 | random | 2 | 35% | 7.22s | 33.30s | 1.03 | 0 |
| toolagent_trace | 1.0 | random | 3 | 36% | 1.23s | 10.31s | 1.02 | 0 |
| toolagent_trace | 1.0 | random | 4 | 36% | 0.74s | 7.64s | 1.04 | 0 |
| toolagent_trace | 1.0 | random | 6 | 36% | 0.41s | 5.64s | 1.04 | 0 |
| toolagent_trace | 1.0 | random | 8 | 36% | 0.28s | 5.14s | 1.09 | 0 |
| toolagent_trace | 1.0 | random | 12 | 36% | 0.17s | 4.43s | 1.05 | 0 |
| toolagent_trace | 1.0 | random | 16 | 36% | 0.12s | 4.26s | 1.14 | 0 |
| toolagent_trace | 1.0 | round_robin | 2 | 35% | 6.25s | 38.85s | 1.02 | 0 |
| toolagent_trace | 1.0 | round_robin | 3 | 35% | 1.09s | 8.05s | 1.02 | 0 |
| toolagent_trace | 1.0 | round_robin | 4 | 36% | 0.64s | 6.91s | 1.06 | 0 |
| toolagent_trace | 1.0 | round_robin | 6 | 36% | 0.32s | 4.90s | 1.03 | 0 |
| toolagent_trace | 1.0 | round_robin | 8 | 36% | 0.20s | 4.41s | 1.08 | 0 |
| toolagent_trace | 1.0 | round_robin | 12 | 36% | 0.11s | 3.78s | 1.10 | 0 |
| toolagent_trace | 1.0 | round_robin | 16 | 36% | 0.08s | 3.41s | 1.13 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 2 | 35% | 4.54s | 17.38s | 1.00 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 3 | 35% | 1.06s | 7.96s | 1.02 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 4 | 36% | 0.64s | 6.51s | 1.03 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 6 | 36% | 0.35s | 5.42s | 1.06 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 8 | 36% | 0.24s | 4.73s | 1.04 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 12 | 36% | 0.14s | 4.06s | 1.06 | 0 |
| toolagent_trace | 1.0 | least_load_p2c | 16 | 36% | 0.10s | 3.90s | 1.17 | 0 |
| toolagent_trace | 1.0 | sticky | 2 | 35% | 0.50s | 2599.76s | 1.88 | 0 |
| toolagent_trace | 1.0 | sticky | 3 | 35% | 0.34s | 2599.76s | 2.82 | 0 |
| toolagent_trace | 1.0 | sticky | 4 | 35% | 0.34s | 2599.76s | 3.76 | 0 |
| toolagent_trace | 1.0 | sticky | 6 | 35% | 0.34s | 2599.76s | 5.64 | 0 |
| toolagent_trace | 1.0 | sticky | 8 | 35% | 0.34s | 2599.76s | 7.51 | 0 |
| toolagent_trace | 1.0 | sticky | 12 | 35% | 0.34s | 2599.76s | 11.27 | 0 |
| toolagent_trace | 1.0 | sticky | 16 | 35% | 0.34s | 2599.76s | 15.03 | 0 |
| toolagent_trace | 1.0 | cache_aware | 2 | 36% | 4.35s | 15.90s | 1.01 | 0 |
| toolagent_trace | 1.0 | cache_aware | 3 | 36% | 1.04s | 8.13s | 1.04 | 0 |
| toolagent_trace | 1.0 | cache_aware | 4 | 38% | 0.63s | 6.15s | 1.05 | 0 |
| toolagent_trace | 1.0 | cache_aware | 6 | 41% | 0.31s | 5.02s | 1.14 | 0 |
| toolagent_trace | 1.0 | cache_aware | 8 | 43% | 0.18s | 4.35s | 1.38 | 0 |
| toolagent_trace | 1.0 | cache_aware | 12 | 47% | 0.11s | 3.75s | 1.41 | 0 |
| toolagent_trace | 1.0 | cache_aware | 16 | 49% | 0.08s | 3.31s | 1.55 | 0 |
| toolagent_trace | 1.0 | cache_aware_migrate | 2 | 36% | 4.38s | 16.66s | 1.00 | 13 |
| toolagent_trace | 1.0 | cache_aware_migrate | 3 | 37% | 1.04s | 7.47s | 1.05 | 17 |
| toolagent_trace | 1.0 | cache_aware_migrate | 4 | 38% | 0.61s | 6.28s | 1.05 | 20 |
| toolagent_trace | 1.0 | cache_aware_migrate | 6 | 41% | 0.31s | 5.02s | 1.19 | 29 |
| toolagent_trace | 1.0 | cache_aware_migrate | 8 | 44% | 0.18s | 4.34s | 1.44 | 28 |
| toolagent_trace | 1.0 | cache_aware_migrate | 12 | 47% | 0.11s | 3.75s | 1.41 | 27 |
| toolagent_trace | 1.0 | cache_aware_migrate | 16 | 49% | 0.08s | 3.35s | 1.60 | 26 |
| conversation_trace | 1.0 | random | 2 | 5% | 12.57s | 53.44s | 1.02 | 0 |
| conversation_trace | 1.0 | random | 3 | 5% | 1.73s | 11.92s | 1.03 | 0 |
| conversation_trace | 1.0 | random | 4 | 5% | 1.12s | 8.33s | 1.05 | 0 |
| conversation_trace | 1.0 | random | 6 | 6% | 0.77s | 6.17s | 1.03 | 0 |
| conversation_trace | 1.0 | random | 8 | 6% | 0.63s | 5.98s | 1.12 | 0 |
| conversation_trace | 1.0 | random | 12 | 6% | 0.51s | 5.20s | 1.05 | 0 |
| conversation_trace | 1.0 | random | 16 | 6% | 0.47s | 5.01s | 1.13 | 0 |
| conversation_trace | 1.0 | round_robin | 2 | 5% | 13.34s | 55.14s | 1.01 | 0 |
| conversation_trace | 1.0 | round_robin | 3 | 5% | 1.42s | 10.80s | 1.03 | 0 |
| conversation_trace | 1.0 | round_robin | 4 | 5% | 0.91s | 6.55s | 1.02 | 0 |
| conversation_trace | 1.0 | round_robin | 6 | 6% | 0.59s | 5.52s | 1.04 | 0 |
| conversation_trace | 1.0 | round_robin | 8 | 6% | 0.46s | 4.98s | 1.04 | 0 |
| conversation_trace | 1.0 | round_robin | 12 | 6% | 0.36s | 4.38s | 1.05 | 0 |
| conversation_trace | 1.0 | round_robin | 16 | 6% | 0.33s | 4.26s | 1.13 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 2 | 5% | 8.05s | 38.22s | 1.01 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 3 | 5% | 1.51s | 9.27s | 1.01 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 4 | 5% | 0.99s | 7.36s | 1.01 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 6 | 6% | 0.70s | 5.98s | 1.03 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 8 | 6% | 0.58s | 5.60s | 1.04 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 12 | 6% | 0.46s | 4.99s | 1.06 | 0 |
| conversation_trace | 1.0 | least_load_p2c | 16 | 6% | 0.42s | 4.84s | 1.09 | 0 |
| conversation_trace | 1.0 | sticky | 2 | 4% | 1795.97s | 3343.86s | 2.00 | 0 |
| conversation_trace | 1.0 | sticky | 3 | 4% | 1795.97s | 3343.86s | 3.00 | 0 |
| conversation_trace | 1.0 | sticky | 4 | 4% | 1795.97s | 3343.86s | 4.00 | 0 |
| conversation_trace | 1.0 | sticky | 6 | 4% | 1795.97s | 3343.86s | 6.00 | 0 |
| conversation_trace | 1.0 | sticky | 8 | 4% | 1795.97s | 3343.86s | 8.00 | 0 |
| conversation_trace | 1.0 | sticky | 12 | 4% | 1795.97s | 3343.86s | 12.00 | 0 |
| conversation_trace | 1.0 | sticky | 16 | 4% | 1795.97s | 3343.86s | 16.00 | 0 |
| conversation_trace | 1.0 | cache_aware | 2 | 5% | 7.79s | 36.56s | 1.00 | 0 |
| conversation_trace | 1.0 | cache_aware | 3 | 6% | 1.47s | 9.09s | 1.03 | 0 |
| conversation_trace | 1.0 | cache_aware | 4 | 8% | 0.98s | 6.96s | 1.04 | 0 |
| conversation_trace | 1.0 | cache_aware | 6 | 13% | 0.62s | 5.78s | 1.08 | 0 |
| conversation_trace | 1.0 | cache_aware | 8 | 17% | 0.47s | 5.20s | 1.20 | 0 |
| conversation_trace | 1.0 | cache_aware | 12 | 22% | 0.33s | 4.74s | 1.28 | 0 |
| conversation_trace | 1.0 | cache_aware | 16 | 24% | 0.28s | 4.57s | 1.46 | 0 |
| conversation_trace | 1.0 | cache_aware_migrate | 2 | 5% | 7.72s | 37.21s | 1.00 | 5 |
| conversation_trace | 1.0 | cache_aware_migrate | 3 | 6% | 1.46s | 9.11s | 1.04 | 7 |
| conversation_trace | 1.0 | cache_aware_migrate | 4 | 8% | 0.98s | 7.05s | 1.04 | 10 |
| conversation_trace | 1.0 | cache_aware_migrate | 6 | 12% | 0.63s | 5.81s | 1.12 | 15 |
| conversation_trace | 1.0 | cache_aware_migrate | 8 | 17% | 0.47s | 5.30s | 1.20 | 19 |
| conversation_trace | 1.0 | cache_aware_migrate | 12 | 22% | 0.33s | 4.74s | 1.28 | 15 |
| conversation_trace | 1.0 | cache_aware_migrate | 16 | 25% | 0.28s | 4.57s | 1.46 | 21 |
| toolagent_trace | 4.0 | random | 8 | 36% | 5.25s | 51.75s | 1.09 | 0 |
| toolagent_trace | 4.0 | random | 12 | 36% | 0.74s | 8.38s | 1.05 | 0 |
| toolagent_trace | 4.0 | random | 16 | 36% | 0.39s | 6.34s | 1.14 | 0 |
| toolagent_trace | 4.0 | random | 24 | 36% | 0.19s | 5.08s | 1.19 | 0 |
| toolagent_trace | 4.0 | random | 32 | 36% | 0.12s | 4.71s | 1.20 | 0 |
| toolagent_trace | 4.0 | round_robin | 8 | 36% | 4.38s | 41.75s | 1.08 | 0 |
| toolagent_trace | 4.0 | round_robin | 12 | 36% | 0.53s | 6.89s | 1.10 | 0 |
| toolagent_trace | 4.0 | round_robin | 16 | 36% | 0.23s | 5.57s | 1.13 | 0 |
| toolagent_trace | 4.0 | round_robin | 24 | 36% | 0.09s | 4.42s | 1.11 | 0 |
| toolagent_trace | 4.0 | round_robin | 32 | 36% | 0.07s | 3.93s | 1.21 | 0 |
| toolagent_trace | 4.0 | least_load_p2c | 8 | 36% | 1.97s | 9.93s | 1.02 | 0 |
| toolagent_trace | 4.0 | least_load_p2c | 12 | 36% | 0.47s | 5.80s | 1.06 | 0 |
| toolagent_trace | 4.0 | least_load_p2c | 16 | 36% | 0.25s | 5.30s | 1.08 | 0 |
| toolagent_trace | 4.0 | least_load_p2c | 24 | 36% | 0.13s | 4.40s | 1.11 | 0 |
| toolagent_trace | 4.0 | least_load_p2c | 32 | 36% | 0.10s | 3.96s | 1.15 | 0 |
| toolagent_trace | 4.0 | sticky | 8 | 35% | 0.35s | 5195.73s | 7.51 | 0 |
| toolagent_trace | 4.0 | sticky | 12 | 35% | 0.35s | 5195.73s | 11.27 | 0 |
| toolagent_trace | 4.0 | sticky | 16 | 35% | 0.35s | 5195.73s | 15.03 | 0 |
| toolagent_trace | 4.0 | sticky | 24 | 35% | 0.35s | 5195.73s | 22.54 | 0 |
| toolagent_trace | 4.0 | sticky | 32 | 35% | 0.35s | 5195.73s | 30.06 | 0 |
| toolagent_trace | 4.0 | cache_aware | 8 | 43% | 0.94s | 7.93s | 1.03 | 0 |
| toolagent_trace | 4.0 | cache_aware | 12 | 47% | 0.26s | 5.37s | 1.09 | 0 |
| toolagent_trace | 4.0 | cache_aware | 16 | 50% | 0.13s | 4.79s | 1.13 | 0 |
| toolagent_trace | 4.0 | cache_aware | 24 | 53% | 0.08s | 3.90s | 1.29 | 0 |
| toolagent_trace | 4.0 | cache_aware | 32 | 55% | 0.07s | 3.39s | 1.34 | 0 |
| toolagent_trace | 4.0 | cache_aware_migrate | 8 | 44% | 0.90s | 7.76s | 1.10 | 227 |
| toolagent_trace | 4.0 | cache_aware_migrate | 12 | 48% | 0.24s | 5.38s | 1.11 | 156 |
| toolagent_trace | 4.0 | cache_aware_migrate | 16 | 50% | 0.13s | 4.70s | 1.15 | 152 |
| toolagent_trace | 4.0 | cache_aware_migrate | 24 | 53% | 0.08s | 3.95s | 1.31 | 108 |
| toolagent_trace | 4.0 | cache_aware_migrate | 32 | 55% | 0.07s | 3.45s | 1.30 | 100 |
