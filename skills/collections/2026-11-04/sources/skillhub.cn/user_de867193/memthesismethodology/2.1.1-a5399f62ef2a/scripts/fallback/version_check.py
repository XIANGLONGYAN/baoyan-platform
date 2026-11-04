#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段卡 20（项目知识库）配套的「论文多文件版本一致性自查」脚本 —— 纯标准库，零依赖。

解决什么问题：
    论文是多文件项目（主文件 / 开题报告 / 目录框架 / 文献综述 / 答辩 PPT 互相引用），
    只靠文件名里一个「终稿」「最新」字样，迟早出现「PPT 引的是三版前的数字」这类错位。
    本脚本把卡 20「论文文件版本管理」那套手工规矩（命名规范 + VERSIONS.md 对照表 +
    交付前三处核对）变成可自动跑的一道闸门。

它做三件事（顺序不可颠倒）：
    1. 扫目录：解析文件名里的 版本号(v主.次) / 状态词 / 日期
    2. 读对照表：解析 VERSIONS.md 的版本登记行与同步状态
    3. 对账：文件名版本 ↔ 对照表登记 ↔ 主文件版本，逐项给出 高 / 中 / 提示 三级结论

用法：
    python version_check.py --dir ./论文
    python version_check.py --dir . --versions VERSIONS.md -o 版本检查报告.md
    python version_check.py --dir . -f json
    python version_check.py --demo

档位（三选一，默认「标准档」）：
    --strict    更严：未纳管的交付物也升为中优先级问题
    --lenient   更松：允许用自己的后缀代替状态词（如「上标交叉引用版」）、不写日期、
                暂时不建 VERSIONS.md —— 这三类只当提示，不计入问题
                ⚠️ 版本错位、禁词写法、未登记版本、未同步项在宽松档下**依然照报**，
                   宽松放的是「命名习惯」，不是「版本对不对得上」

也可作为模块 import（import 无副作用）：
    import version_check
    rc = version_check.main(['--dir', '.'])        # rc: 0 / 1 / 2

退出码（与 check_format.py / check_consistency.py 一致，供卡 24 统一判断）：
    0 = 无高优先级问题
    1 = 有高优先级问题
    2 = 运行错误（目录不存在 / 对照表不可读）/ 参数错误

与 check_consistency.py 的分工（别混淆，两件事）：
    本脚本查「版本号层面」的一致  —— 文件名、对照表、主文件三者对不对得上；
    check_consistency.py 查「论文内容层面」的数字一致 —— 章节间同一指标、表格勾稽、结论追溯。
    两个都跑，才覆盖卡 20 交付前三处核对（版本一致 / 引用同步 / 数字一致）。
