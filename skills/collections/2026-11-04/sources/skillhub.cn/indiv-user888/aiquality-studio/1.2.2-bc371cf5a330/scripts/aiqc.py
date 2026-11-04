# -*- coding: utf-8 -*-
"""aiqc.py —— AI 交付前全自动自检闸门

为什么需要它：AI 生成的交付物（报告、邮件、PPT 大纲、数据表、方案）最常见的翻车点，
恰恰是**机械可判、但没人会去查**的那些——占位符忘了替换、同一指标两个数、
手机号忘了脱敏、代码围栏不配对、绝对化承诺写了。这些不需要大模型来看，
正则就能抓，且抓了就能改。

命令：
    scan     单文件自检（自动识别交付物类型 → 启用对应检查器）
    gate     批量闸门：扫整个目录/文件列表，有 ERROR 则退出码非 0
    profile  查看某类型启用了哪些检查器
    rules    列出全部规则
    compare  两份文档交叉核对（数字、结论是否一致）——用于「初稿 vs 终稿」

十五个检查器：
    C01 占位符残留   C02 AI 口头禅   C03 数字自相矛盾  C04 敏感信息
    C05 时间线矛盾   C06 结构损坏    C07 单位混用      C08 过度承诺
    C09 空话密度     C10 交付要素缺失 C11 引用与文献表对应 C12 引用图片缺失
    C13 表格合计纵向求和不符          C14 含税/不含税口径混用  C15 英文拼写

支持 .docx / .xlsx / .pptx：用 zipfile + re 从 OOXML 里抠纯文本再检（不装任何依赖）。

依赖：纯 Python 标准库，零第三方依赖，不联网。
"""
import argparse
import html
import json
import os
import re
import sys
import zipfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
RULES = os.path.join(os.path.dirname(HERE), "data", "rules.json")

# 可检文件扩展名（含 Office 三件套）
SCAN_EXTS = (".md", ".txt", ".csv", ".json", ".rst", ".log", ".py", ".js",
             ".ts", ".html", ".htm", ".yaml", ".yml", ".docx", ".xlsx", ".pptx")

# 交付物类型识别规则
TYPE_RULES = [
    ("mail",     re.compile(r"(?mi)^(主题|Subject|收件人|To|致)\s*[:：]")),
    # 招投标文件与财务报告必须排在 contract / report 前面：
    # 招标文件里满是「甲方/乙方/违约责任」，会被 contract 抢走；
    # 财务报告里有「一、二、三」和「结论」，会被 report 抢走
    ("tender",   re.compile(r"(招标文件|投标文件|投标函|投标书|标书|评标办法|"
                            r"开标记录|中标通知书|资格预审|响应文件|应标)")),
    ("finance",  re.compile(r"(资产负债表|利润表|现金流量表|财务报表|财务分析|"
                            r"审计报告|财务报表附注|所有者权益变动表)")),
    ("contract", re.compile(r"(甲方|乙方|买方|卖方|合同编号|第\s*\d+\s*条|违约责任|不可抗力)")),
    # PPT 必须排在 code 前面：PPT 大纲里常有代码块围栏，先判 code 会把 PPT 误认成代码，
    # 导致只在 report/mail 生效的过度承诺等检查器被跳过
    ("ppt",      re.compile(r"(幻灯片|第\s*\d+\s*页|放映|PPT|pptx?)", re.I)),
    # CSV / TSV 数据表：表头里同时出现「序号/编号」与「数量/金额/合计/占比」，
    # 竖线或逗号分隔都要认，否则 CSV 会被误判成 report 并要求"编制单位"
    ("data",     re.compile(r"(?mi)^[^,\n]{0,12}(序号|编号|name|id)[,|][^\n]*"
                            r"(数量|金额|合计|占比|单位|单价|qty|amount)[:,|]", re.I)),
    ("code",     re.compile(r"(def\s+\w+\s*\(|import\s+\w+|function\s+\w+\s*\(|#include|class\s+\w+\s*[(:])")),
    ("report",   re.compile(r"(摘要|引言|结论|建议|目录|概述|背景|正文|一、|二、|三、)")),
]

# Office 文件扩展名 → 兜底交付物类型
EXT_TYPE_HINT = {".docx": "report", ".xlsx": "data", ".pptx": "ppt"}


def _unescape(s):
    return (s.replace("&lt;", "<").replace("&gt;", ">")
             .replace("&quot;", '"').replace("&apos;", "'")
             .replace("&amp;", "&"))


def _docx_text(path):
    """从 .docx 抠纯文本：word/document.xml 里的 <w:t> 节点，段落换行保留。"""
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    parts = re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", xml, re.S)
    return _unescape("".join(parts))


def _xlsx_text(path):
    """从 .xlsx 抠纯文本：共享字符串表 + 各 sheet 的单元格值，按行拼接。"""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            sx = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
            for si in re.findall(r"<si>(.*?)</si>", sx, re.S):
                txt = "".join(re.findall(r"<t(?:\s[^>]*)?>(.*?)</t>", si, re.S))
                shared.append(_unescape(txt))
        rows = []
        sheets = sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
        for sh in sheets:
            sx = z.read(sh).decode("utf-8", "replace")
            for row in re.findall(r"<row[^>]*>(.*?)</row>", sx, re.S):
                cells = []
                for c in re.finditer(r"<c\b([^>]*)>(.*?)</c>|<c\b([^>]*)/>", row, re.S):
                    attrs = c.group(1) if c.group(1) is not None else (c.group(3) or "")
                    body = c.group(2) or ""
                    typ = (re.search(r't="([^"]+)"', attrs) or [None, "n"])[1]
                    if typ == "s":
                        m = re.search(r"<v>(.*?)</v>", body, re.S)
                        idx = int(m.group(1)) if m and m.group(1).isdigit() else -1
                        cells.append(shared[idx] if 0 <= idx < len(shared) else "")
                    elif typ == "inlineStr":
                        cells.append(_unescape("".join(
                            re.findall(r"<t(?:\s[^>]*)?>(.*?)</t>", body, re.S))))
                    else:
                        m = re.search(r"<v>(.*?)</v>", body, re.S)
                        cells.append(_unescape(m.group(1)) if m else "")
                if any(c.strip() for c in cells):
                    rows.append("\t".join(cells))
    return "\n".join(rows)


