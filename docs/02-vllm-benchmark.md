# vLLM serving and concurrency benchmark

**Date:** 2026-12-23 (short runs), 2026-12-24 (long-output run)  
**Environment:** WSL2 Ubuntu 24.04 · RTX 5080 16 GB · vLLM 0.35.0 · PyTorch 2.14.0+cu130  
**Model:** Qwen3-8B-AWQ (4-bit, Marlin kernel, FlashAttention 2)  
**Start arguments (recorded):**

```text
vllm serve ~/models/Qwen3-8B-AWQ \
  --served-model-name qwen3-8b-awq \
  --gpu-memory-utilization 0.8 \
  --max-model-len 4096 \
  --port 8000 --host 0.0.0.0
```

The script in this repo wraps that launch with `$HOME/vllm-env` and `$HOME/models/...`; see [scripts/llm_start.sh](../scripts/llm_start.sh).

## Startup checks

- Application startup completed; weights loaded in 9.79 s (5.71 GiB).
- GPU KV cache: 5.63 GiB / **37,888 tokens**; theoretical concurrency for 4096-token requests was reported as about 9.25×.
- `GET /v1/models` returned `qwen3-8b-awq`, `max_model_len=4096`.
- `POST /v1/chat/completions` with `enable_thinking:false` returned HTTP 200 and a clean non-thinking answer.

The KV-cache capacity is configuration-dependent (here `--max-model-len 4096` and `--gpu-memory-utilization 0.8`); it is not a fixed property of the model.

## Short-output concurrency

`bench_concurrency.py` sends streaming chat completions without thinking, `temperature=0`, `max_tokens=128`. Each level runs in one round; a warm-up request happens first. The table below is the run saved in [data/bench_short_20261223_180148.csv](../data/bench_short_20261223_180148.csv).

| Concurrent requests | Requests | Success / fail | Wall (s) | Avg TTFT | P95 TTFT | Avg latency | Generated tokens | Avg per-request throughput | Aggregate throughput |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 8 | 8 / 0 | 4.143 | 0.019 s | 0.020 s | 0.518 s | 584 | 140.99 tok/s | 140.95 tok/s |
| 8 | 8 | 8 / 0 | 0.572 | 0.055 s | 0.062 s | 0.559 s | 574 | 128.37 tok/s | 1003.23 tok/s |
| 16 | 16 | 16 / 0 | 0.649 | 0.073 s | 0.100 s | 0.623 s | 1148 | 115.17 tok/s | 1769.41 tok/s |

**Repeat short runs:** the same bench was run four times on 2026-12-23. Aggregate throughput ranges across those four files:

| Concurrency | Aggregate throughput range | Average per-request range |
|---:|---:|---:|
| 1 | 136.38 – 140.95 tok/s | 136.44 – 140.99 tok/s |
| 8 | 919.38 – 1009.69 tok/s | 118.19 – 129.31 tok/s |
| 16 | 1694.00 – 1769.41 tok/s | 109.35 – 115.17 tok/s |

All 12 rows across the four runs had zero failed requests.

### Interpretation

- Raising concurrency from 1 to 16 increased aggregate throughput by about **12.5×**, while per-request generation rate fell from about 141 to 115 tok/s and average TTFT rose from 19 to 73 ms. More work was batched per GPU step, but individual requests waited longer.
- **Limit of this measurement:** short outputs (~72 generated tokens), one round per level, one GPU, maximum concurrency 16. It is a sanity check that vLLM continuous batching is working, not a production capacity plan.

## Long-output / KV-cache pressure

To move beyond the light test, a later run used a long prompt (~800 Chinese characters, roughly 725 generated tokens per response), `max_tokens=1024`, levels 8/32/64 and 32 requests per level (64 at the last level).

| Concurrent requests | Requests | Success / fail | Wall (s) | Avg TTFT | P95 TTFT | Avg latency | Avg per-request throughput | Aggregate throughput |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 8 | 32 | 32 / 0 | 22.819 | 0.049 s | 0.069 s | 5.675 s | 128.07 tok/s | 1019.23 tok/s |
| 32 | 32 | 32 / 0 | 7.768 | 0.144 s | 0.185 s | 7.631 s | 95.36 tok/s | 2997.88 tok/s |
| 64 | 64 | 64 / 0 | 13.608 | 0.255 s | 0.399 s | 12.771 s | 56.75 tok/s | 3407.91 tok/s |

At 64 concurrency Prometheus showed:

- `num_requests_running` peak **64**
- `num_requests_waiting` peak **0**
- `kv_cache_usage_perc` peak **0.9771 (97.7%)**
- `num_preemptions_total` rose to **15**

Doubling concurrency from 32 to 64 increased aggregate throughput only ~13.7% while per-request throughput dropped to ~57 tok/s and TTFT more than doubled. This is the point where KV-cache capacity and preemption/recompute are the useful explanation; waiting count alone would hide it.

Raw data: [data/bench_long_20261224_152245.csv](../data/bench_long_20261224_152245.csv).

## Reproduce

```bash
python scripts/bench_concurrency.py --levels 1,8,16 --requests 8 --max-tokens 128

python scripts/bench_concurrency.py --levels 8,32,64 --requests 32 --max-tokens 1024 \
  --prompt "请详细写一篇约 800 字的中文文章，主题是 Kubernetes 的核心架构、调度流程与常见故障。"
```

Requires a running vLLM server at `http://localhost:8000` and `requests` installed. The script writes its CSV next to itself.
