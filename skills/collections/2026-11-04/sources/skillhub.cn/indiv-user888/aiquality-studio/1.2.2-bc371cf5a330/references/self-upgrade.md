# 自升级规则

本技能每月巡检一次 SkillHub 上质检 / 校验 / 审查类技能，按下面四条规则决定是否升级。

## 巡检执行

```bash
python scripts/market_watch.py --update-baseline
```

产出 `local-extras/MARKET_WATCH.md`，基线存 `data/baseline.json`。

关键词：`check`、`verify`、`verification`、`qa`、`quality check`、`audit`、`review`、
`校验`、`自检`、`质检`、`reviewer`、`fact check`、`lint`、`validator`、`交付`。

## 四条规则

### 规则 1：新说法 → 补触发词（version +0.0.1）

市场出现新的用户叫法（新说法如"卡点检查""红队自检""交付前红线"），
**只补进 SKILL.md 的 `description` 触发词**，不动代码。

### 规则 2：功能增强 → 只在纯标准库可实现时做（version +0.1.0）

可以做：

- **新检查器**（这是主要扩展方向）：
  - 图片/图表里的文字未 OCR → 记录 TODO，不引入 OCR
  - 新格式支持：`.docx` / `.xlsx` / `.pptx` 解析（能用 `zipfile` + `re` 从 XML 里抠文本，可做）
  - 新语言规则（英文缩写检查、法文/德文报告的常见问题）
  - 引用/来源检查（正文中 `[1]` 编号与参考文献表是否对应）
  - 财务口径检查（亿元/万元混用、含税/不含税）
  - 图片占位检查（`![](image1.png)` 但文件不存在）
  - 表格数字纵向合计校验（`总计` 行是否等于各行相加）
  - 英文拼写常见错（`recieve` / `seperate` 等）
- **新交付物类型**：代码评审、招投标文件、财务报告等
- **新的量纲组**：汇率、面积、质量、温度
- **新输出格式**：HTML 报告、JSON 输出（便于接入其他工具）
- **批量能力**：`.docx` 批量、递归深度控制、排除规则（跳过 `vendor`/`node_modules`）

### 已实现清单（做过的别再做）

**1.2.2（2026-11-02）已实现，下月巡检时不必重复评估：**

| 项 | 落地位置 |
|---|---|
| C11 引用编号与文献表对应 | `aiqc.py::c11_citations` |
| C12 引用的图片文件缺失 | `aiqc.py::c12_images` |
| C13 表格合计与明细求和不符 | `aiqc.py::c13_table_sum` |
| C14 含税/不含税口径混用 | `aiqc.py::c14_tax_basis` |
| C15 英文常见拼写错误 | `aiqc.py::c15_spelling` + `SPELL` 词典 |
| 新交付物类型 tender / finance | `aiqc.py::TYPE_RULES` + `rules.json::elements` |
| 新量纲组 汇率/面积/质量/温度 | `rules.json::C03.groups` |
| HTML / JSON 输出 | `aiqc.py::report_html` / `report_json`，`--format` |
| `.docx/.xlsx/.pptx` 直接解析 | `aiqc.py::_docx_text` / `_xlsx_text` / `_pptx_text` |

**2026-11-02 顺带修掉的既有 bug**（不是新增功能，但同样是硬伤）：

- C05 时间线规则的月份 pattern 写成了 `(?:3[3-9]|[4-9]\d|1\d\d|[2-3]\d\d)`，
  只能命中 33 月以上，**13~32 月全部漏掉**；
  季度 pattern 同理漏掉一位数季度（"第 5 季度"从来没报过）。
  文档里一直写着「`2025年13月` ✓ WARN」，实际是假的。已重写为
  `(?:1[3-9]|[2-9]\d)` / `(?:[5-9]|1\d)`，并补了 ISO 日期写法。

**不做**（记 TODO，写进 SKILL.md 的边界章节）：

- 内置 OCR（tesseract / PaddleOCR）：依赖太重
- 联网调用大模型做语义审查：本技能定位是"机械可判的硬伤"，
  一旦依赖大模型就退化成"再叫一次 AI 检查"，失去意义与速度优势
- 需要 GUI / Office COM
- 事实核查（需要联网查证数据真伪）
- PDF 解析：暂不支持，请先导出为 Markdown 或文本再检
- 图片里的文字：需要 OCR，不做

### 规则 3：无实质变化 → 不发版

市场没有新东西、也没有新需求信号时，**不要为了发版而发版**。
只在巡检报告里记一句「本次无变化」。

### 规则 4：任何改动必须过测试闸门

发布前必须全绿：

```bash
python scripts/make_demo.py

# 坏样本：5 个文件必须全部拦下，gate 退出码非 0
python scripts/aiqc.py gate local-extras/坏样本
# 须含：占位符残留、手机号、绝对路径、API 密钥、要素缺失、13 月、保证 100%

# 好样本：4 个文件必须全部通过，退出码 0，且 C03 的量级归一生效
python scripts/aiqc.py gate local-extras/好样本
# good_report 的 C03 不应出现「2100 万千瓦时」与「31.2 亿千瓦时」混报

# 类型识别不能回归
python scripts/aiqc.py scan local-extras/坏样本/bad_data.csv   # → data
python scripts/aiqc.py scan local-extras/坏样本/bad_ppt.md     # → ppt（不是 code）
```

**任一项异常即中止发布**。

## 发布

```bash
export PATH="$HOME/.local/bin:$PATH"
export PYTHONIOENCODING=utf-8
skillhub publish <技能包目录> --changelog "本次变化说明"
```

- slug **固定 `aiquality-studio` 不变**
- version 按上述规则递增
- changelog 写明具体变化

## 不改的东西

- slug、displayName（`AI交付前全自动自检`）
- ERROR / WARN 两级制与「有 ERROR 即不通过」的闸门逻辑
- **"只查机械可判的硬伤、不做语义与事实核查"这条定位**——
  这是本技能与"再叫一次大模型帮你审一遍"的根本区别
- 规则库放 `data/rules.json`（纯 JSON、用户可自行扩展）这个形态——
  让用户不改代码就能加自己的口径规则