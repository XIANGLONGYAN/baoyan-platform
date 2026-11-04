# -*- coding: utf-8 -*-
"""audit_report.py — 星盘报告成品的两道必跑闸门（照 mingli-report-routing 规范）

闸门一（标记泄漏）：扫成品 HTML 的
  ① 裸 `**`（未被 _md 转换的 Markdown 粗体）
  ② 未替换的 `@@xxx@@` 占位符
  ③ `&lt;b&gt;` 这类双重转义
关键点：**比对「成品」而不是「源码」** —— 源码里 esc( 和 _md( 长得都对，
只有成品能证明谁真的调了。

闸门二（指路）：正文里用引号引用了一个像章节名的短语，但报告里找不到 → 悬空。
「悬空」的第一性定义是「读者找不到」，所以判据落在**报告实际内容**上，
不是「标题集合里有没有」（那个判据实测漏检过真悬空）。

两道闸门都**自带阳性对照**：每次运行都喂一条人造问题，
抓不到就判定闸门自身失效并非零退出 ——
「扫描型闸门的『通过』和『它根本没在工作』长得一模一样」。

用法：
    python audit_report.py <报告.html> [更多.html ...]
退出码：0 全过 / 1 有命中 / 2 用法错
"""
from __future__ import annotations

import io
import os
import re
import sys

# 章节名判据里的关键词：带这些词的引号短语才当「疑似章节名」审
#
# ⚠ 「表」曾经在这个集合里，结果「钟表时间」被当成疑似章节名报了假警报 ——
# 这正是规范里警告的「噪音会让人忽略真警报」。判据要窄，宁可漏也不能吵。
# 另外短语长度下限 3：两字短语误伤太多。
TITLE_HINT = ("部分", "总论", "运势", "依据", "口径", "推算", "分析",
              "提示", "篇", "章节", "篇目")
MIN_LEN = 3

# 方向词：指向「后面还有内容」的说法。命中后要能对上真实章节。
DIR_WORDS = ("往下", "下面", "下方", "末尾", "之后", "后文", "上文", "上方", "前面")


def strip_tags(s):
    return re.sub(r"<[^>]+>", "", s)


def scan_mark_leaks(html):
    """闸门一。返回命中列表 [(类型, 位置, 上下文)]"""
    hits = []
    for m in re.finditer(r"\*\*", html):
        i = m.start()
        hits.append(("裸粗体标记 **", i, html[max(0, i - 40):i + 40]))
    for m in re.finditer(r"@@[A-Z0-9_]+@@", html):
        i = m.start()
        hits.append(("未替换占位符", i, html[max(0, i - 40):i + 40]))
    for m in re.finditer(r"&lt;b&gt;", html):
        i = m.start()
        hits.append(("双重转义 &lt;b&gt;", i, html[max(0, i - 40):i + 40]))
    return hits


def scan_dangling_refs(html):
    """闸门二。引号里的疑似章节名，在报告别处找不到 → 悬空。"""
    body = strip_tags(html)
    titles = [strip_tags(t) for t in re.findall(r"<h[1-5][^>]*>(.*?)</h[1-5]>",
                                                html, re.S)]
    titles = [re.sub(r"\s+", "", t) for t in titles]
    hits = []
    for m in re.finditer(r"[「『]([^」』]{2,20})[」』]", body):
        word = m.group(1)
        if len(word) < MIN_LEN or not any(k in word for k in TITLE_HINT):
            continue
        key = re.sub(r"\s+", "", word)
        # 判据：这个词在整篇里是否还能被找到（自己引用自己那一处不算）
        rest = body[:m.start()] + body[m.end():]
        found = (key in re.sub(r"\s+", "", rest)
                 or any(key in t or t in key for t in titles))
        if not found:
            hits.append((word, m.start(), body[max(0, m.start() - 50):m.start() + 60]))
    return hits, titles