def _pptx_text(path):
    """从 .pptx 抠纯文本：每页 <a:t> 文本，页间加分隔并标注页码。"""
    with zipfile.ZipFile(path) as z:
        slides = sorted((n for n in z.namelist()
                         if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                        key=lambda n: int(re.search(r"slide(\d+)\.xml$", n).group(1)))
        out = []
        for i, s in enumerate(slides, 1):
            xml = z.read(s).decode("utf-8", "replace")
            txt = _unescape("".join(
                re.findall(r"<a:t>(.*?)</a:t>", xml, re.S)))
            if txt.strip():
                out.append(f"第 {i} 页\n{txt}")
    return "\n\n".join(out)


def read_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".docx", ".xlsx", ".pptx"):
        try:
            fn = {".docx": _docx_text, ".xlsx": _xlsx_text, ".pptx": _pptx_text}[ext]
            return fn(path)
        except Exception as e:  # noqa: BLE001
            return f"[无法解析的二进制文件：{os.path.basename(path)}，原因 {e}]"
    for enc in ("utf-8-sig", "utf-8", "gbk", "gb18030", "utf-16", "latin-1"):
        try:
            with open(path, encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, LookupError):
            continue
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def guess_type(text, path=None):
    for t, pat in TYPE_RULES:
        if pat.search(text):
            return t
    if path:
        hint = EXT_TYPE_HINT.get(os.path.splitext(path)[1].lower())
        if hint:
            return hint
    return "report"


def load_rules():
    with open(RULES, encoding="utf-8") as f:
        return json.load(f)


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def snippet(text, pos, span=28):
    s = max(0, pos - span)
    t = min(len(text), pos + span)
    return text[s:t].replace("\n", " ").strip()


# ------------------------------------------------------------------ 各检查器

def c01_placeholder(text, ck, cfg, hits, ctx=None):
    for p in ck["patterns"]:
        for m in re.finditer(p["re"], text):
            hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                             line=line_of(text, m.start()),
                             found=m.group(0)[:40], hint=p["hint"], flag=p["flag"]))


def c02_aitics(text, ck, cfg, hits, ctx=None):
    for p in ck["patterns"]:
        for m in re.finditer(p["re"], text, re.M):
            hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                             line=line_of(text, m.start()),
                             found=m.group(0)[:40], hint=p["hint"], flag=p["flag"]))


def c03_numbers(text, ck, cfg, hits, ctx=None):
    """同一量纲出现多个数值 → 提示核对。

    关键点：**必须按量级归一后再比**。否则「2100 万千瓦时」和「31.2 亿千瓦时」
    会被当成同量纲的两个值报出来，纯噪音。归一后仍不同才是真候选。
    """
    for g in ck.get("groups", []):
        units = g.get("units") or {}
        if not units:
            continue
        # 长单位优先匹配（"万千瓦时" 必须排在 "千瓦时" 前面）
        ordered = sorted(units, key=len, reverse=True)
        pat = (r"(\d+(?:\.\d+)?)\s*(" + "|".join(re.escape(u) for u in ordered) + r")")
        found = {}          # 归一后的值 -> [(行号, 原文片段)]
        for m in re.finditer(pat, text):
            try:
                num = float(m.group(1))
            except ValueError:
                continue
            factor = units[m.group(2)]
            key = round(num * factor, 6)
            found.setdefault(key, []).append(
                (line_of(text, m.start()), m.group(0).strip(), m.group(2)))
        if len(found) > 1:
            items = sorted(found.items(), key=lambda kv: -kv[0])
            listed = "；".join(f"{snip}（第 {ln} 行）" for _, hits_ in items[:4]
                               for ln, snip, _ in hits_)
            lines = sorted({ln for hits_ in found.values() for ln, _, _ in hits_})
            hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                             line=lines[0],
                             found=f"{g['name']}：{len(found)} 个不同值 → {listed}",
                             hint=f"「{g['name']}」归一后有 {len(found)} 个值，出现在第 "
                                  f"{', '.join(map(str, lines[:6]))} 行。同一口径即为矛盾，必须改；"
                                  f"不同口径（总/分项、计划/设计）请在文中显式写清",
                             flag="#"))


def mask(val):
    """脱敏显示：保留首尾各 2 位，中间打码；路径只保留盘符/首层目录。"""
    if re.match(r"^[A-Za-z]:[\\/]", val) or val.startswith("/home/") or val.startswith("/Users/"):
        parts = re.split(r"[\\/]", val)
        return (parts[0] + "\\" + parts[1] + "\\***") if len(parts) > 2 else "****"
    if len(val) <= 4:
        return "****"
    return val[:2] + "*" * (len(val) - 4) + val[-2:]


def c04_sensitive(text, ck, cfg, hits, ctx=None):
    for p in ck["patterns"]:
        for m in re.finditer(p["re"], text):
            hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                             line=line_of(text, m.start()), found=mask(m.group(0)),
                             hint=p["hint"] + f"（第 {line_of(text, m.start())} 行）", flag=p["flag"]))


