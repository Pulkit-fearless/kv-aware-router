#!/usr/bin/env bash
# Mooncake FAST'25 production traces (Apache-2.0, kvcache-ai/Mooncake): timing, lengths and
# 512-token prefix block hashes only -- no text. ~7 MB.
set -euo pipefail
mkdir -p "$(dirname "$0")/../traces"
cd "$(dirname "$0")/../traces"
for f in conversation_trace toolagent_trace; do
  curl -sSfLO "https://raw.githubusercontent.com/kvcache-ai/Mooncake/main/FAST25-release/traces/$f.jsonl"
done
ls -la
