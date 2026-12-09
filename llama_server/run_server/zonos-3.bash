MODEL="/app/models/base_models/ZONOS3-Mini-BF16.gguf"
MMPROJ="/app/models/mmproj/mmproj-ZONOS3-Mini-F32.gguf"
SERVER="/src/llama-server"

mkdir -p /app/logs

$SERVER \
  -m $MODEL \
  -mm $MMPROJ \
  --host 0.0.0.0 \
  --port "$PORT" \
  -ngl 99 \
  -c 16384 \
  -fa on

