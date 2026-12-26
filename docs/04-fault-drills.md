# 故障演练记录：OOM、模型加载失败与 KV cache 压力

日期：2026-12-24（按实际填）
环境：WSL2 Ubuntu 24.04 / RTX 5080 16GB / vLLM 0.35.0 / Qwen3-8B-AWQ
服务参数：--gpu-memory-utilization 0.8 --max-model-len 4096 --port 8000

> **English TL;DR —** I deliberately triggered three failures on the local vLLM service. (1) CUDA OOM while vLLM was running: `/v1/models` still answered 200, but GPU memory fell from about 14.4 GiB to 1.56 GiB until vLLM was restarted. (2) Wrong local model path: HFValidationError appeared before any GPU work. (3) Long-output run at high concurrency: KV cache reached 97.7% with 15 preemptions even though waiting count stayed at zero. The Chinese sections below are the raw lab notes.

---

## 演练 1：OOM（显存不足）

**目标**：观察 CUDA OOM 报错长什么样，能读懂并说明为什么会发生。

**操作记录**
- 重启 vLLM 后正常时 GPU 显存：used **14427** / 16303 MiB
- 触发方式：在独立 Python 进程里用 `torch.empty` 向 GPU 申请超大未初始化字节张量
- 第一步：申请 16 GiB → **竟然成功**（`allocated 17179869184`）
- 第二步：申请 32 GiB → 触发 OOM
- 命令：
  ```bash
  ~/vllm-env/bin/python -c "import torch; x=torch.empty(32*1024**3, dtype=torch.uint8, device='cuda'); print('allocated', x.numel())"
  ```

**现象（关键报错原文）**
```
[W1224 14:57:12.728147796 CUDACachingAllocator.cpp:3934] memory allocation failed with OOM on device 0 while trying to allocate 34359738368 bytes (free: 15679356928, total: 17066360832).
...
torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 32.00 GiB. GPU 0 has a total capacity of 15.89 GiB of which 14.60 GiB is free. Process 17953 has 17179869184.00 GiB memory in use. Including non-PyTorch memory, this process has 17179869184.00 GiB memory in use. Of the allocated memory 0 bytes is allocated by PyTorch, and 0 bytes is reserved by PyTorch but unallocated.
```
（注：`17179869184.00 GiB` 是单位显示 bug，17179869184 字节 = 16 GiB。）

**定位思路**
- 看 `Tried to allocate 32.00 GiB`：本次要申请 32GiB
- 看 `total capacity 15.89 GiB`：整卡总量；`free 14.60 GiB`：报错当刻的空闲量；32 > 15.89 → 必然 OOM
- 异常点：16 GiB 的 `torch.empty` 竟然成功；且 32GiB 报错时 free=14.60 GiB（约等于整卡空置），`nvidia-smi` 当时 used 只有 1564 MiB——与 vLLM 应占 14.2GiB 不符
- 解释（WSL2 特有，待进一步验证）：WSL2 的 GPU 经 Windows WDDM 虚拟化，除专用 VRAM 外还有“共享 GPU 内存”（约 RAM 的一半）与分页机制；`torch.empty` 不写入、可能懒提交；16GiB 可溢出到共享内存并把 vLLM 的显存页换走；32GiB 超过可提交上限才 OOM
- 结论：OOM 报错只杀死那个独立 Python 进程，vLLM API 仍返回 200；但**“活着”不等于没受影响**——vLLM 的 GPU 驻留被换页，重启后才恢复

**恢复 / 验证**
- OOM 进程退出后 `curl -s http://localhost:8000/v1/models` 仍返回 `qwen3-8b-awq`（API 正常）
- `nvidia-smi --query-gpu=memory.used,memory.total --format=csv` → **1564 MiB / 16303 MiB**（异常：vLLM 不再占显存）
- 用 `llm_stop.sh` 停止 vLLM → 重新 `llm_start.sh` → used 回到 **14427 MiB / 16303 MiB**，`llm_status.sh` 全部 200

**预防措施**
- 设置合理的 `--gpu-memory-utilization`（留出系统/其他进程空间）
- 控制 `--max-model-len`，避免单请求上下文过长
- 监控 `kv_cache_usage_perc`、`preemptions` 和显卡显存
- 不要在 vLLM 服务运行时用 `torch.empty` 做超大显存压力测试（WSL2/WDDM 下可能把 vLLM 换页而不是直接失败）
- 若做过显存压测，之后用 `nvidia-smi` 确认 vLLM 仍占 ~14GB；若异常就 `llm_stop.sh` → `llm_start.sh` 重启

---

## 演练 2：模型加载失败

**目标**：能根据启动日志定位模型路径/配置错误。

**操作记录**
- 用错误模型路径在另一端口起第二个 vLLM（主服务 8000 不受影响）：
  ```bash
  vllm serve ~/models/Qwen3-8B-AWQ-typo --served-model-name typo-test --port 8001 --max-model-len 4096
  ```
- 预期报错：路径不存在，transformer 把绝对路径当成 HuggingFace repo id 校验失败
- 修复：把路径改回 `~/models/Qwen3-8B-AWQ`（或直接 `llm_start.sh`），确认服务恢复

**现象（关键报错原文）**
```
huggingface_hub.errors.HFValidationError: Repo id must be in the form 'repo_name' or 'namespace/repo_name': '~/models/Qwen3-8B-AWQ-typo'. Use `repo_type` argument if needed.
...
OSError: Repo id must be in the form 'repo_name' or 'namespace/repo_name': '~/models/Qwen3-8B-AWQ-typo'. Use `repo_type` argument if needed.
```

