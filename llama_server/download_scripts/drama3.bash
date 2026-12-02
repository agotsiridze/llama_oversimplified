set -euo pipefail

. /app/download_scripts/download.bash

download \
    "https://huggingface.co/prithivMLmods/drama-3-TTS-GGUF/resolve/main/drama-3.MXFP4_MOE.gguf" \
    "base_models/drama-3.MXFP4_MOE.gguf" \
    16 &

download \
    "https://huggingface.co/prithivMLmods/drama-3-TTS-GGUF/resolve/main/drama-3.mmproj-bf16.gguf" \
    "mmproj/drama-3.mmproj-bf16.gguf" \
    16 &


wait

echo "All downloads finished."
