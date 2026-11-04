#!/usr/bin/env python3
"""办公指令台 · 统一命令行入口。

一套语法管三个模块：

    run.sh <模块> <动作> [输入...] [-o 输出] [选项]

    run.sh doc   merge  a.docx b.docx -o 合集.docx
    run.sh sheet query  台账.xlsx --sql "SELECT 部门,SUM(金额) FROM 台账 GROUP BY 部门"
    run.sh slide new    大纲.md -o 汇报.pptx
    run.sh ls                  # 列出全部命令
    run.sh panel               # 开窗口化面板
    run.sh doctor --fix        # 体检并补齐依赖

三件贯穿全工具的事：

1. **原文件永远不动。** 除非显式 --inplace，结果都写到新文件。
2. **报错说人话。** 每个可预期错误都是一句能照着做的提示，不是 traceback。
3. **能降级就降级。** 缺 LibreOffice 就用 Chrome 打 PDF，缺 Chrome 就导 HTML，
   实在不行明确告诉你缺什么——不假装成功。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import doc as DOC
import sheet as SHEET
import slide as SLIDE
from common import DOC_EXT, PPTX_EXT, SHEET_EXT, OfficeError, expand_inputs

# ---------------------------------------------------------------------------
# 命令一览（ls 打印它）
# ---------------------------------------------------------------------------

MANIFEST: list[tuple[str, str, str]] = [
    # 模块, 用法, 说明
    ("doc", "run.sh doc new 大纲.md -o 文档.docx", "从 Markdown / 文本生成 Word"),
    ("doc", "run.sh doc merge a.docx b.docx -o 合集.docx", "多份 Word 合并（保留图片与样式）"),
    ("doc", "run.sh doc split 长文.docx --level 1", "按标题级别拆成多份"),
    ("doc", "run.sh doc replace *.docx --find 旧 --repl 新", "批量查找替换（含页眉页脚 / 文本框）"),
    ("doc", "run.sh doc info 文档.docx --outline", "看结构：字数 / 大纲 / 表格 / 图片"),
    ("doc", "run.sh doc watermark 文档.docx --text 内部资料", "加斜向文字水印"),
    ("doc", "run.sh doc export 文档.docx --format pdf", "导出 PDF / HTML / Markdown / 文本"),
    ("sheet", "run.sh sheet convert *.csv --to xlsx", "CSV ↔ Excel 批量互转"),
    ("sheet", "run.sh sheet merge 1月.xlsx 2月.xlsx", "多表纵向堆叠（按表头对齐）"),
    ("sheet", "run.sh sheet split 台账.xlsx --by 部门", "按某列取值拆成多份"),
    ("sheet", 'run.sh sheet query 台账.xlsx --sql "SELECT * FROM 台账"', "用 SQL 查表格（支持多表 join）"),
    ("sheet", "run.sh sheet clean 乱表.xlsx --dedupe", "去空行 / 去重 / 去首尾空格"),
    ("sheet", "run.sh sheet stats 数据.xlsx", "每列的类型 / 空值 / 数值汇总"),
    ("sheet", "run.sh sheet chart 数据.xlsx --x 月份 --y 销售额", "写柱状 / 折线 / 饼图进工作簿"),
    ("sheet", "run.sh sheet style 原表.xlsx --zebra", "套表头样式 / 列宽 / 冻结首行"),
    ("slide", "run.sh slide new 大纲.md -o 汇报.pptx", "从 Markdown 大纲生成 PPT"),
    ("slide", "run.sh slide merge a.pptx b.pptx -o 合集.pptx", "多份 PPT 合并"),
    ("slide", "run.sh slide split 汇报.pptx --every 5", "拆页：一页一份，或每 N 页一份"),
    ("slide", "run.sh slide replace *.pptx --find 旧 --repl 新", "批量替换文字（含表格与备注）"),
    ("slide", "run.sh slide notes 汇报.pptx", "导出演讲者备注为 Markdown"),
    ("slide", "run.sh slide info 汇报.pptx", "页数 / 标题清单 / 尺寸 / 素材统计"),
    ("slide", "run.sh slide export 汇报.pptx --format pdf", "导出 PDF / 讲义 HTML / 大纲"),
    ("", "run.sh panel", "打开窗口化操作面板（浏览器）"),
    ("", "run.sh ls", "列出全部命令（就是这张表）"),
    ("", "run.sh doctor --fix", "环境体检，缺什么装什么"),
]

_CN = {"doc": "文字（Word）", "sheet": "表格（Excel）", "slide": "演示（PPT）", "": "通用"}


def _print_manifest() -> None:
    tty = sys.stdout.isatty()
    cur = None
    for mod, usage, desc in MANIFEST:
        if mod != cur:
            cur = mod
            print(f"\n\033[1m{_CN.get(mod, mod)}\033[0m" if tty else f"\n{_CN.get(mod, mod)}")
            print("-" * 76)
        print(f"  {desc}")
        print(f"    \033[2m{usage}\033[0m" if tty else f"    {usage}")
    print(
        "\n输入可以是文件、目录或通配符：*.docx、./某目录/ 都会被摊开。\n"
        "结果默认写到 ~/Documents/office-kit-output/，用 -o 改。原文件不动。\n"
        "看某个动作的详细选项：run.sh sheet split --help\n"
    )


# ---------------------------------------------------------------------------
# 参数解析
# ---------------------------------------------------------------------------


class _Parser(argparse.ArgumentParser):
    """把 argparse 的报错也变成一句人话。"""

    def error(self, message):
        raise OfficeError(f"{message}\n      用法：{self.format_usage().strip()}")


def _sub(parent, name: str, description: str) -> _Parser:
    return parent.add_parser(
        name,
        help=description,
        description=description,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )


def _common(p: _Parser, *, out: bool = True, outdir: bool = True) -> _Parser:
    if out:
        p.add_argument("-o", "--out", help="输出文件或目录（不填则写到默认输出目录）")
    if outdir:
        p.add_argument("--outdir", help="默认输出目录，覆盖 ~/Documents/office-kit-output")
    p.add_argument("--emit-json", action="store_true",
                   help="结尾额外输出一行结果 JSON（面板调用时用）")
    return p


def build_parser() -> _Parser:
    p = _Parser(
        prog="run.sh",
        description="办公指令台：文字 / 表格 / 演示 三大模块的机制化命令。",
        epilog="run.sh ls  # 命令一览",
    )
    sub = p.add_subparsers(dest="module")

    # ---------------- 通用 ----------------
    sub.add_parser("ls", help="列出全部命令", description="列出全部命令（就是命令一览表）")
    m = sub.add_parser("panel", help="打开窗口化面板", description="打开窗口化操作面板")
    m.add_argument("--port", type=int, default=8790)
    m.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    m.add_argument("--open", action="append", default=[],
                   help="启动即载入的文件或目录，可重复")
    m = sub.add_parser("doctor", help="环境体检",
                       description="环境体检（--fix 会补齐缺失的依赖）")
    m.add_argument("--fix", action="store_true", help="缺什么装什么")

    # ================= doc =================
    d = sub.add_parser("doc", help="文字模块（.docx）")
    ds = d.add_subparsers(dest="action")

    m = _sub(ds, "new", "从 Markdown / 纯文本 / HTML 生成 Word")
    m.add_argument("src", help="源文件：.md / .txt / .html")
    m.add_argument("--title", help="封面大标题")
    m.add_argument("--toc", action="store_true", help="插入目录域（Word 里按 F9 更新）")
    m.add_argument("--toc-depth", type=int, default=3, help="目录收录到第几级标题")
    m.add_argument("--page-numbers", action="store_true", help="页脚加页码")
    _common(m)
    m.set_defaults(func=_doc_new)

    m = _sub(ds, "merge", "多份 Word 合并成一份，保留图片 / 表格 / 样式")
    m.add_argument("files", nargs="+", help="要合并的 docx（顺序即结果顺序）")
    m.add_argument("--title", help="在最前插入一个居中大标题")
    m.add_argument("--page-break", action="store_true", help="每份之间插入分页符")
    _common(m)
    m.set_defaults(func=_doc_merge)

    m = _sub(ds, "split", "按标题级别把长文档拆成多份")
    m.add_argument("src")
    m.add_argument("--level", type=int, default=1, help="按第几级标题切（默认 1）")
    _common(m)
    m.set_defaults(func=_doc_split)

    m = _sub(ds, "replace", "批量查找替换：正文 / 表格 / 页眉页脚 / 文本框全覆盖")
    m.add_argument("files", nargs="+")
    m.add_argument("--find", help="要查找的内容")
    m.add_argument("--repl", default="", help="替换成什么（不填即删除）")
    m.add_argument("--regex", action="store_true", help="把 --find 当正则")
    m.add_argument("-i", "--case-sensitive", action="store_true", help="区分大小写")
    m.add_argument("--inplace", action="store_true", help="就地改原文件（默认另存）")
    m.add_argument("--keep-all", action="store_true", help="没命中的文件也照样输出一份")
    _common(m)
    m.set_defaults(func=_doc_replace)

    m = _sub(ds, "info", "看文档结构：字数 / 大纲 / 表格 / 图片")
    m.add_argument("files", nargs="+")
    m.add_argument("--outline", dest="print_outline", action="store_true",
                   help="把标题大纲打印出来")
    _common(m, outdir=False)
    m.set_defaults(func=_doc_info)

    m = _sub(ds, "watermark", "加斜向文字水印（Word 原生水印，不是假文本框）")
    m.add_argument("files", nargs="+")
    m.add_argument("--text", default="内部资料", help="水印文字")
    m.add_argument("--color", default="C0C0C0", help="颜色，如 C0C0C0 或 #D0D0D0")
    m.add_argument("--rotate", type=int, default=315, help="旋转角度，默认 315（斜向）")
    m.add_argument("--size", type=int, default=52, help="字号")
    m.add_argument("--inplace", action="store_true")
    _common(m)
    m.set_defaults(func=_doc_watermark)

    m = _sub(ds, "export", "导出 PDF / HTML / Markdown / 纯文本")
    m.add_argument("src")
    m.add_argument("--format", default="pdf", help="pdf / html / md / txt")
    m.add_argument("--name", help="输出文件名（不含扩展名）")
    _common(m)
    m.set_defaults(func=_doc_export)

    # ================= sheet =================
    s = sub.add_parser("sheet", help="表格模块（.xlsx / .csv）")
    ss = s.add_subparsers(dest="action")

    m = _sub(ss, "convert", "CSV ↔ Excel 批量互转")
    m.add_argument("files", nargs="+")
    m.add_argument("--to", help="目标格式：xlsx / csv / tsv / json")
    m.add_argument("--sheet", help="只处理某张工作表")
    _common(m)
    m.set_defaults(func=_sheet_convert)

    m = _sub(ss, "merge", "多份表格纵向堆叠")
    m.add_argument("files", nargs="+")
    m.add_argument("--align", choices=["header", "position"], default="header",
                   help="header=按列名对齐（默认），position=按列序硬拼")
    m.add_argument("--source-col", help="加一列记录每行来自哪个文件（填列名）")
    m.add_argument("--name", help="输出文件主名")
    m.add_argument("--sheet", help="只读某张工作表")
    _common(m)
    m.set_defaults(func=_sheet_merge)

    m = _sub(ss, "split", "按某列取值或按行数拆成多份")
    m.add_argument("src")
    m.add_argument("--by", help="按这一列的取值拆（列名或列序号）")
    m.add_argument("--max-rows", type=int, help="每 N 行拆一份（与 --by 二选一）")
    m.add_argument("--format", default="xlsx", help="拆出的格式：xlsx / csv / json")
    m.add_argument("--sheet", help="只读某张工作表")
    _common(m)
    m.set_defaults(func=_sheet_split)

    m = _sub(ss, "query", "用 SQL 查表格；多份文件 = 多张表，可 join")
    m.add_argument("files", nargs="+")
    m.add_argument("--sql", help="SQL 语句")
    m.add_argument("--sql-file", help="从文件读 SQL")
    m.add_argument("--as", dest="as_name", help="把单一输入表命名为这个名字")
    m.add_argument("--sheet", help="只读某张工作表")
    m.add_argument("--limit", type=int, default=0, help="终端最多显示多少行（0=全部）")
    _common(m)
    m.set_defaults(func=_sheet_query)

    m = _sub(ss, "clean", "清洗表格：去空行 / 去重 / 去首尾空格 / 数字识别")
    m.add_argument("src")
    m.add_argument("--dedupe", nargs="?", const="all", default=None,
                   help="去重；可跟列名（逗号分隔）只按这些列判重")
    m.add_argument("--keep-empty-rows", dest="drop_empty_rows",
                   action="store_false", default=True, help="保留全空的行")
    m.add_argument("--keep-spaces", dest="trim", action="store_false", default=True,
                   help="不去掉单元格首尾空格")
    m.add_argument("--numeric", action="store_true", help="把纯数字的文本列转成数值")
    m.add_argument("--drop-empty-cols", action="store_true", help="删掉全空的列")
    m.add_argument("--name", help="输出文件主名")
    m.add_argument("--sheet", help="只处理某张工作表")
    _common(m)
    m.set_defaults(func=_sheet_clean)

    m = _sub(ss, "stats", "每列的类型 / 空值 / 去重数 / 数值汇总")
    m.add_argument("src")
    m.add_argument("--sheet", help="只统计某张工作表")
    _common(m)
    m.set_defaults(func=_sheet_stats)

    m = _sub(ss, "chart", "往工作簿里写柱状 / 折线 / 饼图")
    m.add_argument("src")
    m.add_argument("--x", help="分类轴用哪一列")
    m.add_argument("-y", "--y", action="append", default=[], help="数值列，可重复")
    m.add_argument("--type", default="bar", help="bar / line / pie")
    m.add_argument("--title", help="图表标题")
    m.add_argument("--stacked", action="store_true", help="堆叠（bar / line）")
    m.add_argument("--height", type=float, default=9, help="图表高度（厘米）")
    m.add_argument("--width-chart", type=float, default=17, help="图表宽度（厘米）")
    m.add_argument("--into", help="加到已有的 xlsx 里")
    m.add_argument("--inplace", action="store_true", help="配合 --into 直接改那个文件")
    m.add_argument("--name", help="输出文件主名")
    m.add_argument("--sheet", help="数据表名")
    _common(m)
    m.set_defaults(func=_sheet_chart)

    m = _sub(ss, "style", "套表头样式 / 自适应列宽 / 冻结首行 / 加筛选")
    m.add_argument("src")
    m.add_argument("--no-freeze", dest="freeze", action="store_false", default=True,
                   help="不冻结首行")
    m.add_argument("--no-filter", dest="filter", action="store_false", default=True,
                   help="不加自动筛选")
    m.add_argument("--zebra", action="store_true", help="隔行浅底色")
    m.add_argument("--borders", action="store_true", help="全表加细边框")
    m.add_argument("--no-header", dest="header", action="store_false", default=True,
                   help="不套表头样式")
    m.add_argument("--header-align", choices=["left", "center", "right"], default="left")
    m.add_argument("--row-height", type=float, help="表头行高")
    m.add_argument("--no-width", dest="width", action="store_false", default=True,
                   help="不自动调列宽")
    m.add_argument("--name", help="输出文件主名")
    m.add_argument("--sheet", help="只处理某张工作表")
    _common(m)
    m.set_defaults(func=_sheet_style)

    # ================= slide =================
    sl = sub.add_parser("slide", help="演示模块（.pptx）")
    sls = sl.add_subparsers(dest="action")

    m = _sub(sls, "new", "从 Markdown 大纲生成 PPT")
    m.add_argument("src", help="Markdown 大纲：# = 章节页，## = 内容页，> = 备注")
    m.add_argument("--title", help="封面主标题")
    m.add_argument("--subtitle", help="封面副标题")
    m.add_argument("--author", help="封面页脚署名")
    m.add_argument("--template", help="套用某个 pptx 的母版与配色")
    m.add_argument("--size", default="16:9", help="16:9 或 4:3")
    m.add_argument("--name", help="输出文件主名")
    _common(m)
    m.set_defaults(func=_slide_new)

    m = _sub(sls, "merge", "多份 PPT 合并成一份")
    m.add_argument("files", nargs="+")
    m.add_argument("--template", help="改用某个 pptx 当母版（不带则用第一份）")
    m.add_argument("--name", help="输出文件主名")
    _common(m)
    m.set_defaults(func=_slide_merge)

    m = _sub(sls, "split", "拆页：默认一页一份，--every N 则每 N 页一份")
    m.add_argument("src")
    m.add_argument("--every", type=int, help="每 N 页合成一份")
    _common(m)
    m.set_defaults(func=_slide_split)

    m = _sub(sls, "replace", "批量替换文字，覆盖文本框 / 表格 / 组合形状")
    m.add_argument("files", nargs="+")
    m.add_argument("--find")
    m.add_argument("--repl", default="")
    m.add_argument("--regex", action="store_true")
    m.add_argument("-i", "--case-sensitive", action="store_true")
    m.add_argument("--notes", action="store_true", help="连演讲者备注一起替换")
    m.add_argument("--inplace", action="store_true")
    m.add_argument("--keep-all", action="store_true")
    _common(m)
    m.set_defaults(func=_slide_replace)

    m = _sub(sls, "notes", "导出演讲者备注")
    m.add_argument("src")
    m.add_argument("--all", action="store_true", help="没有备注的页也列出来")
    _common(m)
    m.set_defaults(func=_slide_notes)

    m = _sub(sls, "info", "看演示结构：页数 / 标题 / 尺寸 / 素材")
    m.add_argument("files", nargs="+")
    _common(m, outdir=False)
    m.set_defaults(func=_slide_info)

    m = _sub(sls, "export", "导出 PDF / 讲义 HTML / 大纲 Markdown")
    m.add_argument("src")
    m.add_argument("--format", default="md", help="md / txt / html / pdf")
    m.add_argument("--handout", action="store_true", help="讲义模式（页眉注明非原版式）")
    m.add_argument("--name", help="输出文件名（不含扩展名）")
    _common(m)
    m.set_defaults(func=_slide_export)

    return p


# ---------------------------------------------------------------------------
# 各命令的输入摊平 + 转发
# ---------------------------------------------------------------------------


def _doc_new(a):
    return DOC.cmd_new(Path(a.src).expanduser(), a)


def _doc_merge(a):
    return DOC.cmd_merge(expand_inputs(a.files, DOC_EXT, name="文档"), a)


def _doc_split(a):
    return DOC.cmd_split(Path(a.src).expanduser(), a)


def _doc_replace(a):
    return DOC.cmd_replace(expand_inputs(a.files, {".docx"}, name="文档"), a)


def _doc_info(a):
    return DOC.cmd_info(expand_inputs(a.files, DOC_EXT, name="文档"), a)


def _doc_watermark(a):
    return DOC.cmd_watermark(expand_inputs(a.files, {".docx"}, name="文档"), a)


def _doc_export(a):
    return DOC.cmd_export(Path(a.src).expanduser(), a)


def _sheet_convert(a):
    return SHEET.cmd_convert(expand_inputs(a.files, SHEET_EXT, name="表格"), a)


def _sheet_merge(a):
    return SHEET.cmd_merge(expand_inputs(a.files, SHEET_EXT, name="表格"), a)


def _sheet_split(a):
    if not a.by and not a.max_rows:
        raise OfficeError(
            "split 要指定拆法：--by 某列（按取值拆）或 --max-rows N（按行数拆）。"
        )
    return SHEET.cmd_split(Path(a.src).expanduser(), a)


def _sheet_query(a):
    files = expand_inputs(a.files, SHEET_EXT, name="表格")
    a.files = files  # --as 只在单表输入时生效，命令层要靠这个判断
    return SHEET.cmd_query(files, a)


def _sheet_clean(a):
    return SHEET.cmd_clean(Path(a.src).expanduser(), a)


def _sheet_stats(a):
    return SHEET.cmd_stats(Path(a.src).expanduser(), a)


def _sheet_chart(a):
    return SHEET.cmd_chart(Path(a.src).expanduser(), a)


def _sheet_style(a):
    return SHEET.cmd_style(Path(a.src).expanduser(), a)


def _slide_new(a):
    return SLIDE.cmd_new(Path(a.src).expanduser(), a)


def _slide_merge(a):
    return SLIDE.cmd_merge(expand_inputs(a.files, PPTX_EXT, name="演示"), a)


def _slide_split(a):
    return SLIDE.cmd_split(Path(a.src).expanduser(), a)


def _slide_replace(a):
    return SLIDE.cmd_replace(expand_inputs(a.files, PPTX_EXT, name="演示"), a)


def _slide_notes(a):
    return SLIDE.cmd_notes(Path(a.src).expanduser(), a)


def _slide_info(a):
    return SLIDE.cmd_info(expand_inputs(a.files, PPTX_EXT, name="演示"), a)


def _slide_export(a):
    return SLIDE.cmd_export(Path(a.src).expanduser(), a)


# ---------------------------------------------------------------------------
# 命令 schema：面板的界面就是从这份定义生成的
#
# 刻意不手写一份「界面配置」——那样迟早和命令行参数对不上。
# 这里直接遍历 argparse 的解析树，命令行加了参数，面板自动就有。
# ---------------------------------------------------------------------------

# argparse 表达不了的约束，在这里补
REQUIRED_OVERRIDES = {
    ("doc", "replace"): ["find"],
    ("sheet", "convert"): ["to"],
    ("sheet", "chart"): ["x"],
    ("slide", "replace"): ["find"],
}

# 面板自己会统一处理，不用暴露成字段
HIDDEN_ARGS = {"emit_json", "outdir", "func", "command", "help", "port", "no_open"}

# 这些字段在界面上要特殊渲染
ARG_KINDS = {
    "out": "out",
    "src": "file",
    "files": "files",
    "template": "file",
    "into": "file",
    "sql_file": "file",
}

# 位置参数没有 --help 文案时，界面上用它当标签。
# 直接显示变量名（src / files）对用户没有任何信息量。
DEST_LABELS = {
    "src": "输入文件",
    "files": "输入文件（可多个，目录或通配符会被摊开）",
    "out": "输出文件或目录",
    "find": "要查找的内容",
    "repl": "替换为",
    "template": "模板文件",
    "into": "目标工作簿",
    "sql_file": "SQL 文件",
}


def _sub_map(p) -> dict:
    for a in p._actions:
        if isinstance(a, argparse._SubParsersAction):
            return dict(a.choices)
    return {}


def _arg_spec(a, mod: str, act: str) -> dict | None:
    if a.dest in HIDDEN_ARGS:
        return None
    if isinstance(a, argparse._HelpAction):
        return None

    positional = not a.option_strings
    kind = "text"
    if isinstance(a, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
        kind = "bool"
    elif a.choices:
        kind = "choice"
    elif a.type is int:
        kind = "int"
    elif a.type is float:
        kind = "float"
    elif positional and (a.nargs in ("+", "*") or a.dest == "files"):
        kind = "files"

    if a.dest in ARG_KINDS:
        kind = ARG_KINDS[a.dest]

    flag = None
    if a.option_strings:
        longs = [s for s in a.option_strings if s.startswith("--")]
        flag = longs[0] if longs else a.option_strings[0]

    required = bool(getattr(a, "required", False)) or positional
    if (mod, act) in REQUIRED_OVERRIDES and a.dest in REQUIRED_OVERRIDES[(mod, act)]:
        required = True
    if a.dest == "files":
        required = True

    label = (a.help or "").split("（")[0].split("(")[0].strip()
    if not label:
        label = DEST_LABELS.get(a.dest, a.dest)

    spec = {
        "name": a.dest,
        "flag": flag,
        "label": label,
        "help": a.help or "",
        "kind": kind,
        "required": required,
    }
    if kind == "choice":
        spec["choices"] = [str(c) for c in a.choices]
    if kind == "bool":
        spec["default_on"] = a.default is True or (
            isinstance(a, argparse._StoreFalseAction)
        )
        spec["default"] = bool(a.default)
    elif a.default not in (None, []) and not (a.nargs == "?" and a.default is None):
        if not callable(a.default):
            spec["default"] = a.default
    if a.nargs in ("+", "*") and kind != "files":
        spec["multi"] = True
    return spec


def build_manifest() -> list[dict]:
    """把 argparse 的解析树摊成一份给面板用的命令清单。"""
    parser = build_parser()
    mods = _sub_map(parser)
    items: list[dict] = []

    for mod in ("doc", "sheet", "slide"):
        for act, ap in _sub_map(mods[mod]).items():
            args = []
            for a in ap._actions:
                if isinstance(a, argparse._SubParsersAction):
                    continue
                spec = _arg_spec(a, mod, act)
                if spec:
                    args.append(spec)
            desc = (ap.description or "").strip()
            items.append(
                {
                    "module": mod,
                    "action": act,
                    "group": {"doc": "文字", "sheet": "表格", "slide": "演示"}[mod],
                    "title": desc or act,
                    "args": args,
                }
            )

    for act, ap in mods.items():
        if act in ("doc", "sheet", "slide"):
            continue
        items.append(
            {
                "module": "",
                "action": act,
                "group": "通用",
                "title": (getattr(ap, "description", None) or act).strip(),
                "args": [],
                "raw": True,
            }
        )
    return items


def run_argv(argv: list[str]) -> int:
    """供面板用：跑一条命令并返回退出码（同进程，输出走 stdout）。"""
    return main(argv)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def _module_actions(module: str) -> int:
    label = {"doc": "文字", "sheet": "表格", "slide": "演示"}[module]
    print(f"\n{label}模块支持的动作：\n")
    for mod, usage, desc in MANIFEST:
        if mod == module:
            print(f"  {desc}")
            print(f"    {usage}")
    print(f"\n加 --help 看详细选项，例如：run.sh {module} new --help\n")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        _print_manifest()
        return 0

    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except OfficeError as e:
        print(f"\n参数不对：{e}", file=sys.stderr)
        return 2

    module = getattr(args, "module", None)

    if module in (None, "ls"):
        _print_manifest()
        return 0

    if module == "panel":
        import panel

        return panel.serve(
            port=args.port, open_files=args.open, open_browser=not args.no_open
        )

    if module == "doctor":
        import doctor

        return doctor.run(fix=args.fix)

    if module in ("doc", "sheet", "slide") and not getattr(args, "action", None):
        return _module_actions(module)

    if not hasattr(args, "func"):
        _print_manifest()
        return 0

    try:
        result = args.func(args) or {}
    except OfficeError as e:
        print(f"\n✗ {e}\n", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n已中断。", file=sys.stderr)
        return 130
    except FileNotFoundError as e:
        print(f"\n✗ 找不到文件：{e.filename}\n", file=sys.stderr)
        return 1
    except PermissionError as e:
        print(
            f"\n✗ 没有权限读写：{e.filename}\n"
            "      · 文件是不是正被 WPS / Word 打开？关掉再试\n",
            file=sys.stderr,
        )
        return 1
    except Exception as e:
        if os.environ.get("OFC_DEBUG"):
            traceback.print_exc()
        else:
            print(
                f"\n✗ 出错了：{type(e).__name__}: {e}\n"
                "      · 设 OFC_DEBUG=1 再跑一次可看到完整调用栈\n",
                file=sys.stderr,
            )
        return 1

    outputs = result.get("outputs") or []
    summary = result.get("summary") or ""

    if summary:
        print(f"\n完成：{summary}")
    if outputs:
        print(f"输出目录：{Path(outputs[0]).parent}")
    if getattr(args, "emit_json", False):
        print(
            "@@RESULT@@"
            + json.dumps(
                {
                    "ok": True,
                    "summary": summary,
                    "outputs": outputs,
                    "data": result.get("data"),
                },
                ensure_ascii=False,
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
