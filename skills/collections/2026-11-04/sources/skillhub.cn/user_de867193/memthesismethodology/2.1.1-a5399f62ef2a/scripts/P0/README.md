# 论文工程化脚本包 v1.0（研究生使用指南）

> 写给 MEM 在职研究生的"论文工程化"工具包  
> 工具：4 个 Python 脚本 + 1 个 Shell 流水线  
> 适用：从“我有一堆数据和草稿”到“我有完整分析报告 + 自检报告”

---

## 30 秒上手

```bash
# 1. 准备你的项目目录
mkdir -p my_paper/00_原始资料 my_paper/01_输出
cp data.csv my_paper/00_原始资料/        # 你的数据
cp paper.md my_paper/00_原始资料/        # 你的草稿（可选）

# 2. 复制脚本到本地
cp scripts_P0/*.py scripts_P0/*.sh my_paper/

# 3. 一键跑
bash end_to_end.sh my_paper

# 4. 看报告
ls my_paper/01_输出/
```

完事。**30 秒出 5 类报告**（第 5 类为降重后的参考文献还原校验，直接看终端输出）。

---

## 5 个脚本是干嘛的

| 脚本 | 一句话 | 必选？ |
|------|--------|-------|
| `data_analysis.py` | 喂 CSV，自动出相关矩阵 + 回归 + 报告 | ⭐必选 |
| `aigc_check.py` | 喂 .md，自动评分“AI 味” + 标套路句 | 推荐 |
| `verify_citations.py` | 喂参考文献，自动验真伪 + 标可疑 | 推荐 |
| `verify_refs_preserved.py` | 降重前后比对，确认参考文献没被误改 | ⭐降重后必跑 |
| `end_to_end.sh` | 串起上面 4 个，一键跑 | ⭐必选 |

---

## 输入文件怎么准备

工具不强求所有文件都在——**有哪个跑哪个**：

| 文件 | 必需? | 内容要求 |
|------|-------|---------|
| `data.csv` | 跑数据分析时必需 | 数值列≥2，行数≥10 |
| `paper.md` | 跑 AIGC/引用时必需 | 任意 .md 论文草稿 |
| `references.md` | 单独跑引用时用 | 可选，没的话会用 paper.md 的"参考文献"章节 |

**推荐**：先准备 data.csv，工具的杀伤力主要在这里。

---

## 输出文件长啥样

`01_输出/` 目录会生成 7 个文件：

```
01_输出/
├── analysis_report.md    ⭐ 数据分析报告（主菜）
├── heatmap.png            ⭐ 相关性热力图
├── aigc_report.md         ⭐ AIGC 痕迹检测报告
├── citation_report.md     ⭐ 引用验证报告
├── aigc_report.json       机器可读（备查）
├── citation_report.json   机器可读（备查）
└── README.md              终稿索引
```

---

## 每个脚本怎么单独跑

### data_analysis.py

```bash
# 自动选目标变量（最相关的那列）
python data_analysis.py --input data.csv

# 手动指定目标变量
python data_analysis.py --input data.csv --target 延期天数

# 输出到指定目录
python data_analysis.py --input data.csv --output ./reports
```

**输出**：
- 描述统计表
- 与目标变量的相关表
- 回归方程
- 分组对比（Cohen's d）
- 热力图

### aigc_check.py

```bash
# 检测论文 AI 味
python aigc_check.py --input paper.md

# 顺便存 JSON
python aigc_check.py --input paper.md --json aigc.json
```

**输出**：6 步法全跑 + 总分（0-100，0=人类味浓，100=AI 味重）

### verify_citations.py

```bash
# 本地模式（无需联网，5s 出结果）
python verify_citations.py --input paper.md

# 联网模式（用 OpenAlex API 二次验证）
python verify_citations.py --input paper.md --mode full
```

**输出**：每条引用打分（✓可信 / ⚠️可疑 / ❌不可信）

### verify_refs_preserved.py

```bash
# 降重后确认参考文献没被误改（防盲审翻车）
python verify_refs_preserved.py --before 降重前.md --after 降重后.md

# 跑自带 demo（演示它能抓住“依托于/探究”这类生造词误改）
python verify_refs_preserved.py --demo
```

