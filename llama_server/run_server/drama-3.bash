MODEL="/app/models/base_models/gemma-4-31B-it-uncensored-heretic-Q5_K_M.gguf"
DRAFT="/app/models/draft_models/gemma-4-E4B-it-ultra-uncensored-heretic-Q4_K_M.gguf"
SERVER="/src/llama-server"

mkdir -p /app/logs

$SERVER \
  -m /app/models/base_models/drama-3.MXFP4_MOE.gguf \
  -mm /app/models/mmproj/drama-3.mmproj-bf16.gguf \
  --host 0.0.0.0 \
  --port "$PORT" \
  -ngl 99 \
  -c 16384 \
  -fa on

