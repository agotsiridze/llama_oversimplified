SERVER="/src/llama-server"
THREADS=8   # set to your PHYSICAL core count

MODEL="/app/models/base_models/Qwen4-35B-A3B-Uncensored-AD-Q4_K_M-00001-of-00002.gguf"
MMPROJ="/app/models/mmproj/mmproj-Qwen4-35B-A3B-BF16.gguf"
LORA="/app/models/LoRA/Qwen4-35B-A3B-Uncensored-LoRA.gguf"




$SERVER \
  -m $MODEL \
  --mmproj $MMPROJ \
  --fit off \
  -ngl 99 \
  -np 1 \
  -c 131072 \
  -ctk q8_0 -ctv q8_0 \
  --n-cpu-moe 10 \
  -fa on \
  --jinja \
  --load-mode mmap \
  --lazy-mode on \
  -ot per_layer_token_embd=CPU \
  --spec-type draft-mtp \
  --spec-draft-n-max 2 \
  --temp 1.0 \
  --top-p 0.95 \
  --top-k 20 \
  --min-p 0.0 \
  --port $PORT \
  --host 0.0.0.0
