---
name: auto-office-kit
description: 本地办公文档自动化，把 Word / Excel / PPT 的日常机械操作变成一条条机制化命令，并自带窗口化操作面板。覆盖文字（Markdown 转 Word、多文档合并、按标题拆分、批量查找替换、加水印、导出 PDF）、表格（CSV↔Excel 批量互转、多表堆叠、按列拆分、SQL 查询、数据清洗、列统计、生成图表、套表头样式）、演示（Markdown 大纲生成 PPT、多份 PPT 合并、拆页、批量替换、导出备注）三大模块共 25 条命令。全程离线，用 python-docx / openpyxl / python-pptx 直接读写文件，不依赖 Office 或 WPS，不上传任何文件。触发词：办公自动化、批量处理文档、Word 批量、Excel 批量、PPT 批量、docx、xlsx、pptx、文档合并、表格合并、拆分文档、拆分表格、批量替换、查找替换、加水印、转 PDF、导出 PDF、Markdown 转 Word、Markdown 转 PPT、大纲转 PPT、CSV 转 Excel、Excel 转 CSV、表格转 PDF、SQL 查表格、表格统计、表格去重、数据清洗、生成图表、演讲者备注、office automation、batch docx、merge documents、split spreadsheet、find and replace、word to pdf。
display_name: "办公指令台"
display_name_en: "Office Command Desk"
description_zh: "把 Word / Excel / PPT 的日常机械操作变成 25 条机制化命令，带窗口化面板，全程离线，不依赖 Office/WPS。"
description_en: "Turn everyday Word/Excel/PPT chores into 25 mechanical commands with a local panel. Fully offline, no Office/WPS required."
visibility: "public"
agent_created: true
version: 1.0.0
author: "kyle"
---

# 办公指令台

把三大办公套件里那些「点了十遍、每次都一样」的机械操作，收敛成一套语法统一的命令。
所有计算在本机完成，用 python-docx / openpyxl / python-pptx 直接读写文件，
**不需要装 Office，也不需要装 WPS，文件不出本机**。

## 何时用 / 何时不用

**用**：批量合并、批量拆分、批量查找替换、批量转格式（尤其转 PDF）、
把 Markdown 大纲一键变成 Word 或 PPT、给一批文档加水印、
用 SQL 查 Excel、表格清洗去重统计、拆页、导出演讲者备注。

**不用**：
- 要精修排版（多栏、复杂页眉、精确对齐文本框）→ 这是 WPS / Word 的活，本工具不替代
- 要做设计稿、图示、海报 → 走 Ardot
- 要让 AI 从零写一篇有观点的报告 → 先写 Markdown，再用 `doc new` 生成 Word
- 要处理云端协作文档 → 走腾讯文档连接器

## 先自检环境

```sh
<SKILL>/run.sh doctor          # 看状态
<SKILL>/run.sh doctor --fix    # 缺什么自动装
```

`<SKILL>` = `~/.workbuddy/skills/auto-office-kit`。

依赖只装进 skill 自己目录里的 `.venv`，**不碰系统 Python、不需要管理员权限**。
首次运行任何命令时如果环境还没建好，会自动补装。

体检分两类结论，别把它们混为一谈：

| | 项目 | 缺了会怎样 |
|---|---|---|
| **必须** | Python 3.9+、python-docx、openpyxl、python-pptx、Pillow、chardet | 跑不起来 |
| **加分** | LibreOffice | PDF 改走 Chrome 打印；老格式 `.doc/.xls/.ppt` 读不了 |
| **加分** | Chrome / Chromium | 没 LibreOffice 时出不了 PDF |

**不会**为了转一个 PDF 去自动下载几百兆的 LibreOffice。缺什么就告诉你缺什么。

## 一套语法管三个模块

```
run.sh <模块> <动作> [输入...] [-o 输出] [选项]
```

输入可以是**文件、目录或通配符**，都会被摊开：`*.docx`、`./某目录/`。

