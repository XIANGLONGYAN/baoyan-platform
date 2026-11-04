# 引用完整性与红旗口径

> 借鉴来源：见 `references/source-map.md` 的「引用红旗口径」条目（对标素材为包外参考，不随包分发）。
> 用途：Gate-Cite 的判定标准。不只查「引用是否真实」，还查「引用是否够」。

## 一、Gate-Cite 判定范围

含参考文献的交付必须执行以下四项，缺任一项不得声明「引用校验通过」：

1. **真实性**：每条引用是否真实存在（DOI / Crossref 可验证）
2. **对账**：正文 citekey 与文献表双向对齐，无悬空、无未引用
3. **量级**：条目数与不同 citekey 数不低于下限
4. **格式**：样式符合目标规范（APA / IEEE / GB-T 等）

## 二、双向对账

| 指标 | 含义 | 触发后果 |
|---|---|---|
| `dangling` | 正文引用了、文献表里没有的 key | DANGLING_CITEKEY，必改 |
| `uncited` | 文献表里有、正文没引的 key | UNCITED_ENTRY，必改或删 |
| `duplicate` | 同一 key 重复出现 | DUPLICATE_CITEKEY，必改 |
| `malformed` | 缺类型必需字段、解析不出条目 | MALFORMED_ENTRY，必改 |

citekey 提取须同时覆盖：`[@key]`（Pandoc）、`\cite{key}`（LaTeX）、`@key`（Typst）。

## 三、7 类红旗

| code | 触发条件 | 严重度 |
|---|---|---|
| DANGLING_CITEKEY | 正文 key 集合 − 文献表 key 集合 非空 | 必改 |
| UNCITED_ENTRY | 文献表 key 集合 − 正文 key 集合 非空 | 必改或删 |
| DUPLICATE_CITEKEY | 同一 key 被命中两次 | 必改 |
| MALFORMED_ENTRY | 解析不出条目，或缺条目类型必需字段 | 必改 |
| UNKNOWN_ENTRY_TYPE | 条目类型不在必需字段表内 | 提示 |
| THIN_COVERAGE | 条目数 < 下限 | 量级红旗 |
| SINGLE_SOURCE | 不同 citekey 数 < 下限，或仅引 1 条 | 量级红旗 |

**补充**：`UNVERIFIED_DOI` —— 仅在纯 DOI 模式（未提供 BibTeX）下出现，计数为 `invalid + empty` 的 DOI 数。提供 BibTeX 时不单列此项，因为四态统计已覆盖。

## 四、量级门禁（最关键的设计）

**不因为「至少提取到一条有效 BibTeX」就放行整篇研究。**

审查两个量级：

| 检查 | 判据 | 依据 |
|---|---|---|
| THIN_COVERAGE | 文献表条目数是否低于该产出类型的合理下限 | 综述类 vs 期刊论文 vs 基金立项依据，下限不同 |
| SINGLE_SOURCE | 正文引用的不同 citekey 数是否 < 2，或仅 1 条 | 单来源支撑的结论不可信 |

阈值按产出类型设定并在交付时声明所用阈值，避免「阈值为 0 所以通过」这类空转。

## 五、校验状态声明口径

`cite_verify.py` 或等效执行后，输出必须包含：

| 字段 | 说明 |
|---|---|
| `passed / total` | 通过校验数与总数 |
| 四态分布 | valid / invalid / empty / error |
| 红旗计数 | 各 code 命中数 |
| 未验证条目 | 上游不可用导致未验证的条目清单 |
| 阈值声明 | 本次使用的量级下限数值 |

**禁止表述**：
- 上游工具不可用时不得出现「已验证」外观
- 不得用「引用基本完整」「文献较为充分」这类不可判定表述
- 部分验证须明确写「X/Y 通过，Z 条未验证（原因：Crossref 不可用）」

## 六、单行 BibTeX 兼容

解析文献表时，单行条目与多行条目同等对待，不得因单行格式而误判为无效条目。

## 七、与本技能其他文件的关系

| 文件 | 职责 |
|---|---|
| `citation-styles.md` | 引用样式规范（APA / IEEE / GB-T） |
| `citation-red-flags.md`（本文件） | 红旗判定与量级门禁 |
| `format_csl.py` | 启发式格式化，**非完整 CSL 实现**，不代替校验 |
| `exception-fallback.md` | 校验失败与上游不可用时的降级路径 |
| `review-rubric.md` 维度五 | 引用完整性的自评口径 |