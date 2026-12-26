#!/usr/bin/env bash
# 一键停止本实验的 vLLM（先 SIGINT 优雅停，20s 不退再 SIGTERM，最后才 SIGKILL）。
# 只匹配 "vllm serve ...Qwen3-8B-AWQ" 的进程，不会碰别的程序。
set -u

PATTERN='vllm serve .*Qwen3-8B-AWQ'

if ! pgrep -f "$PATTERN" >/dev/null 2>&1; then
  echo "未找到正在运行的 vLLM（pattern: $PATTERN）"
  if ss -ltn 2>/dev/null | grep -q ':8000 '; then
    echo "但 8000 端口仍在监听，请手动检查: ss -ltnp | grep ':8000'"
  fi
  exit 0
fi

echo "找到 vLLM 进程："
pgrep -af "$PATTERN"

echo "发送 SIGINT（相当于 Ctrl+C）..."
pkill -INT -f "$PATTERN" 2>/dev/null || true

for i in $(seq 1 20); do
  if ! pgrep -f "$PATTERN" >/dev/null 2>&1; then
    echo "vLLM 已停止。"
    exit 0
  fi
  sleep 1
done

echo "20 秒仍未退出，发送 SIGTERM..."
pkill -TERM -f "$PATTERN" 2>/dev/null || true
for i in $(seq 1 10); do
  if ! pgrep -f "$PATTERN" >/dev/null 2>&1; then
    echo "vLLM 已停止。"
    exit 0
  fi
  sleep 1
done

echo "仍未退出，发送 SIGKILL（强制）..."
pkill -KILL -f "$PATTERN" 2>/dev/null || true
sleep 1

if pgrep -f "$PATTERN" >/dev/null 2>&1; then
  echo "停止失败，残存进程："
  pgrep -af "$PATTERN"
  exit 1
fi

if ss -ltn 2>/dev/null | grep -q ':8000 '; then
  echo "vLLM 进程已退出，但 8000 端口仍被占用，请检查: ss -ltnp | grep ':8000'"
  exit 1
fi

echo "vLLM 已停止，8000 端口已释放。"