def c05_timeline(text, ck, cfg, hits, now=None, ctx=None):
    now = now or datetime.now()
    for p in ck["patterns"]:
        for m in re.finditer(p["re"], text):
            g = m.groups()
            y = int(g[0]) if g and g[0] and g[0].isdigit() else 0
            if y and y > now.year + 2:
                hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                                 line=line_of(text, m.start()), found=m.group(0),
                                 hint=f"年份 {y} 超出合理范围（当前 {now.year} 年）", flag="D"))
            else:
                hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                                 line=line_of(text, m.start()), found=m.group(0)[:40],
                                 hint=p["hint"], flag=p["flag"]))


def c06_structure(text, ck, cfg, hits, ctx=None):
    lines = text.split("\n")
    fence = sum(1 for l in lines if re.match(r"^\s*(```|~~~)", l))
    if fence % 2:
        hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"], line=0,
                         found=f"代码围栏 {fence} 个（奇数）",
                         hint="代码块 ``` 没有闭合，渲染会乱", flag="#"))
    prev = 0
    for i, l in enumerate(lines, 1):
        m = re.match(r"^(#{1,6})\s+\S", l)
        if not m:
            continue
        lv = len(m.group(1))
        if prev and lv > prev + 1:
            hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"], line=i,
                             found=f"H{prev} → H{lv} 跳级",
                             hint=f"标题从 H{prev} 直接跳到 H{lv}，应补中间级", flag="#"))
        prev = lv
    # 表格列数一致性（连续块内）
    block = []
    for i, l in enumerate(lines + [""], 1):
        if re.match(r"^\s*\|.*\|\s*$", l):
            block.append((i, l.count("|")))
        else:
            if len(block) >= 2:
                counts = {c for _, c in block}
                if len(counts) > 1:
                    hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                                     line=block[0][0],
                                     found=f"第 {block[0][0]}–{block[-1][0]} 行列数 {sorted(counts)}",
                                     hint="同一表格各行竖线数不一致（漏了单元格）", flag="#"))
            block = []


def c07_units(text, ck, cfg, hits, ctx=None):
    fams = ck.get("unit_family", {})
    for fname, fam in fams.items():
        used = {}
        for u in fam["members"]:
            n = len(re.findall(r"(?<![\w])" + re.escape(u) + r"(?![\w])", text))
            if n:
                used[u] = n
        if len(used) > 1:
            listed = "、".join(f"{k}×{v}" for k, v in used.items())
            hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"], line=0,
                             found=f"{fname}：{listed}",
                             hint=f"同一量纲出现 {len(used)} 种写法。{fam['note']}", flag="U"))


def c08_overpromise(text, ck, cfg, hits, ctx=None):
    for p in ck["patterns"]:
        for m in re.finditer(p["re"], text):
            hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                             line=line_of(text, m.start()), found=m.group(0)[:40],
                             hint=p["hint"], flag=p["flag"]))


def c09_emptyratio(text, ck, cfg, hits, ctx=None):
    """按段统计：既没有数字/日期/机构，也没有动作动词的段落视为空话段。"""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 40]
    if len(paras) < 3:
        return
    empty = []
    for i, p in enumerate(paras):
        has_fact = re.search(r"\d", p) or re.search(r"\d{4}\s*年", p) or re.search(r"[A-Za-z一-鿿]{2,12}(公司|局|部|委|集团|部|院)", p)
        has_act = re.search(r"(提出|明确|要求|完成|实现|达到|签订|启动|部署|整改|落实|推进|签订|投入)", p)
        if not has_fact and not has_act:
            empty.append(i + 1)
    ratio = len(empty) / len(paras)
    if ratio > 0.35:
        hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"], line=0,
                         found=f"{len(empty)}/{len(paras)} 段无事实与动作（{ratio*100:.0f}%）",
                         hint=f"空话密度 {ratio*100:.0f}% 偏高（>35%），建议每段至少一个数字或一个具体动作",
                         flag="空"))


def c10_elements(text, ck, cfg, hits, ctx=None):
    # 用 scan 已确定的类型，避免与报告头显示的类型不一致
    t = (ctx or {}).get("type") or guess_type(text)
    elems = list((cfg.get("elements") or {}).get(t, []))
    if not elems:
        return          # 该类型不要求落款要素（数据表、代码等）
    missing = []
    for e in elems:
        ok = {
            "日期": re.search(r"\d{4}\s*年\s*\d{1,2}\s*月(\s*\d{1,2}\s*日)?|\d{4}-\d{2}-\d{2}", text),
            "单位": re.search(r"[一-鿿]{2,12}(公司|集团|局|部|院|中心|事业部)", text),
            "编制": re.search(r"编制|起草|撰写|拟稿", text),
            "主题": re.match(r"(?mi)^(主题|Subject)\s*[:：]", text),
            "收件人": re.search(r"(?mi)^(收件人|To|致)\s*[:：]\s*\S", text),
        }.get(e)
        if not ok:
            missing.append(e)
    if missing:
        hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"], line=0,
                         found=f"[{t}] 缺 {'、'.join(missing)}",
                         hint=f"{t} 类交付物应包含：{'、'.join(missing)}", flag="缺"))


# ------------------------------------------------------------------ C11 引用与文献表

REF_SECTION = re.compile(r"(?m)^\s{0,3}(?:#{1,6}\s*)?(?:参考文献|参考资料|引用文献|"
                         r"文献目录|References)\s*[:：]?\s*$")
REF_ENTRY = re.compile(r"^\s*(?:\[(\d{1,3})\]|(\d{1,3})[.、)）])\s*\S")
INLINE_CITE = re.compile(r"\[(\d{1,3}(?:\s*[,，-]\s*\d{1,3})*)\]")


