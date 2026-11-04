# AI交付前全自动自检（aiquality-studio）

AI 生成的交付物在发出去之前跑一遍机械自检，抓的是
**不需要大模型、纯正则就能判、但人最容易漏**的那类硬伤。

## 无依赖

```bash
python scripts/aiqc.py --help
```

纯 Python 标准库，无第三方依赖，不联网。

## 三条命令

```bash
# 单文件——发出去之前跑这个（.docx/.xlsx/.pptx 也能直接丢进来）
python scripts/aiqc.py scan 报告.md

# 整个目录——有 ERROR 退出码非 0
python scripts/aiqc.py gate ./交付目录 -o 闸门报告.md

# 两稿交叉核对
python scripts/aiqc.py compare 初稿.md 终稿.md

# HTML 报告（可直接发同事）/ JSON 输出（便于接 CI）
python scripts/aiqc.py gate ./交付目录 -o 闸门报告.html
python scripts/aiqc.py scan 数据表.xlsx --format json
```

## 十五个检查器

| ID | 检查项 | 级别 |
|---|---|---|
| C01 | 占位符残留（`[待补充]`/`TODO`/句尾"金额待补充。"） | **ERROR** |
| C04 | 敏感信息泄露（手机号/身份证/银行卡/API 密钥/明文密码/含用户名的本地路径） | **ERROR** |
| C10 | 交付要素缺失（报告缺编制单位、邮件缺收件人日期） | **ERROR** |
| C03 | 数字自相矛盾（按量级归一后同量纲多值） | WARN |
| C05 | 时间线矛盾（13 月、45 日、第 5 季度） | WARN |
| C06 | 结构损坏（围栏不闭合、标题跳级、表格列数不齐） | WARN |
| C07 | 单位混用（MW 与兆瓦、kW 与千瓦） | WARN |
| C08 | 过度承诺（保证 100% / 必然实现 / 国内领先） | WARN |
| C02 | AI 口头禅（综上所述、随着…快速发展） | WARN |
| C09 | 空话密度（段落无数字也无动作动词，超 35%） | WARN |
| C11 | 引用编号与文献表不对应（正文引了 `[7]` 但文献表里没有） | WARN |
| C13 | 表格合计与明细纵向求和不符 | WARN |
| C12 | 引用的图片文件在磁盘上不存在 | WARN |
| C14 | 含税/不含税口径混用 | WARN |
| C15 | 英文常见拼写错误（recieve/seperate 等） | WARN |

**ERROR = 硬伤，不修不能发；WARN = 需人看一眼。**

## 交付物类型自动识别

`mail > tender > finance > contract > ppt > data > code > report`，按类型只启用适用检查器：

| 类型 | 要素要求 |
|---|---|
| report | 日期、单位、编制 |
| mail | 主题、收件人、日期 |
| tender | 日期、单位 |
| finance | 日期、单位、编制 |
| contract | 日期、单位 |
| ppt | 日期 |
| data / code | 无 |

```bash
python scripts/aiqc.py profile mail   # 看某类型启用了哪些检查器
python scripts/aiqc.py rules          # 看全部规则
python scripts/aiqc.py scan x.md --only C01 C04   # 只跑指定检查器
```

## Word / Excel / PPT 直接检

`.docx` / `.xlsx` / `.pptx` 不用先导出——用 `zipfile` + `re` 从 OOXML 里抠出纯文本再检，
**零依赖、不联网、不开 Office**。PDF 不支持，请先导出为 Markdown 或文本。

## C03 的量级归一

`2100 万千瓦时` 与 `31.2 亿千瓦时` 不算同量纲；`1.5 亿元` 与 `15000 万元` 算同一个数。

机器分不清"真矛盾"和"不同口径"（总装机/单机、总量/累计、总投资/资本金），
所以只报 WARN，并给出每处的原文片段与行号。

## 接进 CI

```bash
python scripts/aiqc.py gate ./out || { echo "自检不通过，停止发送"; exit 1; }
```

## 测试

```bash
python scripts/make_demo.py
python scripts/aiqc.py gate local-extras/坏样本   # 应退出码 1，5 个文件全拦
python scripts/aiqc.py gate local-extras/好样本   # 应退出码 0，4 个文件全过
```

坏样本埋的坑覆盖 C01–C15 全部 15 个检查器；好样本刻意包含合规的引用编号、
明细相加等于合计的表格、真实存在的图片引用与正确英文拼写，用来验证新检查器不误报。

## 目录结构

```
aiquality-studio/
├─ SKILL.md
├─ README.md
├─ LICENSE.md
├─ scripts/
│  ├─ aiqc.py          # 主工具：scan / gate / compare / rules / profile
│  ├─ make_demo.py     # 5 份坏样本 + 4 份好样本
│  └─ market_watch.py  # 市场巡检（月度自升级）
├─ data/
│  ├─ rules.json       # 规则库，纯 JSON 可自行扩展
│  └─ baseline.json    # 市场基线（自动维护）
└─ references/
   ├─ checkers.md      # 十五个检查器详解与扩展方法
   ├─ final-review.md  # 人工复核清单（30 项）
   └─ self-upgrade.md  # 自升级规则
```

## 扩展自己的规则

编辑 `data/rules.json`，无需改代码：

```json
{
  "id": "C11",
  "name": "公司口径用词",
  "level": "warn",
  "applies": ["report", "ppt"],
  "desc": "对外统一用「项目」而非「工程」",
  "patterns": [{"re": "本工程", "hint": "统一用「本项目」", "flag": "用"}]
}
```

## 许可

MIT