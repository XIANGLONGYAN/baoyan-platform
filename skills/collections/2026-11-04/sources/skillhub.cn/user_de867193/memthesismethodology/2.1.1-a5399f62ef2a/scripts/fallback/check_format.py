#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段卡 09（格式审查）配套自动化核查脚本 —— 自包含，不依赖任何外部 skill。

用法：
    python check_format.py 论文.docx
    python check_format.py 论文.docx -o 格式检查报告.md

也可作为模块 import（import 无副作用；因各检查函数依赖文档解析状态，
本脚本只提供入口函数，不提供可脱离主流程调用的细粒度函数）：
    import check_format
    rc = check_format.main(['论文.docx', '-o', '格式检查报告.md'])   # rc: 0 / 1 / 2

依赖：python-docx（通用库，pip install python-docx）
输出：Markdown 格式检查报告，逐块对应 stages/09-格式审查.md 的检查项
退出码：0 = 无高优先级问题，1 = 有高优先级问题，2 = 运行错误（与 check_consistency.py 一致，供卡 24 自动化判断）

覆盖的检查块：
    【前置部分】封面 / 中英摘要标题 / 关键词行 / 目录域 / 页码域 / 分节
    【内容硬数值】关键词个数 / 中英摘要字数 / 题目汉字数 / 参考文献条数与近 5 年占比
    【页面设置】页边距 / 行距
    【编号体系】章节编号体系 / 不编号部分 / 图表编号分章连续性
    【公式】OMML 可编辑对象 / 公式编号 / LaTeX 残留 / 疑似公式截图
    【表格】三线表（样式级 + 直接格式双向判定）

为什么这么写（两条踩过的坑，勿改回）：
    1. 判定"边框/字体"类问题必须同时看【样式定义】与【直接格式】。只查直接格式会把
       套用 Table Grid（样式本身自带全框线含竖线）的表误判成三线表。
    2. 公式编号正则必须排除括号内小数。连字符式 (2-1) 必为编号；点号式 (5.00) 多为
       评分小数，仅在"所在段落含 OMML / 紧邻'式'字 / 位于段末"时才计为编号。
    3. 无法自动判定的项（封面是否合规、变量符号是否斜体）标注"需人工确认"，不臆断。
    4. 【内容硬数值】里的阈值全部抄自 `references/学位论文写作规范.md`，
       且以 20260109 版为准（关键词 4—8 个、中文摘要 300~500 字）。
       2023 版写的是"关键词 3~5 个、摘要写满一页"——**别改回旧数值**。
