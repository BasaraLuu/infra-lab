#!/usr/bin/env bash
# 一键体检：看 3 个 systemd 服务 + 4 个 HTTP 端口是否活着。
echo "== systemd services =="
for s in prometheus grafana-server gpu-exporter; do
  state=$(systemctl is-active "$s" 2>/dev/null || true)
  printf '%-16s %s\n' "$s" "${state:-unknown}"
done

echo "== HTTP endpoints =="
printf '%-34s -> ' "vllm :8000 /v1/models"
curl -s -o /dev/null -w '%{http_code}\n' --max-time 5 http://localhost:8000/v1/models || true
printf '%-34s -> ' "gpu exporter :9400 /metrics"
curl -s -o /dev/null -w '%{http_code}\n' --max-time 5 http://localhost:9400/metrics || true
printf '%-34s -> ' "prometheus :9090 /-/healthy"
curl -s -o /dev/null -w '%{http_code}\n' --max-time 5 http://localhost:9090/-/healthy || true
printf '%-34s -> ' "grafana :3000 /api/health"
curl -s -o /dev/null -w '%{http_code}\n' --max-time 5 http://localhost:3000/api/health || true
