MODEL="/app/models/base_models/gemma-4-31B-it-uncensored-heretic-Q5_K_M.gguf"
DRAFT="/app/models/draft_models/gemma-4-E4B-it-ultra-uncensored-heretic-Q4_K_M.gguf"
SERVER="/src/llama-server"

mkdir -p /app/logs

$SERVER \
--model $MODEL \
--model-draft $DRAFT \
--device CUDA0 \
--n-gpu-layers all \
--n-gpu-layers-draft all \
--fit off \
--ctx-size 98304 \
--cache-type-k q4_0 \
--cache-type-v q4_0 \
--cache-type-k-draft q4_0 \
--cache-type-v-draft q4_0 \
--batch-size 1024 \
--ubatch-size 256 \
--flash-attn on \
--parallel 1 \
--cont-batching \
--draft-p-min 0.2 \
--reasoning off \
--port "$PORT" \
--host 0.0.0.0 2>&1 | tee /app/logs/server.log
