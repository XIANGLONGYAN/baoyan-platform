#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MEM 论文工具包 · 外部依赖 Skill 检测（多平台、自包含、纯标准库）

用途：检查 DEPENDENCIES.md 列出的外部 skill 在当前机器上装没装，
      并明确告诉你「在哪个目录里找的」「名字是怎么对上的」。

为什么要读 SKILL.md 的 frontmatter（勿改回只比目录名）：
    skill 的**目录名与它声明的名字经常不一致**，实测：
      · wzx-09__skillhub            → name: reference-verification
      · paper-deweight-fd__skillhub → name: paper-deweight（少了 -fd）
      · 统筹学                       → name: thinking-framework
      · word-docx                   → name: "Word / DOCX"（slug: word-docx）
    只比目录名会把已装的 skill 报成「未安装」。

为什么要扫多个目录再选（勿改回「第一个存在的就返回」）：
    机器上常有多个 skills 目录，其中某个可能是空的或只装了一两个（实测：
    ~/.openclaw/skills/ 只有 1 个 skill，而 ~/.workbuddy/skills/ 有 59 个）。
    「取第一个存在的」会把空目录当成技能目录，全盘报「未安装」。

用法：
    python check_skills.py                          # 自动探测目录
    python check_skills.py --skills-dir ~/.workbuddy/skills
    python check_skills.py --required-only          # 只看必装
    python check_skills.py --json                   # 结构化输出（供卡片自动化）
    python check_skills.py --strict                 # 任何缺失都算失败

