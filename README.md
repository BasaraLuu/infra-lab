# infra-lab

**Local LLM serving → GPU observability → failure drills → Kubernetes.**

A four-day hands-on lab on one RTX 5080 16 GB machine (WSL2, Ubuntu 24.04). I built a small inference service, measured it, wired up monitoring, broke things on purpose, and started an operations track on Kubernetes. This repository is the sanitized working record: scripts, metrics, notes, and the limits of what these results actually prove.

> This is a **personal learning lab**, not a production benchmark or a CKA credential. The Kubernetes track is in progress. See [Scope and limitations](#scope-and-limitations).

## What I built

- **Serving:** an Ollama baseline (`qwen3:8b` / `qwen3:14b`), then Qwen3-8B-AWQ 4-bit on vLLM 0.35.0 with an OpenAI-compatible API.
- **Benchmarking:** a Python concurrent client (streaming, TTFT, latency, token usage) and raw CSV results for short-output and long-output workloads.
- **Observability:** Prometheus scraping vLLM's metrics, a custom Python GPU exporter that turns `nvidia-smi` into metrics, and a 21-panel Grafana dashboard.
- **Failure drills:** CUDA OOM under WSL2/WDDM, an invalid local model path, and KV-cache pressure from high-concurrency long output.
- **Operations:** a Bash health check for four endpoints, disk usage and GPU memory; a Python `requests` smoke test for the vLLM API; a Git branch/merge workflow.
- **Kubernetes:** a 3-node kind cluster (Kubernetes 1.37), a 3-replica nginx Deployment, a rolling update and `kubectl rollout undo` rollback. B1 is complete; B2 is in progress.

![Architecture of the local inference and monitoring path](docs/assets/architecture.png)

## Results at a glance

### Short-output concurrency

Qwen3-8B-AWQ 4-bit · vLLM 0.35.0 · `max_tokens=128` · streaming · thinking disabled. Full settings and caveats: [docs/02-vllm-benchmark.md](docs/02-vllm-benchmark.md).

| Concurrent requests | Requests | Success | Aggregate throughput | Avg TTFT | Avg per-request throughput |
|---:|---:|---:|---:|---:|---:|
| 1 | 8 | 8/8 | 140.95 tok/s | 19 ms | 140.99 tok/s |
| 8 | 8 | 8/8 | 1003.23 tok/s | 55 ms | 128.37 tok/s |
| 16 | 16 | 16/16 | 1769.41 tok/s | 73 ms | 115.17 tok/s |

This is the first of four short runs; the other runs are in [data/](data/). Across the four: aggregate throughput stayed in the ranges **136–141 / 919–1010 / 1694–1769 tok/s** at concurrency 1 / 8 / 16. It is a single-GPU, short-output, single-round test — not a production capacity claim.

### Long-output pressure

Long prompts (~725 generated tokens per request), streaming, thinking disabled. At 64 concurrent requests the KV cache reached **97.7%** and Prometheus recorded **15 preemptions**. Aggregate throughput flattened between 32 and 64 concurrency while latency and TTFT rose.

| Concurrent requests | Requests | Success | Aggregate throughput | Avg TTFT |
|---:|---:|---:|---:|---:|
| 8 | 32 | 32/32 | 1019.23 tok/s | 49 ms |
| 32 | 32 | 32/32 | 2997.88 tok/s | 144 ms |
| 64 | 64 | 64/64 | 3407.91 tok/s | 255 ms |

Failure notes and recovery steps: [docs/04-fault-drills.md](docs/04-fault-drills.md).

## Observability

| Component | Port | Role |
|---|---:|---|
| vLLM | 8000 | Inference and `/metrics` |
| GPU exporter (custom) | 9400 | Samples `nvidia-smi` every 2 s; exposes five `nvidia_gpu_*` gauges |
| Prometheus | 9090 | Scrapes every 5 s; PromQL queries |
| Grafana | 3000 | 21-panel **vLLM Inference Overview** dashboard |

![Grafana vLLM dashboard after load](docs/assets/dashboard-vllm.jpg)

![Grafana GPU dashboard during load](docs/assets/dashboard-gpu.jpg)

Across load runs the GPU approached ~100% utilisation, power rose to roughly 200–250 W and temperature to roughly 44–50 °C. The vLLM memory pool was preallocated and stayed around ~14k/16.3k MiB. Dashboard JSON, provisioning files and exporter are under [configs/](configs/) and [scripts/gpu_exporter.py](scripts/gpu_exporter.py).

## Three engineering takeaways

1. **API 200 doesn't mean the GPU is healthy.** In the OOM drill, `/v1/models` still returned 200 after a separate process evicted vLLM's GPU pages, while `nvidia-smi` showed used memory fall from ~14.4 GiB to ~1.56 GiB. Restarting vLLM restored normal residency. Check memory residency and KV metrics, not just process liveness.
2. **Waiting requests can stay at zero while the service is under pressure.** The long-output run hit 97.7% KV-cache usage and 15 preemptions with `num_requests_waiting` at zero. Observing preemption and TTFT together makes the bottleneck visible.
3. **Throughput and per-request latency move in opposite directions.** Moving from 1 to 16 concurrent short requests raised aggregate throughput ~12× while per-request throughput fell and TTFT rose. The useful answer depends on the service objective.

## Repository map

| Path | Contents |
|---|---|
| [docs/01-ollama-baseline.md](docs/01-ollama-baseline.md) | 8B vs 14B Ollama baseline and timing notes |
| [docs/02-vllm-benchmark.md](docs/02-vllm-benchmark.md) | vLLM setup, short-output benchmark, interpretation and limits |
| [docs/03-observability.md](docs/03-observability.md) | Metrics path, selected PromQL and observed GPU values |
| [docs/04-fault-drills.md](docs/04-fault-drills.md) | OOM, bad model path, latency/preemption drill in detail |
| [docs/05-kubernetes-lab.md](docs/05-kubernetes-lab.md) | kind cluster notes, component map and current B1/B2 status |
| [scripts/](scripts/) | Bench client, API smoke tests, exporter, start/stop/status and health-check scripts |
| [configs/](configs/) | Prometheus, Grafana provisioning/dashboard and an exporter service template |
| [data/](data/) | Raw benchmark CSVs and saved Ollama responses |

## Reproduce the main steps

**Prerequisites:** an NVIDIA GPU visible in WSL2, Python 3, vLLM installed in a virtualenv, and the Qwen3-8B-AWQ model downloaded locally. The scripts assume `$HOME/vllm-env` and `$HOME/models/Qwen3-8B-AWQ`; adjust those paths for your machine.

```bash
python -m pip install -r requirements.txt

# 1. Ollama baseline (Ollama must be running, model pulled)
python scripts/ollama_api_test.py
MODEL=qwen3:14b python scripts/ollama_api_test.py

# 2. Start vLLM and run the short-output benchmark
bash scripts/llm_start.sh
python scripts/bench_concurrency.py --levels 1,8,16 --requests 8 --max-tokens 128

# 3. Long-output pressure test
python scripts/bench_concurrency.py --levels 8,32,64 --requests 32 --max-tokens 1024 \
  --prompt "请详细写一篇约 800 字的中文文章，主题是 Kubernetes 的核心架构、调度流程与常见故障。"

# 4. Health/status checks
python scripts/api_smoke_test.py
bash scripts/healthcheck.sh
```

For monitoring, run `python scripts/gpu_exporter.py` and point Prometheus/Grafana at the files under `configs/` (the service unit is a template: set your user and paths first). The dashboard expects Grafana datasource UID `prometheus` and `http://localhost:9090`.

## Scope and limitations

- Single GPU, single-node local lab; all numbers are observations on this machine, not guarantees or production capacity.
- The short-output test is light: one round per level, ~72 generated tokens per request, concurrency up to 16. Repeat runs are included to show variance, not statistical significance.
- The 8B/14B Ollama comparison uses different model sizes; timings include load-state effects, which are called out in the notes.
- The Kubernetes track covers cluster basics, workload relationships and rolling update/rollback so far. Probes, ConfigMap/Secret, Service exposure, RBAC, ingress, storage, CKA simulation etc. are **not done yet**.
- The OOM explanation involving WSL2/WDDM shared memory and page migration is a hypothesis consistent with the observations, not a kernel-level proof.

**Next:** finish B2 probes and ConfigMap/Secret, containerise the vLLM service, then continue the B-CKA track. Honest, reproducible evidence first.
