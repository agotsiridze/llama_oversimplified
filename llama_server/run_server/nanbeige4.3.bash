MODEL="/app/models/base_models/Nanbeige4.3-33B-UNCENSORED-Q4_K_M.gguf"
SERVER="/src/llama-server"

mkdir -p /app/logs

$SERVER \
--model $MODEL \
--device CUDA0 \
--n-gpu-layers all \
--fit off \
--ctx-size 65536 \
--cache-type-k q4_0 \
--cache-type-v q4_0 \
--flash-attn on \
--parallel 1 \
--cont-batching \
--reasoning off \
--port "$PORT" \
--host 0.0.0.0 2>&1 | tee /app/logs/server.log
