set -euo pipefail

. /app/downloads/download.sh

download \
    "https://huggingface.co/Shockem/Qwen4-35B-A3B-Uncensored-NVFP4-Basalt/resolve/main/Qwen4-35B-A3B-Uncensored-NVFP4.basalt" \
    "base_models/Qwen4-35B-A3B-Uncensored-NVFP4.basalt" \
    16 &



wait

echo "All downloads finished."