def c11_citations(text, ck, cfg, hits, ctx=None):
    """正文的 [n] 引用编号与文末参考文献表必须一一对应。

    AI 生成报告最常见的引用硬伤：正文引了 [7]，文献表里根本没有 [7]；
    或者文献表列了 12 条，正文只引了 [1][2]，剩下 10 条是凑数的。
    """
    m = REF_SECTION.search(text)
    if not m:
        return                       # 没有文献表就无从对照
    body = text[:m.start()]
    tail = text[m.end():]
    listed = set()
    for line in tail.split("\n"):
        if re.match(r"^\s{0,3}#{1,6}\s", line):
            break                   # 下一个标题之后不是文献表了
        em = REF_ENTRY.match(line)
        if em:
            listed.add(int(em.group(1) or em.group(2)))
    if not listed:
        return
    cited = set()
    first_pos = None
    for cm in INLINE_CITE.finditer(body):
        if first_pos is None:
            first_pos = cm.start()
        for part in re.split(r"[,，]", cm.group(1)):
            rng = re.split(r"\s*-\s*", part.strip())
            try:
                a = int(rng[0])
            except (ValueError, IndexError):
                continue
            if len(rng) == 2:
                try:
                    b = int(rng[1])
                except ValueError:
                    continue
                cited.update(range(min(a, b), max(a, b) + 1))
            else:
                cited.add(a)
    if not cited:
        return
    ghost = sorted(cited - listed)
    if ghost:
        hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                         line=line_of(body, first_pos),
                         found="正文引用了文献表中没有的编号 " +
                               "、".join(f"[{n}]" for n in ghost[:6]),
                         hint=f"正文出现引用编号 {', '.join(f'[{n}]' for n in ghost[:6])}，"
                              f"但参考文献表里没有这些条目——引用是凭空编的，"
                              f"必须补真实文献或删掉引用",
                         flag="引"))
    orphan = sorted(listed - cited)
    if orphan:
        valid_cited = len(cited - set(ghost))
        hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"], line=0,
                         found="文献表有 " + str(len(orphan)) + " 条正文从未引用：" +
                               "、".join(f"[{n}]" for n in orphan[:8]),
                         hint=f"参考文献表列出 {len(listed)} 条，正文真正引到的是 "
                              f"{valid_cited} 条。"
                              f"未被引用的条目通常是凑数或遗留，要么在正文引用，要么从表里删掉",
                         flag="引"))


# ------------------------------------------------------------------ C12 图片占位缺失

IMG_MD = re.compile(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)")
IMG_HTML = re.compile(r"""<img[^>]*\ssrc\s*=\s*["']([^"']+)["']""", re.I)


def c12_images(text, ck, cfg, hits, ctx=None):
    """Markdown/HTML 里引用的图片文件必须真实存在。

    只判「文件在不在磁盘上」，不判图里画了什么（那需要 OCR，明确不做）。
    """
    base = (ctx or {}).get("dir")
    if not base:
        return
    refs = [(m.start(), m.group(1)) for m in IMG_MD.finditer(text)]
    refs += [(m.start(), m.group(1)) for m in IMG_HTML.finditer(text)]
    missing = []
    seen = set()
    for pos, src in refs:
        if re.match(r"(?i)^(https?:|data:|//)", src):
            continue                # 外链图片不在本地校验范围
        cands = [os.path.join(base, src),
                 os.path.join(os.path.dirname(HERE), src)]
        if not any(os.path.isfile(c) for c in cands):
            if src in seen:
                continue
            seen.add(src)
            missing.append((pos, src))
    if not missing:
        return
    hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                     line=line_of(text, missing[0][0]),
                     found=f"{len(missing)} 个图片引用找不到文件：" +
                           "、".join(s for _, s in missing[:5]),
                     hint="正文引用了这些图片但磁盘上没有对应文件："
                          + "、".join(s for _, s in missing[:5])
                          + "。补齐图片，或删掉引用——发出去就是一片裂图",
                     flag="图"))


# ------------------------------------------------------------------ C13 表格合计纵向求和


def _num(s):
    s = (s or "").strip().replace(",", "").replace("，", "")
    s = re.sub(r"[¥￥$€£%]", "", s).strip()
    if not s or not re.match(r"^-?\d+(\.\d+)?$", s):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def c13_table_sum(text, ck, cfg, hits, ctx=None):
    """表格「合计」行必须等于各明细行之和（纵向求和）。

    只做加法核对，不判断业务口径；允许 0.5% 的浮点/四舍五入容差。
    """
    lines = text.split("\n")
    blocks = []
    cur = []
    for i, l in enumerate(lines, 1):
        if re.match(r"^\s*\|.*\|\s*$", l):
            cur.append((i, l, "|"))
        else:
            if len(cur) >= 2:
                blocks.append(cur)
            cur = []
    if len(cur) >= 2:
        blocks.append(cur)
    # CSV / TSV 数据表：连续多行同分隔符即视作一张表
    # （Markdown 表、CSV、xlsx 抽取出的 TSV 都走这里）
    for sep in (",", "\t"):
        run_ = []
        for i, l in enumerate(lines, 1):
            if l.count(sep) >= 1 and l.strip():
                run_.append((i, l, sep))
            else:
                if len(run_) >= 2:
                    blocks.append(run_)
                run_ = []
        if len(run_) >= 2:
            blocks.append(run_)

    for blk in blocks:
        rows = []
        sep = blk[0][2]
        for ln, l, sp in blk:
            s_ = l.strip()
            if sp == "|":
                s_ = s_.strip("|")
            cells = [c.strip() for c in s_.split(sp)]
            rows.append((ln, cells))
        tidx = None
        for i, (ln, cells) in enumerate(rows):
            if not cells:
                continue
            head = cells[0]
            if re.match(r"(?i)^(合计|总计|小计|合\s*计|total|sum)\s*$", head) or \
               re.match(r"(?i)^(合计|总计|小计|total|sum)\s*[:：]", head):
                tidx = i
                break
        if tidx is None or tidx == 0:
            continue
        _, tcells = rows[tidx]
        detail = [cells for ln, cells in rows[:tidx]
                  if cells and not re.match(r"^\s*[-:| ]+\s*$", cells[0])
                  and not re.match(r"(?i)^(序号|编号|item|name|项目|科目|name)", cells[0])]
        if not detail:
            continue
        ncol = min(len(cells) for _, cells in rows)
        for ci in range(1, ncol):
            tv = _num(tcells[ci]) if ci < len(tcells) else None
            if tv is None:
                continue
            vals = []
            ok = True
            for cells in detail:
                if ci >= len(cells):
                    ok = False
                    break
                v = _num(cells[ci])
                if v is None:
                    ok = False
                    break
                vals.append(v)
            if not ok or not vals:
                continue
            s = sum(vals)
            if abs(s - tv) > max(abs(tv) * 0.005, 0.01):
                hdr = rows[0][1][ci] if ci < len(rows[0][1]) else ""
                hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                                 line=rows[tidx][0],
                                 found=(f"{hdr or '第%d列' % (ci + 1)}：明细合计 {s:g} "
                                        f"≠ 报表值 {tv:g}"),
                                 hint=f"该列 {len(vals)} 行明细相加为 {s:g}，"
                                      f"但合计行写的是 {tv:g}，差 {s - tv:g}。"
                                      f"合计行是机械加出来的，出错必然有一处——逐行核对",
                                 flag="Σ"))


