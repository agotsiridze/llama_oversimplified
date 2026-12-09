set -euo pipefail

. /app/downloads/download.sh


download \
    "https://huggingface.co/SC117/Qwen3.8-Flash-Next-GSQ-RCO-abliterated-GGUF/resolve/main/mmproj-Qwen3.8-Flash-Next-BF16.gguf" \
    "Qwen3.8-Flash-Next/mmproj-Qwen3.8-Flash-Next-BF16.gguf" \
    3 &

download \
    "https://huggingface.co/SC117/Qwen3.8-Flash-Next-GSQ-RCO-abliterated-GGUF/resolve/main/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-abliterated-IQ3_S-00001-of-00002.gguf" \
    "Qwen3.8-Flash-Next/Qwen3.8-Flash-Next-GSQ-RCO-abliterated-IQ3_S-00001-of-00002.gguf" \
    8 &


wait
download \
    "https://huggingface.co/SC117/Qwen3.8-Flash-Next-GSQ-RCO-abliterated-GGUF/resolve/main/IQ3_S/Qwen3.8-Flash-Next-GSQ-RCO-abliterated-IQ3_S-00002-of-00002.gguf" \
    "Qwen3.8-Flash-Next/Qwen3.8-Flash-Next-GSQ-RCO-abliterated-IQ3_S-00002-of-00002.gguf" \
    5 &


wait

echo "All downloads finished."
