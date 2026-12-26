#!/usr/bin/env bash

fail=0

for url in \
  "http://localhost:8000/v1/models" \
  "http://localhost:9400/metrics" \
  "http://localhost:9090/-/healthy" \
  "http://localhost:3000/api/health"
do
  code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 3 "${url}")
  echo "${url} -> ${code}"
  if [ "${code}" = "200" ]; then
    echo "  OK"
  else
    echo "  FAIL"
    fail=1
  fi
done

disk_used=$(df -P / | awk 'NR==2 {gsub("%","",$5); print $5}')
echo "disk / -> ${disk_used}%"
if [ "${disk_used}" -ge 80 ]; then
  echo "  WARN"
else
  echo "  OK"
fi

used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
total=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits)
gpu_pct=$(( ${used} * 100 / ${total} ))
echo "GPU memory -> ${used} / ${total} MiB (${gpu_pct}%)"
if [ "${gpu_pct}" -ge 90 ]; then
  echo "  HIGH"
else
  echo "  OK"
fi

if [ "${fail}" -eq 0 ]; then
  echo "OVERALL: OK"
  exit 0
else
  echo "OVERALL: FAIL"
  exit 1
fi
