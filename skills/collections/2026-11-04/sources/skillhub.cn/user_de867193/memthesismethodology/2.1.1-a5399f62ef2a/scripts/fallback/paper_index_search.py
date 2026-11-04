#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
离线题录索引检索 — 第 0 级文献检索（零网络、零成本、秒回）

数据源：references/MEM论文题录索引.csv（610 篇 MEM 学位论文题录，10 大行业类）

定位：**先查本地索引，命中不了再走联网检索**。
      本脚本只负责"有没有人写过类似的"这个问题 —— 给出同行业/同主题的先行论文清单，
      用来定选题方向、找参照系、看方法分布。
      需要摘要、被引量、英文文献、最新文献时，转联网：
        python scripts/fallback/literature_search.py --query "..." --limit 20
        （中文文献也可让 AI 直接搜：把 cnki / 万方 写进查询串，不用校园网）
        （知网高级检索要你自己连校园网操作，AI 进不去）

用法：
  python scripts/fallback/paper_index_search.py --assess "基于FAHP-熵权法的软件实施项目需求管理评价与改进研究"
  python scripts/fallback/paper_index_search.py --keyword "需求管理 测试"
  python scripts/fallback/paper_index_search.py --keyword 软件 --school 浙江大学 --year-from 2022
  python scripts/fallback/paper_index_search.py --industry 软件 --limit 30
  python scripts/fallback/paper_index_search.py --list-categories
  python scripts/fallback/paper_index_search.py --stats

⚠️ `--keyword` 是 **OR** 语义、且**跨字段**匹配（标题 / 作者 / 学校 / 分类，加权排序）：
   给多个词时会返回"命中任意一个"的全部结果，不是交集。
   所以 `-k 铁路` 会连分类为"交通/轨道/铁路"的 36 篇一起带出来，其中只有 3 篇标题真含"铁路"。
   想看"概念交叉后还剩几篇"请用 `--assess`（它按标题字段做严格 AND）。