"""
import sys
import os
import re
import json
import argparse
import datetime

# 状态词白名单（与 stages/20-项目知识库.md「文件命名规范」表保持一致，改一处要改两处）
STATUS_WORDS = ('初稿', '修改稿', '评审修改稿', '送审稿', '定稿')

# 版本号位置的禁词 —— 「无法排序、无法对照」的那类写法
BANNED_WORDS = ('最终版', '最新版', '终版', '终稿', '最终', '最新', '打死不改版', '完整版')

# 文件名里允许被扫描为「交付物」的扩展名
DOC_EXTS = ('.docx', '.doc', '.pdf', '.pptx', '.ppt', '.xlsx', '.xls')

# 主文件识别关键词（自动判断时用；显式指定 --main 优先）
MAIN_HINTS = ('论文', '学位论文', '毕业设计')
# 明确不算主文件的衍生词 —— 防止「开题报告_…论文…」被误判成主文件
DERIV_HINTS = ('开题', '综述', '框架', 'PPT', 'ppt', '答辩', '申报', '汇报', '投稿')

VER_RE = re.compile(r'v(\d+)\.(\d+)')
DATE8_RE = re.compile(r'\b(20\d{2})(\d{2})(\d{2})\b')
DATE_DASH_RE = re.compile(r'\b(20\d{2})-(\d{2})-(\d{2})\b')
SYNC_BAD = re.compile(r'[⚠❌✖×]')

# 档位标签 —— 报告头必须显示当前档位。同一目录在标准 / 严格 / 宽松三档下结论不同，
# 不标档位的话，两份报告数字不一样会被读成「脚本时好时坏」。
PROFILE_LABEL = {'standard': '标准档（默认）',
                 'strict': '严格档（--strict：未纳管的交付物也计为问题）',
                 'lenient': '宽松档（--lenient：自定义后缀代替状态词 / 缺日期 / 无对照表，只当提示）'}


# ---------------------------------------------------------------- 文件名解析

def parse_filename(name):
    """解析交付物文件名。

    返回 dict：{'name','ext','stem','base','version','major','minor','status','date','warnings'}
    若无版本号，version 为 None（仍返回对象，交给调用方决定是否算「未纳管」）。
    """
    stem, ext = os.path.splitext(name)
    rec = {'name': name, 'ext': ext.lower(), 'stem': stem, 'base': stem,
           'version': None, 'major': None, 'minor': None,
           'status': None, 'date': None, 'free_tail': [], 'warnings': []}

    m = VER_RE.search(stem)
    if not m:
        # 无版本号：整个 stem 当 base，只检查禁词
        for w in BANNED_WORDS:
            if w in stem:
                rec['warnings'].append('文件名含禁词「%s」' % w)
        return rec

    rec['major'] = int(m.group(1))
    rec['minor'] = int(m.group(2))
    rec['version'] = '%d.%d' % (rec['major'], rec['minor'])
    rec['base'] = stem[:m.start()].rstrip('_- 	')

    tail = stem[m.end():]                      # 版本号之后的片段，如「_评审修改稿_20260928」
    parts = [p for p in re.split(r'[_\-\s]+', tail) if p]

    for p in parts:
        if p in STATUS_WORDS and rec['status'] is None:
            rec['status'] = p
            continue
        d = DATE8_RE.fullmatch(p) or DATE_DASH_RE.fullmatch(p)
        if d and rec['date'] is None:
            rec['date'] = '%s-%s-%s' % d.groups()
            continue
        # 既不是状态词也不是日期 —— 作者名 / 学院名 / 自定义后缀（如「上标交叉引用版」「格式规范版」）。
        # 记下来供宽松档判断：有自定义后缀 ＝ 作者用自己的方式标了版本含义，不算「没标」。
        rec['free_tail'].append(p)

    # 版本号前后的禁词（如「论文最终版_v1.9_…」仍是禁词写法）
    for w in BANNED_WORDS:
        if w in stem:
            rec['warnings'].append('文件名含禁词「%s」' % w)

    if rec['status'] is None:
        rec['warnings'].append('文件名缺状态词（%s 之一）' % ' / '.join(STATUS_WORDS))
    if rec['date'] is None:
        rec['warnings'].append('文件名缺日期（YYYYMMDD）')
    return rec


def looks_like_deliverable(rec):
    """是不是「该有版本号的交付物」——用于决定无版本号时要不要提示。

    两类都算：① 名字命中交付物关键词；② 名字含禁词（`未命名最终版.docx` 这种
    正是最该被点名的，不能因为不含关键词就放过）。
    参考文献 PDF 之类的非交付物通常两者都不命中，于是不进清单，避免噪音。
    """
    if rec['ext'] not in DOC_EXTS:
        return False
    blob = rec['stem']
    if any(h in blob for h in MAIN_HINTS + DERIV_HINTS):
        return True
    return any(w in blob for w in BANNED_WORDS)


def pick_main_file(records):
    """自动挑主文件：名字命中 MAIN_HINTS、不被 DERIV_HINTS 命中、取版本号最大者。"""
    cands = []
    for r in records:
        if r['version'] is None or r['ext'] not in ('.docx', '.doc'):
            continue
        if not any(h in r['stem'] for h in MAIN_HINTS):
            continue
        if any(h in r['stem'] for h in DERIV_HINTS):
            continue
        cands.append(r)
    if not cands:
        cands = [r for r in records if r['version'] is not None and r['ext'] in ('.docx', '.doc')]
    if not cands:
        return None
    return max(cands, key=lambda r: (r['major'], r['minor']))


# ---------------------------------------------------------------- VERSIONS.md 解析

def parse_versions_md(path):
    """解析 VERSIONS.md 的版本-内容对照表。

    返回 dict：{'found':bool,'rows':[{'version','date','change','files','sync','sync_ok'}],
                'header':[...],'warnings':[...]}
    只认「表头含『版本』」的第一张表；其余表格忽略（避免抓到改动记录之外的杂表）。
    """
    out = {'found': False, 'rows': [], 'header': [], 'warnings': []}
    try:
        with open(path, encoding='utf-8-sig', errors='replace') as fh:
            lines = fh.read().splitlines()
    except OSError as exc:
        out['warnings'].append('对照表读取失败：%s' % exc)
        return out

    out['found'] = True
    header_idx = None
    for i, ln in enumerate(lines):
        if ln.strip().startswith('|') and '版本' in ln and not VER_RE.search(ln.split('|')[1] if len(ln.split('|')) > 1 else ''):
            header_idx = i
            break
    if header_idx is None:
        out['warnings'].append('未在对照表里找到含「版本」列的表头')
        return out

    header = [c.strip() for c in lines[header_idx].strip().strip('|').split('|')]
    out['header'] = header
    for key in ('版本', '日期', '同步状态'):
        if not any(key in h for h in header):
            out['warnings'].append('对照表表头缺「%s」列' % key)

    for ln in lines[header_idx + 1:]:
        s = ln.strip()
        if not s.startswith('|'):
            if out['rows']:
                break                      # 表格结束
            continue
        cells = [c.strip() for c in s.strip('|').split('|')]
        if re.fullmatch(r'[:\-\s|]+', s.strip('|')):      # 分隔行 |:--|
            continue
        m = VER_RE.search(cells[0]) if cells else None
        if not m:
            continue
        sync = cells[-1] if len(cells) >= 2 else ''
        # ⚠️ 同步状态判定看「坏符号」而不是「好符号」：一行可能写成
        #    「✅ PPT 已同步；⚠️ 综述待改」——只要出现 ⚠/❌ 就是未同步。
        #    反过来「只认 ✅」会把用户写的「已同步」纯文字判成未同步（假报警）。
        bad = SYNC_BAD.search(sync) is not None
        out['rows'].append({
            'version': '%d.%d' % (int(m.group(1)), int(m.group(2))),
            'major': int(m.group(1)), 'minor': int(m.group(2)),
            'cells': cells,
            'change': cells[2] if len(cells) > 2 else '',
            'sync': sync,
            'sync_ok': not bad,
        })
    return out


# ---------------------------------------------------------------- 检查

def _issue(id_, level, title, detail):
    return {'id': id_, 'level': level, 'title': title, 'detail': detail}


def run_checks(records, unmanaged, reg, main_rec, strict=False, lenient=False):
    """逐项对账，返回 issues 列表。level ∈ {'high','mid','info'}。

    strict / lenient 只影响「命名习惯类」检查项的严重级别，不影响「版本对不对得上」：
        严格档 → V-9 升为中；宽松档 → V-2（自定义后缀豁免）/ V-3 / V-10 降为提示。
        两者互斥，由 main() 把关（同时给要报错，不静默取其一）。
    """
    issues = []
    by_ver = {r['version']: r for r in reg['rows'] if r['version']}

    # V-1 文件名含禁词 —— 「最终版/最新/终稿」这类无法排序的写法
    # ⚠️ 扫描范围必须含 unmanaged：`未命名最终版.docx` 这种没有版本号、只有禁词的
    #    文件才是最该被点名的，第一版只扫 records 把它漏了（只剩 V-9 一条轻提示）。
    hits = [r for r in (records + unmanaged) if any('禁词' in w for w in r['warnings'])]
    if hits:
        issues.append(_issue(
            'V-1', 'high', '文件名用了无法排序的版本写法',
            ['`%s` —— %s' % (r['name'], '；'.join(w for w in r['warnings'] if '禁词' in w))
             for r in hits]
            + ['改用 `_v{主}.{次}_{状态}_{日期}` 形式（状态词五选一：%s）' % ' / '.join(STATUS_WORDS)]))

    # V-2 状态词不在白名单（有版本号但状态词缺失/自造）
    # PPT / 表格类不检查状态词：卡 20 的示例本身写作 `答辩PPT_v1.9_20260928.pptx`，
    # 这类文件没有「初稿/送审稿」的阶段语义，报了就是假阳性。
    # 宽松档（--lenient）：版本号后已有自定义后缀（「上标交叉引用版」「格式规范版」这类）
    #    ＝作者用自己的方式标了版本含义，不算缺；只有「版本号后什么都不写」才提示，且降为提示级。
    no_status_ext = ('.pptx', '.ppt', '.xlsx', '.xls')
    hits = [r for r in records if r['version'] and r['status'] is None
            and r['ext'] not in no_status_ext
            and any('缺状态词' in w for w in r['warnings'])]
    if lenient:
        hits = [r for r in hits if not r['free_tail']]
    if hits:
        detail = ['`%s`' % r['name'] for r in hits]
        detail.append('状态词五选一：%s（不确定就留在上一档，别自造）' % ' / '.join(STATUS_WORDS))
        detail.append('PPT / 表格类无阶段语义，已豁免本项')
        if lenient:
            detail.append('宽松档：版本号后写了自定义后缀的已豁免，只报「版本号后为空」的')
        issues.append(_issue('V-2', 'info' if lenient else 'mid',
                             '文件名缺状态词或用了自造状态词', detail))

    # V-3 缺日期（宽松档降为提示：日期只影响排序与追溯，不影响版本号本身对不对得上）
    hits = [r for r in records if r['version'] and r['date'] is None
            and any('缺日期' in w for w in r['warnings'])]
    if hits:
        detail = ['`%s`' % r['name'] for r in hits]
        detail.append('补 `_YYYYMMDD`，且与 VERSIONS.md 登记日一致（日期对不上，追溯就断了）')
        if lenient:
            detail.append('宽松档：降为提示 —— 日期不影响版本号对账，但对照表里的登记日仍要写')
        issues.append(_issue('V-3', 'info' if lenient else 'mid', '文件名缺日期', detail))

    # V-4 文件名版本在对照表里没有登记 —— 「对照表里没有的版本等于不存在」
    if reg['found']:
        hits = [r for r in records if r['version'] and r['version'] not in by_ver]
        if hits:
            issues.append(_issue(
                'V-4', 'high', '文件版本未在 VERSIONS.md 登记',
                ['`%s` → v%s' % (r['name'], r['version']) for r in hits]
                + ['卡 20 原话：对照表里没有的版本等于不存在。改完先登记，再关闭文档。']))

    # V-5 对照表里存在未同步项
    if reg['rows']:
        bad = [row for row in reg['rows'] if not row['sync_ok']]
        if bad:
            issues.append(_issue(
                'V-5', 'high', 'VERSIONS.md 里有未同步（⚠️/❌）的版本',
                ['v%s ｜ %s ｜ %s' % (row['version'], row['change'][:28], row['sync'])
                 for row in bad]
                + ['未同步的文件是下一轮的第一件事——交付前必须清零']))

    # V-6（核心）衍生文件版本与主文件不一致 —— 「PPT 引的是三版前的数字」
    # ⚠️ 必须跳过与主文件同名（同 base）的旧版本：`论文_v1.5_初稿.docx` 与
    #    `论文_v1.9_修改稿.docx` 的关系是「同一交付物的历史版本」（归 V-8 管），
    #    不是「衍生文件落后主文件」。第一版没跳过，一目录两版论文就连报两条假错位。
    if main_rec and main_rec['version']:
        drift = []
        for r in records:
            if r is main_rec or not r['version']:
                continue
            if r['base'] == main_rec['base']:
                continue
            if r['major'] != main_rec['major']:
                drift.append('`%s` v%s —— 主版本号为 %d，主文件已是 %d（跨主版本，最危险）'
                             % (r['name'], r['version'], r['major'], main_rec['major']))
            elif r['minor'] < main_rec['minor']:
                drift.append('`%s` v%s —— 落后主文件 v%s 共 %d 个次版本'
                             % (r['name'], r['version'], main_rec['version'],
                                main_rec['minor'] - r['minor']))
            elif r['minor'] > main_rec['minor']:
                drift.append('`%s` v%s —— 比主文件 v%s 还新（衍生文件不能超前主文件）'
                             % (r['name'], r['version'], main_rec['version']))
        if drift:
            issues.append(_issue(
                'V-6', 'high', '衍生文件 / 其它交付物与主文件版本不一致（版本错位）',
                ['主文件：`%s` → v%s' % (main_rec['name'], main_rec['version'])] + drift
                + ['文件的版本号 = 它基于的主文件版本号，不是自己的修改次数；'
                   '主文件自身的历史版本不在此列（见 V-8）']))

    # V-7 同一主版本内次版本号跳号（可能是漏登记，也可能是真跳了）
    if reg['rows']:
        minors = {}
        for row in reg['rows']:
            minors.setdefault(row['major'], set()).add(row['minor'])
        gaps = []
        for maj, ms in sorted(minors.items()):
            if len(ms) < 2:
                continue
            for x in range(min(ms), max(ms)):
                if x not in ms:
                    gaps.append('v%d.%d 缺号（区间 v%d.%d — v%d.%d）' % (maj, x, maj, min(ms), maj, max(ms)))
        if gaps:
            issues.append(_issue(
                'V-7', 'info', '对照表里次版本号有跳号',
                gaps + ['若确实跳过了，忽略本条；若是漏登记，补上那一行']))

    # V-8 同一交付物存在多个历史版本（提示归档，不是错）
    groups = {}
    for r in records:
        if r['version']:
            groups.setdefault((r['base'], r['ext']), []).append(r)
    multi = {k: v for k, v in groups.items() if len(v) > 1}
    if multi:
        detail = []
        for (base, ext), rs in sorted(multi.items()):
            rs = sorted(rs, key=lambda r: (r['major'], r['minor']))
            detail.append('%s%s —— %s' % (base, ext, ' / '.join('v%s' % r['version'] for r in rs)))
        issues.append(_issue(
            'V-8', 'info', '同一文件存在多个历史版本',
            detail + ['留最新一版在交付目录，旧版移进 `历史版本/` 子目录（避免误发旧版）']))

    # V-9 无版本号的疑似交付物（未纳管）—— 已被 V-1 点过名的禁词文件不再重复列
    rest = [r for r in unmanaged if not any('禁词' in w for w in r['warnings'])]
    if rest:
        issues.append(_issue(
            'V-9', 'mid' if strict else 'info', '疑似交付物没有版本号（未纳管）',
            ['`%s`' % r['name'] for r in rest]
            + ['交付物都要带版本号，否则无从对照；不是交付物可忽略本条']))

    # V-10 对照表自身的问题（未找到 / 缺列）
    # 宽松档下「暂时没建表」降为提示：一个人写的时候不建表也能跑（V-4/V-5/V-7 自动跳过）；
    # 但一旦要送导师 / 送审 / 多人协作，表就得补上，否则版本无从追溯。
    if not reg['found']:
        detail = ['在交付目录放一份 VERSIONS.md（模板见卡 20），否则版本无从核对']
        if lenient:
            detail.append('宽松档：降为提示 —— 自用可以先不建；要送审或多人协作时建议补上')
        issues.append(_issue('V-10', 'info' if lenient else 'mid',
                             '未找到 VERSIONS.md 版本对照表', detail))
    elif reg['warnings']:
        issues.append(_issue('V-10', 'mid', '对照表结构有点问题', reg['warnings']))

    order = {'high': 0, 'mid': 1, 'info': 2}
    issues.sort(key=lambda x: order.get(x['level'], 9))
    return issues


# ---------------------------------------------------------------- 渲染

def render_md(rep):
    out = []
    out.append('# 版本一致性检查报告')
    out.append('')
    out.append('- 扫描目录：`%s`' % rep['dir'])
    out.append('- 版本对照表：%s' % ('`%s`（登记 %d 个版本）' % (rep['versions_file'], len(rep['registered']))
                                    if rep['versions_file'] else '**未找到**'))
    out.append('- 主文件：%s' % ('`%s` → v%s' % (rep['main']['name'], rep['main']['version'])
                                  if rep['main'] else '**未识别（可用 --main 指定）**'))
    out.append('- 扫描到带版本号的文件：%d 个；未纳管（无版本号）交付物：%d 个'
               % (len(rep['scanned']), len(rep['unmanaged'])))
    out.append('- 检查档位：%s' % PROFILE_LABEL[rep['profile']])
    out.append('')
    c = rep['counts']
    out.append('## 结论')
    out.append('')
    if c['high']:
        out.append('**%d 项高优先级问题**（交付前必须处理）· %d 项中优先级 · %d 项提示'
                   % (c['high'], c['mid'], c['info']))
    elif c['mid']:
        out.append('无高优先级问题 · **%d 项中优先级** · %d 项提示' % (c['mid'], c['info']))
    else:
        out.append('**通过**：无高优先级与中优先级问题（%d 项提示）' % c['info'])
    out.append('')

    if rep['issues']:
        out.append('## 逐项明细')
        out.append('')
        label = {'high': '高', 'mid': '中', 'info': '提示'}
        for it in rep['issues']:
            out.append('### [%s] %s %s' % (label[it['level']], it['id'], it['title']))
            out.append('')
            for d in it['detail']:
                out.append('- %s' % d)
            out.append('')

    if rep['scanned']:
        out.append('## 文件版本清单')
        out.append('')
        out.append('| 文件 | 版本 | 状态词 | 日期 | VERSIONS 登记 |')
        out.append('|:--|:--|:--|:--|:--|')
        for r in sorted(rep['scanned'], key=lambda x: (x['major'], x['minor'], x['name'])):
            reg = ''
            if rep['registered']:
                hit = [x for x in rep['registered'] if x['version'] == r['version']]
                reg = ('✅ 已登记' + ('（%s）' % hit[0]['sync'][:16] if hit and hit[0]['sync'] else '')) if hit else '❌ 未登记'
            out.append('| `%s` | v%s | %s | %s | %s |'
                       % (r['name'], r['version'], r['status'] or '—', r['date'] or '—', reg))
        out.append('')

    if rep['unmanaged']:
        out.append('## 未纳管文件（无版本号）')
        out.append('')
        for r in rep['unmanaged']:
            out.append('- `%s`' % r['name'])
        out.append('')

    out.append('---')
    out.append('')
    out.append('> 本报告只覆盖「版本号层面」的一致。')
    out.append('> 卡 20 交付前三处核对的第三条「数字一致」（摘要与正文/表格的关键数字）请另跑：')
    out.append('> `python scripts/fallback/check_consistency.py --file 论文.docx`')
    return '\n'.join(out) + '\n'


def render_text(rep):
    """纯文本版（无 Markdown 标记），适合直接贴进聊天窗口或终端看。"""
    c = rep['counts']
    out = ['版本一致性检查报告',
           '=' * 30,
           '扫描目录：%s' % rep['dir'],
           '版本对照表：%s' % (rep['versions_file'] or '未找到'),
           '主文件：%s' % ('%s -> v%s' % (rep['main']['name'], rep['main']['version'])
                           if rep['main'] else '未识别（可用 --main 指定）'),
           '带版本号文件 %d 个；未纳管交付物 %d 个' % (len(rep['scanned']), len(rep['unmanaged'])),
           '检查档位：%s' % PROFILE_LABEL[rep['profile']],
           '',
           '结论：高优先级 %d 项 / 中优先级 %d 项 / 提示 %d 项' % (c['high'], c['mid'], c['info']),
           '']
    label = {'high': '高', 'mid': '中', 'info': '提示'}
    for it in rep['issues']:
        out.append('[%s] %s %s' % (label[it['level']], it['id'], it['title']))
        for d in it['detail']:
            out.append('    - ' + d)
        out.append('')
    if rep['scanned']:
        out.append('文件版本清单：')
        for r in sorted(rep['scanned'], key=lambda x: (x['major'], x['minor'], x['name'])):
            out.append('    v%-5s %-22s %s' % (r['version'], r['status'] or '—', r['name']))
        out.append('')
    out.append('（本报告只覆盖版本号层面；数字一致请另跑 check_consistency.py --file 论文.docx）')
    return '\n'.join(out) + '\n'


def counts_of(issues):
    return {'high': sum(1 for i in issues if i['level'] == 'high'),
            'mid': sum(1 for i in issues if i['level'] == 'mid'),
            'info': sum(1 for i in issues if i['level'] == 'info')}


# ---------------------------------------------------------------- 主流程

def collect(target_dir, versions_path, recursive, main_name, strict, lenient, ext_filter):
    """返回 (records, unmanaged, reg, main_rec, issues, versions_path)；出错时 issues 为 None。"""
    files = _iter_files(target_dir, recursive, ext_filter)
    if files is None:                       # 目录不可读，_iter_files 已报错
        return None, None, None, None, None, None

    records, unmanaged = [], []
    for path in files:
        rec = parse_filename(os.path.basename(path))
        if rec['version']:
            records.append(rec)
        elif looks_like_deliverable(rec):
            unmanaged.append(rec)

    if versions_path is None:
        for cand in ('VERSIONS.md', '版本记录.md', '版本管理.md'):
            p = os.path.join(target_dir, cand)
            if os.path.isfile(p):
                versions_path = p
                break
    reg = parse_versions_md(versions_path) if versions_path else {'found': False, 'rows': [], 'header': [], 'warnings': []}

    if main_name:
        main_rec = next((r for r in records if r['name'] == main_name), None)
        if main_rec is None:
            _err('[ERROR] --main 指定的文件没在扫描结果里找到：%s' % main_name)
            _err('        已扫到：%s' % ('、'.join(r['name'] for r in records) or '（无）'))
            return None, None, None, None, None, None
    else:
        main_rec = pick_main_file(records)

    issues = run_checks(records, unmanaged, reg, main_rec, strict=strict, lenient=lenient)
    return records, unmanaged, reg, main_rec, issues, versions_path


def _iter_files(target_dir, recursive, ext_filter):
    """产出文件路径列表；跳过隐藏目录与常见垃圾/归档目录。目录不可读时返回 None。"""
    skip_dirs = {'__pycache__', '.git', 'node_modules', '历史版本', 'history', 'old'}
    if not recursive:
        try:
            names = sorted(os.listdir(target_dir))
        except OSError as exc:
            _err('[ERROR] 目录不可读：%s（%s）' % (target_dir, exc))
            return None
        return [os.path.join(target_dir, n) for n in names
                if os.path.isfile(os.path.join(target_dir, n))
                and os.path.splitext(n)[1].lower() in ext_filter]
    out = []
    for dp, dn, fn in os.walk(target_dir):
        dn[:] = sorted(d for d in dn if d not in skip_dirs and not d.startswith('.'))
        for f in sorted(fn):
            if os.path.splitext(f)[1].lower() in ext_filter:
                out.append(os.path.join(dp, f))
    return out


def _err(msg):
    sys.stderr.write(msg + '\n')


def build_parser():
    ap = argparse.ArgumentParser(
        prog='version_check.py',
        description='论文多文件版本一致性自查（文件名版本 ↔ VERSIONS.md ↔ 主文件）',
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dir', '-d', default='.', help='要扫描的目录（默认当前目录）')
    ap.add_argument('--versions', '-V', default=None,
                    help='VERSIONS.md 路径（默认在 --dir 下按 VERSIONS.md / 版本记录.md / 版本管理.md 查找）')
    ap.add_argument('--main', '-m', default=None,
                    help='显式指定主文件名（默认按名字含「论文」且不含「开题/综述/PPT」自动识别）')
    ap.add_argument('--recursive', '-r', action='store_true', help='递归扫描子目录')
    ap.add_argument('--ext', default=None,
                    help='只扫这些扩展名，逗号分隔（默认 docx,doc,pdf,pptx,ppt,xlsx,xls）')
    ap.add_argument('--strict', action='store_true',
                    help='更严：把「未纳管交付物」也升为中优先级')
    ap.add_argument('--lenient', action='store_true',
                    help='更松：允许自定义后缀代替状态词、不写日期、暂不建 VERSIONS.md（三类只当提示）')
    ap.add_argument('--format', '-f', choices=('md', 'text', 'json'), default='md',
                    help='输出格式（默认 md）')
    ap.add_argument('--out', '-o', default=None, help='输出到文件（默认打印到 stdout）')
    ap.add_argument('--demo', action='store_true', help='用内置样例跑一遍，验证脚本可用')
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)

    # ⚠️ 两档同时给必须**报错**，不能静静以某一个为准 —— 那又是「参数悄悄失效」（约定 29）：
    #    用户以为跑的是宽松档，拿到的却是严格档结论，而且退出码还一样，根本看不出来。
    if args.strict and args.lenient:
        _err('[ERROR] --strict 与 --lenient 互斥，二选一。')
        _err('        --strict＝更严（未纳管交付物也算问题）；--lenient＝更松（缺状态词/日期只提示）。')
        return 2

    # ⚠️ demo 也要走统一输出：原先 `--demo` 直接 return，`--demo -o 报告.md`
    #    会被静默忽略（只打印不落盘）——又是「参数悄悄失效」，一并收进 _emit。
    #    demo 同样吃 --strict / --lenient，否则「换了参数但结果没变」，验证等于没做。
    if args.demo:
        return _emit(_demo_report(args.strict, args.lenient), args)

    target = args.dir
    if not os.path.isdir(target):
        _err('[ERROR] --dir 不是有效目录：%s' % target)
        _err('        换成存在的目录，或用 `--demo` 先看样例输出。')
        return 2

    if args.versions and not os.path.isfile(args.versions):
        _err('[ERROR] --versions 指定的对照表不存在：%s' % args.versions)
        _err('        省略该参数则由脚本在 --dir 下自动查找。')
        return 2

    # ⚠️ 判据用 `is not None` 而不是真值：`--ext ""` 也是「用户显式给了参数」，
    #    按真值判会静默退回默认扩展名，把「参数写错」伪装成「正常跑完」（约定 29）。
    if args.ext is not None:
        ext_filter = []
        for part in args.ext.split(','):
            p = part.strip().lower()
            if p:
                ext_filter.append(p if p.startswith('.') else '.' + p)
        if not ext_filter:
            _err('[ERROR] --ext 没解析出任何扩展名：%r' % args.ext)
            _err('        写法示例：--ext docx,pdf（逗号分隔，带不带点都行）')
            return 2
    else:
        ext_filter = list(DOC_EXTS)

    records, unmanaged, reg, main_rec, issues, vpath = collect(
        target, args.versions, args.recursive, args.main, args.strict, args.lenient, ext_filter)
    if issues is None:                      # collect 内部已报错（目录不可读 / --main 找不到）
        return 2
    if not records and not unmanaged:
        _err('[WARN] 在 %s 下没扫到任何 %s 文件 —— 先确认目录对不对，再当结论。'
             % (target, '/'.join(ext_filter)))

    rep = {'dir': os.path.abspath(target),
           'versions_file': os.path.abspath(vpath) if vpath else None,
           'scanned': records, 'unmanaged': unmanaged,
           'registered': reg['rows'], 'main': main_rec,
           'profile': 'lenient' if args.lenient else ('strict' if args.strict else 'standard'),
           'issues': issues, 'counts': counts_of(issues)}
    return _emit(rep, args)


def _json_payload(rep):
    main = rep['main']
    return {'dir': rep['dir'], 'profile': rep['profile'], 'versionsFile': rep['versions_file'],
            'main': (main['name'] if main else None),
            'scanned': [{k: r[k] for k in ('name', 'version', 'status', 'date', 'ext')}
                        for r in rep['scanned']],
            'unmanaged': [r['name'] for r in rep['unmanaged']],
            'registered': [{'version': x['version'], 'sync': x['sync'], 'syncOk': x['sync_ok']}
                           for x in rep['registered']],
            'issues': rep['issues'], 'counts': rep['counts']}


def _emit(rep, args):
    """按 --format 渲染并按 --out 落盘；返回退出码 0/1/2。"""
    if args.format == 'json':
        text = json.dumps(_json_payload(rep), ensure_ascii=False, indent=2) + '\n'
    elif args.format == 'text':
        text = render_text(rep)
    else:
        text = render_md(rep)

    if args.out:
        try:
            with open(args.out, 'w', encoding='utf-8') as fh:
                fh.write(text)
        except OSError as exc:
            _err('[ERROR] 报告写入失败：%s（%s）' % (args.out, exc))
            return 2
        sys.stdout.write('报告已写入：%s（%d 项高优先级 / %d 项中优先级）\n'
                         % (args.out, rep['counts']['high'], rep['counts']['mid']))
    else:
        sys.stdout.write(text)

    return 1 if rep['counts']['high'] else 0


# ---------------------------------------------------------------- demo

DEMO_FILES = [
    ('论文_v1.9_评审修改稿_20260928.docx', 'main'),
    ('答辩PPT_v1.7_20260920.pptx', 'drift'),
    ('开题报告_v1.9_定稿_20260928.docx', 'ok'),
    ('文献综述_v2.0_修改稿_20260928.docx', 'ahead'),
    ('未命名最终版.docx', 'banned'),
    # ↓ 专门用来演示档位差别：有自定义后缀「正式发放版」、没有日期
    #   标准档 → V-2 + V-3 两条中优先级；宽松档 → V-2 豁免、V-3 降为提示
    ('调研问卷_v1.9_正式发放版.docx', 'free_tail'),
]
DEMO_VERSIONS = [
    '# 版本记录',
    '',
    '| 版本 | 日期 | 改了什么（一句话） | 影响的文件 | 同步状态 |',
    '|:--|:--|:--|:--|:--|',
    '| v1.9 | 2026-09-28 | 按评审意见改 4.2 节指标权重 | 主文件、答辩PPT | ✅ PPT 已同步 |',
    '| v1.8 | 2026-09-20 | 上标交叉引用修复 | 主文件 | ✅ |',
    '| v1.7 | 2026-09-15 | 摘要重写（300→450 字） | 主文件、开题报告 | ⚠️ 开题报告未同步 |',
]


def _demo_report(strict=False, lenient=False):
    """构造内置样例的 rep（不打印、不落盘，交给 _emit 统一输出）。"""
    records, unmanaged = [], []
    for name, tag in DEMO_FILES:
        r = parse_filename(name)
        if r['version']:
            records.append(r)
        else:
            unmanaged.append(r)

    reg = {'found': True, 'rows': [], 'header': [], 'warnings': []}
    for ln in DEMO_VERSIONS:
        cells = [c.strip() for c in ln.strip().strip('|').split('|')]
        m = VER_RE.search(cells[0])
        if m:
            sync = cells[-1]
            reg['rows'].append({'version': '%d.%d' % (int(m.group(1)), int(m.group(2))),
                                'major': int(m.group(1)), 'minor': int(m.group(2)),
                                'cells': cells, 'change': cells[2], 'sync': sync,
                                'sync_ok': (SYNC_BAD.search(sync) is None)})

    main_rec = pick_main_file(records)
    issues = run_checks(records, unmanaged, reg, main_rec, strict=strict, lenient=lenient)
    # 样例里故意留了 3 类问题（PPT 落后 / 综述超前 / 未命名最终版）＋ 1 个未同步登记，
    # 所以正常应当报出高优先级问题（退出码 1）；若返回 0 说明检查项没触发，是脚本坏了。
    # 宽松档只放 V-2/V-3/V-10，高优先级项照报 —— 所以 `--demo --lenient` 退出码仍是 1。
    return {'dir': '（内置样例，未真实扫描磁盘）', 'versions_file': 'VERSIONS.md（内置样例）',
            'scanned': records, 'unmanaged': unmanaged, 'registered': reg['rows'],
            'main': main_rec,
            'profile': 'lenient' if lenient else ('strict' if strict else 'standard'),
            'issues': issues, 'counts': counts_of(issues)}


if __name__ == '__main__':
    sys.exit(main())
