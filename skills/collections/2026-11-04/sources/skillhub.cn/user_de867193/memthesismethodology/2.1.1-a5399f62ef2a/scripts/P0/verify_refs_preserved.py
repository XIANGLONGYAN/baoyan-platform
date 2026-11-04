#!/usr/bin/env python3
"""
verify_refs_preserved.py - 参考文献还原校验脚本（v1.0）

用途：降重前后比对「参考文献」段，确保参考文献未被降重工具误改
- 降重脚本的重写范围必须排除参考文献段（绝对红线，盲审比对原文必抓）
- 本脚本在降重后、二次查重前运行，逐条比对，任一被改即报警

解决问题：v1.63 真实事故 P0-1——降重工具把参考文献标题误改 12 条
（"基于→依托于、分析→剖析、研究→探究、方法→蹊径"），盲审比对原文必被识破。

用法：
    python verify_refs_preserved.py --before before.md --after after.md
    python verify_refs_preserved.py --demo   # 跑自带 demo

依赖：仅 Python 3 标准库
"""
import argparse
import os
import re
import sys
from collections import OrderedDict


# ============ 1. 参考文献段提取 ============

def extract_refs(text):
    """
    从文本中提取参考文献段（允许 md 或 docx 转成的纯文本）。
    返回有序 dict：编号 -> 条目内容（去空白）。
    """
    refs = OrderedDict()
    # 匹配 '## 参考文献' / '### 5. 参考文献（GB/T 7714）' / 'References' / '参考文献：' 等
    _ref_head = re.compile(
        r'^#{1,3}\s*(?:[0-9]+[.、]\s*)?(?:参考文献|References|Bibliography|引用文献)[^\n]*:?\s*$',
        re.MULTILINE | re.IGNORECASE,
    )
    split_pos = None
    for m in _ref_head.finditer(text):
        split_pos = m.end()
    if split_pos is None:
        # 找不到专门章节 → 无法比对，返回空（由调用方决定）
        return refs

    ref_text = text[split_pos:]

    # 条目：'[1] ...' / '1. ...' / '[1]. ...' / '1、...'
    _item = re.compile(r'(?:^|\n)\s*\[?(\d{1,3})\]?[\.、]?\s*([^\n]+)', re.MULTILINE)
    for m in _item.finditer(ref_text):
        num, content = m.group(1), m.group(2).strip()
        # 排除正文列表项（带加粗或章节话术关键词）
        if content.startswith('**') or '**' in content[:5]:
            continue
        if any(kw in content for kw in ['研究局限', '未来方向', '方法局限', '主成分', '因子分析']):
            continue
        content_ns = re.sub(r'\s+', '', content)
        if len(content_ns) > 3:
            refs[num] = content_ns
    return refs


def _norm(text):
    """归一化：去空白 + 去标点，用于宽容比较（允许格式差异）。"""
    text = re.sub(r'[\s，。、；：（）()\[\]【】\.]', '', text)
    return text


# ============ 2. 比对逻辑 ============

def diff_refs(before_refs, after_refs):
    """
    逐条比对两版参考文献（按编号对齐；容忍编号重排导致的整体平移）。
    返回 (changed_items, added_items, removed_items)：
      - changed_items: 同编号但内容被改的条目（含原/新内容 + 相似度）
      - added_items:   降重后新增的条目（编号在 after 有但 before 没有）
      - removed_items: 降重后消失的条目（编号在 before 有但 after 没有）
    """
    changed, added, removed = [], [], []

    # 用编号匹配（多数降重不动编号，只可能改内容）
    for num, b_content in before_refs.items():
        if num in after_refs:
            a_content = after_refs[num]
            bn, an = _norm(b_content), _norm(a_content)
            if bn != an:
                sim = _similarity(bn, an)
                changed.append((num, b_content, a_content, sim))
        else:
            removed.append((num, b_content, None))

    for num, a_content in after_refs.items():
        if num not in before_refs:
            added.append((num, None, a_content))

    return changed, added, removed


def _similarity(a, b):
    """简单字符级相似度（0-1），用于判断是"微调"还是"大改"。"""
    if not a or not b:
        return 0.0
    a, b = set(a), set(b)
    if not a or not b:
        return 0.0
    return round(len(a & b) / len(a | b), 3)


# ============ 3. 主流程 ============

def check_files(before_path, after_path):
    with open(before_path, 'r', encoding='utf-8') as f:
        before_text = f.read()
    with open(after_path, 'r', encoding='utf-8') as f:
        after_text = f.read()
    return check_texts(before_text, after_text)