# ------------------------------------------------------------------ C14 含税/不含税口径

TAX_INCL = re.compile(r"(含税|税前)")
TAX_EXCL = re.compile(r"(不含税|未税|除税|裸票|不含增值税)")


def c14_tax_basis(text, ck, cfg, hits, ctx=None):
    """同一份文件里不能混用含税与不含税口径。

    典型事故：报价表写「含税 1200 万」，结算条款写「不含税 1062 万」，
    读者无从判断该按哪个数付款。
    """
    incl = list(TAX_INCL.finditer(text))
    excl = list(TAX_EXCL.finditer(text))
    if not incl or not excl:
        return
    hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                     line=line_of(text, incl[0].start()),
                     found=f"同时出现含税口径 {len(incl)} 处、不含税口径 {len(excl)} 处",
                     hint=f"第 {line_of(text, incl[0].start())} 行起有含税表述，"
                          f"第 {line_of(text, excl[0].start())} 行起有不含税表述。"
                          f"同一份文件混用两种口径，付款金额会算错——"
                          f"统一标注，或在文中写明哪一处是哪个口径",
                     flag="税"))


# ------------------------------------------------------------------ C15 英文拼写

SPELL = {
    "recieve": "receive", "seperate": "separate", "occured": "occurred",
    "definately": "definitely", "acheive": "achieve", "adress": "address",
    "arguement": "argument", "beleive": "believe", "calender": "calendar",
    "catagory": "category", "concious": "conscious", "enviroment": "environment",
    "existance": "existence", "goverment": "government",
    "independant": "independent", "maintainance": "maintenance",
    "occassion": "occasion", "publically": "publicly", "recomend": "recommend",
    "refered": "referred", "relevent": "relevant", "responce": "response",
    "seperator": "separator", "succesful": "successful", "tommorow": "tomorrow",
    "untill": "until", "wich": "which", "writeing": "writing",
    "accomodate": "accommodate", "embarass": "embarrass",
    "millenium": "millennium", "noticable": "noticeable",
    "priviledge": "privilege", "proffesional": "professional",
    "pronounciation": "pronunciation", "responsability": "responsibility",
    "similiar": "similar", "sucess": "success", "supercede": "supersede",
    "threshhold": "threshold", "finaly": "finally", "foriegn": "foreign",
    "grammer": "grammar", "harrass": "harass", "knowlege": "knowledge",
    "liason": "liaison", "neccessary": "necessary",
    "persistant": "persistent", "posession": "possession",
    "prefered": "preferred", "refering": "referring",
    "succesfully": "successfully", "unfortunatly": "unfortunately",
    "wierd": "weird", "acommodate": "accommodate", "beleived": "believed",
}


# 常见词尾变体：词典里的错拼加上这些后缀后同样算错拼
SUFFIXES = ("", "d", "s", "ed", "ing", "es", "ly")


def c15_spelling(text, ck, cfg, hits, ctx=None):
    """英文常见拼写错误——纯词典比对，不联网、不调模型。

    词典条目按「错拼 + 常见词尾」展开，recieve / recieved 都能命中，
    同时用 \b 词边界避免把正确拼写误伤（如 occur 不会被 occurred 的词典项命中）。
    """
    for wrong in sorted(SPELL):
        right = SPELL[wrong]
        hit = None
        for suf in SUFFIXES:
            form = wrong + suf
            m = re.search(r"(?i)\b" + re.escape(form) + r"\b", text)
            if m:
                hit = (m, form)
                break
        if hit:
            m, form = hit
            hits.append(dict(level=ck["level"], cid=ck["id"], cname=ck["name"],
                             line=line_of(text, m.start()),
                             found=m.group(0)[:40],
                             hint=f"英文拼写错误，应为「{right}」", flag="拼"))


DISPATCH = {
    "C01": c01_placeholder, "C02": c02_aitics, "C03": c03_numbers,
    "C04": c04_sensitive, "C05": c05_timeline, "C06": c06_structure,
    "C07": c07_units, "C08": c08_overpromise, "C09": c09_emptyratio,
    "C10": c10_elements, "C11": c11_citations, "C12": c12_images,
    "C13": c13_table_sum, "C14": c14_tax_basis, "C15": c15_spelling,
}
ORDER = ["C01", "C04", "C03", "C10", "C11", "C13", "C05", "C06", "C07",
         "C08", "C09", "C02", "C12", "C14", "C15"]