### 三条贯穿全工具的原则

1. **原文件永远不动。** 除非显式 `--inplace`，结果一律写到新文件。
2. **报错说人话。** 每个可预期错误都是一句能照着做的提示，不是 traceback。
3. **能降级就降级。** 缺 LibreOffice 就用 Chrome 打 PDF，缺 Chrome 就导 HTML，
   实在不行明确告诉你缺什么——不假装成功。

## 文字模块（Word）

```sh
# Markdown / 文本 / HTML → Word
run.sh doc new 大纲.md -o 报告.docx --title "季度报告" --toc --page-numbers

# 多份合并（图片、表格、样式一起搬，不是抄文字）
run.sh doc merge 1.docx 2.docx 3.docx -o 合集.docx --page-break

# 按标题级别拆分
run.sh doc split 长文.docx --level 1

# 批量查找替换（正文 / 表格 / 页眉页脚 / 文本框全覆盖）
run.sh doc replace *.docx --find "旧公司名" --repl "新公司名"

# 看结构
run.sh doc info 文档.docx --outline

# 加水印（Word 原生水印，不是假文本框）
run.sh doc watermark 文档.docx --text 内部资料 --color C0C0C0 --rotate 315

# 导出
run.sh doc export 文档.docx --format pdf     # 也可 html / md / txt
```

**`doc new` 认的 Markdown 语法**：标题 `#`~`######`、无序/有序列表（两空格缩进分级）、
引用 `>`、代码围栏、表格、分隔线 `---`、行内 `**粗**` `*斜*` `` `代码` `` `[链接](url)`。
`<!-- pagebreak -->` 强制分页。

`--toc` 插的是 **Word 目录域**，不是静态文字——所以在 Word / WPS 里要按 **F9**
或右键「更新域」才会出现条目。这是 Word 的机制，不是没生效。

## 表格模块（Excel）

```sh
# 格式互转（中文 CSV 会自动识别 GBK 等编码）
run.sh sheet convert 旧数据.csv --to xlsx
run.sh sheet convert 台账.xlsx --to csv          # 多工作表会各出一个文件

# 纵向堆叠（按列名对齐，缺的列补空）
run.sh sheet merge 1月.xlsx 2月.xlsx --source-col 来源

# 按列取值拆 / 按行数拆
run.sh sheet split 台账.xlsx --by 部门
run.sh sheet split 台账.xlsx --max-rows 1000

# 用 SQL 查（多份文件 = 多张表，可以 join）
run.sh sheet query 台账.xlsx --sql "SELECT 部门, SUM(金额) AS 合计 FROM 台账 GROUP BY 部门 ORDER BY 合计 DESC"
run.sh sheet query 订单.xlsx 客户.xlsx --sql "SELECT o.单号, c.客户名 FROM 订单 o JOIN 客户 c ON o.客户ID = c.ID"

# 清洗
run.sh sheet clean 乱表.xlsx --dedupe --numeric --drop-empty-cols

# 统计
run.sh sheet stats 数据.xlsx

# 生成图表
run.sh sheet chart 数据.xlsx --x 月份 -y 销售额 --type bar

# 套样式
run.sh sheet style 原表.xlsx --zebra --borders
```

**SQL 的表名规则**：默认取文件名（去扩展名，非字母数字换成下划线，数字开头加 `t_` 前缀），
列名取表头首行。单表输入可以用 `--as` 指定表名。`query` 会先把表名和列名打印出来，
照着写就行。

`chart` 的 `--type` 支持 `bar` / `line` / `pie`。`--y` 可以重复传多个系列。
不指定 `--y` 时会自动挑数值列，并在日志里说明挑了哪几列。

## 演示模块（PPT）

