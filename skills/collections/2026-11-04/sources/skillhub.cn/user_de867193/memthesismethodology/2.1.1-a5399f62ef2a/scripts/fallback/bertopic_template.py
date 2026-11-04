#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段卡 05（数据计算）配套脚本：BERTopic 式文本主题挖掘（零依赖降级版）。

对应卡05「新方法专用流程 · BERTopic（文本主题挖掘）」。

**为什么有降级版**：标准 BERTopic = 句向量(SBERT) + UMAP 降维 + HDBSCAN 聚类
+ c-TF-IDF，需要 transformers/bertopic/sentence-transformers 一整套（装起来重、还常踩版本坑）。
本脚本用**纯 Python 标准库**做同一条流水线的可跑替代：
    中文「领域词表 + 新词发现」分词 + 英文按词切分 → TF-IDF → k-means++ 聚类 → c-TF-IDF 提主题词
输出的表结构（主题 / 文档数 / 占比 / 主题词 / 代表文档）与 BERTopic 一致，
论文里可以直接替换：写「采用 c-TF-IDF 主题聚类（BERTopic 的表示层）」。

**为什么中文分词要带词表**：纯统计的新词发现在小语料（十几份访谈、几百条工单）上
是不确定的——「生产环境」因频次低被拆开，而「压较」「头通」这种偶然相邻反倒分数高。
所以用 `lexicon_mem.txt`（内置 500+ 管理/工程/生产领域词）兜底，
统计只负责补词表外的新词。词表可替换：`--lexicon 我的词表.txt`。
把公司内部系统名/岗位名/流程名补进词表，效果提升最明显。

⚠️ 与真正的 BERTopic 的**差异必须写进论文局限**：
   - 没有语义向量，靠字面共现聚类，同义异形（"拖延"/"延期"）不会被合并
   - 主题数需人工指定，不做 HDBSCAN 自动定数
   - 没有离群主题（-1 类）机制

门槛与失效条件（卡03 §6 表）：语料建议 ≥ 500 条；< 200 条时主题不稳定，只作探索性描述。

数据格式：
  ① 纯文本：一行一条（.txt）
  ② CSV：需用 --text-col 指定文本列名

用法：
    python bertopic_template.py 需求文本.txt --topics 6
    python bertopic_template.py 工单.csv --text-col 描述 --topics 5 --min-df 3 --output 主题报告.md
    python bertopic_template.py 工单.csv --text-col 描述 --lexicon 我方专有名词.txt