def check_texts(before_text, after_text):
    before_refs = extract_refs(before_text)
    after_refs = extract_refs(after_text)
    changed, added, removed = diff_refs(before_refs, after_refs)

    # ===== 汇总 =====
    n_before = len(before_refs)
    n_after = len(after_refs)
    print('=' * 60)
    print('参考文献还原校验：')
    print(f'  降重前条目数：{n_before}  |  降重后条目数：{n_after}')
    print('=' * 60)

    if not before_refs and not after_refs:
        print('⚠️  两版都未检测到「参考文献」章节，无法比对。')
        print('  请确认文件包含参考文献段（如 "## 参考文献"）。')
        return 'WARN'

    issues = []
    if changed:
        print(f'\n❌ 检测到 {len(changed)} 条参考文献被改动（违反红线！）：')
        for num, b, a, sim in changed:
            print(f'  [{num}] 相似度 {sim}')
            print(f'      原：{b[:60]}')
            print(f'      新：{a[:60]}')
        issues.append(f'changed={len(changed)}')
    else:
        print('\n✅ 参考文献段无内容改动。')

    if removed:
        print(f'\n⚠️  检测到 {len(removed)} 条参考文献消失：')
        for num, b, _ in removed[:10]:
            print(f'  [{num}] {str(b)[:50]}')
        issues.append(f'removed={len(removed)}')
    if added:
        print(f'\n⚠️  检测到 {len(added)} 条新增参考文献（可能只是编号重排，请人工确认）：')
        for num, _, a in added[:10]:
            print(f'  [{num}] {str(a)[:50]}')
        issues.append(f'added={len(added)}')

    if changed:
        print('\n🔴 结论：FAIL —— 存在被改动的参考文献，请先还原，禁止带伤二次查重！')
        print('   还原方法：对比上面"原/新"，把新内容改回原样（术语/数据/引用格式必须原封不动）。')
        return 'FAIL'
    elif removed:
        print('\n🟡 结论：WARN —— 存在消失的参考文献（疑似误删），请人工确认后处理。')
        return 'WARN'
    else:
        print('\n✅ 结论：PASS —— 参考文献段完好，可进入二次查重。')
        return 'PASS'


# ============ 4. Demo ============

def run_demo():
    before_text = """# 论文

## 正文
本研究基于 FAHP 与熵权法，构建综合评价模型。

## 参考文献
[1] 张三. 基于模糊层次分析法的综合评价研究[J]. 系统工程, 2020.
[2] 李四. 熵权法在工程管理中的应用[J]. 管理科学, 2021.
[3] Wang, L. Research on Software Implementation Project[J]. IEEE Access, 2022.
"""
    # 正常情况：降重只改正文，不动参考文献
    after_text_ok = """# 论文（降重后）

## 正文
本研究依托于模糊层次分析法与熵权法，搭建了综合评价模型，用以解决工程管理中的多准则决策难题。

## 参考文献
[1] 张三. 基于模糊层次分析法的综合评价研究[J]. 系统工程, 2020.
[2] 李四. 熵权法在工程管理中的应用[J]. 管理科学, 2021.
[3] Wang, L. Research on Software Implementation Project[J]. IEEE Access, 2022.
"""
    # 事故情况：降重工具越界把参考文献[1]标题也改了
    after_text_bad = """# 论文（降重后）

## 正文
本研究依托于模糊层次分析法与熵权法，搭建了综合评价模型，用以解决工程管理中的多准则决策难题。

## 参考文献
[1] 张三. 依托于模糊层次分析法的综合评价探究[J]. 系统工程, 2020.
[2] 李四. 熵权法在工程管理中的应用[J]. 管理科学, 2021.
[3] Wang, L. Research on Software Implementation Project[J]. IEEE Access, 2022.
"""
    print('\n########## Demo A：正常降重（参考文献应完好） ##########')
    print('>>> 降重前正文改了，参考文献[1]中文标题被误改成"依托于...探究"（模拟事故）:\n')
    r = check_texts(before_text, after_text_bad)
    assert r == 'FAIL', f'Demo A 应 FAIL，实际 {r}'

    print('\n\n########## Demo B：降重只改正文（参考文献应 PASS） ##########')
    print('>>> 正文改了，参考文献段原封不动:\n')
    r = check_texts(before_text, after_text_ok)
    assert r == 'PASS', f'Demo B 应 PASS，实际 {r}'
    print('\n✅ demo 全部通过（能识别参考文献被误改，也能放行正常降重）')


# ============ 5. CLI ============

def main(argv=None):
    parser = argparse.ArgumentParser(description='降重前后参考文献还原校验（防 P0-1 事故）')
    parser.add_argument('--before', help='降重前的论文文件（md/docx 转文本）')
    parser.add_argument('--after', help='降重后的论文文件')
    parser.add_argument('--demo', action='store_true', help='跑自带 demo')
    args = parser.parse_args(argv)

    if args.demo:
        run_demo()
        return 0

    if not (args.before and args.after):
        parser.error('需要 --before 和 --after，或用 --demo')

    for p in (args.before, args.after):
        if not os.path.exists(p):
            print(f'❌ 文件不存在：{p}')
            return 1

    result = check_files(args.before, args.after)
    # 退出码三态：PASS=0 放行 / FAIL=1 阻塞（参考文献被改）/ WARN=2 阻塞（参考文献疑似消失，需人工确认）
    # 原则：只要不是 PASS（含 WARN），都不允许进入二次查重
    return {'PASS': 0, 'FAIL': 1, 'WARN': 2}.get(result, 1)


if __name__ == '__main__':
    sys.exit(main())
