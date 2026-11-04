# 上传前审核报告 · v2.1.0

| 字段 | 内容 |
|---|---|
| 审核对象 | `academic-research-expert` v2.1.0 |
| 审核时间 | 2026-10-07 |
| 审核人 | 小浣熊肖恩（作者自审） |
| 审核结论 | **通过** —— 0 个需删除文件，5 份孤儿文件已处置，6 类扫描零真实命中 |

---

## 一、审核项汇总（9 项）

| # | 审核项 | 方法 | 真实命中 | 处置 |
|---:|---|---|---:|---|
| 1 | 冗余文件（临时/日志/缓存） | `find` 匹配 9 类模式 | 0 | 无需处理 |
| 2 | 版本控制残留 | 查 `.git` / `.gitignore` / `.gitattributes` | 0 | 无需处理 |
| 3 | 敏感信息（密钥/令牌/密码） | `grep` 7 类模式 | 0 |16 处原始命中经判定全为误报，见 §二 |
| 4 | 主机名/用户名/绝对路径 | `grep` 4 类模式 | 0 | 无需处理 |
| 5 | 品牌专有词 | `grep -i` 全库 | 0 | 1 处为检测器自身，见 §三 |
| 6 | 真实邮箱/标识 | 邮箱正则 | 0 | 1 处为占位符，见 §四 |
| 7 | 目录结构与命名规范 | 文件名正则 + 顶层目录枚举 | 0 | 7 个顶层目录全部合规 |
| 8 | 未引用资源（孤儿文件） | 引用图谱分析 | 5 | **已处置，见 §五** |
| 9 | 与功能无关的杂物 | 非 md/py/json/yaml 文件扫描 | 0 | 无需处理 |

---

## 二、敏感信息原始命中的逐条判定

**结论：全部为误报，无真实敏感信息。**

| 原始命中模式 | 出现位置 | 实际含义 | 判定 |
|---|---|---|---|
| `password_storage` | `agent.yaml`、`workflows/paid-mcp-consent.md` | **禁止清单项名**（禁止存储密码），非真实密码 | 误报 |
| `token` | `scripts/verify_provenance.py` 的 `tokenize()` / `tokens` / `ngrams()` | **文本分词器的变量名**（ngram 算法的 token），非认证令牌 | 误报 |
| `token` | `references/provenance-rules.md` | 文档中「token」指分词单元 | 误报 |

**判定依据**：包内唯一对外网络请求是 `cite_verify.py` 调 Crossref GET，**不携带任何认证头**；`agent.yaml` 明确 `never_store_credentials: true`，且 `prohibited` 含 `credential_collection` / `password_storage`。

## 三、品牌词命中的判定

| 位置 | 内容 | 判定 |
|---|---|---|
| `scripts/health_check.py` | 品牌词检测正则本身 | **检测器**。若移除则无法执行第 5 项审核 |

已加 `BRAND_CHECK_SKIP` 白名单，使检测器豁免自身但仍检测全库其余文件。**这是「检测规则」而非「品牌露出」**，属必要设计。

## 四、邮箱命中的判定

| 位置 | 内容 | 判定 |
|---|---|---|
| `scripts/cite_verify.py` | `mailto:research-skill@example.com` | RFC 2606 保留域名 `example.com`，**非真实邮箱** |

保留原因：Crossref 礼仪要求提供联系邮箱，使用保留域名既满足礼仪又不暴露真实地址。

## 五、5 份孤儿文件的处置（**已重写/补写 + 登记，未删除**）

初检发现 5 份文件未被任何文档引用。逐份评估后**全部保留**：

| 文件 | 行数变化 | 处置 | 理由 |
|---|---:|---|---|
| `qa/listing-copy.md` | 17 → 66 | **重写** | 上架文案，含与期刊格式类专家的分工表（消解撞名） |
| `qa/before-after-diff-case.md` | 10 → 106 | **重写** | 内容原停在 v1.1.3→v2.0.0，改为 v2.0.0→v2.1.0 逐项对照 |
| `qa/evaluation-run-log.md` | 13 → 46 | **补写** | 补入本轮 20 条实测记录（含 1 条已修复缺陷） |
| `qa/trace-depth-review.md` | 6 → 23 | **重写** | 更新为 v2.1.0 四维度复核结论 |
| `examples/trigger-negative.md` | 9 | **保留** | 反向触发用例，是 `examples/` 三态之一，删则触发态不完整 |

**处置方式**：在 `references/playbook.md` 新增「附：qa / examples / assets 索引」章节，把 15 份资源全部登记并写明读取时机，**每份文件都有明确引用**。