退出码：0 正常（含"未命中"）／1 索引文件缺失或格式异常／2 参数错误（argparse，或 --assess / --industry 取值校验）
"""
import argparse
import csv
import io
import json
import os
import re
import sys
from difflib import SequenceMatcher

PLAIN_LINK_RE = re.compile(r'\[打开\]\(([^)]+)\)')

INDEX_NAME = 'MEM论文题录索引.csv'
DEFAULT_INDEX = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'references', INDEX_NAME)

COLUMNS = ['编号', '分类', '论文标题', '作者', '年份', '学校', '状态', '链接类型', '链接']

# 关键词 → 分类 的启发式提示（仅用于"你可能想限定哪个分类"的建议，不参与过滤）
CATEGORY_HINTS = {
    '软件': '软件/IT/互联网/云', 'IT': '软件/IT/互联网/云', '信息': '软件/IT/互联网/云',
    '系统': '软件/IT/互联网/云', '数据': '软件/IT/互联网/云', '互联网': '软件/IT/互联网/云',
    '云': '软件/IT/互联网/云', 'APP': '软件/IT/互联网/云', '平台': '软件/IT/互联网/云',
    '制造': '制造/机械/电子/汽车', '机械': '制造/机械/电子/汽车', '汽车': '制造/机械/电子/汽车',
    '电子': '制造/机械/电子/汽车', '生产线': '制造/机械/电子/汽车', '工艺': '制造/机械/电子/汽车',
    '建筑': '建筑/房地产/土木', '房地产': '建筑/房地产/土木', '土木': '建筑/房地产/土木',
    '施工': '建筑/房地产/土木', '工程': '建筑/房地产/土木',
    '金融': '金融/银行/支付', '银行': '金融/银行/支付', '支付': '金融/银行/支付',
    '投资': '金融/银行/支付', '保险': '金融/银行/支付', '证券': '金融/银行/支付',
    '能源': '能源/化工/材料', '电力': '能源/化工/材料', '化工': '能源/化工/材料',
    '材料': '能源/化工/材料', '光伏': '能源/化工/材料', '燃气': '能源/化工/材料',
    '交通': '交通/轨道/铁路', '铁路': '交通/轨道/铁路', '轨道': '交通/轨道/铁路',
    '地铁': '交通/轨道/铁路', '物流': '交通/轨道/铁路', '调度': '交通/轨道/铁路',
    '政府': '政府/事业单位/公共服务', '政务': '政府/事业单位/公共服务',
    '公共服务': '政府/事业单位/公共服务', '事业单位': '政府/事业单位/公共服务',
    '医院': '医药/生物/医疗', '医疗': '医药/生物/医疗', '医药': '医药/生物/医疗',
    '生物': '医药/生物/医疗', '制药': '医药/生物/医疗',
    '通信': '通信', '5G': '通信', '运营商': '通信', '网络': '通信',
}

# 选题体检用词表：从论文题目里扫出"研究概念"。
# 只收录 MEM 学位论文标题里的常客，长词优先，避免"系统"与"系统测试"各自成词。
# 追加原则：宁少勿滥 —— 词表里每多一个宽泛词（管理、研究），体检就多一行废话。
ASSESS_LEXICON = [
    # 对象 / 行业
    '铁路', '轨道交通', '地铁', '动车', '高铁', '公路', '桥梁', '隧道', '机场', '港口', '物流',
    '电力', '电网', '发电', '输变电', '新能源', '光伏', '风电', '储能', '化工', '材料', '钢铁',
    '制造', '汽车', '电子', '机械', '装备', '半导体', '芯片', '医药', '医疗', '医院', '制药',
    '金融', '银行', '保险', '证券', '支付', '建筑', '房地产', '施工', '政务', '政府', '通信', '运营商',
    # v2.1.1 补：服务行业与物业场景 —— 实测「M 物业公司报修服务质量」类题目
    # 只能拆出「质量/评价/改进」三个泛词，判不了特色概念的新颖度
    '物业', '报修', '工单', '催缴', '客服', '投诉', '满意度', '零售', '餐饮', '酒店', '快递',
    # 技术 / 载体
    '自主可控', '国产化', '信创', '数字化', '信息化', '智能化', '智慧', '工业互联网', '物联网',
    '大数据', '云计算', '人工智能', '算法', '模型', '区块链', 'BIM', '平台', '软件', '系统', 'APP',
    '调度', '监控', '监测', '运维', '集成', '接口',
    # 管理域
    '测试', '测试过程', '测试用例', '缺陷', '质量', '服务质量', '质量管理', '质量控制', '质量改进', '质量改善',
    '质量优化', '过程管理', '过程改进', '需求', '需求管理', '范围', '进度', '成本', '风险',
    '采购', '供应链', '人力资源', '绩效', '知识管理', '安全', '合规', '成熟度', '能力',
    # 方法与工具
    'AHP', 'FAHP', '层次分析', '熵权', 'DMAIC', '六西格玛', 'PDCA', 'SPC', '控制图', '模糊综合',
    '因子分析', '结构方程', 'DEA', 'TOPSIS', '灰色关联', '平衡计分卡', 'KPI', '关键链',
    # v2.1.1 补：卡05 专用流程里点过名的方法 —— 此前词表有 AHP/DMAIC 却无 SERVQUAL/IPA，
    # 与卡05「SERVQUAL 专用流程」不一致（方法适配支持、选题体检不认）
    'SERVQUAL', 'SERVPERF', 'IPA', 'KANO', 'DEMATEL', 'ISM', '解释结构模型', 'ANP',
    'fsQCA', 'QCA', '扎根理论', '系统动力学', '秩和比',
    # 动作（放最后，最宽泛）
    '评价', '评估', '改进', '优化', '提升', '设计', '开发', '建设', '实施',
]


def extract_concepts(title):
    """从题目里抽出研究概念，长词在前。

    不去重"长词覆盖短词"：题目写「质量优化」时，要同时报「质量优化」和「质量」两行 ——
    前者说明"这个组合"没人写（新意），后者说明"质量"本身是老题材（可借方法）。
    只报长词会让用户误以为"质量"在库里只有 1 篇，结论就反了。
    """
    return [w for w in sorted(ASSESS_LEXICON, key=len, reverse=True) if w in title]


# 概念的近义扩展 —— 只用于「找先例」，不用于「算命中」。
#
# ⚠️ 为什么必须分开：
#   题录只有标题，字面匹配抓不到换过说法的同源论文。实测「铁路…质量优化」体检时，
#   最该看的 #433《C公司轨道交通工程建设管控软件质量管理改善研究》被漏掉 ——
#   它的标题里没有"铁路"（写的是"轨道交通"）、没有"质量优化"（写的是"质量管理改善"）。
#   于是先例表里只剩三篇不相干的，体检结论直接跑偏。
#   所以：第 1 节用严格字面（结论不能虚高），第 3 节用近义扩展（先例不能漏）。
ASSESS_SYNONYMS = {
    '铁路': ['轨道', '地铁', '动车', '高铁', '城际'],
    '电力': ['电网', '发电', '输变电', '配电'],
    '调度': ['调度', '排程'],
    '自主可控': ['国产化', '信创', '国产替代', '安全可控'],
    '系统': ['系统', '平台', '软件'],
    '软件': ['软件', '系统', '平台'],
    '测试': ['测试', '验证', '试验'],
    '测试过程': ['测试过程', '测试流程', '测试过程管理'],
    '过程管理': ['过程管理', '过程改进', '过程优化'],
    '质量': ['质量'],
    '质量管理': ['质量管理', '质量控制', '质量改善', '质量改进', '质量提升'],
    '质量优化': ['质量优化', '质量改进', '质量改善', '质量管理', '质量控制'],
    '质量改进': ['质量改进', '质量改善', '质量优化', '质量管理'],
    '运维': ['运维', '运营维护'],
    '监测': ['监测', '监控', '检测'],
    # v2.1.1 补：服务/物业场景的近义扩展（只用于找先例，不用于算命中）
    '物业': ['物业', '物业服务', '社区', '住宅'],
    '报修': ['报修', '工单', '维修'],
    '满意度': ['满意度', '顾客满意', '客户满意'],
    'SERVQUAL': ['SERVQUAL', 'SERVPERF'],
    'IPA': ['IPA', '重要性-绩效分析'],
}


def term_variants(term):
    """概念的全部写法；没配近义词就返回它自己"""
    out = [term]
    for v in ASSESS_SYNONYMS.get(term, []):
        if v not in out:
            out.append(v)
    return out


def assess_title(rows, title, limit=8):
    """选题体检：拆概念 → 逐概念命中 → 交叉收敛 → 挑可对标先例

    返回 dict，含 concepts / stat / pairs / blanks / precedents 五块。
    """
    concepts = extract_concepts(title)
    TITLE, CAT = '论文标题', '分类'

    def title_hits(w):
        return [r for r in rows if w in (r.get(TITLE) or '')]

    def cat_hits(w):
        return [r for r in rows if w in (r.get(CAT) or '')]

    def loose_hits(w):
        """含近义写法的标题命中（只给先例用）"""
        vs = term_variants(w)
        return [r for r in rows if any(v in (r.get(TITLE) or '') for v in vs)]

    stat = []
    for w in concepts:
        ht, hc = len(title_hits(w)), len(cat_hits(w))
        stat.append({'term': w, 'title': ht, 'cate': hc})

    # 交叉：标题同时含两个概念。已占位的看撞车风险，为 0 的看创新空间。
    live = [s for s in stat if s['title'] > 0]
    pairs, blanks = [], []
    self_pairs = 0                     # 被跳过的"长短写法"对数，用于解释 2a 为什么是空的
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            # 跳过自包含对（"测试过程"×"测试"）：同一概念的长短写法，不是真交叉。
            # 不排掉的话 2a 表会被这类伪组合占满，"最窄组合"结论直接失效。
            if a['term'] in b['term'] or b['term'] in a['term']:
                self_pairs += 1
                continue
            both = [r for r in rows
                    if a['term'] in (r.get(TITLE) or '')
                    and b['term'] in (r.get(TITLE) or '')]
            item = {'a': a['term'], 'b': b['term'], 'n': len(both), 'rows': both,
                    'na': a['title'], 'nb': b['title']}
            (pairs if both else blanks).append(item)
    pairs.sort(key=lambda p: (p['n'], min(p['na'], p['nb'])))
    # 空交叉里只报"两边各自都有量"的 —— 这才是真正的"两个成熟领域没被接起来"
    blanks = [b for b in blanks if b['na'] >= 2 and b['nb'] >= 2]
    blanks.sort(key=lambda p: -(p['na'] + p['nb']))

    # 先例：按"题目概念命中数"排；用近义扩展，避免漏掉换说法的同源论文
    live_terms = [s['term'] for s in live]
    var_map = {w: term_variants(w) for w in live_terms}
    scored = []
    for r in rows:
        t = r.get(TITLE) or ''
        hit_terms = [w for w in live_terms if any(v in t for v in var_map[w])]
        exact = [w for w in hit_terms if w in t]
        if len(hit_terms) >= 2:
            scored.append({'n': len(hit_terms), 'exact': len(exact),
                           'terms': hit_terms, 'rec': r})
    scored.sort(key=lambda kv: (-kv['n'], -kv['exact'],
                                -(int(kv['rec'].get('年份') or 0))))
    return {'title': title, 'concepts': concepts, 'stat': stat,
            'pairs': pairs, 'blanks': blanks, 'precedents': scored[:limit],
            'live': live_terms, 'self_pairs': self_pairs}


def load_index(path):
    """读取 CSV 题录索引。返回 (records, err)"""
    if not os.path.isfile(path):
        return None, '索引文件不存在：%s' % path
    try:
        # utf-8-sig：兼容 Excel 另存过的 BOM
        with io.open(path, 'r', encoding='utf-8-sig', newline='') as fh:
            rows = list(csv.DictReader(fh))
    except Exception as exc:                       # noqa: BLE001
        return None, '索引文件读取失败：%s' % exc
    if not rows:
        return None, '索引文件为空：%s' % path
    missing = [c for c in COLUMNS if c not in rows[0]]
    if missing:
        return None, '索引文件缺少列：%s' % '、'.join(missing)
    return rows, None


def field_score(query, value):
    """单字段匹配分：完全子串 2.0 / 相似度 ≥0.6 按相似度折算 / 否则 0

    ⚠️ 弱匹配必须给 0，不能给"很小的正数"。
       曾经把 SequenceMatcher 的原始 ratio 直接乘系数返回 —— 中文短词与任意长标题
       几乎总有一两个共同字，ratio 恒为正，于是"需求管理"命中了 285 篇（真含该词的
       只有 20 余篇），检索等于失效。弱匹配要么给 0、要么设明确阈值。
    """
    if not query or not value:
        return 0.0
    if query in value:
        return 2.0
    ratio = SequenceMatcher(None, query, value).ratio()
    return ratio if ratio >= 0.6 else 0.0


def score_record(rec, terms):
    """按 标题 > 作者/学校 > 分类 加权汇总"""
    total = 0.0
    for t in terms:
        total += field_score(t, rec.get('论文标题', '')) * 3.0
        total += field_score(t, rec.get('作者', '')) * 1.0
        total += field_score(t, rec.get('学校', '')) * 1.0
        total += field_score(t, rec.get('分类', '')) * 1.5
    return total


def parse_terms(text):
    """空格 / 逗号 / 顿号 / 分号 分词，长度降序（长词优先，减少碎字噪声）"""
    raw = (text or '').replace(',', ' ').replace('，', ' ').replace('、', ' ')
    raw = raw.replace(';', ' ').replace('；', ' ')
    terms = [w for w in raw.split() if w]
    return sorted(terms, key=len, reverse=True)


def match_category(rec, want):
    """分类过滤：支持"软件"这类简称命中"软件/IT/互联网/云" """
    cat = rec.get('分类', '')
    return want in cat or cat in want


def year_ok(rec, y_from, y_to):
    try:
        y = int(rec.get('年份') or 0)
    except (TypeError, ValueError):
        return False
    if y_from is not None and y < y_from:
        return False
    if y_to is not None and y > y_to:
        return False
    return True


def do_search(rows, args):
    terms = parse_terms(args.keyword)
    hits = []
    for rec in rows:
        if args.industry and not match_category(rec, args.industry):
            continue
        if args.school and args.school not in rec.get('学校', ''):
            continue
        if not year_ok(rec, args.year_from, args.year_to):
            continue
        sc = score_record(rec, terms) if terms else 0.0
        if terms and sc <= 0:
            continue
        hits.append((sc, rec))
    # 有分数先按分数、再按年份新→旧；无关键词时纯按年份新→旧
    hits.sort(key=lambda kv: (-kv[0], -(int(kv[1].get('年份') or 0))))
    return hits, terms


def render_md(hits, terms, args, rows):
    out = []
    out.append('## 离线题录索引检索结果')
    out.append('')
    cond = []
    if terms:
        cond.append('关键词：%s' % ' / '.join(terms))
    if args.industry:
        cond.append('分类：%s' % args.industry)
    if args.school:
        cond.append('学校：%s' % args.school)
    if args.year_from or args.year_to:
        cond.append('年份：%s—%s' % (args.year_from or '不限', args.year_to or '不限'))
    out.append('- 检索条件：%s' % ('；'.join(cond) if cond else '（无，列出全部）'))
    out.append('- 命中：**%d** 篇 ／ 索引总量 **%d** 篇' % (len(hits), len(rows)))
    out.append('')
    shown = hits[:args.limit]
    if shown:
        out.append('| # | 论文标题 | 作者 | 年份 | 学校 | 分类 | 链接类型 | 链接 |')
        out.append('|:--|:--|:--|:--|:--|:--|:--|:--|')
        for _, r in shown:
            out.append('| %s | %s | %s | %s | %s | %s | %s | [打开](%s) |' % (
                r['编号'], r['论文标题'], r['作者'], r['年份'],
                r['学校'], r['分类'], r['链接类型'], r['链接']))
        if len(hits) > len(shown):
            out.append('')
            out.append('> 仅显示前 %d 条（共 %d 条）。加 `--limit` 调整。' % (len(shown), len(hits)))
    else:
        out.append('**索引内未命中。**')
        out.append('')
        out.append('→ 这正是"该转联网"的信号，请改用：')
        out.append('')
        out.append('```bash')
        out.append('python scripts/fallback/literature_search.py --query "%s" --limit 20'
                   % (args.keyword or ''))
        out.append('# 中文文献：让 AI 直接搜 —— 把 cnki / 万方 写进查询串（不用校园网）')
        out.append('# 知网高级检索要你自己连校园网操作（AI 进不去），见卡02「知网高级检索」')
        out.append('```')
        out.append('')
        out.append('也建议：换个更宽的关键词（去掉限定词）、或去掉 `--industry` 再试一次 ——')
        out.append('同义说法在题录里命中率差别很大（如"需求管理"↔"需求变更""范围管理"）。')
    return '\n'.join(out)


def render_stats(rows):
    from collections import Counter
    out = ['## 索引全库统计', '']
    out.append('| 分类 | 篇数 |')
    out.append('|:--|--:|')
    for k, v in Counter(r['分类'] for r in rows).most_common():
        out.append('| %s | %d |' % (k, v))
    out.append('| **合计** | **%d** |' % len(rows))
    out.append('')
    out.append('| 学校 | 篇数 |')
    out.append('|:--|--:|')
    for k, v in Counter(r['学校'] for r in rows).most_common():
        out.append('| %s | %d |' % (k, v))
    out.append('')
    out.append('| 链接类型 | 条数 | 说明 |')
    out.append('|:--|--:|:--|')
    notes = {'知网检索页': '打开是"用该标题再搜一次"的检索结果页，不是原文页'}
    for k, v in Counter(r['链接类型'] for r in rows).most_common():
        note = notes.get(k) or ('可直接打开该论文页面' if k.endswith('详情页')
                                else '来源待确认，需自行判断')
        out.append('| %s | %d | %s |' % (k, v, note))
    return '\n'.join(out)


def render_categories(rows):
    from collections import Counter
    cnt = Counter(r['分类'] for r in rows)
    out = ['## 索引覆盖的行业分类', '', '| 序号 | 分类 | 篇数 | 常用简称 |', '|--:|:--|--:|:--|']
    short = {'软件/IT/互联网/云': '软件', '制造/机械/电子/汽车': '制造',
             '建筑/房地产/土木': '建筑', '金融/银行/支付': '金融',
             '能源/化工/材料': '能源', '交通/轨道/铁路': '交通',
             '政府/事业单位/公共服务': '政府', '医药/生物/医疗': '医药',
             '通信': '通信', '其他（餐饮/服装/传媒等）': '其他'}
    for i, (k, v) in enumerate(cnt.most_common(), 1):
        out.append('| %d | %s | %d | `--industry %s` |' % (i, k, v, short.get(k, k)))
    out.append('')
    out.append('> `--industry` 支持简称，如 `--industry 软件` 即命中"软件/IT/互联网/云"。')
    return '\n'.join(out)


def render_assess(data, total):
    """选题体检报告（md）"""
    out = ['## 选题体检：%s' % data['title'], '']
    if not data['concepts']:
        out.append('**未能从题目中识别出可检索的概念。**')
        out.append('')
        out.append('词表只收录 MEM 常见研究对象/管理域词，冷门提法识别不到。')
        out.append('改用 `--keyword` 手动给几个词，或先把题目换成更常规的说法。')
        return '\n'.join(out)

    out.append('从题目中识别到 **%d** 个概念。' % len(data['concepts']))
    out.append('')
    out.append('### 1. 逐概念命中')
    out.append('')
    out.append('| 概念 | 标题命中 | 分类命中 | 判断 |')
    out.append('|:--|--:|--:|:--|')
    for s in data['stat']:
        if s['title'] == 0:
            judge = '**空白**（标题里没人写过）'
        elif s['title'] <= 3:
            judge = '稀缺'
        elif s['title'] <= 15:
            judge = '有先例'
        else:
            judge = '常规题材'
        out.append('| %s | %d | %d | %s |' % (s['term'], s['title'], s['cate'], judge))
    out.append('')
    out.append('> 标题命中 = 论文题目里出现过这个词；分类命中 = 10 大行业类标签里出现过。')
    out.append('> 前者才是"有人写过这个题"，后者只说明"这类行业里有人写过"。')

    out.append('')
    out.append('### 2a. 已被占用的交叉（撞车风险）')
    out.append('')
    if data['pairs']:
        out.append('| 概念组合（标题同时含） | 篇数 |')
        out.append('|:--|--:|')
        for p in data['pairs'][:12]:
            out.append('| %s × %s | %d |' % (p['a'], p['b'], p['n']))
        out.append('')
        top = data['pairs'][0]
        out.append('> 最窄的组合是 **%s × %s**，%d 篇 —— 这就是你的题目最接近的已有研究，'
                   '**必须逐篇读完**，否则开题时会被问"你和它有什么区别"。'
                   % (top['a'], top['b'], top['n']))
    else:
        # 2a 为空有三种原因，不能一律说成"概念彼此还没被接起来"（那句话暗示这是研究空白，
        # 而下面这两种情况其实只是"题目太短"——实测 `--assess "需求管理"` 会踩到：
        # 拆出「需求管理」和「需求」两个包含关系概念，真实数据里 10 篇同时含两者，
        # 输出却说"没有一对概念同时出现在同一篇标题里"，与事实相反）。
        if len(data['live']) < 2:
            out.append('**标题命中 >0 的概念不足 2 个，做不出交叉分析** —— 这个题目太短或太偏。')
            out.append('')
            out.append('→ 请传入**完整论文题目**（研究对象 + 管理动作 + 方法），例如：')
            out.append('`--assess "基于FAHP-熵权法的软件实施项目需求管理评价与改进研究"`；')
            out.append('若只是想分别查这几个词，请改用 `--keyword`。')
        elif data.get('self_pairs'):
            out.append('**概念之间是包含关系**（如"需求管理"含"需求"、"测试过程"含"测试"）——')
            out.append('这类只是同一概念的长短写法，不算真交叉，所以没有可报的撞车组合。')
            out.append('')
            out.append('→ 多半是**题目给得太短**；传完整题目重跑，交叉分析才有意义。')
        else:
            out.append('**没有一对概念同时出现在同一篇标题里** —— 题目里的概念彼此都还没被接起来。')

    out.append('')
    out.append('### 2b. 空着的交叉（创新空间）')
    out.append('')
    if data['blanks']:
        out.append('下表两边各自都有研究，但**没有人把它们放在一起做过**：')
        out.append('')
        out.append('| 概念组合 | 各自篇数 | 同时命中 |')
        out.append('|:--|:--|--:|')
        for p in data['blanks'][:10]:
            out.append('| %s × %s | %d / %d | **0** |' % (p['a'], p['b'], p['na'], p['nb']))
        out.append('')
        out.append('> 这几行是**开题时最该讲的地方**：两边都有人做，交叉处没人做 —— ')
        out.append('> 这正是"研究空白"的标准写法。挑一行写进你的研究意义。')
    else:
        if len(data['live']) < 2 or data.get('self_pairs'):
            out.append('> 概念太少、或彼此是包含关系，判断不了"空着的交叉" —— '
                       '请用完整论文题目重跑（原因见 2a）。')
        else:
            out.append('> 没有找到"两边都有量却互不交叉"的组合。')
            out.append('> 说明题目里的概念要么都很宽泛（必然互相覆盖），要么都很窄（两边都没量）。')

    out.append('')
    out.append('### 3. 可对标先例（越靠上越像你的题）')
    out.append('')
    if data['precedents']:
        out.append('| # | 论文标题 | 作者 | 年份 | 学校 | 分类 | 命中概念 | 链接 |')
        out.append('|:--|:--|:--|:--|:--|:--|:--|:--|')
        for pr in data['precedents']:
            r = pr['rec']
            terms = '、'.join(pr['terms'][:4]) + ('…' if len(pr['terms']) > 4 else '')
            out.append('| %s | %s | %s | %s | %s | %s | %s | [打开](%s) |' % (
                r['编号'], r['论文标题'], r['作者'], r['年份'],
                r['学校'], r['分类'], terms, r['链接']))
        out.append('')
        out.append('> 「命中概念」按题目原词 + 近义写法一并匹配，所以会出现标题里没有你那个词、'
                   '但确实同源的论文（如"铁路"↔"轨道交通"）。')
        out.append('> **别看它们的结论，看三样东西**：一级/二级指标怎么设、数据从哪来、'
                   '改进效果怎么证明。')
    else:
        out.append('**没有任何一篇同时命中两个以上概念。**')
        out.append('')
        out.append('→ 索引库覆盖不到这个方向，请转联网检索（见本目录说明文档）。')

    out.append('')
    out.append('### 4. 怎么读这份体检')
    out.append('')
    out.append('| 体检结果 | 含义 | 下一步 |')
    out.append('|:--|:--|:--|')
    out.append('| 空白概念（标题 0 命中）| 这个提法库里没有 | 先确认是真空白，还是只是'
               '"换了种说法"——用同义词再查一遍 |')
    out.append('| **2b 空着的交叉** | 两边有研究、交叉处没有 | **这就是研究意义**，直接写进开题 |')
    out.append('| 2a 最窄的交叉 ≤3 篇 | 有极少数先行者 | 逐篇读完，答清"我与它有何不同" |')
    out.append('| 常规题材（>15 篇）| 已充分研究 | 不能作为创新点，只能作背景/方法参照 |')
    out.append('| 先例命中概念 ≥3 | 结构可直接对标 | 优先读它的章节骨架与指标体系 |')
    out.append('')
    out.append('> ⚠️ 索引只有 %d 篇，且 **71%% 是浙江大学**的论文。'
               '空白 ≠ 全国没人写，只说明"这个小库里没有"。' % total)
    out.append('> **最终判断必须用知网复核**（见 `MEM论文题录索引说明.md` 的四级检索）。')
    return '\n'.join(out)


def to_plain_text(body):
    """md → 纯文本：去掉表头分隔行与强调符、把链接还原成裸 URL"""
    out = []
    for line in body.split('\n'):
        s = line.strip()
        if s.startswith('|') and set(s) <= set('|:- '):
            continue
        line = PLAIN_LINK_RE.sub(r'\1', line)
        # 顺序不能反：先剥 ### 再剥 ##，否则 `### 1. 标题` 会剩一个孤立的 `#`
        out.append(line.replace('**', '').replace('### ', '').replace('## ', ''))
    return '\n'.join(out)


def suggest_category(terms):
    hit = []
    for t in terms:
        for key, cat in CATEGORY_HINTS.items():
            if key and key in t and cat not in hit:
                hit.append(cat)
    return hit


def main(argv=None):
    ap = argparse.ArgumentParser(
        description='离线题录索引检索（第 0 级文献检索，零网络）')
    ap.add_argument('--keyword', '-k', default='', help='关键词，多个用空格分隔')
    ap.add_argument('--industry', '-i', default='', help='按行业分类过滤，支持简称（软件/制造/交通…）')
    ap.add_argument('--school', default='', help='按学校过滤（子串匹配，如 浙江大学）')
    ap.add_argument('--year-from', type=int, default=None, help='起始年份（含）')
    ap.add_argument('--year-to', type=int, default=None, help='截止年份（含）')
    ap.add_argument('--limit', '-n', type=int, default=20, help='最多显示条数，默认 20')
    ap.add_argument('--format', '-f', choices=['md', 'text', 'json'], default='md',
                    help='输出格式，默认 md')
    ap.add_argument('--index', default=DEFAULT_INDEX, help='索引 CSV 路径（一般不用改）')
    ap.add_argument('--list-categories', action='store_true', help='列出覆盖的行业分类与篇数')
    # default=None（不是 ''）：要能区分"没给 --assess"与"--assess 给了个空串"。
    # 用 '' 当默认值时，`--assess ""` 是 falsy，会被当成"没开体检"静默退回普通检索，
    # 用户看到的是"列出全库 610 篇"——以为自己的题目命中了 610 篇。
    ap.add_argument('--assess', default=None,
                    help='选题体检：传入完整论文题目，输出概念命中 / 撞车风险 / 可对标先例')
    ap.add_argument('--stats', action='store_true', help='输出全库统计后退出')
    args = ap.parse_args(argv)          # ⚠️ 不用 parse_known_args：会静默吞掉拼错的参数

    rows, err = load_index(args.index)
    if err:
        sys.stderr.write('[ERROR] %s\n' % err)
        return 1

    if args.stats:
        print(render_stats(rows))
        return 0
    if args.list_categories:
        print(render_categories(rows))
        return 0

    if args.assess is not None:
        # 空题目不能静默放过：否则会退回"列出全库"，用户误以为题目命中了 610 篇。
        if not args.assess.strip():
            sys.stderr.write(
                '[ERROR] --assess 需要完整论文题目，收到的是空值。\n'
                '        例：--assess "基于FAHP-熵权法的软件实施项目需求管理评价与改进研究"\n'
                '        只是想看库里有什么，请用 --list-categories 或 --stats。\n')
            return 2
        # 体检是"题目驱动"的，与关键词/行业/学校筛选是两套逻辑；同给时后者会被忽略，
        # 不能静默吞掉 —— 否则用户以为"我限定了 2022 年后"，其实根本没生效。
        ignored = [n for n, v in (('--keyword', args.keyword),
                                  ('--industry', args.industry),
                                  ('--school', args.school),
                                  ('--year-from', args.year_from),
                                  ('--year-to', args.year_to)) if v]
        if ignored:
            sys.stderr.write('[WARN] --assess 模式下下列条件不参与过滤，已被忽略：%s\n'
                             '       体检按整库统计；要按条件筛选请改用 --keyword / --industry。\n'
                             % '、'.join(ignored))
        data = assess_title(rows, args.assess, limit=args.limit)
        if args.format == 'json':
            payload = {
                'title': data['title'],
                'index_size': len(rows),
                'concepts': data['stat'],
                'taken_cross': [{'a': p['a'], 'b': p['b'], 'n': p['n']}
                                for p in data['pairs']],
                'blank_cross': [{'a': p['a'], 'b': p['b'],
                                 'na': p['na'], 'nb': p['nb']} for p in data['blanks']],
                'precedents': [dict(pr['rec'], hit_concepts=pr['terms'])
                               for pr in data['precedents']],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        body = render_assess(data, total=len(rows))
        if args.format == 'text':
            body = to_plain_text(body)
        print(body)
        return 0

    # --industry 取值校验：分类名写错（"软件类""计算机"）时若不拦，
    # 结果页会显示"索引内未命中"→ 用户读成"这个方向没人研究"，直接误导选题判断。
    if args.industry and not any(match_category(r, args.industry) for r in rows):
        # 简写取法：先按 '/' 切、再按全角括号切（"其他（餐饮/服装/传媒等）" → "其他"）。
        # ⚠️ 只按 '/' 切会留下"其他（餐饮"这种断括号，提示语看着像分隔错乱。
        from collections import Counter
        order = [k for k, _ in Counter(r['分类'] for r in rows).most_common()]
        short = [c.split('/')[0].split('（')[0] for c in order]
        sys.stderr.write(
            '[ERROR] --industry 的取值 "%s" 匹配不到任何分类。\n'
            '        可用分类（简写即可）：%s\n'
            '        或跑 `--list-categories` 查看全部 10 类。\n'
            % (args.industry, '、'.join(short)))
        return 2

    hits, terms = do_search(rows, args)

    if args.format == 'json':
        payload = {
            'index_size': len(rows),
            'hit_count': len(hits),
            'terms': terms,
            'results': [dict(r, _score=round(s, 2)) for s, r in hits[:args.limit]],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    body = render_md(hits, terms, args, rows)
    if args.format == 'text':
        body = to_plain_text(body)
    print(body)

    # 启发式提示：没命中提醒转联网；命中但可能限定错了分类时提醒
    if not hits:
        pass
    else:
        guess = suggest_category(terms)
        if guess and not args.industry and len(hits) > args.limit:
            print('')
            print('> 提示：本次命中跨多个分类。若想聚焦，可加 `--industry %s`。'
                  % guess[0].split('/')[0])
    return 0


if __name__ == '__main__':
    sys.exit(main())