```sh
# Markdown 大纲 → PPT
run.sh slide new 大纲.md -o 汇报.pptx --title "季度汇报" --subtitle "2026 Q3" --author "张三"

# 套用某个 pptx 的母版与配色
run.sh slide new 大纲.md -o 汇报.pptx --template 公司模板.pptx

# 合并 / 拆页
run.sh slide merge a.pptx b.pptx -o 合集.pptx
run.sh slide split 汇报.pptx --every 5

# 批量替换（文本框 / 表格 / 组合形状；--notes 连备注一起）
run.sh slide replace *.pptx --find "2025" --repl "2026" --notes

# 导出备注 / 看结构 / 导出
run.sh slide notes 汇报.pptx
run.sh slide info 汇报.pptx
run.sh slide export 汇报.pptx --format pdf
```

**写 Markdown 大纲的四条约定**，记住就能用：

| 写法 | 变成 |
|---|---|
| `# 一级标题` | 章节封面页（整页大字） |
| `## 二级标题` | 内容页标题 |
| `### 三级标题` | 该页里的一行强调文字 |
| `- 列表` | 页面要点（缩进两级） |
| `> 引用` | **本页的演讲者备注**（不上海报） |

## 窗口化面板

```sh
run.sh panel                    # 默认 http://127.0.0.1:8790，自动开浏览器
run.sh panel --port 8800 --no-open
run.sh panel --open 台账.xlsx   # 启动即载入
```

面板能力：左侧按模块分组的命令列表 · **点一条命令自动生成表单** ·
原生文件/目录选择器 · 实时日志 · 结果一键在访达里定位 · 支持深链 `#sheet/split` ·
`Ctrl/Cmd + Enter` 直接运行 · 一键环境体检。

**一个刻意的设计**：面板界面不写死任何字段，而是从命令行解析树
（`ofc.build_manifest()`）生成。命令行加了参数，面板刷新就有——
不存在「面板有、命令没有」或者两套定义对不上的分叉。

服务只监听 `127.0.0.1`，不对外暴露、不联网。任务跑在子进程里，
所以一条命令崩了不会带倒面板，取消能直接杀掉进程组。

## 能力边界（别承诺做不到的）

**能**：文档级的结构操作——读写段落 / 表格 / 图片 / 样式、格式转换、
跨文件搬运内容、文本级批量替换、表格数据变换与统计、
基于 Markdown 的文档与演示生成。

**不能**：
- **像素级排版还原**。多栏布局、文本框的精确坐标、艺术字、SmartArt 会走样。
  要排版就别用命令行，用 WPS 打开改
- **`.pptx` 合并时的嵌入图表 / SmartArt**。文字、表格、图片、形状都能搬；
  图表这类「part 里还套着 part」的对象只会**警告并跳过**，不会静默损坏。
  要合并带图表的 PPT，建议用 LibreOffice 或手工处理
- **老格式 `.doc` / `.xls` / `.ppt`**。python 的三个库只认 OOXML，
  这类文件必须先有 LibreOffice 转一道
- **没有 LibreOffice 时的 PPT → PDF**。降级产物是按大纲重排的讲义，
  **不是原始版面**（页眉会明确标注这一点）
- **云端协作 / 在线文档** —— 本工具只碰本机文件
- **修改公式、宏、数据透视表的语义** —— `sheet style` 会连公式一起保留，
  但本工具不理解它们

**要跟用户说清楚**：这套东西省掉的是**机械劳动**，不是判断力。
批量替换之前先拿一份文件试；水印和目录域建议在 WPS / Word 里看一眼效果。

## 实测记录（本机实测，2026-09-16）

端到端回归：`python3 tests/run_tests.py`，**34 项全部通过**。
每个用例都验两件事：退出码为 0，且产物能被对应的库重新读出来
（「文件存在但内容坏了」是这类工具最典型的静默故障）。

