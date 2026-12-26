# Observability: vLLM → Prometheus → Grafana, plus a GPU exporter

I wanted to see whether "the inference service is slow" was queuing, KV-cache pressure, GPU limits, or just a misleading single metric. The dashboard is **vLLM Inference Overview** with 21 panels: 13 from vLLM metrics and 8 GPU panels (4 stat + 4 time-series).

## Data path

| Component | Port | What it does here |
|---|---:|---|
| vLLM | 8000 | Serves inference and its own `/metrics` (requests running/waiting, KV cache, TTFT, generation tokens, request success). |
| `gpu_exporter.py` | 9400 | Custom Python service; runs `nvidia-smi` every 2 s and exposes five Prometheus gauges (`nvidia_gpu_utilization_percent`, `memory_used_mib`, `memory_total_mib`, `temperature_celsius`, `power_draw_watts`). |
| Prometheus | 9090 | Scrapes every 5 s; jobs `prometheus`, `vllm`, `nvidia_gpu`. Stores the time series and serves PromQL. |
| Grafana | 3000 | Queries Prometheus through datasource UID `prometheus`; draws the 21-panel dashboard. |

### Why a custom GPU exporter?

WSL2 exposes an `nvidia-smi` binary via `/usr/lib/wsl/lib`, but that path is missing from a systemd service's default `PATH`. The exporter searches known locations for `nvidia-smi`, then records GPU data with `prometheus_client`. It is intentionally small and readable; a production deployment might prefer DCGM Exporter.

![vLLM dashboard after a load](assets/dashboard-vllm.jpg)

![GPU dashboard during a long-output run](assets/dashboard-gpu.jpg)

## Useful PromQL

```promql
sum(vllm:num_requests_running)
sum(vllm:num_requests_waiting)
sum(vllm:kv_cache_usage_perc) * 100
sum(rate(vllm:generation_tokens_total[1m]))
histogram_quantile(0.95, sum by (le) (rate(vllm:time_to_first_token_seconds_bucket[5m])))
histogram_quantile(0.95, sum by (le) (rate(vllm:e2e_request_latency_seconds_bucket[5m])))
sum by (finished_reason) (rate(vllm:request_success_total[1m]))
```

## What the dashboards showed

Across short and long load runs:

- GPU utilization approached **~100%**, GPU power rose to roughly **200–250 W**, and temperature to roughly **44–50 °C**.
- GPU memory stayed near **~14k / 16.3k MiB** because vLLM preallocated its memory pool at startup; the more revealing signals under load were KV-cache usage, preemptions and TTFT.
- In the long-output run at 64 concurrency, `kv_cache_usage_perc` reached **97.7%**, `num_preemptions_total` reached **15**, and `num_requests_waiting` stayed at **0**. Queue Time P95 rose, and inter-token latency P95 rose from roughly 9.6 ms toward the mid-teens.

That last observation matters: if I had only watched "Waiting Requests", I would have said there was no pressure while KV pressure was already causing preemption/recompute and hurting latency.

## Files

- [scripts/gpu_exporter.py](../scripts/gpu_exporter.py)
- [configs/prometheus.yml](../configs/prometheus.yml)
- [configs/grafana/dashboards/vllm-dashboard.json](../configs/grafana/dashboards/vllm-dashboard.json)
- [configs/gpu-exporter.service](../configs/gpu-exporter.service) — template unit; update the user/path placeholders.
- Provisioning: [configs/grafana/provisioning/](../configs/grafana/provisioning/)

Screenshots are from the working dashboard; browser chrome was cropped out.