"""
import sys
import re
import io
import os
import zipfile
import collections
import datetime

try:
    from docx import Document
except ImportError:
    sys.stderr.write(
        "[缺少依赖] python-docx\n"
        "  用途：解析 .docx，核查前置部分/编号/三线表/页边距与内容硬数值\n"
        "  安装：pip install python-docx\n"
        "  或  ：python scripts/install_deps.py --install    # 一次把常用依赖装齐\n"
    )
    sys.exit(2)

# 显式命名空间，避免 python-docx 版本差异
NS_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
NS_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"



def main(argv=None):
    # ---------------------------------------------------------------- 参数解析
    if argv is None:
        argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        sys.stderr.write(__doc__)
        return 0

    DOCX = None
    OUT = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-o", "--output"):
            i += 1
            OUT = argv[i] if i < len(argv) else None
        elif DOCX is None:
            DOCX = a
        i += 1

    if not DOCX or not os.path.isfile(DOCX):
        sys.stderr.write("找不到文件：%s\n" % DOCX)
        return 2

    if not OUT:
        base = os.path.splitext(os.path.basename(DOCX))[0]
        OUT = os.path.join(os.path.dirname(os.path.abspath(DOCX)), base + "_格式检查报告.md")

    try:
        doc = Document(DOCX)
    except Exception as e:
        # 传了非 docx（如把 .md 当 .docx 用），python-docx 会抛 PackageNotFoundError。
        # 直接抛 traceback 对用户没有帮助 —— 给出可操作的提示并按「运行错误」退出。
        sys.stderr.write("无法作为 .docx 打开：%s\n" % DOCX)
        sys.stderr.write("  原因：%s\n" % type(e).__name__)
        sys.stderr.write("  提示：本脚本只认 .docx（Word 2007+）。\n")
        sys.stderr.write("        · 若是 .doc，请用 Word 另存为 .docx；\n")
        sys.stderr.write("        · 若是 .md 文稿，请先转成 docx，或改用 check_consistency.py（支持 md）。\n")
        return 2

    lines = []
    def w(s=""):
        lines.append(s)

    # 全篇 findings：[严重度, 检查项, 说明]
    findings = []
    def flag(level, item, msg):
        findings.append([level, item, msg])

    # ---------------------------------------------------------------- 基础数据
    with zipfile.ZipFile(DOCX) as z:
        pkg_names = z.namelist()
        doc_xml = z.read("word/document.xml").decode("utf-8", "ignore")
        try:
            styles_xml = z.read("word/styles.xml").decode("utf-8", "ignore")
        except KeyError:
            styles_xml = ""

    paras = doc.paragraphs
    tables = doc.tables

    n_omath = len(re.findall(r"<m:oMath[ >]", doc_xml))
    n_omathpara = len(re.findall(r"<m:oMathPara[ >]", doc_xml))
    n_drawing = len(re.findall(r"<w:drawing[ >]", doc_xml))
    n_pict = len(re.findall(r"<w:pict[ >]", doc_xml))
    media = [n for n in pkg_names if n.startswith("word/media/")]
    hf_files = sorted(n for n in pkg_names if re.match(r"word/(header|footer)\d*\.xml", n))


    def norm(s):
        """去掉空白，便于匹配"摘 要"这类带空格的标题。"""
        return re.sub(r"\s+", "", s or "")


    def is_heading(p):
        st = p.style.name or ""
        return st.startswith("Heading") or st.startswith("标题") or ("标题" in st)


    w("# 论文格式检查报告（阶段卡 09 配套）")
    w()
    w("- **待检文件**：`%s`" % DOCX)
    w("- **文件大小**：%.2f MB" % (os.path.getsize(DOCX) / 1024.0 / 1024.0))
    w("- **段落 / 表格数**：%d / %d" % (len(paras), len(tables)))
    w("- **生成方式**：`scripts/fallback/check_format.py`（python-docx + 原始 OOXML 双路校验）")
    w()
    w("> 本报告只做**机械核查**：能自动判定的给出判定，不能自动判定的明确标注\"需人工确认\"。")
    w()

    # ================================================================ 1. 前置部分
    w("## 一、【前置部分】封面 / 摘要 / 目录 / 页码")
    w()

    # 1.1 中英摘要标题
    txt_paras = [(i, p) for i, p in enumerate(paras) if p.text.strip()]
    abs_cn, abs_en = [], []
    for i, p in txt_paras:
        t = p.text.strip()
        nt = norm(t)
        if nt in ("摘要", "中文摘要", "摘要：") or (nt.startswith("摘要") and len(nt) <= 6):
            abs_cn.append((i, t, p.style.name or ""))
        if re.match(r"^(Abstract|ABSTRACT|abstract)$", t.strip()) or (
            re.match(r"^Abstract\b", t.strip()) and len(t.strip()) < 30
        ):
            abs_en.append((i, t, p.style.name or ""))

    w("### 1.1 摘要标题齐备性")
    w()
    w("| 项 | 命中 | 判定 |")
    w("|:--|:--|:--:|")
    w("| 中文「摘要」标题 | %d 处%s | %s |" % (
        len(abs_cn),
        ("：" + "；".join("段%d `%s`[%s]" % (i, t, s) for i, t, s in abs_cn[:2])) if abs_cn else "",
        "✅" if abs_cn else "❌"))
    w("| 英文「Abstract」标题 | %d 处%s | %s |" % (
        len(abs_en),
        ("：" + "；".join("段%d `%s`[%s]" % (i, t, s) for i, t, s in abs_en[:2])) if abs_en else "",
        "✅" if abs_en else "❌"))
    w()
    if not abs_cn:
        flag("高", "前置部分·中文摘要标题", "未找到「摘要」标题段落")
    if not abs_en:
        alltxt = "".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", doc_xml, re.S))
        if not re.search(r"abstract", alltxt, re.I):
            flag("高", "前置部分·英文摘要标题",
                 "全篇无 Abstract 字样 —— 若英文摘要正文存在，缺的是标题；若正文也没有，则是整块缺失")
            w("> ❌ 全文（含正文、表格）检索 `abstract` **零命中**。")
        else:
            flag("高", "前置部分·英文摘要标题", "检出 abstract 字样但未形成独立标题段落，需人工在 Word 中确认")
            w("> ⚠️ 检出 `abstract` 字样但未识别为独立标题段落（可能是样式未用标题、或写成句子开头）。")
        w()

    # 1.2 关键词行
    kw_cn = [p.text.strip() for _, p in txt_paras if norm(p.text).startswith("关键词") or norm(p.text).startswith("关键字")]
    kw_en = [p.text.strip() for _, p in txt_paras if re.match(r"^\s*(Key\s*words|KEY\s*WORDS|Keywords)", p.text.strip(), re.I)]
    w("### 1.2 关键词行")
    w()
    w("| 项 | 数量 | 判定 |")
    w("|:--|--:|:--:|")
    w("| 中文关键词行 | %d | %s |" % (len(kw_cn), "✅" if kw_cn else "❌"))
    w("| 英文关键词行 | %d | %s |" % (len(kw_en), "✅" if kw_en else "❌"))
    w()
    if not kw_cn or not kw_en:
        flag("中", "前置部分·关键词", "中/英关键词行不齐备（中%d / 英%d）" % (len(kw_cn), len(kw_en)))

    # 1.3 目录
    toc_field = len(re.findall(r"TOC\s*\\?[oO]", doc_xml))
    toc_title = [p.text.strip() for _, p in txt_paras if norm(p.text) in ("目录", "目录：")]
    toc_hint = [t for t in re.findall(r"<w:t[^>]*>(.*?)</w:t>", doc_xml, re.S) if "更新域" in t or "自动更新" in t]
    w("### 1.3 目录")
    w()
    w("| 项 | 实测 | 判定 |")
    w("|:--|:--|:--:|")
    w("| 目录标题 | %s | %s |" % (("`%s`" % toc_title[0]) if toc_title else "未找到", "✅" if toc_title else "⚠️"))
    w("| 目录域 `TOC` | %d 处 | %s |" % (toc_field, "✅ 可一键更新" if toc_field else "⚠️ 可能是手工静态目录"))
    if toc_hint:
        w("| 未更新的提示语 | 存在：`%s` | ❌ |" % toc_hint[0][:50])
    else:
        w("| 未更新的提示语 | 无 | ✅ |")
    w()
    if toc_hint:
        flag("中", "前置部分·目录域", "目录仍是\"右键更新域\"提示语，说明尚未生成目录内容")
    if not toc_field:
        flag("中", "前置部分·目录域", "未发现 TOC 域，目录可能是手工录入，改标题后不会同步")

    # 1.4 页码
    w("### 1.4 页码与分节")
    w()
    page_domains = []
    w("| 页眉/页脚文件 | 含 PAGE 域 | 可见文本 |")
    w("|:--|:--|:--|")
    with zipfile.ZipFile(DOCX) as z:
        for n in hf_files:
            x = z.read(n).decode("utf-8", "ignore")
            has_page = ("PAGE" in x)
            if has_page:
                page_domains.append(n)
            t = "".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", x, re.S))
            w("| `%s` | %s | %s |" % (n, "是" if has_page else "否", (t[:34] or "（空）")))
    w()
    sec_cnt = len(re.findall(r"<w:sectPr[ >]", doc_xml))
    pg_fmt_all = re.findall(r"<w:pgNumType([^/>]*)/>", doc_xml)
    pg_fmts = re.findall(r"<w:pgNumType[^>]*w:fmt=\"([a-zA-Z]+)\"", doc_xml)
    w("- 分节数 `w:sectPr`：**%d**；页码设置 `w:pgNumType`：**%d** 处，格式：%s" % (
        sec_cnt, len(pg_fmt_all), "、".join(pg_fmts) if pg_fmts else "未显式设置（默认阿拉伯数字）"))
    if page_domains:
        w("> ✅ 在 %d 个页眉/页脚文件中检出 PAGE 域，页码已设置。" % len(page_domains))
    else:
        w("> ❌ 全部 %d 个页眉/页脚文件中**都没有 PAGE 域** —— 该文档没有页码。" % len(hf_files))
        flag("高", "前置部分·页码", "全部 %d 个页眉页脚文件均无 PAGE 域，全篇无页码" % len(hf_files))
    if len(pg_fmt_all) < 2:
        w("> ⚠️ 页码格式设置少于 2 处，摘要/目录与正文**很可能共用同一套阿拉伯页码**；")
        w(">   若学校要求前置部分用罗马数字、正文从 1 起，需人工在正文与前置各建一节分别设置。")
        flag("中", "前置部分·页码分节", "pgNumType 少于 2 处，前置部分与正文可能未分段编号")
    w()

    # 1.5 封面
    w("### 1.5 封面（需人工确认）")
    w()
    cover_kw = ["题目", "作者", "学号", "导师", "专业", "学院", "日期", "分类号", "密级", "UDC"]
    head25 = [p.text.strip() for _, p in txt_paras[:25]]
    hit_kw = [k for k in cover_kw if any(k in t for t in head25[:15])]
    w("- 文档前 15 段中命中的封面要素：%s" % ("、".join(hit_kw) if hit_kw else "**均未命中**"))
    w("- 文档开头前 8 个非空段落（供人工核对是否为规范封面）：")
    w()
    for n, t in enumerate(head25[:8], 1):
        w("  %d. %s" % (n, t[:70]))
    w()
    if len(hit_kw) < 3:
        w("> ⚠️ 封面要素命中较少，**需人工确认封面是否用了学校模板**（脚本无法判定版式是否合规）。")
        flag("中", "前置部分·封面", "未检出典型封面要素，需人工确认是否使用学校模板封面")
    w()

    # 1.6 内容硬数值
    #
    # 本脚本原先只查「格式」（页边距 / 编号 / 公式 / 三线表），但规范里还有一批
    # **内容层面**的硬数值同样是机械可判的 —— 漏查等于少了一道关：
    #   关键词 4—8 个 / 中文摘要 300~500 字 / 题目 ≤ 25 汉字 / 参考文献以近 5 年为主
    # 阈值依据：references/学位论文写作规范.md §3.1 / §3.2 / §3.3、§7.1（20260109 版）
    w("### 1.6 内容硬数值（关键词数 / 摘要字数 / 题目字数 / 文献时效）")
    w()

    def _body_after(idx, limit=60):
        """取 idx 之后、到下一个标题或关键词行之前的正文"""
        buf = []
        for k in range(idx + 1, min(idx + limit, len(paras))):
            p = paras[k]
            t = p.text.strip()
            if not t:
                continue
            nt = norm(t)
            if is_heading(p) or nt in ("目录", "参考文献", "致谢", "附录"):
                break
            if re.match(r"^(关键词|关键字|Key\s*words|Keywords)\s*[:：]?", t, re.I):
                break
            buf.append(t)
        return "\n".join(buf)

    def _kw_split(line):
        """拆关键词：先按中英标点分，再退化为空白分"""
        s = re.sub(r"^(关键词|关键字|Key\s*words|Keywords)\s*[:：]?", "",
                   line.strip(), flags=re.I)
        parts = [x.strip() for x in re.split(r"[；;、,，]+", s) if x.strip()]
        if len(parts) <= 1:
            parts = [x.strip() for x in re.split(r"\s+", s) if x.strip()]
        return parts

    cn_body = _body_after(abs_cn[0][0]) if abs_cn else ""
    en_body = _body_after(abs_en[0][0]) if abs_en else ""
    n_cn = len(norm(cn_body))
    n_en = len(re.findall(r"[A-Za-z][A-Za-z'\-]*", en_body))
    n_kw_cn = len(_kw_split(kw_cn[0])) if kw_cn else 0
    n_kw_en = len(_kw_split(kw_en[0])) if kw_en else 0

    # 题目：封面区候选 —— 前 25 段里「最长、不含冒号、不含封面字段名」的那一段。
    # 这是启发式，报告里会明确标注"候选，需人工确认"。
    t_cand = []
    for _, p in txt_paras[:25]:
        t = p.text.strip()
        if not t or "：" in t or ":" in t:
            continue
        if any(k in t for k in cover_kw):
            continue
        if 6 <= len(norm(t)) <= 60:
            t_cand.append(t)
    t_title = max(t_cand, key=lambda s: len(norm(s))) if t_cand else ""
    n_title = len(re.findall(r"[\u4e00-\u9fff]", t_title))

    def _ok(cond):
        return "✅" if cond else "❌"

    w("| 项 | 规范要求 | 实测 | 判定 |")
    w("|:--|:--|--:|:--:|")
    w("| 中文关键词个数 | 4—8 个 | %d | %s |"
      % (n_kw_cn, _ok(4 <= n_kw_cn <= 8)))
    w("| 英文关键词个数 | 4—8 个 | %d | %s |"
      % (n_kw_en, _ok(4 <= n_kw_en <= 8)))
    w("| 中文摘要字数 | 300~500 字 | %d | %s |"
      % (n_cn, _ok(300 <= n_cn <= 500)))
    w("| 英文摘要实词数 | 300~500 | %d | %s |"
      % (n_en, _ok(300 <= n_en <= 500)))
    w("| 题目汉字数 | 一般 ≤ 25 个 | %d | %s |"
      % (n_title, _ok(0 < n_title <= 25) if t_title else "—"))
    w()
    if t_title:
        w("> 题目候选（脚本按封面区启发式选出，**需人工确认**）：`%s`" % t_title[:60])
        w()
    else:
        w("> ⚠️ 未能从封面区识别出题目候选，请人工核对题目字数。")
        w()

    if n_kw_cn and not 4 <= n_kw_cn <= 8:
        flag("中", "内容·中文关键词个数",
             "实测 %d 个，规范要求 4—8 个（20260109 版口径）" % n_kw_cn)
    if n_kw_en and not 4 <= n_kw_en <= 8:
        flag("中", "内容·英文关键词个数",
             "实测 %d 个，规范要求 4—8 个" % n_kw_en)
    if abs_cn and not 300 <= n_cn <= 500:
        flag("中", "内容·中文摘要字数",
             "实测 %d 字，规范要求 300~500 字（2023 版是\"写满一页\"，已作废）" % n_cn)
    if abs_en and en_body and not 300 <= n_en <= 500:
        flag("低", "内容·英文摘要实词数",
             "实测约 %d 个实词，规范要求 300~500" % n_en)
    if t_title and n_title > 25:
        flag("低", "内容·题目汉字数",
             "候选题目 %d 个汉字，规范表述为\"一般不超过 25 个\"（建议性要求，酌情精简）"
             % n_title)

    # ---- 参考文献条数与时效
    ref_title = [i for i, p in enumerate(paras)
                 if norm(p.text) in ("参考文献", "References", "REFERENCES")]
    this_year = datetime.date.today().year
    n_ref = n_ref_dated = n_ref_recent = 0
    if ref_title:
        for k in range(ref_title[0] + 1, len(paras)):
            t = paras[k].text.strip()
            if not t:
                continue
            nt = norm(t)
            if nt in ("致谢", "附录", "攻读学位期间"):
                break
            if is_heading(paras[k]) and nt != "参考文献":
                break
            if re.match(r"^\s*[\[［]\s*\d+\s*[\]］]", t):
                n_ref += 1
                ys = re.findall(r"(?:19|20)\d{2}", t)
                if ys:
                    n_ref_dated += 1
                    if max(int(y) for y in ys) >= this_year - 5:
                        n_ref_recent += 1

    w("| 项 | 规范要求 | 实测 | 判定 |")
    w("|:--|:--|--:|:--:|")
    if ref_title:
        w("| 参考文献条目数 | 与正文引用一一对应 | %d | %s |"
          % (n_ref, "✅" if n_ref >= 15 else "⚠️ 偏少"))
        if n_ref_dated:
            pct = 100.0 * n_ref_recent / n_ref_dated
            w("| 近 5 年（%d 年起）条目 | 以近 5 年为主 | %d 条 / %d 条可辨年份（%.0f%%） | %s |"
              % (this_year - 5, n_ref_recent, n_ref_dated, pct,
                 "✅" if pct >= 50 else "⚠️ 占比偏低"))
    else:
        w("| 参考文献 | 独立成节 | 未找到「参考文献」标题 | ❌ |")
    w()
    if not ref_title:
        flag("高", "内容·参考文献", "全篇未找到「参考文献」标题段落")
    else:
        if n_ref == 0:
            flag("中", "内容·参考文献",
                 "找到「参考文献」标题但未识别出编号条目（形如 `[1] …`），可能是编号格式不规范")
        if n_ref_dated and n_ref_recent / float(n_ref_dated) < 0.5:
            flag("低", "内容·参考文献时效",
                 "近 5 年文献占比仅 %.0f%%，规范要求\"以近 5 年为主\""
                 % (100.0 * n_ref_recent / n_ref_dated))

    # ================================================================ 2. 页面设置
    w("## 二、【页面设置】")
    w()
    sec = doc.sections[0]


    def cm(v):
        return "—" if v is None else "%.2f cm" % v.cm


    WORD_DEFAULT = (2.54, 2.54, 3.17, 3.17)  # 上下 / 左右，Word 空白文档默认
    actual = (
        sec.top_margin.cm if sec.top_margin else None,
        sec.bottom_margin.cm if sec.bottom_margin else None,
        sec.left_margin.cm if sec.left_margin else None,
        sec.right_margin.cm if sec.right_margin else None,
    )
    w("| 边距 | 实测 | Word 默认 |")
    w("|:--|--:|--:|")
    w("| 上 | %s | 2.54 cm |" % cm(sec.top_margin))
    w("| 下 | %s | 2.54 cm |" % cm(sec.bottom_margin))
    w("| 左 | %s | 3.17 cm |" % cm(sec.left_margin))
    w("| 右 | %s | 3.17 cm |" % cm(sec.right_margin))
    w()
    is_default = all(
        a is not None and abs(a - d) < 0.02 for a, d in zip(actual, WORD_DEFAULT)
    )
    if is_default:
        w("> ℹ️ 四项页边距**与 Word 默认值一致**。**这不代表有问题** —— 南京大学《附件4》模板")
        w(">   的页边距正好就是 上下 2.54 / 左右 3.17。请拿学校下发的模板文件逐项比对，")
        w(">   不要仅凭“与默认值相同”就判定没套模板。")
    else:
        w("> ⚠️ 页边距**以学校模板为准**，本表只给实测值与 Word 默认值供比对，不做合规判定。")
    w()

    # 行距
    ls = collections.Counter()
    for p in paras:
        if not p.text.strip():
            continue
        if is_heading(p):
            continue
        v = p.paragraph_format.line_spacing
        if v is None:
            ls["未显式设置（继承样式）"] += 1
        elif isinstance(v, float):
            ls["%.2f 倍行距" % v] += 1
        else:
            try:
                ls["固定值 %.1f pt" % v.pt] += 1
            except Exception:
                ls["其他"] += 1
    w("**正文行距分布（前 6 类）**：%s" % ("；".join("%s×%d" % (k, v) for k, v in ls.most_common(6)) or "无"))
    w()
    w("> 行距同样以学校模板为准（常见 1.5 倍或固定值 20pt）；若大量显示\"未显式设置\"，说明由样式统一控制，属正常做法。")
    w()

    # ================================================================ 3. 编号体系
    w("## 三、【编号体系】")
    w()
    w("### 3.1 章节编号体系")
    w()

    pat_chap = re.compile(r"^第\s*[0-9一二三四五六七八九十]+\s*章")
    pat_cn_enum = re.compile(r"^[一二三四五六七八九十]+\s*[、\.]")
    pat_cn_paren = re.compile(r"^（[一二三四五六七八九十]+）")
    pat_num3 = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+")
    pat_num2 = re.compile(r"^[0-9]+\.[0-9]+(?!\.)")
    pat_num1 = re.compile(r"^[0-9]+(?![\.0-9])")

    head_count = collections.Counter()
    head_samples = collections.defaultdict(list)
    for p in paras:
        t = p.text.strip()
        if not t or not is_heading(p):
            continue
        kind = "其他/未识别"
        if pat_chap.match(t):
            kind = "第X章"
        elif pat_num3.match(t):
            kind = "X.Y.Z"
        elif pat_num2.match(t):
            kind = "X.Y"
        elif pat_num1.match(t):
            kind = "X"
        elif pat_cn_paren.match(t):
            kind = "（一）"
        elif pat_cn_enum.match(t):
            kind = "一、"
        head_count[kind] += 1
        if len(head_samples[kind]) < 3:
            head_samples[kind].append("`%s`" % t[:40])

    w("| 编号形态 | 命中数 | 样例 |")
    w("|:--|--:|:--|")
    for k, c in head_count.most_common():
        w("| %s | %d | %s |" % (k, c, "<br>".join(head_samples[k])))
    w()

    has_cn = head_count["一、"] + head_count["（一）"]
    has_num = head_count["第X章"] + head_count["X"] + head_count["X.Y"] + head_count["X.Y.Z"]
    if has_cn and has_num:
        w("> ❌ 命中**两套体系混用**：中文序数 %d 处 + 阿拉伯数字 %d 处。" % (has_cn, has_num))
        w(">   学位论文国标（GB/T 7713.1）用 `1 / 1.1 / 1.1.1`；`一、／（一）／1.` 是公文序数（GB/T 9704），两者不可混用。")
        flag("高", "编号体系·章节编号", "中文序数与阿拉伯数字两套体系混用（中文 %d / 数字 %d）" % (has_cn, has_num))
    elif has_num:
        w("> ✅ 统一使用阿拉伯数字连续编号（第X章 / X.Y / X.Y.Z），无公文序数混用。")
    elif has_cn:
        w("> ⚠️ 使用中文章节序数体系 —— 若学校模板未如此规定，应按 GB/T 7713.1 改为阿拉伯数字。")
        flag("中", "编号体系·章节编号", "使用中文章节序数体系，需与学校模板核对")
    w()

    w("### 3.2 不编号部分")
    w()
    for kw in ["摘要", "Abstract", "目录", "参考文献", "致谢", "附录"]:
        hit = []
        for p in paras:
            t = p.text.strip()
            if norm(t).startswith(norm(kw)) and is_heading(p):
                hit.append((t, p.style.name or ""))
        if hit:
            w("- `%s`：作为标题出现 %d 次，样式 %s，编号情况：%s" % (
                kw, len(hit), "、".join(sorted({s for _, s in hit})),
                "带序号 ⚠️" if re.match(r"^[0-9第]", hit[0][0]) else "不带序号 ✅"))
        else:
            w("- `%s`：未识别为标题（可能是普通段落，或样式未用标题）" % kw)
    w()

    w("### 3.3 图表编号")
    w()
    cap_pat = re.compile(r"^(图|表)\s*([0-9]+)\s*([\-\.·])\s*([0-9]+)")
    caps = {"图": [], "表": []}
    sep_count = collections.Counter()
    for p in paras:
        t = p.text.strip()
        m = cap_pat.match(t)
        if m:
            kind, chap, sep, seq = m.groups()
            caps[kind].append((int(chap), int(seq), sep, t[:40]))
            sep_count[kind + ("连字符" if sep == "-" else "点号")] += 1

    w("| 题注 | 连字符式（图3-1） | 点号式（图3.1） |")
    w("|:--|--:|--:|")
    for kind in ["图", "表"]:
        w("| %s | %d | %d |" % (kind, sep_count.get(kind + "连字符", 0), sep_count.get(kind + "点号", 0)))
    w()
    for kind in ["图", "表"]:
        items = sorted(caps[kind])
        if not items:
            w("- **%s**：未识别到题注（题注可能写在文本框、或未用\"图X.Y\"格式）" % kind)
            flag("中", "编号体系·%s题注" % kind, "未识别到 %s题注，需人工确认编号格式" % kind)
            continue
        seps = sorted({x[2] for x in items})
        chaps = sorted({x[0] for x in items})
        w("- **%s**：%d 条题注，分布第 %s 章，分隔符 %s" % (
            kind, len(items), "、".join(str(c) for c in chaps), "、".join(seps)))
        if len(seps) > 1:
            w("  - ❌ **全文分隔符不统一**（同时出现 %s）" % "、".join(seps))
            flag("高", "编号体系·%s编号" % kind, "%s题注分隔符全文不统一：%s" % (kind, "、".join(seps)))
        bychap = collections.defaultdict(list)
        for c, s, sep, t in items:
            bychap[c].append(s)
        problems = []
        for c, seqs in sorted(bychap.items()):
            seqs = sorted(seqs)
            if seqs != list(range(1, len(seqs) + 1)):
                dup = [x for x, n in collections.Counter(seqs).items() if n > 1]
                problems.append("第%d章：%s%s" % (c, seqs, "（重号 %s）" % dup if dup else "（跳号）"))
        if problems:
            w("  - ❌ 分章连续性异常：%s" % "；".join(problems))
            flag("高", "编号体系·%s编号" % kind, "%s题注分章编号异常：%s" % (kind, "；".join(problems)))
        else:
            w("  - ✅ 各章内部均从 1 起连续，无跳号、无重号")
    w()
    w("> 注：图表编号与公式编号**可分属两套体系**（图表点号、公式连字符均在国标允许范围内），")
    w(">   但**各自内部必须全文统一**，且须与目录/图表目录一致。附录若用 `附录A-1` 字母式，不构成体系混用。")
    w()

    # ================================================================ 4. 公式
    w("## 四、【公式】")
    w()
    w("### 4.1 可编辑性")
    w()
    w("| 项 | 实测 | 判定 |")
    w("|:--|--:|:--:|")
    w("| OMML 公式对象 `<m:oMath>` | %d | %s |" % (n_omath, "✅ 原生可编辑" if n_omath else "❌ 未发现"))
    w("| 独立公式段 `<m:oMathPara>` | %d | — |" % n_omathpara)
    w("| 内嵌图片 `<w:drawing>`（含插图与可能的公式截图） | %d | — |" % n_drawing)
    w("| media 目录文件数 | %d | — |" % len(media))
    w()
    if n_omath:
        w("> ✅ 存在 %d 个 OMML 公式对象 —— 公式是 Word 原生可编辑对象，不是截图。这是关键项。" % n_omath)
    else:
        w("> ❌ 未发现任何 OMML 对象。若正文里有公式，说明公式被做成了**截图或纯文本**，不可编辑、也不参与编号。")
        flag("高", "公式·可编辑性", "未发现 OMML 公式对象，公式可能是截图或纯文本")

    # 疑似公式截图：图片段落上下文中出现"式/公式"字样
    suspect = []
    for i, p in enumerate(paras):
        if p._p.findall(".//" + NS_W + "drawing") or p._p.findall(".//" + NS_W + "pict"):
            ctx = "".join(x.text for x in paras[max(0, i - 1):i + 2]).strip()
            if re.search(r"式\s*[（(]|公式|=[^=]{0,20}[（(]\s*[0-9]", ctx):
                suspect.append(ctx[:70])
    w("### 4.2 疑似公式截图（图片紧邻\"式/公式\"字样）")
    w()
    if suspect:
        w("> ⚠️ 检出 %d 处，**需人工确认是否把公式做成了截图**：" % len(suspect))
        for s in suspect[:5]:
            w(">   - %s" % s)
        flag("中", "公式·截图嫌疑", "有 %d 处图片紧邻\"式/公式\"字样，需人工确认" % len(suspect))
    else:
        w("> ✅ 未发现图片紧邻\"式/公式\"字样的可疑组合。")
    w()

    # 公式编号：连字符必为编号；点号需上下文佐证，避免把括号内小数误判为编号
    w("### 4.3 公式编号")
    w()
    eq_pat = re.compile(r"[（(]\s*([0-9]{1,2})\s*([\-\u2013\.])\s*([0-9]{1,2})\s*[）)]")

    omath_para_idx = set()
    for i, p in enumerate(paras):
        if p._p.findall(".//" + NS_M + "oMath") or p._p.findall(".//" + NS_M + "oMathPara"):
            omath_para_idx.add(i)


    def collect_eq_idx():
        """返回 [(kind, sep, chap, seq, ctx, where)]"""
        out = []
        for i, p in enumerate(paras):
            txt = p.text
            for m in eq_pat.finditer(txt):
                a, sep, b = m.groups()
                # 前一个字符是数字/字母 → 属于"文献卷期"这类，如 11(1-3): 229-
                if m.start() > 0 and re.match(r"[0-9A-Za-z]", txt[m.start() - 1]):
                    continue
                s, e = max(0, m.start() - 24), min(len(txt), m.end() + 6)
                has_omath = i in omath_para_idx
                near = txt[max(0, m.start() - 20):m.start()]
                at_end = txt[m.end():].strip() in ("", "。", "，", ",")
                verified = (sep == "-") or has_omath or bool(re.search(r"式|公式", near)) or at_end
                out.append((sep, a, b, txt[s:e].replace("\n", " "), "para#%d" % i, verified))
        for ti, tb in enumerate(tables):
            for row in tb.rows:
                for c in row.cells:
                    for m in eq_pat.finditer(c.text):
                        if m.start() > 0 and re.match(r"[0-9A-Za-z]", c.text[m.start() - 1]):
                            continue
                        a, sep, b = m.groups()
                        s, e = max(0, m.start() - 24), min(len(c.text), m.end() + 6)
                        out.append((sep, a, b, c.text[s:e], "table#%d" % ti, sep == "-"))
        return out


    eqrows = collect_eq_idx()
    real_eq = [r for r in eqrows if r[5]]
    fake_eq = [r for r in eqrows if not r[5]]
    w("| 候选 | 条数 | 说明 |")
    w("|:--|--:|:--|")
    w("| 判定为**公式编号** | %d | 连字符式 (2-1)；或点号式但位于含公式的段落 / 紧邻\"式\"字 / 段末 |" % len(real_eq))
    w("| 判为**非编号**（括号内小数） | %d | 如 `（5.00）`，已排除，不计入编号一致性检查 |" % len(fake_eq))
    w()
    w("> 排除规则：① 括号内为 `d.d` 且不含公式上下文（多为评分小数）；")
    w("> ② 左括号前紧邻数字/字母（如参考文献卷期 `11(1-3)`）。")
    w("> 同一编号出现两次属正常 —— 正文引用\"公式 (2-6)\"与公式自身编号 `(2-6)` 都会命中。")
    w()
    if real_eq:
        seps = collections.Counter(r[0] for r in real_eq)
        w("- 真编号采用的分隔符：%s" % "、".join("%s×%d" % (k, v) for k, v in seps.most_common()))
        if len(seps) > 1:
            w("  - ❌ **公式编号分隔符不统一**，建议全文统一（括号内、右端对齐）")
            flag("中", "公式·编号", "公式编号分隔符不统一：%s" % "、".join(seps))
        else:
            w("  - ✅ 分隔符统一")
        w()
        w("| 编号 | 出处 | 上下文 |")
        w("|:--|:--|:--|")
        for r in real_eq[:25]:
            w("| `%s%s%s` | %s | …%s… |" % (r[1], r[0], r[2], r[4], r[3]))
        w()
    if fake_eq:
        w("<details><summary>被排除的 %d 条候选（点此展开核对，确认确为小数而非编号）</summary>" % len(fake_eq))
        w()
        for r in fake_eq[:20]:
            w("- `（%s%s%s）` ← %s：…%s…" % (r[1], r[0], r[2], r[4], r[3]))
        w()
        w("</details>")
        w()

    # 公式段落是否居中
    if omath_para_idx:
        align = collections.Counter()
        for i in sorted(omath_para_idx):
            a = paras[i].alignment
            align[str(a) if a is not None else "未显式设置"] += 1
        w("- 含公式的段落共 %d 个，对齐方式分布：%s" % (
            len(omath_para_idx), "；".join("%s×%d" % (k, v) for k, v in align.most_common(5))))
        w("  - 注：「公式另行起、居中」属人工判定项，此处仅提供客观分布。")
        w()

    # LaTeX 残留
    latex_tokens = ["\\frac", "\\sum", "\\times", "\\begin{", "$$", "^{", "_{", "\\alpha", "\\beta"]
    latex_found = collections.Counter()
    for p in paras:
        for tok in latex_tokens:
            if tok in p.text:
                latex_found[tok] += 1
    w("### 4.4 LaTeX 源码残留")
    w()
    if latex_found:
        w("> ❌ 正文出现疑似未渲染的公式源码：%s" % "，".join("%s×%d" % (k, v) for k, v in latex_found.items()))
        flag("高", "公式·LaTeX残留", "正文有未渲染的公式源码：%s" % "，".join(latex_found))
    else:
        w("> ✅ 正文未发现 LaTeX 源码残留。")
    w()

    # ================================================================ 5. 表格（三线表）
    w("## 五、【表格】三线表判定（样式级 + 直接格式）")
    w()

    # 解析 styles.xml：styleId -> 有效边框（含 basedOn 递归）
    style_borders = {}
    style_names = {}
    style_based = {}
    if styles_xml:
        # 注意：w:type 在【开标签】里，不在标签内容里 —— 必须把属性段单独捕获，
        # 否则会误判为"没有表格样式"，进而漏掉样式级边框（曾据此得出"全无竖线"的假阴性）。
        style_re = re.compile(r"<w:style\b([^>]*)>(.*?)</w:style>", re.S)
        for attrs, seg in style_re.findall(styles_xml):
            sid_m = re.search(r'w:styleId="([^"]+)"', attrs)
            if not sid_m:
                continue
            if 'w:type="table"' not in attrs:
                continue
            sid = sid_m.group(1)
            nm = re.search(r"<w:name\s+w:val=\"([^\"]+)\"", seg)
            bo = re.search(r"<w:basedOn\s+w:val=\"([^\"]+)\"", seg)
            style_names[sid] = nm.group(1) if nm else sid
            style_based[sid] = bo.group(1) if bo else None
            b = {}
            for tb in re.finditer(r"<w:tblBorders\b[^>]*>(.*?)</w:tblBorders>", seg, re.S):
                for tag in ("left", "right", "insideV", "insideH", "top", "bottom"):
                    e = re.search(r"<w:%s\b[^>]*w:val=\"([^\"]+)\"" % tag, tb.group(1))
                    if e:
                        b[tag] = e.group(1)
            style_borders[sid] = b


    def effective_borders(sid, _seen=None):
        """递归合并 basedOn 链上的边框，子样式覆盖父样式。"""
        _seen = _seen or set()
        if not sid or sid in _seen or sid not in style_borders:
            return {}
        _seen.add(sid)
        base = effective_borders(style_based.get(sid), _seen)
        merged = dict(base)
        merged.update(style_borders.get(sid, {}))
        return merged


    def is_line(val):
        return val is not None and val not in ("none", "nil")


    tbl_style_count = collections.Counter()
    grid_tables = []          # 含竖线 = 非三线表
    for idx, t in enumerate(tables, 1):
        try:
            sname = t.style.name
            sid = t.style.style_id
        except Exception:
            sname, sid = "(无法解析)", None
        tbl_style_count[sname] += 1

        eff = effective_borders(sid)
        if not eff and "grid" in (sname or "").lower():
            # 兜底启发式：样式取名含 Grid（如 Table Grid）者必为全框线。
            # 仅在样式定义解析不到时启用，避免误判。
            eff = {"left": "single", "right": "single", "insideV": "single"}
        direct = {}
        tblPr = t._tbl.tblPr
        if tblPr is not None:
            for tb in tblPr.findall(NS_W + "tblBorders"):
                for tag in ("left", "right", "insideV"):
                    e = tb.find(NS_W + tag)
                    if e is not None:
                        direct[tag] = e.get(NS_W + "val") or "single"

        reasons = []
        for tag in ("left", "right", "insideV"):
            val = direct.get(tag) if tag in direct else eff.get(tag)
            if is_line(val):
                src = "直接格式" if tag in direct else "样式"
                reasons.append("%s=%s(%s)" % (tag, val, src))
        if reasons:
            grid_tables.append((idx, sname, "; ".join(reasons)))

    w("| 表格样式 | 数量 |")
    w("|:--|--:|")
    for k, v in tbl_style_count.most_common():
        w("| %s | %d |" % (k, v))
    w()
    if grid_tables:
        w("### 判定含竖线（非三线表）的表：**%d** 张" % len(grid_tables))
        w()
        w("| 表序号 | 样式 | 竖线来源 |")
        w("|--:|:--|:--|")
        for idx, sname, why in grid_tables:
            w("| %d | %s | %s |" % (idx, sname, why))
        w()
        flag("中", "表格·三线表",
             "%d 张表存在竖线（非三线表），已含样式级判定" % len(grid_tables))
    else:
        w("> ✅ 全部 %d 张表均无竖线（左/右/内竖线均为无，样式级与直接格式双向核对通过）。" % len(tables))
    w()
    w("> 判定方法：先取表格样式的边框（含 basedOn 继承链），再看表格自身的直接边框；")
    w("> **直接格式优先于样式**。只查直接格式会漏掉套用 `Table Grid`（样式自带全框线）的表 —— 这是常见误判来源。")
    w()

    # 字体抽样
    fonts = collections.Counter()
    for p in paras[:800]:
        for r in p.runs:
            if r.font.name:
                fonts[r.font.name] += 1
    w("### 附：正文字体抽样（前 6）")
    w()
    w("> %s" % ("；".join("%s(%d)" % (k, v) for k, v in fonts.most_common(6)) or "基本未显式设置，由样式统一控制（属正常做法）"))
    w()
    w("> 📌 本项**只报抽样事实、不判对错** —— 字体字号以**你学校**下发的规范为准。")
    w("> 本包内置口径来自南京大学 MEM，仅作样例；填一页学校要求见 `references/学校格式规范采集单.md`。")
    w()

    # ================================================================ 6. 汇总
    w("## 六、问题清单汇总")
    w()
    if findings:
        order = {"高": 0, "中": 1, "低": 2}
        findings.sort(key=lambda x: order.get(x[0], 9))
        w("| 严重度 | 检查项 | 说明 |")
        w("|:--:|:--|:--|")
        for lv, item, msg in findings:
            mark = {"高": "🔴 高", "中": "🟠 中", "低": "🟡 低"}.get(lv, lv)
            w("| %s | %s | %s |" % (mark, item, msg))
    else:
        w("> ✅ 本次机械核查未发现问题。")
    w()
    w("---")
    w()
    w("**需人工确认的项**（脚本无法判定）：")
    w()
    w("- [ ] 封面是否为学校模板版式（要素齐备 ≠ 版式合规）")
    w("- [ ] 变量符号是否斜体（pH 例外）")
    w("- [ ] 页边距 / 行距 是否符合**本校**模板数值")
    w("- [ ] 前置部分与正文的页码分节是否符合要求（封面/摘要不编或罗马数字）")
    w("- [ ] 公式是否另行起、居中，编号是否右端对齐")
    w()
    w("> 报告由 `check_format.py` 生成，规则对应 `stages/09-格式审查.md`。机械核查不能替代人工终审。")

    io.open(OUT, "w", encoding="utf-8").write("\n".join(lines))
    n_high = sum(1 for f in findings if f[0] == "高")
    n_mid = sum(1 for f in findings if f[0] == "中")
    n_low = sum(1 for f in findings if f[0] == "低")
    print("格式检查报告已生成：%s" % OUT)
    print("发现问题 %d 项（高 %d / 中 %d）" % (len(findings), n_high, n_mid))
    # 退出码与同目录的 check_consistency.py / assumption_checks.py 保持一致：
    # 0 = 无高优先级问题，1 = 有高优先级问题，2 = 运行错误。
    # 卡 24 的自动化流程靠退出码判断"是否需要回修"，缺了它整条链路形同虚设。
    return 1 if n_high else 0


if __name__ == '__main__':
    sys.exit(main())
