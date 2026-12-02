set -euo pipefail

. /app/download_scripts/download.bash

download \
    "https://huggingface.co/dealignai/Nanbeige4.3-33B-UNCENSORED-GGUF/resolve/main/Nanbeige4.3-33B-UNCENSORED-Q4_K_M.gguf" \
    "base_models/Nanbeige4.3-33B-UNCENSORED-Q4_K_M.gguf" \
    16 &


wait

echo "All downloads finished."
