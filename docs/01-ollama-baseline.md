# Local LLM baseline with Ollama

**Date:** 2026-12-23  
**Machine:** Ryzen 7 9800X3D · RTX 5080 16 GB · 32 GB RAM · Windows  
**Setup:** WSL2 not involved yet; Ollama on Windows (0.40.25, NVIDIA driver 621.14).

## Why this step

Before choosing a serving stack I wanted a simple reference point: run an 8B and a 14B Qwen3 model through the same prompt and read the timing fields returned by Ollama's API.

## Measured baseline

Prompt: *"用两句话解释什么是 Kubernetes。"* · non-streaming · GPU only.

| Metric | qwen3:8b | qwen3:14b |
|---|---:|---:|
| Quantisation | Q4_K_M | Q4_K_M |
| `ollama ps` memory | 5.6 GB | 9.6 GB |
| `nvidia-smi` used / total | 7889 / 16303 MiB | 12190 / 16303 MiB |
| Generation speed | 135.23 tok/s | 86.65 tok/s (first run) / 88.46 tok/s (warm) |
| `eval_count` / `eval_duration` | 261 / 1.930 s | 295 / 3.404 s (first run) |
| Wall time seen by client | 6.07 s | 12.49 s first run; 6.07 s warm request |

Both models ran 100% on GPU (`llamacpp`, runtime context 4096).

## What was interesting

- **Idle GPU utilisation does not mean the model is gone.** `nvidia-smi` showed ~3% utilisation while 5.6 GB (8B) or 9.6 GB (14B) was still held in VRAM; the model computes only when a request arrives.
- **First request vs warm request.** For 14B the first `prompt_eval_duration` was 6.985 s; a second request without reloading fell to 0.0136 s. The first-load/prewarm overhead is large and must not be mixed with steady-state generation throughput.
- **Qwen3 thinking is part of the budget.** The API response contained a `thinking` field. Its tokens counted toward `eval_count`, so the visible final answer is not the whole token count. Later vLLM tests disable thinking with `chat_template_kwargs: {"enable_thinking": false}` for deterministic short tests.

## Raw response

- [qwen3:8b response](../data/ollama_qwen3_8b_response.json)
- [qwen3:14b response](../data/ollama_qwen3_14b_response.json)
- Script: [scripts/ollama_api_test.py](../scripts/ollama_api_test.py) — `python scripts/ollama_api_test.py`; set `MODEL=qwen3:14b` for the larger model.

This was a baseline to choose a direction, not a controlled model comparison: the 14B model has a different size and quantisation memory footprint, and load state changes timings.
