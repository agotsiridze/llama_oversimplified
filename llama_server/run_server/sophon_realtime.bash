MODEL="/app/models/base_models/Sophon-Realtime-32B-Flash-Q5_K_M.gguf"
SERVER="/src/llama-server"

mkdir -p /app/logs

$SERVER \
  -m "$MODEL" \
  --host 0.0.0.0 \
  --port "$PORT" \
  -ngl 99 \
  -c 32768 \
  -np 1 \
  -fa on \
  -ctk q8_0 \
  -ctv q8_0
