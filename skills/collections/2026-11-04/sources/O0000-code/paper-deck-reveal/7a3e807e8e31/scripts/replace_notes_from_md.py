#!/usr/bin/env python3
"""
replace_notes_from_md.py — 路径 B：用户自写讲稿 → speaker notes 机械装入（D 域）

用途：把用户**自己写的整篇讲稿**（md，按页分段）逐页装进 deck 的 <aside class="notes">，
      逐字保留。这是路径 B（首选交付）的装入工序。内容安全 file→file：讲稿正文由脚本
      直接搬运，不经主/子 Agent 手键（与刺激 _stimuli 同理）。

★ 这个脚本**只做机械搬运**，三件事：
    1) 按声明的分隔规则把讲稿 md 切成 N 段；
    2) **段==页断言**：N 段必须等于 deck 里"带 notes 的页"数，不等就**报错中止**并打印差异——
       绝不猜测对齐（成片实测 md 顶层 46 项 ≠ deck 40 页，因为装配有判断，所以必须断言）；
    3) 逐页把 <aside class="notes"> 整段替换为对应段（包成 <ul><li>…），并**去重**同页重复 aside。

★ 这个脚本**绝不做**的事（D-⑮ 铁律）：
    - 不改用户原文一个字。**修笔误是替换前由 agent 人工过一遍的有判断步骤，不进脚本**
      （自动改写脚本与"绝不润色用户原文"相悖）。脚本只搬运，笔误识别交给 agent 判断。
    - 不"优化"口吻、不删破折号、不改"label："枚举、不动"不只是…而是"这类用户签名表达。

工序定位（见 references/speaker_notes_method.md §6）：
    [agent 人工过一遍 md、只修明显事实/术语笔误] → [本脚本机械装入 + 段==页断言 + 去重]
    → [render-QA #2：speaker view 实测分层 bullet]

输入：
    --md     用户讲稿 md
    --deck   deck index.html（会被改写；脚本自动先备份 .before-notes-load.html）
    --split  分段规则（见下）；--dry-run 只断言不写

分段规则（--split，因"页"的定义每个 deck 不同，做成可声明）：
    h2        : 按 Markdown 二级标题 (## ) 分段（默认）
    h1        : 按一级标题 (# )
    topnum    : 按顶层有序列表项（^N. ），SadArt 用户 md 是这种
    hr        : 按 --- 分隔线
    regex:PAT : 自定义：每个匹配 PAT 的行开启新段

每段内部：以 "- " 或 "* " 或 "N. " 起头的行 → 一个 <li>；缩进的同类行 → 嵌套 <li>；
           其余非空行 → 并入当前 <li> 文本。这样保留用户的分层结构。
           分层用显式状态机（见 seg_to_ul）：一个一级项后面跟 ≥2 个同级二级项时，
           这些子项是 <ul> 内的**兄弟** <li>（不会被错嵌成祖孙）。

自检：python3 replace_notes_from_md.py --self-test  # 锁住上面"同级子项平级"不变量
"""
import argparse
import re
import shutil
import sys


# ---------- 分段 ----------
def split_segments(md, rule):
    lines = md.splitlines()
    if rule == 'h2':
        starts = [i for i, l in enumerate(lines) if re.match(r'^##\s+', l)]
    elif rule == 'h1':
        starts = [i for i, l in enumerate(lines) if re.match(r'^#\s+', l)]
    elif rule == 'topnum':
        starts = [i for i, l in enumerate(lines) if re.match(r'^\d+\.\s+', l)]
    elif rule == 'hr':
        starts = [i for i, l in enumerate(lines) if re.match(r'^---+\s*$', l)]
    elif rule.startswith('regex:'):
        pat = re.compile(rule[len('regex:'):])
        starts = [i for i, l in enumerate(lines) if pat.search(l)]
    else:
        sys.exit(f'未知 --split 规则：{rule}')
    if not starts:
        sys.exit(f'--split {rule} 没切出任何段，检查 md 与规则是否匹配。')
    starts.append(len(lines))
    # h1/h2/hr 的分隔行是"页标记"、不是讲稿正文，从段体里去掉；topnum/regex 的首行可能是真内容，保留
    drop_marker_line = rule in ('h1', 'h2', 'hr')
    segs = []
    for a, b in zip(starts, starts[1:]):
        body = lines[a + 1:b] if drop_marker_line else lines[a:b]
        chunk = '\n'.join(body).strip()
        if chunk:
            segs.append(chunk)
    return segs


