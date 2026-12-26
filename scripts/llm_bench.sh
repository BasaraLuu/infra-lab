#!/usr/bin/env bash
# 一键跑并发压测（1 / 8 / 16 并发）。额外参数会透传给 bench_concurrency.py。
set -euo pipefail
source "$HOME/vllm-env/bin/activate"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec python "$REPO_ROOT/scripts/bench_concurrency.py" "$@"
