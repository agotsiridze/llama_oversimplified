SERVER="/src/llama-server"
THREADS=8   # set to your PHYSICAL core count

MODEL="/app/models/base_models/Qwen4-35B-A3B-abliterated-Mix-33G.gguf"
MMPROJ="/app/models/mmproj/mmproj-Qwen4-35B-A3B-BF16.gguf"
LORA="/app/models/LoRA/Qwen4-35B-A3B-Uncensored-LoRA.gguf"



$SERVER -m $MODEL \
  -ngl 99 --n-cpu-moe 30 --fit off \
  -c 131072 -np 1 \
  -fa on -ctk q8_0 -ctv q8_0 \
  -b 2048 -ub 2048 \
  -t $THREADS \
  --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU \
  --cache-reuse 256 \
  --jinja \
  --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0 \
  --host 0.0.0.0 --port $PORT



$SERVER \
  -m $MODEL \
  --mmproj $MMPROJ \
  --fit off \
  -ngl 99 \
  -np 1 \
  -c 131072 \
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
  --min-p 0.0