| 项目 | 实测 |
|---|---|
| 用例数 | 34 项（doc 10 / sheet 12 / slide 9 / 错误路径 4，部分用例含多项断言） |
| DOCX 往返 | 生成 → 读回大纲 → 导出 md，标题层级与表格完整 |
| DOCX 合并 | 3 份 9+5 块搬入，图片关系重映射成功 |
| DOCX 拆分 | 按 1 级标题拆出的文件可独立打开且非空 |
| DOCX 水印 | Word 原生 VML 写进 default/even/first 三个页眉 |
| CSV 编码 | GBK 旧表自动识别，读取正常 |
| XLSX 图表 | 产物内含 `xl/charts/` part，可被 openpyxl 复读 |
| PPTX 合并 | 两份 5+2 页合并为 7 页 |
| PPTX 拆页 | 复制原件删页，母版与配色完整保留 |
| Chrome 打 PDF | **5.5 秒**出图，无残余进程 |

> `tests/` 是开发期验证脚本，**不随市场包分发**——官方包结构只允许
> `SKILL.md` 加 `scripts/` `references/` `templates/` 三个子目录。

## 排查

| 现象 | 处理 |
|---|---|
| `[环境缺失]` / `ModuleNotFoundError` | `run.sh doctor --fix` |
| 提示要装 LibreOffice | 转 PDF 或处理老格式需要它。想省事就装（免费）；不装则 PDF 走 Chrome |
| PDF 导出来版式不对 | 你在用降级链路。装 LibreOffice 后会自动改走它 |
| `doc split` 说「没找到 N 级标题」 | 标题可能不是「标题 N」样式，是手改的大字。改用 `--level` 调层级，或在 Word 里套标准标题样式 |
| 水印看不见 | 检查一下：水印在页眉里、位于文字下方、颜色很浅。换成 `--color 808080 --size 60` 会更明显 |
| 目录是空的 | 目录是**域**，在 Word / WPS 里按 F9 或右键「更新文件」 |
| 替换说「没有命中」 | Word 会把一句话拆成多个 run，本工具已按段落拼起来再找；仍不中多半是空格或全半角不一致，试 `--regex` |
| `sheet query` 报「no such table」 | 表名不是文件名原样。命令会先打印可用表名和列名，照着写 |
| `sheet query` 报「no such column」 | 列名取表头首行。表头有合并单元格或空行时会偏，先用 `clean` 清一下 |
| `--by 某列` 说找不到列 | 用 `sheet stats` 或 `query` 看实际列名；列里有空格/换行会导致对不上，先 `clean` |
| PPT 合并后某些页少了图表 | 已知限制：chart / SmartArt 这类复合对象不搬运，日志里会有警告 |
| 文件被占用 / 权限错误 | 关掉正在打开这个文件的 WPS / Word 再试 |
| 想看完整报错 | 加环境变量 `OFC_DEBUG=1` |

## 代码结构

```
run.sh                  统一入口（首次运行会自动补装依赖）
scripts/
  ofc.py                命令行：参数定义 + 命令 schema 生成 + 错误呈现
  common.py             公共层：定位自身、摊平输入、定输出、统一日志
  mdlite.py             小 Markdown 解析器（doc new / slide new 共用）
  convert.py            格式转换：LibreOffice / 无头 Chrome / HTML 脚手架
  doc.py                文字模块引擎
  sheet.py              表格模块引擎
  slide.py              演示模块引擎
  panel.py              窗口化面板服务端
  doctor.py             环境体检与自动补装
templates/              面板前端（HTML/CSS/JS，无外部依赖）
tests/                  端到端回归（开发期用，不随包分发）
.venv/                  独立依赖环境（doctor --fix 自动创建，不随包分发）
```

## 与其它工具的关系

- **腾讯文档连接器 / 腾讯文档 skill** —— 管的是**在线**文档协作；
  本工具管的是**本机文件**的批处理。两者互补，不冲突
- **tencent-docx / sheetagent / tencent-pptx** —— 那些是**生成精美单一文档**的
  创作型 skill；本工具是**批量 + 可重复**的机械操作。要写一份排版讲究的研报，
  用前者；要把 200 份合同里的公司名替换掉，用本工具
- **LibreOffice / Chrome** —— 只是可选的外部转档工具，不是依赖