# ---------- 段 → <ul><li> 分层 ----------
def seg_to_ul(seg):
    """把一段文本转成 <ul><li>…（含一层嵌套）。保留用户分层；不改字。

    分层用**显式状态机**（不靠"上一个输出是不是 </li>"这种隐式判据猜状态）：
    在一级 <li> 内最多保留一个未闭合标记 `open_li`；下探到二级时若 open_li 还在，
    就把它的 `</li>` 推迟、改开一个嵌套 <ul>，并置 in_nested=True。**只要 in_nested
    为真，后续同级二级项一律是兄弟 <li>**（直接 append，不再 pop/重开 <ul>）——这正是
    旧实现用 `html[-1] == '</li>'` 当判据时在"一级项后跟 ≥2 个同级二级项"会失真的地方：
    第二个二级项必须与第一个平级，绝不能被嵌成祖孙。回到一级项时先闭嵌套 `</ul>` 再闭
    一级 `</li>`，状态归零。--self-test 锁这条不变量。
    """
    rows = []  # (indent_level, text)
    for raw in seg.splitlines():
        if not raw.strip():
            continue
        indent = len(raw) - len(raw.lstrip(' \t'))
        text = raw.strip()
        # 去掉列表/标题/有序号的行首记号，但**不改正文内容**
        text = re.sub(r'^#{1,6}\s+', '', text)        # 标题记号
        text = re.sub(r'^[-*]\s+', '', text)          # 无序号
        text = re.sub(r'^\d+\.\s+', '', text)         # 有序号
        text = re.sub(r'^[（(][a-z][）)]\s*', '', text)  # (a)(b) 这类子枚举记号
        rows.append((indent, esc(text)))
    if not rows:
        return '<ul><li></li></ul>'
    # 用缩进定层级：最小缩进=一级，其余并到上一个一级项的嵌套里（仅一层嵌套）
    base = min(r[0] for r in rows)
    html = ['<ul>']
    in_nested = False   # 当前是否已在某个一级项的嵌套 <ul> 内
    li_open = False     # 当前是否有一个一级 <li> 尚未闭合（其 </li> 被推迟）
    for indent, text in rows:
        if indent <= base:
            # 回到一级：先闭掉还开着的嵌套与一级 <li>，再开新的一级 <li>
            if in_nested:
                html.append('</ul>')
                in_nested = False
            if li_open:
                html.append('</li>')
                li_open = False
            html.append(f'<li>{text}')
            li_open = True
        else:
            # 二级项：首次下探时在当前一级 <li> 内开嵌套 <ul>；之后的同级项一律是兄弟
            if not in_nested:
                if not li_open:
                    # 段以缩进项开头（无父一级项）：补一个空壳一级 <li> 兜底，避免悬空 <ul>
                    html.append('<li>')
                    li_open = True
                html.append('<ul>')
                in_nested = True
            html.append(f'<li>{text}</li>')
    # 收尾：闭掉残留的嵌套与一级 <li>
    if in_nested:
        html.append('</ul>')
    if li_open:
        html.append('</li>')
    html.append('</ul>')
    return ''.join(html)


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


# ---------- 自检：锁住"同级二级项是兄弟、不是祖孙"不变量 ----------
def run_self_test():
    """喂"1 个一级项 + ≥2 个同级二级项 + 回到一级"的样例，断言嵌套结构正确。
    这是 P1 修复的回归护栏：旧实现在第二个同级二级项处会再 pop/重开一层 <ul>，
    把本应平级的子项错嵌成祖孙；现用显式状态机保证它们是兄弟。
    现有 render-QA #2 只验"有 li ul li 存在"、不验同级是否平级，所以这条断言不可省。"""
    failures = []

    def check(name, seg, expected):
        got = seg_to_ul(seg)
        if got != expected:
            failures.append(f'  [{name}]\n    期望: {expected}\n    实得: {got}')
        else:
            print(f'  ✓ {name}')

    # 核心样例：1 个一级 + 2 个同级二级 + 回到一级。
    # 不变量：两个子项是 <ul> 内的相邻兄弟 <li>，第二个绝不嵌进第一个里。
    check(
        '1L + 2 同级二级 + 回到一级',
        '- 第二点，下面要展开子项：\n  - 子项一\n  - 子项二\n- 第三点',
        '<ul><li>第二点，下面要展开子项：'
        '<ul><li>子项一</li><li>子项二</li></ul></li>'
        '<li>第三点</li></ul>',
    )
    # 3 个同级二级：三个都必须是兄弟（旧 bug 会让第 2、3 个层层下沉）
    check(
        '1L + 3 同级二级',
        '- A\n  - a1\n  - a2\n  - a3',
        '<ul><li>A<ul><li>a1</li><li>a2</li><li>a3</li></ul></li></ul>',
    )
    # 两个一级块各带子项：块间不串层
    check(
        '2 个一级块各带 2 同级二级',
        '- A\n  - a1\n  - a2\n- B\n  - b1\n  - b2',
        '<ul><li>A<ul><li>a1</li><li>a2</li></ul></li>'
        '<li>B<ul><li>b1</li><li>b2</li></ul></li></ul>',
    )
    # 纯一级（无嵌套）
    check('纯一级无嵌套', '- A\n- B\n- C',
          '<ul><li>A</li><li>B</li><li>C</li></ul>')

    if failures:
        print('\n✗ --self-test 失败（同级二级项被错嵌成祖孙或结构不符）：', file=sys.stderr)
        for f in failures:
            print(f, file=sys.stderr)
        sys.exit(1)
    print('✓ --self-test 全部通过：同级二级项是兄弟、不是祖孙。')