def scan_text(text, force_type=None, cfg=None, only=None, ctx=None):
    cfg = cfg or load_rules()
    t = force_type or guess_type(text, (ctx or {}).get("path"))
    if ctx is not None:
        ctx["type"] = t
    hits = []
    used = []
    for ck in cfg["checks"]:
        if only and ck["id"] not in only:
            continue
        ap = ck.get("applies", [])
        if "all" not in ap and t not in ap:
            continue
        used.append(ck["id"])
        fn = DISPATCH.get(ck["id"])
        if fn:
            try:
                fn(text, ck, cfg, hits, ctx)
            except Exception as e:
                hits.append(dict(level="warn", cid=ck["id"], cname=ck["name"], line=0,
                                 found="检查器异常", hint=str(e), flag="!"))
    order = {cid: i for i, cid in enumerate(ORDER)}
    hits.sort(key=lambda h: (h["level"] != "error", order.get(h["cid"], 99), h["line"]))
    return t, used, hits


def report_text(name, path, t, used, hits):
    n_err = sum(1 for h in hits if h["level"] == "error")
    n_warn = len(hits) - n_err
    out = [f"# 交付自检：{name}"]
    out.append(f"- 文件：{path}")
    out.append(f"- 识别类型：**{t}** ｜ 启用检查器 {len(used)} 个（{', '.join(used)}）")
    out.append(f"- 结论：**{'✗ 不通过' if n_err else '✓ 通过'}** —— "
               f"ERROR {n_err} 项 ／ WARN {n_warn} 项")
    if not hits:
        out.append("\n未发现问题。")
        return "\n".join(out) + "\n", 0
    out.append("")
    out.append("| 级别 | 规则 | 行 | 命中 | 建议 |")
    out.append("|---|---|---|---|---|")
    for h in hits:
        found = h["found"].replace("|", "\\|")[:52]
        hint = h["hint"].replace("|", "\\|")[:76]
        out.append(f"| {h['level'].upper()} | {h['cid']} {h['cname']} | "
                   f"{h['line'] or '-'} | {found} | {hint} |")
    out.append("")
    if n_err:
        out.append("**必须修完 ERROR 再交付。**")
    else:
        out.append("**无 ERROR，WARN 项建议逐条确认后交付。**")
    return "\n".join(out) + "\n", (1 if n_err else 0)


def report_json(name, path, t, used, hits):
    """机器可读输出，便于接 CI / 其他工具。"""
    n_err = sum(1 for h in hits if h["level"] == "error")
    return json.dumps({
        "file": name, "path": path, "type": t, "checkers": used,
        "conclusion": "fail" if n_err else "pass",
        "error": n_err, "warn": len(hits) - n_err,
        "issues": [{"level": h["level"], "id": h["cid"], "name": h["cname"],
                    "line": h["line"], "found": h["found"], "hint": h["hint"]}
                   for h in hits],
    }, ensure_ascii=False, indent=2)