**为什么不删**：`qa/` 与 `examples/` 是**证据层与用例层**，其价值恰恰在于「不被业务流程直接引用」—— 它们服务于审计与上架核查，而非运行时。删除会丢失可审计性。

## 六、目录结构与命名

| 项 | 现状 | 判定 |
|---|---|---|
| 顶层目录 | `assets/ examples/ qa/ references/ scripts/ templates/ workflows/` + 8 个根文件 | 符合分层设计 |
| 文件名 | 全部 kebab-case 或小写单文件 | 合规 |
| 版本号位置 | 仅在 `SKILL.md` frontmatter / `package.json` / `CHANGELOG.md` / `README.md` | 合规（正文不写「v2.1.0 增强版」） |
| 中文文件名 | 0 | 合规 |

## 七、清理动作执行结果

| 动作 | 数量 | 明细 |
|---|---:|---|
| 删除文件 | **0** | 无冗余/垃圾文件可删 |
| 重写文件 | **3** | `qa/listing-copy.md`、`qa/before-after-diff-case.md`、`qa/trace-depth-review.md` |
| 补写文件 | **2** | `qa/evaluation-run-log.md`、本报告 |
| 索引登记 | **15 份** | 全部登记进 `references/playbook.md` |
| 代码修正 | **1** | `health_check.py` 新增 `BRAND_CHECK_SKIP` |
| 缺陷修复 | **1** | `cite_verify.py` 纯 DOI 模式恒返回 0（见 §八） |
| 措辞修正 | **2 处** | `CHANGELOG.md` 与 `qa/release-gate.md` 中对包外路径的字面引用改为描述性表述 |

## 八、开发过程中发现并修复的缺陷

| 缺陷 | 发现方式 | 影响 | 修复 |
|---|---|---|---|
| `cite_verify.py` 纯 DOI 模式恒返回 exit 0 | 解压后冒烟测试 | **假 DOI 会被判为通过** —— 门禁失效，属严重缺陷 | 红旗累加逻辑移出 BibTeX 分支；纯 DOI 模式下用 `invalid`/`empty` 计数生成 `UNVERIFIED_DOI` 红旗 |
| `health_check.py` 品牌词检测命中自身 | 全量验证 | 误报阻断打包 | 新增 `BRAND_CHECK_SKIP` 白名单 |

**回归防护**：`qa/smoke-tests.md` §六已把「退出码契约」列为发版最低项，并加回归提醒 —— 修改 `cite_verify.py` 后必须复测 0/1/2/3 全部退出码。

## 九、最终校验结果

| 命令 | 期望 | 判定 |
|---|---|:--:|
| `health_check.py --depth 1` | exit 0，0 错误 0 警告 | 通过 |
| `validate-skill.py --depth 1` | exit 0 | 通过 |
| `validate-skill.py --skip-platform-checks` | v2.0.0 兼容 | 通过 |
| `cite_verify.py` 真 DOI | exit 0 | 通过 |
| `cite_verify.py` 假 DOI | exit 1 | 通过 |
| `cite_verify.py` 无参数 | exit 2 | 通过 |
| `verify_provenance.py` 高风险 claim | exit 1 | 通过 |
| `verify_provenance.py` PDF 输入 | exit 2 | 通过 |
| `verify_provenance.py --in-place` | 拒绝 | 通过 |
| 品牌词全库扫描 | 0 处 | 通过 |
| 绝对路径扫描 | 0 处 | 通过 |
| 真实密钥/邮箱 | 0 处 | 通过 |
| 孤儿文件 | 0 份 | 通过 |
| 第三方依赖 | 0 处 | 通过 |
| 解压后 `diff -r` | 内容一致 | 通过 |

## 十、遗留事项（非清理项）

| 事项 | 性质 | 责任层 |
|---|---|---|
| AC-001–031 会话 transcript 未归档 | 证据层缺口 | 需真实会话运行 |
| 北极星指标未验证 | 证据层缺口 | 需全量运行统计 |
| 独立安全审计未执行 | 证据层缺口 | 需第三方复核 |
| `format_csl.py` 无 Chicago 双系自动判定 | 技术性缺口 | 用户按骨架人工核对 |
| 无 DOCX 导出 | 技术性缺口（突破纯标准库约束） | 用户在 Word/LaTeX 侧导出 |

**审核结论：通过，可打包上传。** 遗留 3 项证据层缺口已在 `qa/release-gate.md` 维度四逐项列明，**阻断正式全量发布但不阻断试运行上架**。
