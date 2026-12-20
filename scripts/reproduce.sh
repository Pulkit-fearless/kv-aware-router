#!/usr/bin/env bash
# Regenerate every number and chart in the README.
#   ./scripts/reproduce.sh             live experiments (~45 min, needs llama-server, use AC power) + simulations
#   ./scripts/reproduce.sh --sim-only  simulations, animation and report only (~2 min, no GPU needed)
set -euo pipefail
cd "$(dirname "$0")/.."

uv run pytest -q

if [[ "${1:-}" != "--sim-only" ]]; then
  command -v llama-server >/dev/null || [[ -n "${LLAMA_SERVER:-}" ]] || { echo "llama-server not found (PATH or LLAMA_SERVER)"; exit 1; }
  if pmset -g batt 2>/dev/null | grep -q "Battery Power"; then
    echo "WARNING: on battery power; the GPU throttles under sustained load and live numbers will be much worse" >&2
  fi
  live() { if command -v caffeinate >/dev/null; then caffeinate -dims "$@"; else "$@"; fi; }  # keep a Mac awake
  live uv run kvrouter-calibrate
  live uv run kvrouter-bench --policies random,round_robin,least_load_p2c,sticky,cache_aware --duration 120 --rate 0.4 --out results/bench
  live uv run kvrouter-bench --policies cache_aware,cache_aware_migrate --overload-threshold 1 --duration 120 --rate 0.4 --out results/bench_migrate
  for t in 1 2 4 8; do
    live uv run kvrouter-bench --policies cache_aware --overload-threshold "$t" --duration 120 --rate 0.4 --out "results/bench_threshold/t$t"
  done
  live uv run kvrouter-migrate-bench
  live uv run kvrouter-sidechannel
fi

uv run kvrouter-sim sessions
uv run kvrouter-sim isolation --policies cache_aware
[[ -f traces/toolagent_trace.jsonl && -f traces/conversation_trace.jsonl ]] || ./scripts/download_traces.sh
uv run kvrouter-sim trace --trace traces/toolagent_trace.jsonl
uv run kvrouter-sim trace --trace traces/conversation_trace.jsonl
uv run kvrouter-sim trace --trace traces/toolagent_trace.jsonl --time-scale 4 --replicas 8,12,16,24,32 \
  --out results/sim/trace_toolagent_trace_4x.csv
uv run python -m kvrouter.animate
uv run kvrouter-report
