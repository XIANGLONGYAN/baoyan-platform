# MLX 大模型微调实战（mlx-finetune）

> 用 Apple Silicon Mac 把你的文章/笔记训成一个"用你的口吻说话"的本地专属模型。
> 无需显卡、无需服务器，16GB 内存即可上手。

本技能是**一套被真实跑通并验证过的方法论 + 工具链**，不是玩具 demo。它来自一个完整案例：把几百篇期货公众号文章，训成一个"期货导师口吻"的 8B 模型。过程中踩过的每一个坑（fuse 精度崩、生成死循环、数字幻觉、8B 天花板）都写进了 `references/pitfalls.md`。

## 它能做什么 / 不能做什么

| ✅ 能 | ❌ 不能 |
|---|---|
| 迁移**风格、语气、术语、分析框架** | 注入大量**全新领域知识**（那是基座 / RAG 的事） |
| 让模型"像某个人在说话" | 让 8B 突然拥有 27B 级的推理与准确性 |
| 离线、私本地运行 | 凭空给出实时/准确的事实数据（需 RAG 注入） |

一句话：**LoRA 负责"像不像"，基座负责"对不对"。** 想清楚你要的是哪一半。

## 五步流水线

```bash
# 0) 环境自检（不会擅自改你环境）
python3 scripts/install.py --doctor

# 1) 造数据（先 --limit 5 试跑，再全量）
python3 scripts/excel_to_finetune.py --excel 文章.xlsx --out ./data --limit 5
python3 scripts/excel_to_finetune.py --excel 文章.xlsx --out ./data \
    --backend openai --base-url https://api.deepseek.com --api-key sk-xxx --model deepseek-chat

# 2) 训练（QLoRA）
mlx_lm.lora --model mlx-community/Qwen3-8B-4bit --data ./data --train \
    --mask-prompt --batch-size 1 --num-layers 16 --learning-rate 1e-5 \
    --iters 400 --adapter-path ./adapters

# 3) 盲测评估
python3 scripts/eval_finetune.py --adapter-path ./adapters --out ./eval.txt

# 4) 融合成独立模型（⚠️ 必须 --de-quantize）
mlx_lm.fuse --model mlx-community/Qwen3-8B-4bit --adapter-path ./adapters \
    --save-path ./mentor-bf16 --de-quantize
mlx_lm.convert --hf-path ./mentor-bf16 --mlx-path ./mentor-4bit -q --q-bits 4 --q-group-size 64

# 5) 部署
mlx_lm.server --model ./mentor-4bit --port 8080
```

## 怎么套用到你自己的领域

1. **数据格式是关键**：想做"导师/助手"，就生成**问答对**（`{"messages":[system, user, assistant]}`）；想做"仿写机器"，就喂**纯文本**。不要混。
2. **改写 `--system` 和生成提示词**：`excel_to_finetune.py` 里默认是期货示例，把领域词、口吻要求换成你的即可。
3. **`--filter` 可扩展**：当前内置 `none / futures`，你可以照着加自己的领域关键词过滤。
4. **评估要自己做**：用 `eval_finetune.py` 跑 10 题只是模板，按你的领域重写那 10 个问题（一定要含"矛盾陷阱题"和"硬答案题"）。

## 文件结构

```
mlx-finetune/
├── SKILL.md                  # 自包含方法论入口
├── README.md / README.en.md
├── LICENSE.md
├── scripts/
│   ├── install.py            # 环境自检 + 安装指引
│   ├── excel_to_finetune.py  # Excel → 训练数据（核心）
│   └── eval_finetune.py      # 10 题盲测 harness
├── references/
│   ├── methodology.md        # 为什么这么训
│   ├── workflow.md           # 完整步骤与参数
│   ├── pitfalls.md           # 踩坑清单
│   └── evaluation.md         # 盲测评分卡
└── assets/
    └── architecture.svg      # fact/style 分离架构图
```

## 参考文档

- `references/methodology.md` — 三条核心判断
- `references/workflow.md` — 每一步的命令与参数详解
- `references/pitfalls.md` — 真实踩坑（fuse 精度、生成死循环、反幻觉、8B 天花板）
- `references/evaluation.md` — 怎么客观地测一个微调模型

---

作者：我才是神龙大侠 ｜ 许可证：MIT
