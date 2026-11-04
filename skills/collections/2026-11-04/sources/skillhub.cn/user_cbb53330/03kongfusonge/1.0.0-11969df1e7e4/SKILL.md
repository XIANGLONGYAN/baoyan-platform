---
name: mlx-finetune
description: 在 Apple Silicon Mac 上用 MLX + QLoRA 微调大模型（fine-tune / LoRA / 微调 / 风格迁移 / 口吻迁移 / 本地训练 / 数据集制作 / 数据生成 / 反幻觉 / 模型融合 fuse / 量化 / 知识蒸馏 / 个人专属模型 / 导师模型 / 领域适配 / 领域微调 / text generation / chat fine-tuning / 私有模型 / 离线模型）。提供从数据清洗切块、调用大模型生成问答对、MLX QLoRA 训练、盲测评估到 bf16 融合的完整可运行工具链与实战避坑指南，无需 GPU 服务器，16GB 内存即可上手。
agent_created: true
---

# MLX 大模型微调实战

把一篇篇自己的文章、笔记、公众号内容，训成一个"用你的口吻说话、懂你领域"的本地模型。
本技能基于在 MacBook Air M4 24GB 上完整跑通的 QLoRA 流程，附带可直接复用的脚本与踩坑清单。

## 这条技能能帮你做什么

- 用 **MLX + QLoRA** 在 Apple Silicon Mac（16GB 起步）上微调 7B–8B 模型，无需显卡、无需服务器
- 把微信公众号文章 / 笔记 / 文档批量转成训练数据（`scripts/excel_to_finetune.py`）
- 训练后 **风格迁移**（口吻、术语、分析框架）效果立竿见影
- 提供 **10 题盲测脚本**和评分卡，客观评估"像不像 / 对不对"
- 告诉你 **fuse（模型融合）的正确姿势**，避免白训一场

## 三条必须先记住的核心判断

1. **训练数据的形式，决定模型的能力形式。**
   - 喂 `{"messages":[问答对]}` → 得到"会按这个口吻回答问题"的导师模型
   - 喂 `{"text":文章}`（纯续写）→ 得到"会写这类文章"的模型
   - 想做"导师"，就做问答对，这是本技能的主线。

2. **基座决定"说得对不对"，LoRA 只决定"像不像"。**
   - 风格、语气、格式、任务模式，LoRA 一学就会（浅层特征）
   - 全新领域知识、严密推理，LoRA 补不上——那是基座的事
   - 推论：8B 能模仿口吻，但给不出比 8B 更强的专业知识。要"既像又准"，要么上更大基座，要么用 RAG 把事实从外部注入。

3. **口吻是 style，数据是 fact。LoRA 能学 style，永远给不了 fact。**
   - 模型会编一个"看起来合理"的数（因为它没有数据源）
   - 正确架构：`外部数据(fact) → 拼进 prompt → 微调模型(style) 负责解读`。这就是 RAG。

## 五步流水线（速查）

```bash
# 0) 准备环境（脚本自带自检，不会擅自改你环境）
python3 scripts/install.py --doctor

# 1) 造数据：Excel → train.jsonl / valid.jsonl
python3 scripts/excel_to_finetune.py --excel 文章.xlsx --out ./data --limit 5   # 先试 5 篇
python3 scripts/excel_to_finetune.py --excel 文章.xlsx --out ./data \
    --backend openai --base-url https://api.deepseek.com --api-key sk-xxx --model deepseek-chat

# 2) 训练（QLoRA，约 40–90 分钟，16GB 也能跑）
mlx_lm.lora --model mlx-community/Qwen3-8B-4bit --data ./data --train \
    --mask-prompt --batch-size 1 --num-layers 16 --learning-rate 1e-5 \
    --iters 400 --adapter-path ./adapters

# 3) 盲测评估（10 题，含矛盾陷阱与硬答案）
python3 scripts/eval_finetune.py --adapter-path ./adapters --out ./eval.txt

# 4) 融合成独立模型（⚠️ 必须 --de-quantize，否则只保留 13% 效果）
mlx_lm.fuse --model mlx-community/Qwen3-8B-4bit --adapter-path ./adapters \
    --save-path ./mentor-bf16 --de-quantize
mlx_lm.convert --hf-path ./mentor-bf16 --mlx-path ./mentor-4bit -q --q-bits 4 --q-group-size 64

# 5) 用起来
mlx_lm.server --model ./mentor-4bit --port 8080   # OpenAI 兼容接口
```

## 选型决策表

| 你的内存 | 推荐基座 | 备注 |
|---|---|---|
| 16 GB | Qwen3-8B-4bit（~4.6 GB） | 起步门槛，风格迁移够用 |
| 24 GB | 同上；或 Qwen3.8-27B-4bit（~16 GB，慢） | 27B 更准但约 5 tok/s、无风扇降频 |
| 48 GB+ | Qwen3.8-27B-4bit | 舒服 |

| 想做 | 喂什么数据 | 预期 |
|---|---|---|
| 口吻/风格导师 | 问答对（messages） | ✅ 立竿见影 |
| 仿写文章 | 纯文本（text） | ✅ 可行 |
| 注入大量新知识 | — | ❌ 别用 LoRA，用 RAG 或全参微调 |

## 必看的三个坑（详细见 references/pitfalls.md）

- **fuse 精度陷阱**：把 adapter 直接合进 4-bit 基座只保留 ~13% 训练效果，必须 `--de-quantize` 先合并成 bf16 再量化。
- **生成死循环**：`mlx_lm.generate` 默认 `temp=0` 贪心解码，遇到矛盾/开放问题会无限重复。用 `--temp 0.7 --top-p 0.9 --xtc-probability 0.5 --xtc-threshold 0.1`（mlx-lm 0.32.2 已移除 `--repetition-penalty`，改用 XTC）。
- **反幻觉只在定向句式生效**：加"不知道就说不知道"的样本能治"编造数字"，但模型仍会顺着错误前提推演。要彻底解决必须配 RAG + 输出护栏。

## 合规提醒

- 若涉及金融/医疗等持牌领域，模型输出可能落入咨询范畴，仅供个人学习研究，勿对外提供确定性建议
- AI 生成内容按 GB 45438-2025 做显式 + 隐式标识
- 训练数据注意版权：公开 ≠ 可免费用于模型训练

## 参考文档

- `references/methodology.md` — 核心方法论（为什么这么训）
- `references/workflow.md` — 完整步骤与参数详解
- `references/pitfalls.md` — 踩坑清单（血泪版）
- `references/evaluation.md` — 10 题盲测评分卡
