# MLX LLM Fine-tuning in Practice (mlx-finetune)

> Turn your articles / notes into a local, personalized LLM that "speaks in your voice" on Apple Silicon Mac.
> No GPU, no server. Works from 16GB of unified memory.

This skill is a **battle-tested methodology + toolchain**, not a toy demo. It comes from a real project: fine-tuning hundreds of futures-trading WeChat articles into an 8B "futures-mentor-voice" model. Every pitfall hit along the way (fuse precision collapse, generation loops, numeric hallucination, the 8B ceiling) is documented in `references/pitfalls.md`.

## What it can do / cannot do

| ✅ Can | ❌ Cannot |
|---|---|
| Transfer **style, tone, jargon, analytical framework** | Inject large amounts of **brand-new domain knowledge** (that's the base model's / RAG's job) |
| Make a model "sound like someone" | Suddenly give an 8B model 27B-level reasoning & accuracy |
| Run fully offline / locally | Produce real-time or accurate facts out of nowhere (needs RAG injection) |

One line: **LoRA owns "how it sounds", the base model owns "whether it's right".** Know which half you want.

## Five-step pipeline

```bash
# 0) Environment check (won't modify your env)
python3 scripts/install.py --doctor

# 1) Make data (try --limit 5 first, then full run)
python3 scripts/excel_to_finetune.py --excel articles.xlsx --out ./data --limit 5
python3 scripts/excel_to_finetune.py --excel articles.xlsx --out ./data \
    --backend openai --base-url https://api.deepseek.com --api-key sk-xxx --model deepseek-chat

# 2) Train (QLoRA)
mlx_lm.lora --model mlx-community/Qwen3-8B-4bit --data ./data --train \
    --mask-prompt --batch-size 1 --num-layers 16 --learning-rate 1e-5 \
    --iters 400 --adapter-path ./adapters

# 3) Blind evaluation
python3 scripts/eval_finetune.py --adapter-path ./adapters --out ./eval.txt

# 4) Fuse into a standalone model (⚠️ must use --de-quantize)
mlx_lm.fuse --model mlx-community/Qwen3-8B-4bit --adapter-path ./adapters \
    --save-path ./mentor-bf16 --de-quantize
mlx_lm.convert --hf-path ./mentor-bf16 --mlx-path ./mentor-4bit -q --q-bits 4 --q-group-size 64

# 5) Serve
mlx_lm.server --model ./mentor-4bit --port 8080
```

## Applying it to your own domain

1. **Data format is the key**: for a "mentor/assistant", generate **QA pairs** (`{"messages":[system, user, assistant]}`); for a "rewriter", feed **raw text**. Don't mix.
2. **Rewrite `--system` and the generation prompt** in `excel_to_finetune.py` (defaults are futures examples).
3. **Extend `--filter`**: built-in `none / futures`; add your own domain keywords.
4. **Write your own eval**: the 10-question set is a template — include a "contradiction trap" and "hard-answer" questions for your domain.

## References

- `references/methodology.md` — three core judgments
- `references/workflow.md` — full steps & parameters
- `references/pitfalls.md` — real pitfalls
- `references/evaluation.md` — how to test a fine-tuned model objectively

---

Author: 我才是神龙大侠 ｜ License: MIT