**定位思路**
- 报错栈在 `create_engine_config` → `PreTrainedConfig.get_config_dict` → `cached_file` → `huggingface_hub.validate_repo_id`，**还没到 GPU 加载**
- 本地目录不存在时，transformers 会把字符串当 HF 仓库名；`~/...` 带斜杠、不符合 repo id 格式 → `HFValidationError`
- 先确认目录：`ls ~/models/Qwen3-8B-AWQ-typo` → No such file or directory
- 再确认正确目录：`ls ~/models/Qwen3-8B-AWQ/config.json` → 文件存在
- 如果目录存在但缺 config.json，会报 “does not appear to have a file named config.json”
- 另一个输入错误：`cd ~/vllm-env/bin/activate` → Not a directory（activate 是文件，不是目录）；应 `source ~/vllm-env/bin/activate`，当时提示符已有 `(vllm-env)`，本来已经激活了

**修复验证**
- 主服务仍在：`curl -s http://localhost:8000/v1/models` → `qwen3-8b-awq`
- 正确启动仍用 `llm_start.sh`；不要同时在 8000 启动第二个实例

**预防**
- 启动前检查模型目录存在、含 config.json 和 *.safetensors
- 用固定变量/脚本封装启动命令

---

## 演练 3：延迟升高（高并发/长上下文）

**目标**：观察 TTFT、E2E 延迟、Queue Time、KV cache usage、Preemptions 的变化。

**操作**
- 先 `llm_status.sh` 确认全 200；然后：
  ```bash
  llm_bench.sh --levels 8,32,64 --requests 32 --max-tokens 1024 --prompt "请详细写一篇约 800 字的中文文章，主题是 Kubernetes 的核心架构、调度流程与常见故障。"
  ```
- 这次是“高并发 + 长输出”（每条约 727 tokens），用来把 KV cache 压力拉高；`--prompt` 是为 Day5 新加的选项，`enable_thinking:false`、stream 流式、temperature=0 不变
- Grafana 看板：TTFT P95、E2E P95、Queue Time P95、KV Cache Usage、Preemptions、Running/Waiting

**现象（bench 输出）**
```
url=http://localhost:8000 model=qwen3-8b-awq max_tokens=1024 levels=[8, 32, 64]
warmup: ok ttft=0.027s latency=5.344s tokens=727
{"concurrency": 8,  "requests": 32, "success": 32, "failed": 0, "wall_s": 22.819, "ttft_avg_s": 0.049, "ttft_p50_s": 0.052, "ttft_p95_s": 0.069, "latency_avg_s": 5.675,  "tokens_total": 23258, "per_req_tokens_avg": 726.8, "per_req_toks_s_avg": 128.07, "aggregate_toks_s": 1019.23}
{"concurrency": 32, "requests": 32, "success": 32, "failed": 0, "wall_s": 7.768,  "ttft_avg_s": 0.144, "ttft_p50_s": 0.162, "ttft_p95_s": 0.185, "latency_avg_s": 7.631,  "tokens_total": 23287, "per_req_tokens_avg": 727.7, "per_req_toks_s_avg": 95.36,  "aggregate_toks_s": 2997.88}
{"concurrency": 64, "requests": 64, "success": 64, "failed": 0, "wall_s": 13.608, "ttft_avg_s": 0.255, "ttft_p50_s": 0.236, "ttft_p95_s": 0.399, "latency_avg_s": 12.771, "tokens_total": 46375, "per_req_tokens_avg": 724.6, "per_req_toks_s_avg": 56.75,  "aggregate_toks_s": 3407.91}
saved: ../data/bench_long_20261224_152245.csv
```

**分析**
- TTFT 平均：0.049s → 0.144s → 0.255s；P95：0.069s → 0.185s → 0.399s（并发越高，batch 变大/抢占重算的影响越明显）
- 平均延迟：5.675s → 7.631s → 12.771s
- 单请求 tok/s：128.07 → 95.36 → 56.75（下降约 56%）
- 聚合吞吐：1019.23 → 2997.88 → 3407.91 tok/s（32→64 并发翻倍只涨 13.7%）
- 总 token：23258 / 23287 / 46375；64 并发 × 约 725 token = 46,375 tokens > KV cache 容量 37,888 → 已超过一整池 KV 的量，触发 KV 压力
- 全部成功：32/32、32/32、64/64，无失败
- 结论：高并发 + 长输出把 KV cache 推向饱和；32→64 聚合吞吐几乎停滞（GPU 算力/KV 容量饱和），单请求 tok/s 大幅下降、TTFT 上升 —— 典型的“吞吐上去但单请求变差”的拐点
- Prometheus max_over_time 查询结果（15:22 左右那轮）：`num_requests_running` 峰值 **64**；`num_requests_waiting` 峰值 **0**；`kv_cache_usage_perc` 峰值 **0.9771（97.7%）**；`num_preemptions_total` 累计 **15**（进程重启后开始计数，本轮从 0 增到 15）
- Grafana 观察（15:22–15:25）：Running 曲线峰值约 60+（与 Prometheus 的 64 一致）；`Preemptions / min` 出现约 10–15/min 尖峰；GPU Utilization ≈ 100%；GPU Power ≈ 250W；GPU Temperature 最高约 50°C；GPU Memory Used 从约 14.2k 升到约 15k / 16.3k MiB
- Queue Time P95 明显抬升（约 200–300ms 量级）；Inter-token Latency P95 从约 9.6ms 升到约 15–18ms
- 注意：`num_requests_waiting` 一直为 0，但 KV 已到 97.7% 且出现 15 次抢占 → 这轮的背压表现为“抢占/重算”，不是 waiting 计数上涨；不要只看 Waiting 面板就判断没压力
- 缓解：降低并发、缩短 max_tokens/prompt、提高 max-model-len 的代价要权衡、增加显存/多副本

**原始数据**：`../data/bench_long_20261224_152245.csv`
