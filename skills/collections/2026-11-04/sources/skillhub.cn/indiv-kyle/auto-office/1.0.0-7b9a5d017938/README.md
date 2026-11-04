# 办公指令台

把 Word / Excel / PPT 里那些「点了十遍、每次都一样」的机械操作，
收敛成 **25 条语法统一的命令**，再配一个窗口化面板。

全程离线。用 python-docx / openpyxl / python-pptx 直接读写文件，
**不需要装 Office，也不需要装 WPS，文件不出本机**。

```
run.sh <模块> <动作> [输入...] [-o 输出] [选项]
```

---

## 三十秒上手

```sh
cd ~/.workbuddy/skills/auto-office-kit

./run.sh doctor --fix      # 首次：装好依赖（只装到本 skill 自己的 .venv 里）
./run.sh ls                # 看全部命令

./run.sh panel             # 开窗口化面板（推荐先试这个）
```

---

## 三大模块

### 文字（Word）

| 命令 | 做什么 |
|---|---|
| `doc new 大纲.md -o 报告.docx --toc` | Markdown / 文本 / HTML → Word |
| `doc merge a.docx b.docx -o 合集.docx` | 多份合并（图片、表格、样式一起搬） |
| `doc split 长文.docx --level 1` | 按标题级别拆成多份 |
| `doc replace *.docx --find 旧 --repl 新` | 批量查找替换（含页眉页脚 / 文本框） |
| `doc info 文档.docx --outline` | 看结构：字数 / 大纲 / 表格 / 图片 |
| `doc watermark 文档.docx --text 内部资料` | 加斜向文字水印 |
| `doc export 文档.docx --format pdf` | 导出 PDF / HTML / Markdown / 文本 |

### 表格（Excel）

| 命令 | 做什么 |
|---|---|
| `sheet convert 旧数据.csv --to xlsx` | CSV ↔ Excel 批量互转（中文编码自动识别） |
| `sheet merge 1月.xlsx 2月.xlsx` | 多表纵向堆叠（按列名对齐） |
| `sheet split 台账.xlsx --by 部门` | 按某列取值拆成多份 |
| `sheet query 台账.xlsx --sql "SELECT ..."` | 用 SQL 查表格，多表可 join |
| `sheet clean 乱表.xlsx --dedupe` | 去空行 / 去重 / 去首尾空格 / 数字识别 |
| `sheet stats 数据.xlsx` | 每列的类型 / 空值 / 数值汇总 |
| `sheet chart 数据.xlsx --x 月份 -y 销售额` | 写柱状 / 折线 / 饼图进工作簿 |
| `sheet style 原表.xlsx --zebra` | 套表头样式 / 列宽 / 冻结首行 |

### 演示（PPT）

| 命令 | 做什么 |
|---|---|
| `slide new 大纲.md -o 汇报.pptx` | Markdown 大纲 → PPT |
| `slide merge a.pptx b.pptx -o 合集.pptx` | 多份合并 |
| `slide split 汇报.pptx --every 5` | 拆页 |
| `slide replace *.pptx --find 旧 --repl 新` | 批量替换文字（含表格与备注） |
| `slide notes 汇报.pptx` | 导出演讲者备注为 Markdown |
| `slide info 汇报.pptx` | 页数 / 标题清单 / 尺寸 / 素材统计 |
| `slide export 汇报.pptx --format pdf` | 导出 PDF / 讲义 HTML / 大纲 |

---

## 写大纲的两套约定

同一份 Markdown 既能变 Word，也能变 PPT，只是分页规则不同：

| 写法 | 变 Word | 变 PPT |
|---|---|---|
| `# 一级标题` | 一级标题 | 章节封面页 |
| `## 二级标题` | 二级标题 | 内容页标题 |
| `### 三级标题` | 三级标题 | 该页里的一行强调文字 |
| `- 列表` | 项目符号 | 页面要点（缩进两级） |
| `> 引用` | 引用块 | **本页的演讲者备注**（不上海报） |
| `<!-- pagebreak -->` | 强制分页 | — |

---

## 窗口化面板

```sh
./run.sh panel                 # http://127.0.0.1:8790，自动开浏览器
./run.sh panel --port 8800 --no-open
```

左侧按模块分组的命令列表 · 点一条命令自动生成表单 · 原生文件选择器 ·
实时日志 · 结果一键在访达里定位 · 深链 `#sheet/split` · `Cmd+Enter` 直接运行。

面板界面**不写死任何字段**，而是从命令行解析树生成。
命令行加了参数，面板刷新就有——不存在两套定义对不上的分叉。

只监听 `127.0.0.1`，不对外暴露、不联网。

---

## 环境依赖

| | 项目 | 缺了会怎样 |
|---|---|---|
| **必须** | Python 3.9+ | 跑不起来 |
| **必须** | python-docx、openpyxl、python-pptx、Pillow、chardet | 跑不起来（`doctor --fix` 自动装） |
| 加分 | LibreOffice | PDF 改走 Chrome 打印；老格式 `.doc/.xls/.ppt` 读不了 |
| 加分 | Chrome / Chromium | 没 LibreOffice 时出不了 PDF |

不会为了转一个 PDF 去自动下载几百兆的 LibreOffice。缺什么就告诉你缺什么。

---

## 三条贯穿全工具的原则

1. **原文件永远不动。** 除非显式 `--inplace`，结果一律写到新文件。
2. **报错说人话。** 每个可预期错误都是一句能照着做的提示，不是 traceback。
3. **能降级就降级。** 缺 LibreOffice 就用 Chrome 打 PDF，缺 Chrome 就导 HTML，
   实在不行明确告诉你缺什么——不假装成功。

---

## 能力边界

**能**：文档级的结构操作、格式转换、跨文件搬运内容、文本级批量替换、
表格数据变换与统计、基于 Markdown 的文档与演示生成。

**不能**：

- **像素级排版还原** —— 多栏布局、文本框精确坐标、艺术字、SmartArt 会走样
- **`.pptx` 合并时的嵌入图表 / SmartArt** —— 文字、表格、图片、形状都能搬，
  图表这类复合对象只警告并跳过，不会静默损坏
- **老格式 `.doc` / `.xls` / `.ppt`** —— 必须先有 LibreOffice 转一道
- **没有 LibreOffice 时的 PPT → PDF** —— 降级产物是按大纲重排的讲义，
  不是原始版面（页眉会明确标注）

这套东西省掉的是**机械劳动**，不是判断力。批量替换之前先拿一份文件试；
水印和目录域建议在 WPS / Word 里看一眼效果。

---

## 回归测试

> `tests/` 是开发期验证脚本，**不随技能包分发**（官方包结构只允许
> `SKILL.md` 加 `scripts/` `references/` `templates/`）。下面这节描述的是
> 开发仓库里的跑法，装在技能市场里的副本不含该目录。

```sh
python3 tests/run_tests.py            # 跑完自动清理
python3 tests/run_tests.py --keep     # 保留产物目录
```

先造带标准答案的素材（含 GBK 编码的 CSV、带图片的 docx、带备注的 pptx），
再把三个模块所有命令跑一遍。每个用例都验两件事：退出码为 0，
且产物能被对应的库**重新读出来**——「文件存在但内容坏了」
是这类工具最典型的静默故障，只查存在性会漏掉。

当前：**34 项全部通过**。

---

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

---

## 许可

MIT。见 `LICENSE.txt`。
