#!/usr/bin/env bash
# Qwen3.8-Flash-Next IQ3_XXS: experts in RAM, no SSD expert reads.
#   docker exec strata_server bash /app/qwen_IQ3_XXS.bash plan   # show the plan, change nothing
#   docker exec -d strata_server bash /app/qwen_IQ3_XXS.bash     # start the server
set -euo pipefail

STRATA=/src/terminal/bin/strata
COMMON=(--family qwen --model IQ3_XXS --model-path /models --data-dir /data
        --vision off --set vram-reserve-mib=1500)

if [ "${1:-}" = "plan" ]; then
  exec "$STRATA" launch --plan "${COMMON[@]}"
fi

: "${API_KEY:?API_KEY is not set: add it to .env (openssl rand -hex 24)}"
export STRATA_LAUNCH_KEY="$API_KEY"
mkdir -p /data/logs
exec "$STRATA" launch --no-tui --access lan --port "${PORT:-8081}" \
  --api-key-env STRATA_LAUNCH_KEY "${COMMON[@]}" >>/data/logs/qwen_IQ3_XXS.log 2>&1