退出码：0 = 无高优先级提示；1 = 有需注意项；2 = 运行错误
"""
import sys
import os
import io
import csv
import re
import math
import random
from argparse import ArgumentParser
from collections import Counter, defaultdict

# ---------------------------------------------------------------- 停用词

CN_STOP_CHARS = set('的了吗呢吧啊呀哦嗯着过就都也很还不没我你他她它这那哪谁什么怎让把被给和与及或对从向往于为以在上下里外中')
CN_STOP_GRAMS = set("""这个 那个 我们 你们 他们 什么 怎么 可以 需要 应该 由于 因为 所以 但是 而且 以及
一个 一种 一些 这些 那些 已经 还在 就是 都是 不是 没有 不能 进行 通过 对于 关于 根据 按照 将会
问题 情况 方面 相关工作 有关 以上 如下 例如""".split())
EN_STOP = set("""a an the and or but if then than that this these those of in on at to for from with without
by as is are was were be been being it its it's we you they he she them us our your their not no yes do does
did doing have has had having can could should would may might must will shall about into over under between
after before during while more most other some such only own same so too very s t just don now""".split())


def tokenize(text):
    """中文二/三元 n-gram + 英文词。返回 token 列表。"""
    if not text:
        return []
    low = text.lower()
    toks = []
    for w in re.findall(r'[a-z][a-z0-9_\-]{2,}', low):
        if w not in EN_STOP:
            toks.append(w)
    for run in re.findall(r'[\u4e00-\u9fff]+', low):
        n = len(run)
        if n < 2:
            continue
        for i in range(n - 1):
            g = run[i:i + 2]
            if g in CN_STOP_GRAMS or g[0] in CN_STOP_CHARS or g[1] in CN_STOP_CHARS:
                continue
            toks.append(g)
        if n >= 3:
            for i in range(n - 2):
                toks.append(run[i:i + 3])
    return toks


def load_lexicon(path):
    """读领域词表，返回 (内容词集合, 停用词集合)。

    词表的作用：小语料下纯统计分词会把「生产环境」拆成「生产|环境」甚至
    「线两」「率偏」这种碎片——统计量太少，切法不唯一。词表给出「这些是词」
    的硬约束，统计只负责补词表外的部分。

    文件格式：一行可放多个词（空格/逗号/顿号分隔），# 开头为注释；
    出现 `#!STOP` 标记行之后，全部视为**停用词**（不进 DP、不进主题词表）。
    """
    lex, stop = set(), set()
    if not path or not os.path.isfile(path):
        return lex, stop
    in_stop = False
    with io.open(path, 'r', encoding='utf-8') as f:
        for raw in f:
            line = raw.strip()
            if line.startswith('#!STOP'):
                in_stop = True
                continue
            line = line.split('#', 1)[0].strip()
            if not line:
                continue
            bucket = stop if in_stop else lex
            for w in re.split(r'[\s,，、;；]+', line):
                w = w.strip()
                if len(w) >= 1:
                    bucket.add(w.lower())
    lex -= stop
    return lex, stop


# ---------------------------------------------------------------- 线性代数

def norm(v):
    s = math.sqrt(sum(x * x for x in v))
    return [x / s for x in v] if s > 0 else v


def kmeans_pp(X, k, rnd):
    n = len(X)
    cents = [X[rnd.randrange(n)]]
    while len(cents) < k:
        d = []
        for x in X:
            best = min(1.0 - sum(a * b for a, b in zip(x, c)) for c in cents)
            d.append(max(best, 0.0))
        tot = sum(d)
        if tot <= 0:
            cents.append(X[rnd.randrange(n)])
            continue
        r = rnd.random() * tot
        acc = 0.0
        for i, v in enumerate(d):
            acc += v
            if acc >= r:
                cents.append(X[i])
                break
        else:
            cents.append(X[-1])
    return cents


def kmeans(X, k, iters=60, restarts=8, seed=42):
    """余弦距离上的 k-means++（输入需已 L2 归一化）"""
    rnd = random.Random(seed)
    dim = len(X[0])
    best = None
    for _ in range(restarts):
        cents = [list(c) for c in kmeans_pp(X, k, rnd)]
        labels = [0] * len(X)
        for _ in range(iters):
            changed = False
            for i, x in enumerate(X):
                ds = [1.0 - sum(a * b for a, b in zip(x, c)) for c in cents]
                lb = min(range(k), key=lambda j: ds[j])
                if lb != labels[i]:
                    changed = True
                    labels[i] = lb
            for j in range(k):
                idx = [i for i in range(len(X)) if labels[i] == j]
                if not idx:
                    continue
                cents[j] = norm([sum(X[i][t] for i in idx) for t in range(dim)])
            if not changed:
                break
        inertia = 0.0
        for i, x in enumerate(X):
            inertia += 1.0 - sum(a * b for a, b in zip(x, cents[labels[i]]))
        if best is None or inertia < best[0]:
            best = (inertia, labels, cents)
    return best


# ---------------------------------------------------------------- 读取

def load_docs(path, text_col):
    if not os.path.isfile(path):
        raise FileNotFoundError('文件不存在: %s' % path)
    docs = []
    if path.lower().endswith('.csv'):
        with io.open(path, 'r', encoding='utf-8-sig', newline='') as f:
            rd = csv.DictReader(f)
            fields = [h.strip() for h in (rd.fieldnames or [])]
            if not fields:
                raise ValueError('CSV 无表头')
            col = text_col or fields[-1]
            if col not in fields:
                raise ValueError('CSV 无列「%s」，可用列：%s' % (col, ', '.join(fields)))
            for r in rd:
                t = (r.get(col) or '').strip()
                if t:
                    docs.append(t)
    else:
        with io.open(path, 'r', encoding='utf-8-sig') as f:
            for line in f:
                t = line.strip()
                if t:
                    docs.append(t)
    return docs


# ---------------------------------------------------------------- 主流程

def main(argv=None):
    ap = ArgumentParser(description='BERTopic 式主题挖掘（零依赖降级版：n-gram + TF-IDF + k-means + c-TF-IDF）')
    ap.add_argument('input', help='文本文件（.txt 一行一条）或 CSV')
    ap.add_argument('--text-col', default=None, help='CSV 中的文本列名（默认取最后一列）')
    ap.add_argument('--topics', type=int, default=0, help='主题数（默认按 sqrt(n/2) 自动定，上限 12）')
    ap.add_argument('--top-words', type=int, default=10, help='每主题输出主题词个数（默认 10）')
    ap.add_argument('--min-df', type=int, default=2, help='词表最小文档频次（默认 2）')
    ap.add_argument('--max-vocab', type=int, default=2000, help='词表上限（默认 2000，按 df 取前 N）')
    ap.add_argument('--lexicon', default=None,
                    help='自定义领域词表（一行或空格分隔多个词，# 为注释）。默认用内置 lexicon_mem.txt')
    ap.add_argument('--no-lexicon', action='store_true', help='关闭领域词表，退回纯统计分词')
    ap.add_argument('-o', '--output', default=None, help='报告输出路径（.md）')
    args = ap.parse_args(argv)

    try:
        docs = load_docs(args.input, args.text_col)
    except Exception as e:
        print('读取失败：%s' % e, file=sys.stderr)
        return 2

    n = len(docs)
    if n < 10:
        print('语料仅 %d 条，太少，无法做主题挖掘' % n, file=sys.stderr)
        return 2

    warn = []
    if n < 200:
        warn.append(['语料规模', '语料 %d 条 < 200 条，主题划分不稳定（换一次随机种子主题词就会变），'
                     '只能作探索性描述，不能写成「主要矛盾」' % n])
    elif n < 500:
        warn.append(['语料规模', '语料 %d 条，未达 BERTopic 常用门槛（≥500 条）；'
                     '结论请标注「探索性」' % n])

    # 领域词表：小语料下纯统计分词不唯一，靠词表把「哪些是词」钉住
    if args.no_lexicon:
        LEX, STOP, lex_path = set(), set(), None
    else:
        lex_path = args.lexicon or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), 'lexicon_mem.txt')
        LEX, STOP = load_lexicon(lex_path)
        if not LEX:
            warn.append(['领域词表', '未加载到领域词表（%s），当前为纯统计分词；'
                         '小语料下会出现「线两」「率偏」这类碎片，建议用 --lexicon 指定词表'
                         % (lex_path or '未指定')])

    tok_docs = [tokenize(d) for d in docs]
    df_counter = Counter()
    for ts in tok_docs:
        for t in set(ts):
            df_counter[t] += 1
    vocab = [w for w, c in df_counter.most_common() if c >= args.min_df][:args.max_vocab]
    if len(vocab) < 20:
        print('有效词汇仅 %d 个：文本太短或 --min-df 过大，请调小 --min-df' % len(vocab), file=sys.stderr)
        return 2
    vidx = {w: i for i, w in enumerate(vocab)}

    # TF-IDF（sublinear tf × 平滑 idf）
    V = len(vocab)
    vecs = []
    for ts in tok_docs:
        tf = Counter(t for t in ts if t in vidx)
        row = [0.0] * V
        for w, c in tf.items():
            row[vidx[w]] = (1.0 + math.log(c)) * math.log((1.0 + n) / (1.0 + df_counter[w])) + 1.0
        vecs.append(norm(row))

    k = args.topics if args.topics > 0 else max(2, min(12, int(round(math.sqrt(n / 2.0)))))
    if k >= n:
        k = max(2, n // 3)
        warn.append(['主题数', '指定主题数 ≥ 文档数，已自动降为 %d' % k])

    inertia, labels, cents = kmeans(vecs, k)

    # ---------------- 第二轮：主题词提取（新词发现 + 最大得分分词）
    # 直接拿 n-gram 当主题词会切出「一线反」「共享中」这种碎片。这里给每个候选串
    # 算一个「成词分」（频次 + 内部凝聚度 + 左右邻字自由度，即经典的新词发现指标），
    # 再用动态规划把每条中文连续串切成成词分之和最大的若干段，最后按主题内
    # c-TF-IDF 排序取前 N 个。
    MAX_N = 4
    CHAR_TOT = 0
    g_freq = Counter()
    g_left = defaultdict(Counter)
    g_right = defaultdict(Counter)
    for d in docs:
        for run in re.findall(r'[\u4e00-\u9fff]+', d.lower()):
            CHAR_TOT += len(run)
            rn = len(run)
            for L in range(1, MAX_N + 1):
                for s in range(rn - L + 1):
                    g = run[s:s + L]
                    g_freq[g] += 1
                    if s > 0:
                        g_left[g][run[s - 1]] += 1
                    if s + L < rn:
                        g_right[g][run[s + L]] += 1
    CHAR_TOT = max(1, CHAR_TOT)

    def entropy(c):
        tot = sum(c.values()) or 1
        return -sum((v / tot) * math.log(v / tot) for v in c.values())

    def gram_cohesion(g):
        """成词度 = f(g) / min(f(左部), f(右部))，取值 (0, 1]。

        含义：「这个串最稀的那一半，有多少比例是跟另一半一起出现的」。
        真词趋近 1（如「积压」的每次出现都带着「积」），
        偶然相邻的碎片趋近 0（如「压较」只在一条里凑巧挨着）。

        注意不能用 f(g) / (f(a)*f(b)/N) 那种卡方式期望——
        低频字之间随便相邻一次都会被算成「凝聚力极强」，
        实测会把「压较」「据积」顶到主题词第一位。
        """
        f = g_freq.get(g, 0)
        if f <= 0:
            return 0.0
        coh = None
        for k in range(1, len(g)):
            a, b = g[:k], g[k:]
            denom = min(g_freq.get(a, 0), g_freq.get(b, 0))
            val = f / float(denom) if denom > 0 else 0.0
            coh = val if coh is None else min(coh, val)
        return coh or 0.0

    def gram_score(g):
        f = g_freq.get(g, 0)
        if f <= 0:
            return None
        if len(g) == 1:
            return 0.0
        coh = gram_cohesion(g)
        fre = min(entropy(g_left.get(g, Counter())), entropy(g_right.get(g, Counter())))
        return math.log1p(f) + 1.6 * coh + 0.35 * min(fre, 3.0)

    def seg_run(run, allow):
        """DP：切分后各段成词分之和最大；单字只作占位，不作主题词输出"""
        n = len(run)
        NEG = -1e18
        dp = [(NEG, None)] * (n + 1)
        dp[0] = (0.0, None)
        for i in range(1, n + 1):
            if dp[i - 1][0] > NEG:
                dp[i] = (dp[i - 1][0], (i - 1, run[i - 1:i]))
            for L in range(2, MAX_N + 1):
                j = i - L
                if j < 0:
                    break
                w = run[j:i]
                if w not in allow and w not in LEX:
                    continue
                cand = dp[j][0] + gram_score(w) + (LEX_BONUS if w in LEX else 0.0)
                if cand > dp[i][0]:
                    dp[i] = (cand, (j, w))
        out, i = [], n
        while i > 0 and dp[i][1] is not None:
            j, w = dp[i][1]
            if len(w) > 1:
                out.append(w)
            i = j
        return list(reversed(out))

    # 成词度硬门槛：最稀的那一半至少有一半场合是跟它一起出现的，才允许被切出来。
    # 这一条专门挡「压较」「头通」这类偶然相邻的碎片——它们的成词度通常 < 0.5。
    # 词表里的词不受这两道统计门槛约束（它们可能是只出现一次的专有名词）。
    COH_MIN = 0.5
    LEX_BONUS = 2.0
    cut = sorted((gram_score(g) or 0.0) for g in list(g_freq) if len(g) > 1 and g_freq[g] >= 2)
    thr = cut[int(len(cut) * 0.7)] if cut else 0.0
    allow = set(g for g in g_freq
                if len(g) > 1
                and g_freq[g] >= 2
                and gram_cohesion(g) >= COH_MIN
                and (gram_score(g) or 0.0) >= thr)
    # 夹在词表词「中段」的碎片不算数：如「产环」是「生产环境」的中段，说明切错了位置。
    # 只掐中段，不掐前缀/后缀——「生产」「环境」本身也是词，要留着。
    interior = set()
    for z in LEX:
        for a in range(1, len(z)):
            for b in range(a + 1, len(z)):
                interior.add(z[a:b])
    allow -= interior
    allow -= STOP                     # 停用词永远不参与切分
    LEX -= STOP

    topic_docs = defaultdict(list)
    for i, lb in enumerate(labels):
        topic_docs[lb].append(i)

    en_tokens = {}
    for i, d in enumerate(docs):
        c = Counter(w for w in re.findall(r'[a-z][a-z0-9_\-]{2,}', d.lower()) if w not in EN_STOP)
        en_tokens[i] = c

    topic_words = {}
    for lb, idxs in topic_docs.items():
        seg = Counter()
        for i in idxs:
            for run in re.findall(r'[\u4e00-\u9fff]+', docs[i].lower()):
                for w in seg_run(run, allow):
                    seg[w] += 1
            for w, c in en_tokens[i].items():
                seg[w] += c
        if not seg:
            topic_words[lb] = []
            continue
        total = sum(seg.values()) or 1
        ranked = []
        for w, c in seg.items():
            if w in STOP:                     # 停用词不进主题词表
                continue
            spec = (c / total) * math.log(1.0 + total / max(1, g_freq.get(w, 1)))
            score = spec * (1.0 + 0.15 * (gram_score(w) or 0.0))
            if w in LEX:                      # 词表词优先（主题词表要给人看，可读性优先）
                score *= 1.6
            ranked.append((w, score))
        ranked.sort(key=lambda z: (-z[1], z[0]))
        picked = []
        for w, _ in ranked:
            if any((w in o) or (o in w) for o in picked):
                continue
            picked.append(w)
            if len(picked) >= args.top_words:
                break
        topic_words[lb] = picked

    # 类内平均相似度（主题凝聚度）
    cohesion = {}
    for lb, idxs in topic_docs.items():
        if len(idxs) < 2:
            cohesion[lb] = float('nan')
            continue
        s, cnt = 0.0, 0
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                s += sum(x * y for x, y in zip(vecs[idxs[a]], vecs[idxs[b]]))
                cnt += 1
        cohesion[lb] = s / cnt if cnt else float('nan')

    # ---------------- 报告
    L = []
    L.append('# 文本主题挖掘报告（BERTopic 式 · 零依赖降级版）')
    L.append('')
    L.append('- 数据文件：`%s`' % os.path.basename(args.input))
    L.append('- 语料规模：%d 条文档；有效词汇：%d 个（最小文档频次 ≥ %d）'
             % (n, V, args.min_df))
    L.append('- 主题数 k = %d；聚类目标函数值（平均余弦距离）= %.4f' % (k, inertia / n))
    L.append('')
    L.append('> 流水线：中文 n-gram + 英文词 → TF-IDF → k-means++（余弦）→ '
             '分词（%s）→ 主题内 c-TF-IDF 排序。'
             '与标准 BERTopic 的差异见文末「必须由人判断的项」。'
             % ('领域词表 + 新词发现：频次×成词度×自由度' if LEX
                else '纯统计新词发现：频次×成词度×自由度'))
    L.append('')
    L.append('- 领域词表：%s' % (
        ('未启用（纯统计分词）' if not LEX
         else '%d 词（`%s`）' % (len(LEX), os.path.basename(lex_path or '')))))
    L.append('')

    L.append('## 一、主题总览')
    L.append('')
    L.append('| 主题 | 文档数 | 占比 | 类内平均相似度 | 主题词（按 c-TF-IDF 降序） |')
    L.append('|:--|--:|--:|--:|:--|')
    for lb in sorted(topic_docs, key=lambda j: -len(topic_docs[j])):
        share = len(topic_docs[lb]) / n
        coh = cohesion[lb]
        L.append('| T%d | %d | %.1f%% | %s | %s |'
                 % (lb, len(topic_docs[lb]), share * 100,
                    ('%.3f' % coh) if coh == coh else 'n/a',
                    '、'.join(topic_words[lb])))
    L.append('')
    L.append('> 主题词是**共现字面**，不是语义标签。写论文时要人工为每个主题起一个业务名'
             '（如 T2 →「需求描述不规范导致的返工」），并**从该类里挑 2–3 条真实文本作引证**。')
    L.append('')

    L.append('## 二、主题 × 文档归属明细')
    L.append('')
    L.append('| # | 主题 | 文本（截断 60 字） |')
    L.append('|--:|:--|:--|')
    for i in range(n):
        t = docs[i].replace('|', '/').replace('\n', ' ')
        L.append('| %d | T%d | %s |' % (i + 1, labels[i], t[:60] + ('…' if len(t) > 60 else '')))
    L.append('')

    L.append('## 三、主题词表（可直接进论文附表）')
    L.append('')
    L.append('| 主题 | 主题词 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |')
    L.append('|:--|:--|:--|:--|:--|:--|:--|:--|:--|:--|:--|')
    for lb in sorted(topic_docs):
        ws = topic_words[lb] + [''] * 10
        L.append('| T%d | %s |' % (lb, ' | '.join(ws[:10])))
    L.append('')

    single = [lb for lb in topic_docs if len(topic_docs[lb]) == 1]
    if single:
        warn.append(['孤立主题', '有 %d 个主题只含 1 条文档（T%s）：多为噪声或极少数个案，'
                     '合并进最近主题或单独作为「极端案例」讨论'
                     % (len(single), '、T'.join('%d' % s for s in single))])

    L.append('---')
    L.append('')
    L.append('## 四、需注意项汇总')
    L.append('')
    if warn:
        L.append('| # | 项目 | 说明 |')
        L.append('|--:|:--|:--|')
        for i, (item, msg) in enumerate(warn, 1):
            L.append('| %d | %s | %s |' % (i, item, msg))
    else:
        L.append('> 未发现需要特别处理的项。')
    L.append('')
    L.append('**必须由人判断的项**（脚本判不了）：')
    L.append('')
    L.append('- [ ] 每个主题的业务命名：脚本给的是共现字面，语义标签必须由你定')
    L.append('- [ ] 同义异形词（"延期"/"拖延"/"滞后"）不会被自动合并，需人工合并后再数')
    L.append('- [ ] 主题数 k 的合理性：换 k 值重跑，主题词是否稳定（不稳定就说明语料支撑不足）')
    if not LEX:
        L.append('- [ ] 主题词的分词质量：**本次未启用领域词表**（纯统计分词），'
                 '小语料下会切出无意义碎片。建议用 `--lexicon 你的词表.txt` '
                 '（可先复制 `lexicon_mem.txt` 作底稿）后重跑')
    else:
        L.append('- [ ] 主题词的分词质量：领域词表已载入 %d 词%s，'
                 '覆盖常见管理/工程/生产词汇；但**你的公司内部系统名、岗位名、流程名不在表里**——'
                 '把它们补进词表后重跑，切出来的词才贴合你的语料'
                 % (len(LEX),
                    '（`%s`）' % os.path.basename(lex_path) if lex_path else ''))
    L.append('- [ ] 与标准 BERTopic 的差异（无语义向量、无 HDBSCAN 自动定数、无离群类）必须写进论文局限')
    L.append('- [ ] 原始文本的敏感信息（人名/客户名）已按卡11 脱敏后再分析')
    L.append('')
    L.append('> 报告由 `bertopic_template.py` 生成（纯标准库）。'
             '装得上 `bertopic` 时优先用真 BERTopic，本脚本用于跑不通时的降级路径。'
             '规则对应 `stages/05-数据计算.md`。')
    L.append('')

    out = args.output or (os.path.splitext(args.input)[0] + '_主题报告.md')
    with io.open(out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(L))
    print('主题报告已生成：%s' % out)
    print('语料 %d 条 → %d 个主题；有效词汇 %d 个' % (n, k, V))
    for item, msg in warn:
        print('  · [%s] %s' % (item, msg))
    return 1 if warn else 0


if __name__ == '__main__':
    sys.exit(main())
