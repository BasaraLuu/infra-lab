#!/usr/bin/env bash
# 一键启动 vLLM（Qwen3-8B-AWQ），前台运行，Ctrl+C 停止。
# 用法: llm_start.sh [额外参数，例如 --max-model-len 8192]
set -euo pipefail
source "$HOME/vllm-env/bin/activate"
exec vllm serve "$HOME/models/Qwen3-8B-AWQ" \
  --served-model-name qwen3-8b-awq \
  --gpu-memory-utilization 0.8 \
  --max-model-len 4096 \
  --port 8000 \
  --host 0.0.0.0 "$@"