def report_html(name, path, t, used, hits):
    """单文件 HTML 报告：自带样式，可直接发给同事。"""
    n_err = sum(1 for h in hits if h["level"] == "error")
    rows = []
    for h in hits:
        cls = "err" if h["level"] == "error" else "warn"
        rows.append(
            f'<tr class="{cls}"><td class="lv">{h["level"].upper()}</td>'
            f'<td class="cid">{h["cid"]}</td><td>{html.escape(h["cname"])}</td>'
            f'<td class="ln">{h["line"] or "-"}</td>'
            f'<td>{html.escape(h["found"][:80])}</td>'
            f'<td>{html.escape(h["hint"][:120])}</td></tr>')
    body = "".join(rows) or '<tr><td colspan="6">未发现问题。</td></tr>'
    verdict = ("✗ 不通过" if n_err else "✓ 通过")
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>交付自检报告 · {html.escape(name)}</title>
<style>
body{{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
margin:0;padding:32px;background:#f6f7f9;color:#1a1a1a;line-height:1.6}}
.card{{max-width:1080px;margin:0 auto;background:#fff;border-radius:10px;
padding:28px 32px;box-shadow:0 1px 4px rgba(0,0,0,.08)}}
h1{{font-size:20px;margin:0 0 6px}}
.meta{{color:#666;font-size:13px;margin-bottom:18px}}
.verdict{{display:inline-block;padding:6px 16px;border-radius:6px;font-weight:700;
font-size:15px;margin-bottom:18px}}
.verdict.fail{{background:#fdecea;color:#b3261e;border:1px solid #f5c6c2}}
.verdict.pass{{background:#e8f5e9;color:#1b5e20;border:1px solid #c8e6c9}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{text-align:left;padding:9px 10px;border-bottom:1px solid #eceff1;vertical-align:top}}
th{{background:#fafafa;font-weight:600;color:#444}}
tr.err td{{background:#fff8f7}} tr.warn td{{background:#fffdf3}}
.lv{{font-weight:700}} tr.err .lv{{color:#b3261e}} tr.warn .lv{{color:#b26a00}}
.cid{{font-family:ui-monospace,Menlo,Consolas,monospace;color:#666}}
.ln{{text-align:right;color:#999;white-space:nowrap}}
.note{{margin-top:18px;padding:12px 14px;background:#f8f9fa;border-left:3px solid #bdbdbd;
border-radius:4px;font-size:13px;color:#555}}
</style></head><body><div class="card">
<h1>交付自检报告 · {html.escape(name)}</h1>
<div class="meta">文件：{html.escape(path)} ｜ 类型：<b>{t}</b> ｜
启用检查器 {len(used)} 个（{html.escape(", ".join(used))}）</div>
<div class="verdict {'fail' if n_err else 'pass'}">{verdict} —— ERROR {n_err} 项 ／ WARN {len(hits)-n_err} 项</div>
<table><thead><tr><th>级别</th><th>编号</th><th>规则</th><th>行</th><th>命中</th><th>建议</th></tr></thead>
<tbody>{body}</tbody></table>
<div class="note">ERROR = 硬伤，不修不能发；WARN = 需要人工确认。
本工具只做机械可判的硬伤检查，不做语义与事实核查。</div>
</div></body></html>"""


def do_scan(path, force_type=None, cfg=None, only=None, out_path=None, quiet=False,
            fmt=None):
    text = read_text(path)
    text = read_text(path)
    ctx = {"dir": os.path.dirname(os.path.abspath(path)), "path": os.path.abspath(path)}
    t, used, hits = scan_text(text, force_type, cfg, only, ctx)
    code = sum(1 for h in hits if h["level"] == "error")
    code = 1 if code else 0
    name = os.path.basename(path)
    if fmt == "json":
        md = report_json(name, path, t, used, hits)
    elif fmt == "html":
        md = report_html(name, path, t, used, hits)
    else:
        md, code = report_text(name, path, t, used, hits)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(md)
        if not quiet:
            print(f"✓ 报告已写入 {out_path}")
            if fmt != "html":
                print(md)
    elif not quiet:
        print(md)
    return code, len(hits), sum(1 for h in hits if h["level"] == "error")


def cmd_scan(a):
    fmt = getattr(a, "format", None)
    if not fmt and a.output:
        ext = os.path.splitext(a.output)[1].lower()
        fmt = {".json": "json", ".html": "html", ".htm": "html"}.get(ext)
    code, _, _ = do_scan(a.file, a.type, only=a.only, out_path=a.output,
                         quiet=a.quiet, fmt=fmt)
    return code


def cmd_gate(a):
    """批量闸门：扫目录或文件列表。任一文件有 ERROR → 退出码 1。"""
    cfg = load_rules()
    targets = []
    if os.path.isdir(a.target):
        skip_dirs = {"node_modules", "vendor", ".git", "__pycache__", "dist", "build"}
        for root, dirs, files in os.walk(a.target):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for fn in files:
                if os.path.splitext(fn)[1].lower() in SCAN_EXTS:
                    targets.append(os.path.join(root, fn))
    else:
        targets = [a.target]
    if not targets:
        print(f"没找到可检文件：{a.target}")
        return 2
    rows = []
    worst = 0
    total_err = total_warn = 0
    for p in sorted(targets):
        code, n, ne = do_scan(p, a.type, cfg, a.only, quiet=True)
        total_err += ne
        total_warn += n - ne
        worst = max(worst, code)
        txt = read_text(p)
        rows.append((os.path.basename(p), guess_type(txt), n, ne))
    lines = ["# 交付自检闸门报告", "",
             f"- 扫描目录/文件：`{a.target}`",
             f"- 文件数：{len(rows)}",
             f"- 合计：**ERROR {total_err}** ／ **WARN {total_warn}**",
             f"- 闸门结论：**{'✗ 不通过（有 ERROR）' if total_err else '✓ 通过'}**", "",
             "| 文件 | 类型 | 问题 | ERROR | WARN | 结论 |", "|---|---|---|---|---|---|"]
    for name, t, n, ne in rows:
        lines.append(f"| {name} | {t} | {n} | {ne} | {n-ne} | "
                     f"{'✗' if ne else '✓'} |")
    lines.append("")
    fmt = getattr(a, "format", None)
    if not fmt and a.output:
        ext = os.path.splitext(a.output)[1].lower()
        fmt = {".json": "json", ".html": "html", ".htm": "html"}.get(ext)
    if fmt == "json":
        payload = {
            "target": a.target, "files": len(rows),
            "error": total_err, "warn": total_warn,
            "conclusion": "fail" if total_err else "pass",
            "items": [{"file": n, "type": t, "issues": c, "error": e, "warn": c - e,
                       "result": "fail" if e else "pass"}
                      for n, t, c, e in rows],
        }
        out_text = json.dumps(payload, ensure_ascii=False, indent=2)
        if a.output:
            with open(a.output, "w", encoding="utf-8") as f:
                f.write(out_text)
            print(f"✓ 闸门报告已写入 {a.output}")
        else:
            print(out_text)
        return 1 if total_err else 0
    if fmt == "html":
        trs = "".join(
            f'<tr><td>{html.escape(n)}</td><td>{t}</td><td>{c}</td>'
            f'<td class="{"err" if e else "ok"}">{e}</td><td>{c-e}</td>'
            f'<td class="{"err" if e else "ok"}">{"✗" if e else "✓"}</td></tr>'
            for n, t, c, e in rows)
        out_text = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>交付自检闸门报告</title>
<style>
body{{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;margin:0;
padding:32px;background:#f6f7f9;color:#1a1a1a;line-height:1.6}}
.card{{max-width:900px;margin:0 auto;background:#fff;border-radius:10px;padding:28px 32px;
box-shadow:0 1px 4px rgba(0,0,0,.08)}}
h1{{font-size:20px;margin:0 0 6px}}.meta{{color:#666;font-size:13px;margin-bottom:16px}}
.verdict{{display:inline-block;padding:6px 16px;border-radius:6px;font-weight:700;margin-bottom:18px}}
.verdict.fail{{background:#fdecea;color:#b3261e;border:1px solid #f5c6c2}}
.verdict.pass{{background:#e8f5e9;color:#1b5e20;border:1px solid #c8e6c9}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{text-align:left;padding:9px 10px;border-bottom:1px solid #eceff1}}
th{{background:#fafafa}}.err{{color:#b3261e;font-weight:700}}.ok{{color:#1b5e20;font-weight:700}}
</style></head><body><div class="card">
<h1>交付自检闸门报告</h1>
<div class="meta">扫描：{html.escape(a.target)} ｜ 文件数 {len(rows)} ｜
ERROR {total_err} ／ WARN {total_warn}</div>
<div class="verdict {'fail' if total_err else 'pass'}">{'✗ 不通过（有 ERROR）' if total_err else '✓ 通过'}</div>
<table><thead><tr><th>文件</th><th>类型</th><th>问题</th><th>ERROR</th><th>WARN</th><th>结论</th></tr></thead>
<tbody>{trs}</tbody></table></div></body></html>"""
        if a.output:
            with open(a.output, "w", encoding="utf-8") as f:
                f.write(out_text)
            print(f"✓ 闸门报告已写入 {a.output}")
        return 1 if total_err else 0
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        print(f"✓ 闸门报告已写入 {a.output}")
    print("\n".join(lines))
    return 1 if total_err else 0


def cmd_profile(a):
    cfg = load_rules()
    print(f"# {a.type or 'report'} 类型启用的检查器")
    print()
    for ck in cfg["checks"]:
        ap = ck.get("applies", [])
        if "all" in ap or (a.type in ap):
            lv = "ERROR" if ck["level"] == "error" else "WARN"
            print(f"  {ck['id']} [{lv}] {ck['name']}")
            print(f"      {ck['desc']}")
    return 0


def cmd_rules(a):
    cfg = load_rules()
    print(f"# 规则库（{len(cfg['checks'])} 个检查器，v{cfg['version']}）")
    print()
    for ck in cfg["checks"]:
        lv = "ERROR" if ck["level"] == "error" else "WARN"
        n = len(ck.get("patterns", [])) or len(ck.get("groups", [])) or \
            len(ck.get("unit_family", {})) or ("内置逻辑" if ck.get("engine") == "custom" else "") or \
            ("结构检查" if ck.get("structural") else "") or \
            ("段落统计" if ck.get("ratio_based") else "") or ("要素检查" if ck.get("elements") else "")
        print(f"{ck['id']} [{lv}] {ck['name']}  —— {n}")
        print(f"     {ck['desc']}")
        print(f"     适用：{', '.join(ck.get('applies', []))}")
    return 0


def cmd_compare(a):
    """两份文档交叉核对：数字与关键结论是否一致。"""
    cfg = load_rules()
    A, B = read_text(a.a), read_text(a.b)
    num_re = re.compile(r"\d+(?:\.\d+)?%?")
    from collections import Counter
    ca = Counter(num_re.findall(A))
    cb = Counter(num_re.findall(B))
    only_a = sorted((ca - cb).elements(), key=lambda x: -float(re.sub(r"[^\d.]", "", x) or 0))
    only_b = sorted((cb - ca).elements(), key=lambda x: -float(re.sub(r"[^\d.]", "", x) or 0))
    print("# 两稿交叉核对")
    print(f"- A：{a.a}")
    print(f"- B：{a.b}")
    print()
    if only_a:
        print(f"## 只在 A 中出现的数字（{len(only_a)} 个）——B 可能是漏了或改成了别的数")
        print("  " + "、".join(only_a[:40]))
        print()
    if only_b:
        print(f"## 只在 B 中出现的数字（{len(only_b)} 个）——B 相对 A 的改动")
        print("  " + "、".join(only_b[:40]))
        print()
    if not only_a and not only_b:
        print("两稿数字完全一致。")
    same_len = abs(len(A) - len(B)) / max(1, max(len(A), len(B)))
    print(f"\n- 长度差：{same_len*100:.1f}%")
    if same_len > 0.5:
        print("  ! 两稿长度差异过大，请确认是不是同一份的两个版本")
    return 0


def main():
    ap = argparse.ArgumentParser(prog="aiqc.py",
                                 description="aiquality-studio：AI 交付前全自动自检闸门")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("scan", help="单文件自检")
    p.add_argument("file")
    p.add_argument("--type", choices=["report", "mail", "ppt", "data", "code",
                                      "contract", "tender", "finance"])
    p.add_argument("--only", nargs="*", help="只跑指定检查器，如 --only C01 C04")
    p.add_argument("-o", "--output")
    p.add_argument("--format", choices=["md", "json", "html"],
                   help="输出格式，默认 md；-o 以 .json/.html 结尾时自动识别")
    p.add_argument("--quiet")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("gate", help="批量闸门，有 ERROR 退出码非 0")
    p.add_argument("target")
    p.add_argument("--type")
    p.add_argument("--only", nargs="*")
    p.add_argument("-o", "--output")
    p.add_argument("--format", choices=["md", "json", "html"],
                   help="输出格式，默认 md；-o 以 .json/.html 结尾时自动识别")
    p.set_defaults(func=cmd_gate)

    p = sub.add_parser("profile", help="查看某类型启用哪些检查器")
    p.add_argument("type", nargs="?", choices=["report", "mail", "ppt", "data", "code",
                                               "contract", "tender", "finance"])
    p.set_defaults(func=cmd_profile)

    p = sub.add_parser("rules", help="列出全部规则")
    p.set_defaults(func=cmd_rules)

    p = sub.add_parser("compare", help="两稿交叉核对")
    p.add_argument("a")
    p.add_argument("b")
    p.set_defaults(func=cmd_compare)

    a = ap.parse_args()
    if not getattr(a, "func", None):
        ap.print_help()
        return 1
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())