# ---------- deck：定位带 notes 的页、去重 ----------
def find_note_slides(html):
    """
    返回每个含 <aside class="notes"> 的页的 (aside_start, aside_end_after_dedup)。
    同页重复的 aside 在替换时去重（只留第一个的位置，其余删除）。
    这里按文档顺序把每个 <section> 的所有 aside 收集起来。
    """
    # 切成顶层+嵌套 section 不必精确——按"每个 aside 属于离它最近的前一个 <section>"分组
    section_iter = list(re.finditer(r'<section\b[^>]*>', html))
    aside_iter = list(re.finditer(r'<aside class="notes">.*?</aside>', html, re.S))
    # 给每个 aside 找它所属 section 的起点
    groups = {}  # section_start_pos -> [aside_match,...]
    for am in aside_iter:
        owner = None
        for sm in section_iter:
            if sm.start() < am.start():
                owner = sm.start()
            else:
                break
        groups.setdefault(owner, []).append(am)
    # 只保留有 aside 的 section，按文档顺序
    ordered = sorted(groups.items(), key=lambda kv: kv[0] if kv[0] is not None else -1)
    return ordered  # [(section_start, [aside_match,...]), ...]


def main():
    ap = argparse.ArgumentParser(description='路径 B：用户讲稿 md 机械装入 speaker notes')
    ap.add_argument('--md', help='用户自写讲稿 md')
    ap.add_argument('--deck', help='deck index.html（将被改写）')
    ap.add_argument('--split', default='h2', help='分段规则：h2|h1|topnum|hr|regex:PAT（默认 h2）')
    ap.add_argument('--dry-run', action='store_true', help='只做段==页断言、不写文件')
    ap.add_argument('--self-test', action='store_true',
                    help='运行内置嵌套分层自检（断言同级二级项是兄弟、不是祖孙），不读文件')
    args = ap.parse_args()

    if args.self_test:
        run_self_test()
        return

    if not args.md or not args.deck:
        ap.error('--md 与 --deck 为必填（除非用 --self-test）')

    md = open(args.md, encoding='utf-8').read()
    html = open(args.deck, encoding='utf-8').read()

    segs = split_segments(md, args.split)
    slides = find_note_slides(html)

    # —— 段==页断言（核心安全门）——
    print(f'讲稿切出 {len(segs)} 段；deck 有 {len(slides)} 页带 notes。')
    if len(segs) != len(slides):
        print('\n✗ 段≠页：拒绝装入（绝不猜测对齐）。', file=sys.stderr)
        print('  常见原因：--split 规则与 deck 的"一页一段"约定不一致，或装配时一页对应了多个 md 项。',
              file=sys.stderr)
        print('  处理：调 --split，或在 md 里把"一页对应一段"对齐，或人工核对页序后重切。', file=sys.stderr)
        # 给一点 diff 线索
        for i, s in enumerate(segs[:3]):
            print(f'    段{i} 首行：{s.splitlines()[0][:40]}', file=sys.stderr)
        sys.exit(1)
    print('✓ 段==页断言通过。')

    if args.dry_run:
        print('（--dry-run：不写文件）')
        return

    # 改前备份（G1 改前备份铁律）
    backup = args.deck + '.before-notes-load.html'
    shutil.copy2(args.deck, backup)
    print(f'已备份：{backup}（回滚：cp "{backup}" "{args.deck}"）')

    # —— 逐页替换 + 去重（从后往前改，避免位移）——
    # 先把每页要替换成的新 aside 算好
    new_html = html
    # 收集所有需要删除/替换的 aside 区间（带页序）
    edits = []  # (start, end, replacement_or_None)  None=删除（去重）
    for page_i, (sec_start, asides) in enumerate(slides):
        new_aside = f'<aside class="notes">{seg_to_ul(segs[page_i])}</aside>'
        # 第一个 aside 替换为新内容；同页其余 aside 删除（去重）
        first = asides[0]
        edits.append((first.start(), first.end(), new_aside))
        for extra in asides[1:]:
            edits.append((extra.start(), extra.end(), ''))  # 去重删除
    # 从后往前应用
    edits.sort(key=lambda e: e[0], reverse=True)
    dedup_n = sum(1 for _, _, r in edits if r == '')
    for start, end, rep in edits:
        new_html = new_html[:start] + rep + new_html[end:]

    open(args.deck, 'w', encoding='utf-8').write(new_html)
    print(f'✓ 已装入 {len(slides)} 页 notes（逐字保留用户原文）；去重删除 {dedup_n} 个重复 aside。')
    print('  下一步（不在本脚本）：① 替换前你应已人工过一遍 md 修明显笔误；'
          '② 跑 check_notes_voice.py；③ render-QA #2 在真实 speaker view 看分层 bullet。')


if __name__ == '__main__':
    main()
