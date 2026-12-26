#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lightweight NVIDIA GPU Prometheus exporter for WSL2.

Uses nvidia-smi (works in WSL2 with GPU passthrough) instead of DCGM Exporter.
Exposes metrics on http://0.0.0.0:9400/metrics every 2 seconds.

Metrics:
  nvidia_gpu_utilization_percent{gpu="0",name="NVIDIA GeForce RTX 5080"}
  nvidia_gpu_memory_used_mib{gpu="0",name="..."}
  nvidia_gpu_memory_total_mib{gpu="0",name="..."}
  nvidia_gpu_temperature_celsius{gpu="0",name="..."}
  nvidia_gpu_power_draw_watts{gpu="0",name="..."}
"""
import os
import shutil
import subprocess
import time

from prometheus_client import Gauge, start_http_server

LABELS = ["gpu", "name"]

GPU_UTIL = Gauge("nvidia_gpu_utilization_percent", "GPU utilization percent", LABELS)
GPU_MEM_USED = Gauge("nvidia_gpu_memory_used_mib", "GPU memory used in MiB", LABELS)
GPU_MEM_TOTAL = Gauge("nvidia_gpu_memory_total_mib", "GPU memory total in MiB", LABELS)
GPU_TEMP = Gauge("nvidia_gpu_temperature_celsius", "GPU temperature in Celsius", LABELS)
GPU_POWER = Gauge("nvidia_gpu_power_draw_watts", "GPU power draw in watts", LABELS)

QUERY = "index,name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw"


def find_nvidia_smi():
    """systemd 的 PATH 不含 WSL 的 /usr/lib/wsl/lib，所以要自动找到 nvidia-smi。"""
    candidates = [
        shutil.which("nvidia-smi"),
        "/usr/lib/wsl/lib/nvidia-smi",
        "/usr/bin/nvidia-smi",
        "/usr/local/nvidia/bin/nvidia-smi",
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    return "nvidia-smi"


NVIDIA_SMI = find_nvidia_smi()


def _num(s):
    try:
        return float(s)
    except ValueError:
        return 0.0


def collect():
    out = subprocess.check_output(
        [NVIDIA_SMI, "--query-gpu=" + QUERY, "--format=csv,noheader,nounits"],
        text=True, timeout=5,
    )
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 7:
            continue
        idx, name, util, mem_used, mem_total, temp, power = parts[:7]
        GPU_UTIL.labels(idx, name).set(_num(util))
        GPU_MEM_USED.labels(idx, name).set(_num(mem_used))
        GPU_MEM_TOTAL.labels(idx, name).set(_num(mem_total))
        GPU_TEMP.labels(idx, name).set(_num(temp))
        GPU_POWER.labels(idx, name).set(_num(power))


def main():
    start_http_server(9400, addr="0.0.0.0")
    print("GPU exporter listening on :9400, nvidia-smi =", NVIDIA_SMI, flush=True)
    while True:
        try:
            collect()
        except Exception as e:  # keep exporter alive if nvidia-smi briefly fails
            print("collect error:", e, flush=True)
        time.sleep(2)


if __name__ == "__main__":
    main()
