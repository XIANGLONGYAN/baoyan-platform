# 完整工作流：从 Excel 到可部署模型

本篇是"术"。每一步都来自真实跑通的命令行，参数均经过实测。环境为 MacBook Air M4 24GB，MLX 生态。

---

## 第 0 步：环境准备

```bash
python3 scripts/install.py --doctor          # 自检（不会改环境）
pip3 install "mlx-lm[train]" pandas openpyxl requests
```

`mlx_lm.lora --help` 能出帮助即 OK。注意：MLX 是 **Apple Silicon 专属**，Windows / Linux 机器请改用 LLaMA-Factory / unsloth（它们消费同样的 messages 格式数据，流程可平移）。

---

## 第 1 步：造数据（Excel → jsonl）

先小样本试跑，确认切块干净：

```bash
python3 scripts/excel_to_finetune.py --excel 文章.xlsx --out ./data --limit 5
python3 scripts/excel_to_finetune.py --excel 文章.xlsx --out ./data --dry-run   # 只切块不调模型
```

确认无误后正式生成。两种后端：

```bash
# 本地 Ollama（已在 Mac 上装好时）
python3 scripts/excel_to_finetune.py --excel 文章.xlsx --out ./data \
    --backend ollama --model qwen2.5:7b

# 云端 OpenAI 兼容接口（质量更好）
python3 scripts/excel_to_finetune.py --excel 文章.xlsx --out ./data \
    --backend openai --base-url https://api.deepseek.com \
    --api-key sk-xxx --model deepseek-chat
```

参数要点：

| 参数 | 建议 | 说明 |
|---|---|---|
| `--limit` | 先 5，再全量 | 先用小样本验证链路 |
| `--per-chunk` | 3–5 | 每个文本块生成几组问答 |
| `--chunk-size` | 900 | 按语义切块，超长段落会自动按句子再切 |
| `--filter futures` | 按需 | 只保留某领域问答（需改 `FILTER_WORDS`） |
| `--workers` | 4 | 并发数；近千块串行要几小时 |
| `--system` | 必改 | 写入每条数据的 system 提示词，定义角色口吻 |

产出：`data/train.jsonl`、`data/valid.jsonl`。**下一步务必人工抽查 20 条**：答案有没有编造、口吻对不对味、有没有残留"原文/作者"之类的旁观者措辞。

---

## 第 2 步：训练（QLoRA）

```bash
mlx_lm.lora \
  --model mlx-community/Qwen3-8B-4bit \
  --data ./data \
  --train \
  --mask-prompt \
  --batch-size 1 \
  --num-layers 16 \
  --learning-rate 1e-5 \
  --iters 400 \
  --adapter-path ./adapters
```

| 参数 | 值 | 原因 |
|---|---|---|
| `--mask-prompt` | 必加 | 只对"回答"算 loss，模型才学**怎么答**，而不是学复述问题 |
| `--batch-size 1` | 保守 | 24GB 可试 2，先用 1 保不崩 |
| `--num-layers 16` | 默认 | 显存吃紧降到 8 |
| `--learning-rate 1e-5` | 常规 | LoRA 一般 1e-5 ~ 5e-5 |
| `--iters 400` | ≈2 轮 | 200 条 batch 1，1 轮 = 200 iters |

看训练过程：train loss 和 valid loss **都在降** → 正常；train 降但 valid 反弹 → 过拟合，停掉减 iters。每 100 iters 存一次 checkpoint。

内存吃紧时加 `--grad-checkpoint`（用速度换内存）或 `--num-layers 8`。

---

## 第 3 步：盲测评估

```bash
python3 scripts/eval_finetune.py --adapter-path ./adapters --out ./eval.txt
# 对照基座：python3 scripts/eval_finetune.py --adapter-path ./adapters --with-base
```

默认 10 题是期货示例评测集（含矛盾陷阱与硬答案）。**评分卡见 `evaluation.md`**。重点看三件事：客观题正确率、矛盾盲（Q4 类）、开放题是否编造。

---

## 第 4 步：融合成独立模型（fuse）⚠️ 最易翻车的一步

**没测过效果前别急着 fuse**——adapter 是独立的，随时能换；fuse 之后要重新训练才能改。

⚠️ **直接把 adapter 合进 4-bit 基座，社区实测只保留约 13% 训练效果**（8-bit 基座保留 99.9%）。原因是「反量化 → 加 delta → 再量化」的二次量化噪声比 delta 本身还大 1.8 倍。**正确顺序：先在 bf16 合并，再按需量化。**

```bash
# 4.1 合并成 bf16 母版（完整保留效果，约 16 GB）
mlx_lm.fuse \
  --model mlx-community/Qwen3-8B-4bit \
  --adapter-path ./adapters \
  --save-path ./mentor-bf16 \
  --de-quantize

# 4.2 再压成 4-bit 日常版（约 4.6 GB，跑得快）
mlx_lm.convert \
  --hf-path ./mentor-bf16 \
  --mlx-path ./mentor-4bit \
  -q --q-bits 4 --q-group-size 64
```

`mentor-bf16` 留着当母版（以后换基座、加数据参照）；`mentor-4bit` 是日常用的版本。

**备选**：训练时直接用 8-bit 基座（`mlx-community/Qwen3-8B-8bit`），fuse 时一步到位保留 99.9%，产物约 8.7 GB，代价是训练内存压力更大。

---

## 第 5 步：部署

```bash
mlx_lm.chat   --model ./mentor-4bit
mlx_lm.server --model ./mentor-4bit --port 8080   # OpenAI 兼容接口，可接 Open WebUI / 你的应用
```

---

## 注意事项

- Air 无风扇，长时间满载会降频；插电、放硬质平面上；超过 1 小时明显变慢属正常。
- 系统设置 → 电池 → 防止自动睡眠，或开着盖子。
- 16GB 机器跑 27B 不现实（装不下）；24GB 能跑 27B-4bit 但约 5 tok/s 且会降频。
