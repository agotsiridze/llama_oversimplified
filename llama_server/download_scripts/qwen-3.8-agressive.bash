set -euo pipefail

. /app/download_scripts/download.bash

download \
    "https://huggingface.co/HauhauCS/Qwen3.8-27B-Uncensored-HauhauCS-Aggressive-MTP-GGUF/resolve/main/Qwen3.8-27B-Uncensored-HauhauCS-Aggressive-IQ4_XS.gguf" \
    "base_models/Qwen3.8-27B-Uncensored-HauhauCS-Aggressive-IQ4_XS.gguf" \
    8 &
download \
    "https://huggingface.co/HauhauCS/Qwen3.8-27B-Uncensored-HauhauCS-Aggressive-MTP-GGUF/resolve/main/mmproj-Qwen3.8-27B-Uncensored-HauhauCS-Aggressive-BF16.gguf" \
    "mmproj/mmproj-Qwen3.8-27B-Uncensored-HauhauCS-Aggressive-BF16.gguf" \
    8 &


wait

echo "All downloads finished."
