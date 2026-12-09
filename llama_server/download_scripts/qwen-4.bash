set -euo pipefail

. /app/download_scripts/download.bash

pids=()

download \
    "https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF/resolve/main/Qwen4-35B-A3B-Uncensored-AD-Q4_K_M.gguf" \
    "base_models/Qwen4-35B-A3B-Uncensored-AD-Q4_K_M.gguf" \
    8 &
pids+=($!)

download \
    "https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF/resolve/main/Qwen4-35B-A3B-Uncensored-LoRA.gguf" \
    "LoRA/Qwen4-35B-A3B-Uncensored-LoRA.gguf" \
    4 &
pids+=($!)

download \
    "https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf" \
    "mmproj/mmproj-Qwen4-35B-A3B-BF16.gguf" \
    4 &
pids+=($!)

for pid in "${pids[@]}"; do
    wait "$pid"
done
echo "All downloads finished."
