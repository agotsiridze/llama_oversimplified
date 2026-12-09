strata launch \
  --model-path "/app/models/Qwen3.8-Flash-Next/Qwen3.8-Flash-Next-GSQ-RCO-abliterated-IQ3_S-00001-of-00002.gguf" \
  --model iq3_s --family swift --data-dir /app/data \
  --context 131k --vision gpu --tune skip \
  --access lan --port 8081 \
  --save-preset main \
  --api-key-env API_KEY \
