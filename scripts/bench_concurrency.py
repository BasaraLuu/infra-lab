# -*- coding: utf-8 -*-
"""vLLM OpenAI-compatible concurrency benchmark.

Usage (inside WSL, vllm-env activated):
    python scripts/bench_concurrency.py

What it does:
  - warm-up request
  - for each concurrency level (1, 8, 16):
      * sends max(level, N) requests concurrently
      * measures TTFT (time to first content token), total latency, completion tokens
      * computes per-request tok/s and aggregate throughput
  - prints a table and saves a CSV next to the script

Notes:
  - enable_thinking is disabled to make output short/deterministic.
  - stream_options.include_usage asks vLLM to return final usage counts.
"""
import argparse
import csv
import json
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import requests

PROMPT = "请用约 120 个字介绍 Kubernetes 容器编排平台的核心功能。"


def percentile(values, p):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    f = int(k)
    c = min(f + 1, len(s) - 1)
    if f == c:
        return s[int(k)]
    return s[f] + (s[c] - s[f]) * (k - f)


def one_request(url, model, prompt, max_tokens, timeout):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0,
        "stream": True,
        "stream_options": {"include_usage": True},
        "chat_template_kwargs": {"enable_thinking": False},
    }
    t0 = time.perf_counter()
    ttft = None
    usage = None
    n_chunks = 0
    try:
        with requests.post(url + "/v1/chat/completions", json=payload,
                           stream=True, timeout=timeout) as r:
            if r.status_code != 200:
                return {"ok": False, "err": f"HTTP {r.status_code}: {r.text[:200]}",
                        "ttft": None, "latency": time.perf_counter() - t0,
                        "tokens": 0}
            for raw in r.iter_lines(decode_unicode=True):
                if not raw:
                    continue
                if raw.startswith("data:"):
                    data = raw[5:].strip()
                else:
                    continue
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except Exception:
                    continue
                choices = obj.get("choices") or []
                if choices:
                    delta = choices[0].get("delta") or {}
                    piece = delta.get("content") or ""
                    if piece and ttft is None:
                        ttft = time.perf_counter() - t0
                    if piece:
                        n_chunks += 1
                if obj.get("usage"):
                    usage = obj["usage"]
        latency = time.perf_counter() - t0
        tokens = (usage or {}).get("completion_tokens", 0) or n_chunks
        return {"ok": True, "ttft": ttft, "latency": latency,
                "tokens": tokens}
    except Exception as e:
        return {"ok": False, "err": f"{type(e).__name__}: {e}",
                "ttft": None, "latency": time.perf_counter() - t0, "tokens": 0}


def run_level(url, model, concurrency, n_requests, max_tokens, timeout, prompt):
    results = []
    wall0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futs = [ex.submit(one_request, url, model, prompt, max_tokens, timeout)
                for _ in range(n_requests)]
        for f in as_completed(futs):
            results.append(f.result())
    wall = time.perf_counter() - wall0

    ok = [r for r in results if r["ok"]]
    fails = [r for r in results if not r["ok"]]
    ttfts = [r["ttft"] for r in ok if r["ttft"] is not None]
    lats = [r["latency"] for r in ok]
    toks = [r["tokens"] for r in ok]
    total_toks = sum(toks)
    agg_tps = total_toks / wall if wall > 0 else 0
    per_req_tps = [t / l if l > 0 else 0 for t, l in zip(toks, lats)]

    row = {
        "concurrency": concurrency,
        "requests": n_requests,
        "success": len(ok),
        "failed": len(fails),
        "wall_s": round(wall, 3),
        "ttft_avg_s": round(statistics.mean(ttfts), 3) if ttfts else None,
        "ttft_p50_s": round(statistics.median(ttfts), 3) if ttfts else None,
        "ttft_p95_s": round(percentile(ttfts, 0.95), 3) if ttfts else None,
        "latency_avg_s": round(statistics.mean(lats), 3) if lats else None,
        "tokens_total": total_toks,
        "per_req_tokens_avg": round(statistics.mean(toks), 1) if toks else None,
        "per_req_toks_s_avg": round(statistics.mean(per_req_tps), 2) if per_req_tps else None,
        "aggregate_toks_s": round(agg_tps, 2),
    }
    if fails:
        row["first_error"] = fails[0]["err"][:200]
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--model", default="qwen3-8b-awq")
    ap.add_argument("--levels", default="1,8,16")
    ap.add_argument("--requests", type=int, default=8,
                    help="min requests per level; actual = max(level, requests)")
    ap.add_argument("--max-tokens", type=int, default=128)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--prompt", default=PROMPT,
                    help="prompt text; default is the short Kubernetes prompt used in the original lab")
    args = ap.parse_args()

    levels = [int(x) for x in args.levels.split(",") if x.strip()]

    print(f"url={args.url} model={args.model} max_tokens={args.max_tokens} levels={levels}")
    print(f"prompt({len(args.prompt)} chars)={args.prompt[:60]}...")
    warm = one_request(args.url, args.model, args.prompt, args.max_tokens, args.timeout)
    print("warmup:", "ok" if warm["ok"] else "FAIL " + warm.get("err", ""),
          "ttft=%.3fs latency=%.3fs tokens=%s" % (
              warm.get("ttft") or -1, warm.get("latency") or -1, warm.get("tokens")))

    rows = []
    for lv in levels:
        n = max(lv, args.requests)
        row = run_level(args.url, args.model, lv, n, args.max_tokens, args.timeout, args.prompt)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False))

    out_dir = os.path.dirname(os.path.abspath(__file__))
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = os.path.join(out_dir, f"bench_results_{stamp}.csv")
    fields = list(rows[0].keys())
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print("saved:", csv_path)


if __name__ == "__main__":
    main()