def scan_reversed_refs(html):
    """闸门二之二。方向词指向的章节，在成品里出现在这句话**之前** → 方向反了。

    这条是纯文本问题：语法正确、渲染干净，任何「扫未处理标记」的闸都抓不到
    （实测漏过：把报告重排成「分析 → 总论 → 延伸推算」之后，
    总论里还留着「依据都列在本报告末尾的『逐项依据』里」，
    而读者翻遍报告也找不到）。
    """
    body = strip_tags(html)
    hits = []
    POS = {}          # 每个标题在正文里的位置（取第一次出现）
    for m in re.finditer(r"[「『]([^」』]{2,20})[」』]", body):
        word = m.group(1)
        if len(word) < MIN_LEN or not any(k in word for k in TITLE_HINT):
            continue
        # 这句话前面 40 字里若出现方向词，且该章节出现在更前面 → 方向反了
        pre = body[max(0, m.start() - 40):m.start()]
        for dw in DIR_WORDS:
            if dw not in pre:
                continue
            # 找该章节在全文中的位置
            idx = body.find(word)
            if idx < 0:
                continue          # 悬空由闸门二负责，这里只管方向
            if idx < m.start() - 2:
                hits.append((word, dw, m.start(),
                             body[max(0, m.start() - 60):m.start() + 40]))
            break
    return hits


def positive_control(html):
    """阳性对照：闸门必须能证明自己在工作。

    每个判据喂一条人造问题，抓不到就说明闸门失效。

    ⚠ 第一版写错过：我同时注入了「幻影依据篇」的**标题**和它的引用，
    于是它本来就「找得到」，闸门判它不悬空 —— 阳性对照永远通不过。
    正确做法是**只注入引用、不注入标题**（这才是真悬空的形状）。
    """
    fake = (html
            + '<p>详见「幻影依据篇」。</p>'          # 悬空：标题不存在
            + '<p>这里有裸**标记</p>'                # 标记泄漏
            + '<h3>底部的篇</h3><p>这一段在最前面。</p>'
            + '<p>请往下看「底部的篇」。</p>')        # 方向反了：章节在当前句之前
    leaks = scan_mark_leaks(fake)
    refs, _ = scan_dangling_refs(fake)
    rev = scan_reversed_refs(fake)
    ok_leak = any(t == "裸粗体标记 **" for t, _, _ in leaks)
    ok_ref = any(w == "幻影依据篇" for w, _, _ in refs)
    ok_rev = any(w == "底部的篇" for w, _, _, _ in rev)
    return (ok_leak and ok_ref and ok_rev), ok_leak, ok_ref, ok_rev


def check(path):
    html = io.open(path, encoding="utf-8").read()
    leaks = scan_mark_leaks(html)
    refs, titles = scan_dangling_refs(html)
    rev = scan_reversed_refs(html)
    ok, ok_leak, ok_ref, ok_rev = positive_control(html)

    name = os.path.basename(path)
    print("── %s（%.1f KB，%d 个标题）" % (name, len(html.encode("utf-8")) / 1024.0,
                                      len(titles)))
    if not ok:
        print("  ✗✗ 阳性对照未通过：闸门自身失效"
              "（泄漏=%s 悬空=%s 方向=%s）—— 本次结果不可信"
              % (ok_leak, ok_ref, ok_rev))
    else:
        print("  阳性对照：通过")

    if leaks:
        print("  闸门一 标记泄漏：%d 处" % len(leaks))
        for t, i, ctx in leaks[:8]:
            print("    · [%s] 偏移 %d … %s" % (t, i, ctx.replace("\n", " ")))
    else:
        print("  闸门一 标记泄漏：0 处 ✓")

    if refs:
        print("  闸门二 指路悬空：%d 处" % len(refs))
        for w, i, ctx in refs[:8]:
            print("    · 「%s」在偏移 %d 处引用，但报告里找不到 … %s"
                  % (w, i, ctx.replace("\n", " ")))
    else:
        print("  闸门二 指路悬空：0 处 ✓")

    if rev:
        print("  闸门二 方向反了：%d 处" % len(rev))
        for w, dw, i, ctx in rev[:8]:
            print("    · 说「%s「%s」」，但该章节出现在这句话之前 … %s"
                  % (dw, w, ctx.replace("\n", " ")))
    else:
        print("  闸门二 方向反了：0 处 ✓")

    return bool(ok) and not leaks and not refs and not rev


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    allok = True
    for p in sys.argv[1:]:
        if not os.path.exists(p):
            print("找不到文件：%s" % p)
            allok = False
            continue
        allok = check(p) and allok
        print()
    print("结论：%s" % ("全部通过" if allok else "有命中，见上"))
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())