退出码：0 = 必装项齐全 / 1 = 有必装项缺失（--strict 下任何缺失都算）/ 2 = 运行错误
"""
import io
import json
import os
import re
import sys

# ================================================================ 依赖清单
# 依据 DEPENDENCIES.md（权威清单）+ 各阶段卡的实际引用点。
# aliases：该 skill 在其它平台的包名/目录名变体（frontmatter 读不到时的兜底）。
REQUIRED, RECOMMENDED, OPTIONAL = 'required', 'recommended', 'optional'

SKILLS = [
    # ---------------- 🔴 必装：缺了核心检查做不实 ----------------
    dict(name='citation-verifier', level=REQUIRED, desc='单条引用真实性核验',
         cards='卡 01b / 02', install='skillhub install citation-verifier'),
    dict(name='reference-verification', level=REQUIRED, desc='整篇参考文献真伪核验',
         cards='卡 01b / 11 / 24', install='skillhub install reference-verification',
         aliases=['wzx-09']),
    dict(name='paper-deweight-fd', level=REQUIRED, desc='降重 + 降 AI 率',
         cards='卡 12', install='skillhub install paper-deweight-fd',
         aliases=['paper-deweight']),

    # ---------------- 🟡 推荐：装上更省心 ----------------
    dict(name='paper-checker', level=RECOMMENDED, desc='查重 + AI 率检测',
         cards='卡 12 / 11', install='skillhub install paper-checker',
         expect=['scripts/check_paper.py']),
    dict(name='paudyyin-thesis-review-pro', level=RECOMMENDED, desc='学位论文智能评审',
         cards='卡 24', install='skillhub install paudyyin-thesis-review-pro'),
    dict(name='literature-review', level=RECOMMENDED, desc='跨库文献检索',
         cards='卡 02', install='skillhub install literature-review',
         substitutes=['literature-research-pipeline', 'academic-search-zh']),
    dict(name='data-cleaner', level=RECOMMENDED, desc='Excel/CSV 数据清洗',
         cards='卡 04', install='skillhub install data-cleaner',
         substitutes=['excel-studio', 'excel']),
    dict(name='leo-csv-stats-analyzer', level=RECOMMENDED, desc='CSV 统计分析',
         cards='卡 05', install='skillhub install leo-csv-stats-analyzer',
         substitutes=['excel-studio', 'excel']),

    # ---------------- 🟢 可选：进阶用 ----------------
    dict(name='llm-paper-review-generator', level=OPTIONAL, desc='批量 PDF → 中文精读总结',
         cards='卡 02', install='skillhub install llm-paper-review-generator',
         note='需配置 DeepSeek API key'),
    dict(name='pdf-parser-mineru', level=OPTIONAL, desc='PDF → Markdown 高级解析',
         cards='卡 02', install='skillhub install pdf-parser-mineru',
         substitutes=['minimax-pdf', 'pdfkit-py'],
         note='无 GPU 可用内置 scripts/vendor/pdf_parser.py'),
    dict(name='deep-research-pro', level=OPTIONAL, desc='深度调研（多源带引用）',
         cards='卡 00 / 01', install='skillhub install deep-research-pro'),

    # ---------------- 🆕 补充依赖：卡片在用，原清单曾漏记 ----------------
    dict(name='cognitive-tools', level=REQUIRED, desc='逻辑谬误排查 / 论证结构',
         cards='卡 04 / 06 / 16', install='skillhub install cognitive-tools'),
    dict(name='thinking-framework', level=REQUIRED, desc='结构统筹 / 多目标规划',
         cards='卡 04 / 06 / 16', install='skillhub install thinking-framework',
         aliases=['统筹学']),
    dict(name='academic-search-zh', level=RECOMMENDED, desc='中文文献检索式生成',
         cards='卡 01 / 02 / 16', install='skillhub install academic-search-zh'),
    dict(name='pptx-master', level=RECOMMENDED, desc='PPT 生成（SVG/pptx）',
         cards='卡 07 / 18', install='skillhub install pptx-master'),
    dict(name='word-docx', level=RECOMMENDED, desc='Word 生成 / 排版',
         cards='卡 07', install='skillhub install word-docx'),
    dict(name='paper-polish', level=OPTIONAL, desc='论文润色（降重+去AI味+出Word）',
         cards='卡 08 / 14', install='skillhub install paper-polish'),
    dict(name='thesis-review', level=OPTIONAL, desc='论文评审意见生成',
         cards='卡 08 / 14', install='skillhub install thesis-review'),
]

LEVEL_META = [
    (REQUIRED, '🔴 必装', '缺了核心检查做不实'),
    (RECOMMENDED, '🟡 推荐', '装上更省心'),
    (OPTIONAL, '🟢 可选', '进阶用'),
]

# 内置候选目录：按平台优先级排列（前面的优先，命中数相同时取前面的）
DEFAULT_CANDIDATES = [
    ('workbuddy', '~/.workbuddy/skills/'),
    ('openclaw-ws', '~/.openclaw/workspace/skills/'),
    ('openclaw', '~/.openclaw/skills/'),
    ('claude', '~/.claude/skills/'),
    ('claude-config', '~/.config/claude/skills/'),
    ('codex', '~/.codex/skills/'),
    ('hermes', '~/.hermes/skills/'),
]

# 平台包后缀 / 用户前缀：匹配前剥掉
SUFFIX_PAT = re.compile(r'(__skillhub|__clawhub|__builtin|-skillhub)$', re.I)
PREFIX_PAT = re.compile(r'^@user_[0-9a-z]+$', re.I)


# ================================================================ 名字归一化
def norm(name):
    """归一化用于匹配：小写、剥平台后缀、只留字母数字。

    'wzx-09__skillhub' → 'wzx09'
    'Word / DOCX'      → 'worddocx'
    'paper-deweight-fd'→ 'paperdeweightfd'
    """
    s = (name or '').strip().lower()
    s = SUFFIX_PAT.sub('', s)
    s = re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', s)
    return s


def read_frontmatter(skill_md):
    """从 SKILL.md 读出 name / slug（手写解析，不引 yaml 依赖）。

    只扫前 80 行；frontmatter 一旦结束就停止。
    """
    out = {}
    try:
        lines = io.open(skill_md, encoding='utf-8', errors='replace').read().split('\n')[:80]
    except OSError:
        return out
    if not lines or lines[0].strip() != '---':
        return out
    for ln in lines[1:]:
        if ln.strip() == '---':
            break
        m = re.match(r'^(name|slug)\s*:\s*(.+?)\s*$', ln)
        if m:
            v = m.group(2).strip().strip('"\'')
            if v:
                out[m.group(1)] = v
    return out


def scan_dir(root):
    """扫描一个 skills 目录，返回 {归一化键: 目录名} 的索引 + 目录名集合。"""
    index = {}
    dirs = []
    try:
        entries = sorted(os.listdir(root))
    except OSError as e:
        return None, [], str(e)
    for e in entries:
        p = os.path.join(root, e)
        if not os.path.isdir(p):
            continue
        skill_md = os.path.join(p, 'SKILL.md')
        if not os.path.isfile(skill_md):
            # 也可能是嵌套一层（如 skills/<group>/<skill>/）
            continue
        dirs.append(e)
        k = norm(e)
        if k:
            index.setdefault(k, e)
        fm = read_frontmatter(skill_md)
        for key in (fm.get('name'), fm.get('slug')):
            k = norm(key)
            if k:
                index.setdefault(k, e)
    return index, dirs, None


def match_skill(index, dep):
    """在索引里找一个依赖对应的目录名；返回 (目录名, 命中方式) 或 (None, None)。"""
    keys = [dep['name']] + list(dep.get('aliases') or [])
    for k in keys:
        nk = norm(k)
        if nk and nk in index:
            how = '目录名' if norm(index[nk]) == nk else 'name/slug'
            return index[nk], how
    return None, None


def find_best_dir(config, explicit=None, verbose=True):
    """在所有候选目录里选「匹配到的依赖数最多」的那个。

    不再「取第一个存在的就返回」——那会因为一个空目录而全盘误报。
    """
    if explicit:
        e = os.path.expanduser(explicit)
        if not os.path.isdir(e):
            print('❌ 指定目录不存在：%s' % explicit)
            sys.exit(2)
        index, dirs, err = scan_dir(e)
        if err:
            print('❌ 无法读取目录 %s：%s' % (e, err))
            sys.exit(2)
        return e, index, dirs, '手动指定'

    cands = []
    sd = (config or {}).get('skills_dir', {}) or {}
    for c in (sd.get('candidates') or []):
        cands.append((None, c))
    for plat, c in DEFAULT_CANDIDATES:
        cands.append((plat, c))

    # 相对路径（config 里的 "skills/"、"../skills/"）按「本 skill 根目录」解析
    skill_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    seen = set()
    best = None
    scanned = []
    for plat, c in cands:
        full = os.path.expanduser(c)
        if not os.path.isabs(full):
            full = os.path.normpath(os.path.join(skill_root, c))
        full = os.path.normpath(full)
        if full in seen:
            continue
        seen.add(full)
        if not os.path.isdir(full):
            continue
        index, dirs, err = scan_dir(full)
        if err or not dirs:
            if verbose and err is None and not dirs:
                scanned.append((full, 0, 0, '空目录（无 SKILL.md）'))
            continue
        hits = sum(1 for d in SKILLS if match_skill(index, d)[0])
        scanned.append((full, len(dirs), hits, ''))
        if best is None or hits > best[3]:
            best = (full, index, dirs, hits)

    if verbose and len(scanned) > 1:
        print('  （候选目录探测）')
        for full, nd, hits, note in scanned:
            mark = '✅ 选中' if best and full == best[0] else '        '
            print('    %s %-42s skill %-4d 匹配依赖 %d %s'
                  % (mark, full, nd, hits, note))
    if best is None:
        return None, {}, [], None
    return best[0], best[1], best[2], '%d/%d 个依赖命中' % (best[3], len(SKILLS))


# ================================================================ 检查与输出
def check_all(index, skills_dir=None):
    rows = []
    for dep in SKILLS:
        found, how = match_skill(index, dep)
        row = dict(dep)
        row['found_dir'] = found
        row['matched_by'] = how
        row['status'] = 'ok' if found else 'missing'
        # 已装时，核对「阶段卡会直接调用的文件」在不在。
        # 只作提示，不改变 status —— 第三方包结构可能变，不该因此判为未就绪。
        row['missing_files'] = []
        if found and skills_dir:
            for f in (dep.get('expect') or []):
                if not os.path.exists(os.path.join(skills_dir, found, f)):
                    row['missing_files'].append(f)
        # 未安装时，看看有没有「可部分替代」的已装 skill。
        # 只列出来，不下「替代够用」的结论 —— 能力是否等价由人判断。
        row['subs_present'] = []
        if not found:
            for s in (dep.get('substitutes') or []):
                d2, _ = match_skill(index, dict(name=s))
                if d2:
                    row['subs_present'].append((s, d2))
        rows.append(row)
    return rows


def print_report(rows, skills_dir, note, required_only=False):
    print()
    print('📍 技能目录：%s' % skills_dir)
    if note:
        print('   %s' % note)
    print()

    for level, title, sub in LEVEL_META:
        group = [r for r in rows if r['level'] == level]
        if required_only and level != REQUIRED:
            continue
        ok = [r for r in group if r['status'] == 'ok']
        print('%s（%d/%d 已就绪）— %s' % (title, len(ok), len(group), sub))
        for r in group:
            if r['status'] == 'ok':
                by = '（按 %s 匹配）' % r['matched_by'] if r['matched_by'] == 'name/slug' else ''
                print('  🟢 %-32s %-22s ← %s%s'
                      % (r['name'], r['desc'], r['found_dir'], by))
                if r.get('missing_files'):
                    print('       └ ⚠️ 该 skill 内未找到 %s —— 阶段卡会直接调用它，请确认版本'
                          % '、'.join(r['missing_files']))
            else:
                print('  🔴 %-32s %-22s 未安装' % (r['name'], r['desc']))
                print('       └ 用到它的阶段卡：%s' % r['cards'])
                if r.get('note'):
                    print('       └ 注意：%s' % r['note'])
                if r['subs_present']:
                    alt = '、'.join('%s（← %s）' % (s, d) for s, d in r['subs_present'])
                    print('       └ ⚠️ 本机有可部分替代的：%s' % alt)
                    print('          替代是否够用由你判断，脚本不下结论')
                print('       └ 安装：%s' % r['install'])
        print()

    n_ok = sum(1 for r in rows if r['status'] == 'ok')
    n_req = sum(1 for r in rows if r['level'] == REQUIRED)
    n_req_ok = sum(1 for r in rows if r['level'] == REQUIRED and r['status'] == 'ok')
    print('─' * 70)
    print('📊 统计：全部 %d/%d 已就绪；必装 %d/%d 已就绪' % (n_ok, len(rows), n_req_ok, n_req))

    miss_req = [r['name'] for r in rows if r['level'] == REQUIRED and r['status'] != 'ok']
    miss_other = [r['name'] for r in rows if r['level'] != REQUIRED and r['status'] != 'ok']
    if miss_req:
        print('🔴 必装缺口（建议先补齐）：%s' % '、'.join(miss_req))
    if miss_other and not required_only:
        print('💡 可选/推荐缺口：%s' % '、'.join(miss_other))
    if not miss_req:
        print('✅ 必装依赖齐全 —— 工具包的核心检查（引用核验、降重）可以跑实')
    return n_req_ok == n_req


# ================================================================ 入口
def parse_args(argv):
    opts = dict(config=None, skills_dir=None, as_json=False,
                required_only=False, strict=False, quiet=False)
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ('-h', '--help'):
            sys.stderr.write(__doc__)
            sys.exit(0)
        elif a == '--config':
            i += 1
            opts['config'] = argv[i] if i < len(argv) else None
        elif a in ('--skills-dir', '-d'):
            i += 1
            opts['skills_dir'] = argv[i] if i < len(argv) else None
        elif a == '--json':
            opts['as_json'] = True
        elif a == '--required-only':
            opts['required_only'] = True
        elif a == '--strict':
            opts['strict'] = True
        elif a in ('-q', '--quiet'):
            opts['quiet'] = True
        else:
            sys.stderr.write('未知参数：%s（--help 看用法）\n' % a)
            sys.exit(2)
        i += 1
    return opts


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    opts = parse_args(argv)

    config = {}
    cfg = opts['config']
    if cfg:
        cfg = os.path.expanduser(cfg)
    else:
        here = os.path.dirname(os.path.abspath(__file__))
        cand = os.path.join(os.path.dirname(here), 'config.json')
        cfg = cand if os.path.exists(cand) else None
    if cfg and os.path.exists(cfg):
        try:
            config = json.load(io.open(cfg, encoding='utf-8'))
        except ValueError as e:
            sys.stderr.write('❌ config.json 解析失败：%s\n' % e)
            return 2

    verbose = not opts['quiet'] and not opts['as_json']
    if verbose:
        print('🔍 MEM 论文工具包 · 外部依赖 Skill 检测')
        print('=' * 70)
        print('（依据 DEPENDENCIES.md；匹配时读取各 skill 的 SKILL.md 声明名）')

    skills_dir, index, dirs, note = find_best_dir(config, opts['skills_dir'], verbose)

    if not skills_dir:
        msg = ('❌ 未找到任何有效的 skills 目录。\n'
               '   已尝试：%s\n'
               '   可在 config.json 的 skills_dir.value 里手动指定，或用 --skills-dir 传入。'
               % '、'.join(os.path.expanduser(c) for _, c in DEFAULT_CANDIDATES))
        if opts['as_json']:
            print(json.dumps({'error': 'no_skills_dir', 'skills_dir': None}, ensure_ascii=False, indent=2))
        else:
            print(msg)
        return 2

    if verbose:
        print('   该目录下识别到 skill：%d 个' % len(dirs))
        print()

    rows = check_all(index, skills_dir)

    if opts['as_json']:
        print(json.dumps({
            'skills_dir': skills_dir,
            'scanned_skills': len(dirs),
            'summary': {
                'total': len(rows),
                'ok': sum(1 for r in rows if r['status'] == 'ok'),
                'required': sum(1 for r in rows if r['level'] == REQUIRED),
                'required_ok': sum(1 for r in rows if r['level'] == REQUIRED and r['status'] == 'ok'),
            },
            'items': [dict(name=r['name'], level=r['level'], status=r['status'],
                           found_dir=r['found_dir'], matched_by=r['matched_by'],
                           cards=r['cards'], install=r['install'],
                           substitutes_present=[s for s, _ in r['subs_present']])
                      for r in rows],
        }, ensure_ascii=False, indent=2))
    else:
        req_ok = print_report(rows, skills_dir, note, opts['required_only'])
        print()
        if opts['strict']:
            return 0 if all(r['status'] == 'ok' for r in rows) else 1
        return 0 if req_ok else 1
    req_ok = all(r['status'] == 'ok' for r in rows if r['level'] == REQUIRED)
    if opts['strict']:
        return 0 if all(r['status'] == 'ok' for r in rows) else 1
    return 0 if req_ok else 1


if __name__ == '__main__':
    sys.exit(main())
