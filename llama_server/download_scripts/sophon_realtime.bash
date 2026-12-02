set -euo pipefail

. /app/download_scripts/download.bash

download \
    "https://huggingface.co/Xylolabs/Sophon-Realtime-32B-Flash-GGUF/resolve/main/Sophon-Realtime-32B-Flash-Q5_K_M.gguf" \
    "base_models/Sophon-Realtime-32B-Flash-Q5_K_M.gguf" \
    16 &


wait

echo "All downloads finished."
