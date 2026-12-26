# -*- coding: utf-8 -*-
"""Day 1: call Ollama /api/generate and print timing / metrics.

Run after Ollama is running and the model has been pulled:
    python ollama_api_test.py
Optional: set MODEL env var to test another model, e.g. qwen3:14b.
"""
import json
import os
import time
import urllib.request

MODEL = os.environ.get("MODEL", "qwen3:8b")
PROMPT = os.environ.get("PROMPT", "用两句话解释什么是 Kubernetes。")
URL = "http://localhost:11434/api/generate"

payload = {"model": MODEL, "prompt": PROMPT, "stream": False}
req = urllib.request.Request(
    URL,
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json"},
)

t0 = time.time()
with urllib.request.urlopen(req, timeout=300) as r:
    body = r.read().decode("utf-8")
wall = time.time() - t0
data = json.loads(body)

print("model:", data.get("model", MODEL))
print("HTTP: 200  wall_s:", round(wall, 2))
print("response:", data.get("response", "").strip()[:300])

for k in ("total_duration", "load_duration", "prompt_eval_duration",
          "eval_duration", "eval_count", "prompt_eval_count"):
    print(f"{k} = {data.get(k)}")

ec = data.get("eval_count") or 0
ed = data.get("eval_duration") or 0
if ec and ed:
    print(f"tokens_per_s = {ec / (ed / 1e9):.2f}")

# save raw response for the report
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"ollama_response_{MODEL.replace(':', '_')}.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
print("saved raw response:", out)
