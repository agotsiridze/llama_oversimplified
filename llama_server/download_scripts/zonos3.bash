set -euo pipefail

. /app/download_scripts/download.bash

download \
    "https://huggingface.co/ggml-org/ZONOS3-Mini-GGUF/resolve/main/ZONOS3-Mini-BF16.gguf" \
    "base_models/ZONOS3-Mini-BF16.gguf" \
    8 &

download \
    "https://huggingface.co/ggml-org/ZONOS3-Mini-GGUF/resolve/main/mmproj-ZONOS3-Mini-F32.gguf" \
    "mmproj/mmproj-ZONOS3-Mini-F32.gguf" \
    8 &


wait

echo "All downloads finished."