**输出**：逐条比对两版参考文献，`PASS`=完好 / `FAIL`=有被改（必须还原后禁止二次查重）。

> 🎯 为什么必须有它：真实事故——降重工具会把参考文献标题也改写（“基于→依托于、分析→剖析、研究→探究”），盲审专家一比对原文献就抓。卡12 降重闭环已强制要求降重后跑它。

### end_to_end.sh

```bash
# 跑完整流水线
bash end_to_end.sh my_project

# 跑 demo（自动生成 10 行示例数据）
bash end_to_end.sh --demo
```

---

## 报告怎么看（解读指南）

### 1. analysis_report.md 怎么读

| 看到 | 意思 | 怎么办 |
|------|------|-------|
| `r > 0.7` 或 `r < -0.7` | 强相关 | 可作为核心结论 |
| `0.4 < |r| < 0.7` | 中等相关 | 配合作讨论 |
| `|r| < 0.4` | 弱相关 | 不写进论文 |
| Cohen's d > 0.8 | 大效应 | 强调差异显著 |
| R² > 0.5 | 回归解释力强 | 适合做主图 |

### 2. aigc_report.md 怎么读

| 等级 | 评分 | 建议 |
|------|------|------|
| A | < 20 | 优秀，直接查重 |
| B | 20-40 | 良好，直接查重 |
| C | 40-60 | **需局部改写** |
| D | 60-80 | 建议大幅改写 |
| E | > 80 | 必须重写 |

**改写优先级**（按建议排序）：
1. 减少"了"字
2. 拆分"A 的 B 与 C"
3. 减少形容词+"的"
4. 减少"在 XXX 中"
5. 拆分长难句
6. 改写套路句

### 3. citation_report.md 怎么读

| 标记 | 含义 | 动作 |
|------|------|------|
| ✓ | 本地检查通过 | 仍建议 `--mode=full` 用 API 二次验证 |
| ⚠️ | 可疑（无 DOI 或无年份）| 立即核实 |
| ❌ | 极可能编造 | **必须换掉** |

### 4. verify_refs_preserved 终端输出怎么读

| 输出 | 含义 | 动作 |
|------|------|------|
| `✅ PASS` | 降重没动参考文献 | 放心进二次查重 |
| `🔴 FAIL + 相似度` | 有参考文献被误改 | **必须还原后再查重** |
| `🟡 WARN` | 有参考文献消失/新增 | 人工确认为何变化 |
| `⚠️ 未检测到参考文献章节` | 文件没有“## 参考文献” | 检查输入文件 |

---

## 已知局限（v1.0）

1. **OpenAlex 联网模式**：国内可能超时，自动 fallback local 模式
2. **中文引用识别**：依赖"参考文献"章节标签，纯散文式引用识别不准
3. **AIGC 检测**：基于规则（不是真 LLM），**对高级 AI 文本识别率约 60%**
4. **数据自动选目标变量**：选"与最多变量强相关"列，**不一定符合论文主线**
5. **场景化建议**：脚本不替你写论文，只**暴露问题**
6. **参考文献还原校验**：按“编号对齐”比对，若降重工具把参考文献**整体重编号且内容微调**，可能误报（会标 WARN 而非 PASS，需人工确认）

---

## 常见问题（FAQ）

**Q: 我没装 matplotlib，能跑吗？**  
A: 能。`data_analysis.py` 没 matplotlib 时自动跳过画图，其他全跑。

**Q: CSV 列名有空格/中文行吗？**  
A: 可以。脚本会尝试自动解析。

**Q: 我的论文是 docx 怎么转 md？**  
A: 用 `pandoc paper.docx -o paper.md` 转换。

**Q: 我想加自己的检查规则怎么办？**  
A: 编辑 `aigc_check.py` 的 `AI_TEMPLATES` 字典，加自己的模板词。

**Q: 跑完报告内容看着不对怎么办？**  
A: 检查输入文件编码（要 UTF-8），检查 CSV 是否含 BOM。

---

## 联系 / 反馈

工具使用中遇到问题，先看 `01_输出/README.md` 和本文件的"已知局限"段。  
真发现 bug，记录：
- 输入文件样例（去掉敏感数据）
- 错误信息
- 你期望的输出 vs 实际输出

**反馈到哪里**：工具包作者
