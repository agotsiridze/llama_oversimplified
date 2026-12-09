set -euo pipefail

. /app/download_scripts/download.bash

# pids=()

download \
    "https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF/resolve/main/Qwen4-35B-A3B-Uncensored-AD-Q4_K_M-00001-of-00002.gguf" \
    "base_models/Qwen4-35B-A3B-Uncensored-AD-Q4_K_M-00001-of-00002.gguf" \
    12 &
pids+=($!)

download \
    "https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF/resolve/main/Qwen4-35B-A3B-Uncensored-AD-Q4_K_M-00002-of-00002.gguf" \
    "base_models/Qwen4-35B-A3B-Uncensored-AD-Q4_K_M-00002-of-00002.gguf" \
    4 &
pids+=($!)

download \
    "https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF/resolve/main/Qwen4-35B-A3B-Uncensored-LoRA.gguf" \
    "LoRA/Qwen4-35B-A3B-Uncensored-LoRA.gguf" \
    1 &
pids+=($!)

download \
    "https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf" \
    "mmproj/mmproj-Qwen4-35B-A3B-BF16.gguf" \
    1 &
pids+=($!)

for pid in "${pids[@]}"; do
    wait "$pid"
done
echo "All downloads finished."
