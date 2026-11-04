#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阶段卡 07（正文章节辅导）/ 卡 24（论文质量自检）配套脚本：全文数字一致性核对。
自包含：.md 输入零依赖；.docx 输入需 python-docx（通用库）。

用途：同一个数字在摘要、正文、表格、结论之间对不上，是盲审最容易抓、
      也最丢分的低级错误。本脚本把全文数值抽出来做交叉核对，
      **只报事实与位置，不判定对错、不评分、不代替人工判断**。

用法：
    python check_consistency.py 论文.docx
    python check_consistency.py 论文.md -o 一致性报告.md
    python check_consistency.py 论文.docx --min-decimals 3

也可作为模块 import 复用（顶层保留了全部检查函数，import 无副作用）：
    from check_consistency import extract_values, check_multi_value, classify_multi
    vals = extract_values(blocks)          # blocks 直接构造即可，不必落盘

依赖：.docx 需 python-docx；.md 仅标准库
输出：Markdown 报告。退出码 0 = 无高优先级问题，1 = 有高优先级问题，2 = 运行错误

覆盖的 6 类核对：
    ① 数字总览           —— 全文数值分布，供人工抽查
    ② 同一指标多值       —— 同一指标名（如「需求覆盖率」）在全文中带出不同数值
    ③ 摘要 → 正文追溯    —— 摘要里的百分比/高精度小数能否在正文或表格中找到同值
    ④ 表格合计勾稽       —— 权重/占比列合计是否 1.000 或 100%；「合计」行是否等于各项之和
    ⑤ 数值写法一致性     —— 半角 % 与全角 ％ 混用、小数位数分布
    ⑥ 结论章新增数值     —— 只在结论章出现、前文从未出现的百分比/高精度小数

为什么这么写（勿改成「自动判对错」）：
    1. 「覆盖率从 0 提升到 92.23%」这类前后对照，在同一指标下出现两个值是**正常的**。
       脚本只提示「同指标多值，请确认是否属前后对照」，由人判断，不替人下结论。
    2. 参考文献、致谢章含大量卷期页码与日期，必须整体排除，否则噪声淹没真问题。
    3. 表格合计的容差按数量级给（比重类 0.005、金额类 1%），避免把四舍五入误差报成错误。
    4. 同一指标在**同一章内**出现不同值比跨章更可疑，报告按此排序，先看同一章的。
"""
import sys
import re
import os
import io
import collections

# 模块级默认值：import 本模块后可直接调用下述检查函数（不必走命令行）。
# main() 会用命令行参数覆盖 SRC / OUT / MIN_DEC / DEC_PAT 四项。
SRC = None
OUT = None
MIN_DEC = 3          # 视为「关键小数」的最少小数位数（权重 0.2033 这类）


# ================================================================ 常量

NS_W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'

# 单位白名单：长单位必须排在短单位前面（个百分点 > 个），否则会被截断匹配
UNITS = ['个百分点', '百分点', '万元', '亿元', '千元', '人次', '小时', '分钟',
         '公里', '公斤', '张', '套', '台', '页', '份', '项', '条', '家', '篇',
         '元', '天', '人', '个', '次', '字', '分', '倍',
         '%', '％']
_unit_alt = '|'.join(re.escape(u) for u in UNITS)

# 数值 + 单位（前面不是数字或点，避免从 92.23 里切出 23；后面不是数字，避免切到长数字中段）
NUM_UNIT_PAT = re.compile(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(%s)(?![\d])' % _unit_alt)

# 高精度小数（权重、得分等，如 0.2033）——无单位也要抓，这类值最怕抄错
DEC_PAT = re.compile(r'(?<![\d.])(0\.\d{%d,})(?![\d])' % MIN_DEC)

# 句读边界：左/右取上下文时到此为止
BOUND = '。！？；\n，、：:;（）()【】[]「」“”"\'' + '\u3000'

# 指标名噪声词：这些词后面跟数字时不是指标名（是行文连接词）
NOISE_NAMES = set(['本文', '本研究', '本章', '其中', '其余', '基于', '综合', '合计', '共计',
                   '分别', '以下', '以上', '全部', '所有', '大约', '此外', '同时', '因此',
                   '那么', '另外', '以及', '如果', '由于', '通过', '对于', '共有', '一共',
                   '再', '又', '也', '则', '并', '且', '共', '约', '近', '达', '有',
                   # 修饰性词，常紧邻数值出现但不是指标名（否则会把「平均为 18.5%」的
                   # 指标名取成「平均」，与别处的「需求变更率」归不到一组 → 漏检）
                   '平均', '均值', '总体', '整体', '方面', '上述', '相关', '本次', '目前'])

# 量词单位：数值 + 这类单位时，该数值是**数量修饰**（「12 个软件实施项目」），
# 不是被测量的指标值，不应参与「同一指标多值」聚合。
QUANT_UNITS = set('个项条家位名种次份组类套部张台辆艘架只匹头页篇章款人')
SYM_NOISE = re.compile(r'[→←↑↓⟨⟩<>%％]')

# 比率类单位（这类指标出现多个值才可疑）；其余单位视为计数类
RATIO_UNITS = set(['%', '％', '个百分点', '百分点', '倍', ''])

# 范围表述提示词：同一句里出现这些词时，「A 到 B」是范围而非矛盾
RANGE_HINT = re.compile(r'介于|范围|区间|之间|不等')

# 显式前后对照提示词：「从 A 提升到 B」这类结构里，同一指标出现两个值是**正常的**
# （改进/优化类论文通篇如此）。不加这条判定，整篇改进前后数据都会被判「高」，
# 报告被红色淹没，真正的抄错反而没人看。仅识别**显式**对照结构，避免掩盖真矛盾。
CONTRAST_HINT = re.compile(
    r'(从|由)[^。；\n]{0,24}(到|至)'
    r'|改进前|改进后|优化前|优化后|实施前|实施后|改造前|改造后|上线前|上线后')

# 指标名头部的阶段/对照修饰词：不剥掉的话「改进前需求覆盖率」与正文的「需求覆盖率」
# 会分成两组 → 同一指标的前后对照反而检测不出来（实测：摘要与正文对不上同一指标）。
# ⚠️ 这是**白名单**，只收「时间 / 来源限定」这类不承载指标语义的词。勿随意扩充：
#    「综合得分」「通过率」这类词一旦被当前缀剥掉，会与别处指标过度合并 → 反而制造误报。
NAME_PREFIX_MODS = ['改进前', '改进后', '优化前', '优化后', '实施前', '实施后',
                    '改造前', '改造后', '应用前', '应用后', '上线前', '上线后',
                    '调整前', '调整后', '治理前', '治理后', '试点前', '试点后',
                    '本研究', '本文', '本次', '上述',
                    '之前', '之后', '原先', '现状', '当前', '目前']


def valid_metric(name):
    """指标名质量门槛：≤12 字、至少 2 个汉字、非通用连接词、不含箭头与百分号。

    没有这道门，「,,」「mpletionfrom」这类碎片会污染聚合结果。
    另排除专有名词（项目名/案例名/公司名）——它们是句子的主语，不是指标：
      「S公司」「A省某高校医疗信息化项目」；含「某」的也一律排除。
    """
    if not name or len(name) < 2 or len(name) > 12:
        return False
    if name in NOISE_NAMES:
        return False
    if '某' in name:
        return False
    if re.match(r'^[A-Za-z][\u4e00-\u9fa5]', name):
        return False
    if len(re.findall(r'[\u4e00-\u9fa5]', name)) < 2:
        return False
    return not SYM_NOISE.search(name)

# 指标名里要剥掉的动作词（长词在前，反复剥到稳定）
VERBS = ['提升到', '提升至', '提升为', '提升了', '提高到', '提高至', '提高了',
         '上升到', '上升至', '下降到', '下降至', '下降了', '降低到', '降低至', '降低了',
         '增加到', '增加至', '增长到', '增长至', '减少到', '减少至',
         '减至', '增至', '降至', '升至', '达', '达到', '为', '是',
         '从', '至', '到', '占', '共', '计', '合计', '平均', '均', '分别']

RIGHT_SKIP = ['的', '为', '是', '达到', '分别', '共']

# 整体排除的章节（含大量卷期页码/人名日期，噪声大）
EXCLUDE_SEC = re.compile(r'参考文献|references|bibliography|致谢|acknowledg', re.I)

# 表头里出现这些词，说明该列是比重类，正常应合计为 1 或 100
RATIO_HEAD = re.compile(r'权重|占比|比例|归一化|频率|构成')
# 行首出现这些词（**整格完全匹配**），才认定为合计行。
# 用完全匹配而非包含匹配：「合计/均值」这种是均值行，包含匹配会把它误判成合计行。
TOTAL_ROW = re.compile(r'^\s*(合计|总计|小计|总和)\s*$')

# ================================================================ 载入器


def load_docx(path):
    """按文档真实顺序遍历 body，保证每个块能归属到正确的章节。"""
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError:
        sys.stderr.write(
            '[缺少依赖] python-docx\n'
            '  用途：解析 .docx，做跨章节数字一致性与表格勾稽核对\n'
            '  安装：pip install python-docx\n'
            '  或  ：python scripts/install_deps.py --install    # 一次把常用依赖装齐\n'
        )
        sys.exit(2)

    doc = Document(path)
    blocks, tables = [], []
    sec = ''
    idx = 0
    for child in doc.element.body.iterchildren():
        tag = child.tag.split('}')[-1]
        if tag == 'p':
            p = Paragraph(child, doc)
            txt = (p.text or '').strip()
            if not txt:
                continue
            st = p.style.name or ''
            is_head = (st.startswith('Heading') or '标题' in st)
            if not is_head and len(txt) < 40:
                # 兜底：有些文档标题没挂样式，只靠编号形态识别
                is_head = bool(re.match(r'^(第[一二三四五六七八九十百\d]+[章节]|\d+(\.\d+){0,2}\s+\S)', txt))
            if is_head:
                sec = txt
                blocks.append(dict(kind='heading', text=txt, sec=sec, idx=idx))
            else:
                blocks.append(dict(kind='para', text=txt, sec=sec, idx=idx))
            idx += 1
        elif tag == 'tbl':
            t = Table(child, doc)
            rows = []
            for r in t.rows:
                rows.append([(c.text or '').strip() for c in r.cells])
            tables.append(dict(section=sec, index=len(tables) + 1, rows=rows))
            for ri, row in enumerate(rows):
                for ci, cell in enumerate(row):
                    if cell:
                        blocks.append(dict(kind='cell', text=cell, sec=sec, idx=idx,
                                           tindex=len(tables), trow=ri + 1, tcol=ci + 1))
            idx += 1
    return blocks, tables


def load_md(path):
    try:
        text = io.open(path, encoding='utf-8').read()
    except UnicodeDecodeError as e:
        # 常见于 Word/记事本另存的 GBK(ANSI) 文件。直接抛 traceback 对用户没有帮助，
        # 这里给出可操作的提示，并按「运行错误」退出（2）。
        sys.stderr.write(
            '文件不是 UTF-8 编码，无法读取：%s\n' % path)
        sys.stderr.write(
            '  提示：请在编辑器里「另存为 → 编码选 UTF-8」后重试；\n'
            '        或在 Word 里导出为 docx 后改用 docx 路径核对。\n')
        sys.exit(2)
    except OSError as e:
        sys.stderr.write('读取文件失败：%s（%s）\n' % (path, e))
        sys.exit(2)
    lines = text.split('\n')
    blocks, tables = [], []
    sec = ''
    idx = 0
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s.startswith('#'):
            sec = s.lstrip('#').strip()
            blocks.append(dict(kind='heading', text=sec, sec=sec, idx=idx))
            idx += 1
            i += 1
            continue
        if s.startswith('|') and s.count('|') >= 2:
            raw_rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                raw_rows.append([c.strip() for c in lines[i].strip().strip('|').split('|')])
                i += 1
            # 去掉 Markdown 表格的 |---|---| 分隔行
            rows = [r for r in raw_rows
                    if not all(re.fullmatch(r':?-{2,}:?', c or '') for c in r)]
            tables.append(dict(section=sec, index=len(tables) + 1, rows=rows))
            for ri, row in enumerate(rows):
                for ci, cell in enumerate(row):
                    if cell:
                        blocks.append(dict(kind='cell', text=cell, sec=sec, idx=idx,
                                           tindex=len(tables), trow=ri + 1, tcol=ci + 1))
            idx += 1
            continue
        blocks.append(dict(kind='para', text=s, sec=sec, idx=idx))
        idx += 1
        i += 1
    return blocks, tables


def clean(text):
    """去掉 Markdown 行内标记，避免 ** 和反引号混进指标名。"""
    return re.sub(r'[*`_~]', '', text or '')


# ================================================================ 指标名提取


def strip_verbs(s):
    """反复剥掉尾部的动作词，直到稳定。

    约束：剥完必须仍剩 ≥2 字。否则单字动词会把正常指标名吃掉——
      如「平均」被 '均' 剥成「平」、「统计」被 '计' 剥成「统」，指标名随即被判无效
      → 该数值不参与聚合 → 「同一指标多值」漏检（实测踩过）。
    """
    changed = True
    while changed:
        changed = False
        for v in VERBS:
            if s.endswith(v) and len(s) - len(v) >= 2:
                s = s[:-len(v)]
                changed = True
                break
    return s


def strip_prefix_mods(s):
    """反复剥掉**头部**的阶段/对照修饰词，直到稳定。

    与 strip_verbs 对称：那个管尾部谓语（「需求覆盖率提升至」→「需求覆盖率」），
    这个管头部阶段词（「改进前需求覆盖率」→「需求覆盖率」）。

    约束同样是剥完必须仍剩 ≥2 字 —— 否则「改进」这类词会把指标名吃空。
    """
    changed = True
    while changed:
        changed = False
        for m in NAME_PREFIX_MODS:
            if s.startswith(m) and len(s) - len(m) >= 2:
                s = s[len(m):]
                changed = True
                break
    return s


def norm_name(s):
    s = re.sub(r'[\s\u3000]', '', s or '')
    s = re.sub(r'[，、：:；;（）()\[\]【】“”"\'’%％]', '', s)
    # 「的」不承载指标区分信息：去掉后「项目的整体需求覆盖率」与「项目整体需求覆盖率」才能归并
    s = s.replace('的', '')
    return s


def left_phrase(text, pos):
    """取数值左侧的指标名：从紧邻的那一段开始，逐段向左回溯，返回第一个有效段。

    为什么要逐段回溯：指标名有时并不在紧邻数值的那一段里。
      例「需求变更率方面，平均为 18.5％」——紧邻段是「平均为」（修饰语，不是指标名），
      跨过一个逗号才是「需求变更率方面」。只取紧邻段就会取不到指标名 → 该数值不参与
      聚合 → 「同一指标多值」漏检（实测踩过）。

    顺序上还有一条铁律（勿改）：**必须先剥空白再剥动作词**。「需求覆盖率提升至 95.00%」
    数值左侧是「需求覆盖率提升至 」（带尾随空格），带空格时 endswith 剥不掉「提升至」，
    指标名变成「需求覆盖率提升至」，与别处的「需求覆盖率」归不到一组 —— 同样会让
    该检测项静默失效（实测踩过）。
    """
    end = pos
    for _ in range(3):                        # 最多向左回溯 3 段
        start = end
        while start > 0 and text[start - 1] not in BOUND:
            start -= 1
        seg = text[start:end]
        seg = re.sub(r'[\s\u3000]', '', seg)
        # 数字连同其后量词一并删除：只删数字会把「12个项目」留成「个项目」，
        # 与别处的「项目」归不到一组。
        seg = re.sub(r'\d+(?:\.\d+)?[个项条家位名种次份组类套部张台辆艘架只匹头页篇章款]', '', seg)
        seg = re.sub(r'\d+(?:\.\d+)?', '', seg)
        seg = strip_verbs(seg)
        seg = strip_verbs(norm_name(seg))     # 去标点后再剥一次，兜住「xx率，」这类残留
        seg = strip_prefix_mods(seg)          # 剥头部阶段词，兜住「改进前需求覆盖率」这类写法
        # 取**前** 12 字而非后 12 字：指标名核心在头部，谓语与口径说明（「经归一化处理后」）
        # 挂在尾部；取后 12 字会把核心截掉，反而让同一指标归不到一组。
        if len(seg) > 12:
            seg = seg[:12]
        if valid_metric(seg):
            return seg
        if start == 0:
            break
        end = start - 1                        # 跳过边界符，继续往左找一段
    return ''


def right_phrase(text, end):
    """数值右侧的指标名（用于「0.2033 权重」这类倒装写法）。

    扫到句读边界**或下一个数字**为止。必须在数字处停：否则会跨过句中的另一个
    数值去取名，把别人的指标名安到这个数上——
      例「12 个项目的整体需求覆盖率为 95.00%」里，若右侧一路扫到句末，
      「12」会拿到「项目整体需求覆盖率为」这个本属于 95.00 的名字，
      两个不同量纲的数被归进同一个指标组，该组随即因单位混搭被降级，真矛盾被埋。
    """
    stop = end
    while stop < len(text) and text[stop] not in BOUND and not text[stop].isdigit():
        stop += 1
    seg = re.sub(r'[\s\u3000]', '', text[end:stop])
    seg = re.sub(r'\d+(?:\.\d+)?', '', seg)
    for v in RIGHT_SKIP:
        if seg.startswith(v):
            seg = seg[len(v):]
    seg = norm_name(seg)
    if len(seg) > 12:
        seg = seg[:12]
    return seg


def metric_of(text, m):
    """先取左侧，左侧不成词再取右侧；两侧都取不到则返回空串（不参与聚合）。

    带**量词单位**的数值（「12 个软件实施项目」）是数量修饰，不是被测量的指标值：
    左侧取不到指标名时直接判空，不用右侧兜底 —— 否则会把右边的指标名顶替过来，
    让样本数混进指标组（实测踩过：`12 个` 混入「需求覆盖率」组，导致该组被判为噪声）。
    """
    name = left_phrase(text, m.start())
    if valid_metric(name):
        return name
    unit = m.group(2) if m.re.groups >= 2 else ''
    if unit in QUANT_UNITS:
        return ''
    alt = right_phrase(text, m.end())
    return alt if valid_metric(alt) else ''


def is_yearish(val, unit):
    """2021 这类年份不是指标值，排除（否则会和「年份」指标名混在一起）。"""
    if unit not in ('%', '％') and re.fullmatch(r'\d{4}', val):
        return 1900 <= int(val) <= 2035
    return False


def extract_values(blocks, exclude_sec=True):
    """返回 [(metric, val, unit, block)]；unit 为空表示高精度小数。"""
    out = []
    for b in blocks:
        if exclude_sec and EXCLUDE_SEC.search(b.get('sec') or ''):
            continue
        txt = clean(b['text'])
        for m in NUM_UNIT_PAT.finditer(txt):
            val, unit = m.group(1), m.group(2)
            if is_yearish(val, unit):
                continue
            out.append((metric_of(txt, m), val, unit, b))
        for m in DEC_PAT.finditer(txt):
            if txt[m.start() - 1:m.start()] == '.':
                continue
            out.append((metric_of(txt, m), m.group(1), '', b))
    return out


def norm_num(s):
    return round(float(s.replace(',', '')), 6)


def fmt_pos(b):
    if b['kind'] == 'cell':
        return '表%d 第%d行' % (b.get('tindex', 0), b.get('trow', 0))
    return '%s（块 #%d）' % (b.get('sec') or '（无章节）', b.get('idx'))

# ================================================================ 各项检查


def classify_multi(items):
    """给一个指标的多值情形定级，返回 (level, note)。

    定级规则（可疑度降序）：
      比率/权重/得分（%、倍、0.xxxx）出现 ≥2 个不同值 → 高：这类指标全文通常只该有一个数
      只有计数类（个、项、条…）出现 ≥2 个不同值       → 中：不同对象本就有不同计数
      比率只有一个值、另混有计数                      → 低：多半是指标名切分噪声
      同句内形如「介于 A 到 B」                       → 低：是范围表述，不是前后矛盾
      同句内形如「从 A 提升到 B」                     → 低：是改进前后对照，不是抄错

    注意：**不可因「单位混搭」就把整组降到低**。同一指标名下混进一个计数（如样本数 12 个），
    并不代表该指标的比率值之间就没有矛盾 —— 那样会把真矛盾埋掉（实测踩过：
    「需求覆盖率 92.23% vs 95.00%」正因为混入「12 个」而被降级成低，险些漏报）。
    """
    # 同句内「介于 A 到 B」是范围表述；「从 A 提升到 B」是改进前后对照 —— 都不是矛盾
    by_block = collections.defaultdict(list)
    for val, unit, b in items:
        by_block[b['idx']].append((val, b))
    for idx, lst in by_block.items():
        if len(lst) < 2:
            continue
        txt = lst[0][1].get('text', '') or ''
        if RANGE_HINT.search(txt):
            return '低', '同句内形如「介于 A 到 B」的范围表述，不是前后矛盾'
        if CONTRAST_HINT.search(txt):
            return '低', ('同句内形如「从 A 提升到 B」的前后对照，属正常；'
                          '请确认两个值确实对应改进前 / 改进后')

    ratio = [(v, u) for v, u, b in items if u in RATIO_UNITS]
    counts = [(v, u) for v, u, b in items if u not in RATIO_UNITS]
    if len(set(norm_num(v) for v, u in ratio)) >= 2:
        return '高', ''
    if len(set(norm_num(v) for v, u in counts)) >= 2:
        return '中', '计数类指标在不同对象上本就有不同计数；若同一对象两次提及请核对'
    return '低', '同名的比率值与计数值混在一起，多半是指标名切分噪声，扫一眼原文即可'


def merge_prefix_groups(groups):
    """把「名称互为前缀」的分组合并（短名须 ≥4 字、长度差 ≤6）。

    指标名常带尾部修饰（方法或口径说明），字符串并不相等，例如：
      摘要「需求管理成熟度综合得分」  vs  正文「需求管理成熟度综合得分经归一化处理后」
    字面不等却实为同一指标 —— 不合并就是整项漏检。宁可多报一组让人确认，
    也不要漏报（漏报会让人误以为全文数字都对得上）。
    """
    names = sorted(groups.keys(), key=len)   # 短的先登记为代表名
    reps, alias = [], {}
    for n in names:
        if n in alias:
            continue
        hit = None
        for r in reps:
            if len(r) >= 4 and n.startswith(r) and len(n) - len(r) <= 6:
                hit = r
                break
        if hit:
            alias[n] = hit
            groups[hit].extend(groups[n])
        else:
            reps.append(n)
    for n in alias:
        del groups[n]
    return groups


def check_multi_value(vals):
    """② 同一指标多值：同一指标名在**正文段落**中带出 ≥2 个不同数值。

    表格单元格不参与：同一列各行本来就是不同项目/对象的值，参与聚合会全线误报。
    表格的数据问题交给「表格合计勾稽」那一项。
    """
    groups = collections.defaultdict(list)
    for name, val, unit, b in vals:
        if b['kind'] == 'cell':
            continue
        if not valid_metric(name):
            continue
        groups[name].append((val, unit, b))

    groups = merge_prefix_groups(groups)   # 吸收尾部修饰语造成的字面差异

    rows = []
    for name, items in groups.items():
        by_num = collections.OrderedDict()
        for val, unit, b in items:
            by_num.setdefault(norm_num(val), []).append((val, unit, b))
        if len(by_num) < 2:
            continue
        # 同一章内出现多个值 → 比跨章更可疑
        per_sec = collections.defaultdict(set)
        for val, unit, b in items:
            per_sec[b.get('sec') or '（无章节）'].add(norm_num(val))
        same_sec = any(len(v) >= 2 for v in per_sec.values())
        level, note = classify_multi(items)
        rows.append(dict(name=name, by_num=by_num, same_sec=same_sec, n=len(by_num),
                         level=level, note=note, secs=list(per_sec.keys())))
    order = {'高': 0, '中': 1, '低': 2}
    rows.sort(key=lambda r: (order.get(r['level'], 9), not r['same_sec'], -r['n']))
    return rows


def find_abstract(blocks):
    """定位中文摘要块区间 [start, end)。"""
    start = None
    for i, b in enumerate(blocks):
        if b['kind'] != 'heading':
            continue
        t = norm_name(b['text'])
        if '摘要' in t and 'abstract' not in t.lower():
            start = i + 1
            break
    if start is None:
        return None, None
    end = len(blocks)
    for j in range(start, len(blocks)):
        b = blocks[j]
        if b['kind'] == 'heading':
            end = j
            break
        if '关键词' in b['text']:
            end = j
            break
    return start, end


def check_abstract_vs_body(blocks, vals):
    """③ 摘要里的关键数值能否在正文/表格中找到相同值。"""
    s, e = find_abstract(blocks)
    if s is None:
        return None, []
    # 用块索引集合判断归属，比 blocks.index() 稳妥（避免内容相同的块互相误判）
    idx_set = set(b['idx'] for b in blocks[s:e])
    abs_vals = [v for v in vals if v[3]['idx'] in idx_set]
    body_nums = collections.defaultdict(list)
    for name, val, unit, b in vals:
        if b['idx'] not in idx_set:
            body_nums[norm_num(val)].append(b)
    miss = []
    for name, val, unit, b in abs_vals:
        # 只追溯比率 / 权重 / 得分这类关键值。计数类（个/条/字）会命中「本文以 S 公司
        # 12 个项目为对象」这种叙述，把样本量当成待追溯的数字 —— 纯噪声（实测踩过）。
        if unit not in RATIO_UNITS:
            continue
        if norm_num(val) not in body_nums:
            miss.append((val, unit or '（高精度小数）', name))
    # 去重（同一数值可能多次出现）
    seen = set()
    uniq = []
    for val, unit, name in miss:
        k = (val, unit)
        if k in seen:
            continue
        seen.add(k)
        uniq.append((val, unit, name))
    return len(idx_set) > 0, uniq


def parse_cell_num(cell):
    """解析单元格里的第一个数值；返回 (值, 是否带百分号) 或 None。"""
    s = clean(cell)
    m = re.search(r'(\d+(?:\.\d+)?)\s*(%|％)?', s)
    if not m:
        return None
    try:
        v = float(m.group(1))
    except ValueError:
        return None
    has_pct = bool(m.group(2))
    return (v / 100.0 if has_pct else v, has_pct)


def check_table_totals(tables):
    """④ 表格合计勾稽（分组感知 + 均值感知）。

    三条避免误报的规则，全部来自实测踩坑：
      1. 比重列可能按首列分组（如各一级维度下的「层内权重」），此时只有**组内**合计
         才等于 1，整列求和必然对不上。先看首列有无重复标签：有 → 分组求和。
      2. 整列和恰为 2~20 的整数倍 → 疑为该数量个分组各合计 1（属正常），只提示不报警。
      3. 「合计」行若实为**均值**（数值 ≈ 上方各项均值）→ 属正常口径，只提示不报警。
      4. 表头是模糊数三元组（l, m, u）的列，合计本就无意义，直接跳过。
    其余情形记「中」：脚本只报位置与差额，由人判断口径。
    """
    out = []
    for t in tables:
        rows = t['rows']
        if len(rows) < 3:
            continue
        header = rows[0]
        data_rows = rows[1:]
        first_col = [(r[0] or '').strip() for r in data_rows if r and (r[0] or '').strip()]
        has_groups = len(first_col) - len(set(first_col)) >= 1

        # 4.1 比重列合计
        for ci, h in enumerate(header):
            if not RATIO_HEAD.search(h or ''):
                continue
            if re.search(r'模糊|\(\s*l\s*,\s*m\s*,\s*u\s*\)', h or '', re.I):
                continue
            groups = collections.OrderedDict()
            pct_flags = set()
            for r in data_rows:
                if not r or ci >= len(r):
                    continue
                if TOTAL_ROW.match((r[0] or '').strip()):
                    continue
                p = parse_cell_num(r[ci])
                if p is None:
                    continue
                key = (r[0] or '').strip() if (has_groups and ci != 0) else '__ALL__'
                groups.setdefault(key, []).append(p[0])
                pct_flags.add(p[1])
            if len(pct_flags) > 1:
                out.append(('中', '表格合计',
                            '表%d 第%d列（%s）：同列中百分数写法不一致（有的带 %% 、有的写小数），'
                            '合计无意义，需先统一口径'
                            % (t['index'], ci + 1, (h or '')[:10])))
                continue
            for key, nums in groups.items():
                if len(nums) < 2:
                    continue
                s = sum(nums)
                if abs(s - 1.0) <= 0.005 or abs(s - 100.0) <= 0.5:
                    continue
                if key == '__ALL__' and 2 <= round(s) <= 20 and abs(s - round(s)) < 0.02:
                    out.append(('低', '表格合计',
                                '表%d 第%d列（%s）：整列合计 = %.4f，恰为 %d 的整数倍，'
                                '疑为 %d 个分组各合计 1（属正常）；若非分组请核对'
                                % (t['index'], ci + 1, (h or '')[:10], s, round(s), round(s))))
                    continue
                where = '（整列）' if key == '__ALL__' else '（%s 分组内）' % key
                out.append(('中', '表格合计',
                            '表%d 第%d列（%s）%s：%d 项合计 = %.4f，既不是 1.000 也不是 100'
                            % (t['index'], ci + 1, (h or '')[:10], where, len(nums), s)))

        # 4.2 「合计」行 = 上方各项之和
        trow = None
        for ri, r in enumerate(rows):
            if r and TOTAL_ROW.match((r[0] or '').strip()):
                trow = ri
        if trow is not None and trow >= 2:
            tr = rows[trow]
            for ci in range(len(tr)):
                tv = parse_cell_num(tr[ci])
                if tv is None:
                    continue
                parts = []
                for r in rows[1:trow]:
                    if ci < len(r):
                        p = parse_cell_num(r[ci])
                        if p is not None:
                            parts.append(p[0])
                if len(parts) < 2:
                    continue
                s = sum(parts)
                tol = max(0.02, abs(s) * 0.01)
                if abs(s - tv[0]) <= tol:
                    continue
                mean = s / len(parts)
                if abs(mean - tv[0]) <= max(tol, 0.02):
                    out.append(('低', '表格合计',
                                '表%d「%s」行第%d列：该行数值 %.4f 等于上方 %d 项的**均值**'
                                '（%.4f）而非合计 —— 若本行口径就是均值，属正常'
                                % (t['index'], (tr[0] or '合计')[:6], ci + 1,
                                   tv[0], len(parts), mean)))
                    continue
                out.append(('中', '表格合计',
                            '表%d「%s」行第%d列：写的是 %.4f，但上方 %d 项相加为 %.4f（差 %.4f）'
                            % (t['index'], (tr[0] or '合计')[:6], ci + 1,
                               tv[0], len(parts), s, s - tv[0])))
    return out


def check_number_style(blocks):
    """⑤ 数值写法一致性。"""
    out = []
    body = [b for b in blocks if not EXCLUDE_SEC.search(b.get('sec') or '')]
    text = '\n'.join(clean(b['text']) for b in body)
    half = len(re.findall(r'\d\s*%', text))
    full = len(re.findall(r'\d\s*％', text))
    if half and full:
        out.append(('中', '数值写法',
                    '百分号半角 %d 处、全角 ％ %d 处**混用**，应全文统一（学位论文通常用半角 %%）'
                    % (half, full)))
    dec = collections.Counter()
    for m in re.finditer(r'(\d+\.(\d+))\s*[%％]', text):
        dec[len(m.group(2))] += 1
    if len([k for k, v in dec.items() if v >= 3]) >= 2:
        parts = '；'.join('保留 %d 位小数 %d 处' % (k, v)
                          for k, v in sorted(dec.items()) if v >= 3)
        out.append(('低', '数值写法', '百分比小数位数不统一（%s）——同一指标应统一精度，'
                                     '不同指标可不同，需人工确认' % parts))
    return out


def check_conclusion_new_numbers(blocks, vals):
    """⑥ 只在结论章出现、前文从未出现的数值。

    两个关键限制（否则会大量误报）：
      1. 取**最后一个**含「结论」的标题作为结论章起点 —— 正文里「假设验证结论」这类
         小节标题很多，取第一个会把全文都算成结论章。
      2. 只用**段落**级数值，不用表格单元格 —— 结论章常带一张前后对比表，
         表里的明细值本来就不必在前文逐一出现。
    """
    cands = [i for i, b in enumerate(blocks)
             if b['kind'] == 'heading' and '结论' in norm_name(b['text'])]
    if not cands:
        return None, []
    # 优先取「其后还有足够正文」的最后一个 —— 正文里「假设验证结论」这类小节标题很多，
    # 取第一个会把全文都算成结论章；一个都不满足时回退到最后一个候选，
    # 否则短论文（或只有一章结论的样本）会整项跳过。
    ci = None
    for i in cands:
        if len(blocks) - i >= 5:
            ci = i
    if ci is None:
        ci = cands[-1]
    if len(blocks) - ci < 2:
        return None, []
    after = set(b['idx'] for b in blocks[ci:] if b['kind'] != 'cell')
    before_num = set()
    for name, val, unit, b in vals:
        if b['kind'] == 'cell':
            continue
        if b['idx'] not in after:
            before_num.add(norm_num(val))
    new = []
    seen = set()
    for name, val, unit, b in vals:
        if b['kind'] == 'cell' or b['idx'] not in after:
            continue
        if unit not in RATIO_UNITS:      # 计数类（个/条/字）不算越界
            continue
        n = norm_num(val)
        if n in before_num or (val, unit) in seen:
            continue
        seen.add((val, unit))
        new.append((val, unit or '（高精度小数）', name))
    return True, new



def main(argv=None):
    global SRC, OUT, MIN_DEC, DEC_PAT
    # ================================================================ 参数解析
    if argv is None:
        argv = sys.argv[1:]
    if not argv or argv[0] in ('-h', '--help'):
        sys.stderr.write(__doc__)
        return 0

    SRC = None
    OUT = None
    MIN_DEC = 3          # 视为「关键小数」的最少小数位数（权重 0.2033 这类）
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ('-o', '--output'):
            i += 1
            OUT = argv[i] if i < len(argv) else None
        elif a == '--min-decimals':
            i += 1
            try:
                MIN_DEC = int(argv[i])
            except (IndexError, ValueError):
                pass
        elif SRC is None:
            SRC = a
        i += 1

    if not SRC or not os.path.isfile(SRC):
        sys.stderr.write('找不到文件：%s\n' % SRC)
        return 2

    if not OUT:
        base = os.path.splitext(os.path.basename(SRC))[0]
        OUT = os.path.join(os.path.dirname(os.path.abspath(SRC)), base + '_一致性核查报告.md')

    # 参数解析后重算（模块级那份是按默认 MIN_DEC=3 编译的）
    DEC_PAT = re.compile(r'(?<![\d.])(0\.\d{%d,})(?![\d])' % MIN_DEC)


    # ================================================================ 主流程

    if SRC.lower().endswith('.md') or SRC.lower().endswith('.markdown'):
        blocks, tables = load_md(SRC)
    else:
        blocks, tables = load_docx(SRC)

    vals = extract_values(blocks)
    findings = []          # [严重度, 检查项, 说明]
    lines = []


    def w(s=''):
        lines.append(s)


    def flag(level, item, msg):
        findings.append([level, item, msg])


    w('# 数字一致性核查报告')
    w()
    w('- 源文件：`%s`' % os.path.basename(SRC))
    w('- 文本块：%d 个（含表格单元格）；表格：%d 个' % (len(blocks), len(tables)))
    w('- 提取到带单位/高精度数值：%d 处（去重后 %d 个不同数值）'
      % (len(vals), len(set(norm_num(v[1]) for v in vals))))
    w()
    w('> 本报告只报**事实与位置**，不判定对错、不评分。同一指标出现多个数值，')
    w('> 常见于「改进前 vs 改进后」对照，属正常；请按位置逐个确认。')
    w()

    # ⚪ 空态短路：全文没有任何可核对的数值时，后面 6 项检查都没有对象。
    # 此时应明确说「本项不适用」并按 0 退出 —— 报一堆空的「未发现」或让退出码非 0，
    # 都会让人误以为「查出问题了」（空文件/草稿实测踩过）。
    if not vals:
        w('## 结论：本项不适用')
        w()
        w('> ⚪ 未从该文件中提取到任何带单位或高精度数值（如 `92.3%`、`0.2033`）。')
        w('>')
        w('> 常见原因：')
        w('>   1. 文档尚未写入量化结果（草稿阶段）；')
        w('>   2. 数值以图片或公式对象形式存在（脚本只能读文本）；')
        w('>   3. 文件内容为空，或选错了文件。')
        w('>')
        w('> 数字一致性核查**本项不适用，不视为问题**。')
        io.open(OUT, 'w', encoding='utf-8').write('\n'.join(lines))
        print('数字一致性核查报告已生成：%s' % OUT)
        print('未提取到任何数值，本项不适用（退出码 0）')
        return 0

    # ① 数字总览（只列比率/权重类关键值，避开「12 个」这类计数刷屏）
    w('## 一、数字总览（供人工抽查）')
    w()
    w('> 只列百分比与高精度小数（权重/得分）这类关键值；计数类（个/条/字）不列入。')
    w()
    counter = collections.defaultdict(list)
    for name, val, unit, b in vals:
        if unit not in RATIO_UNITS:
            continue
        counter[norm_num(val)].append((val, unit, b))
    w('| 数值 | 出现次数 | 散布章节 | 位置示例 |')
    w('|--:|--:|--:|:--|')
    for n, items in sorted(counter.items(), key=lambda kv: -len(kv[1]))[:12]:
        val0 = items[0][0] + (items[0][1] or '')
        secs = set(b.get('sec') or '（无章节）' for _, _, b in items)
        pos = '、'.join(sorted(set(fmt_pos(b) for _, _, b in items))[:3])
        w('| %s | %d | %d | %s |' % (val0, len(items), len(secs), pos))
    w()

    # ② 同一指标多值
    w('## 二、同一指标多值检测 ⭐')
    w()
    multi = check_multi_value(vals)
    if not multi:
        w('> ✅ 正文段落未发现「同一指标名带出多个不同数值」的情况。')
    else:
        n_hi = sum(1 for r in multi if r['level'] == '高')
        n_mi = sum(1 for r in multi if r['level'] == '中')
        n_lo = sum(1 for r in multi if r['level'] == '低')
        w('> 正文段落中检出 %d 个指标带出了多个数值：高 %d / 中 %d / 低 %d。' % (len(multi), n_hi, n_mi, n_lo))
        w()
        w('> 定级依据：比率/权重类（%、倍、0.xxxx）本应全文只有一个数 → 高；计数类（个、条）')
        w('> 在不同对象上本就有不同计数 → 中；同句里形如「介于 A 到 B」的范围表述、「从 A')
        w('> 提升到 B」的前后对照、或同名下比率与计数混在一起（指标名切分噪声）→ 低；')
        w('> 表格单元格不参与本项。')
        w()
        shown = 0
        for r in multi:
            if r['level'] == '低' or shown >= 15:
                continue
            shown += 1
            w('### %s %s多值：%s' % ('🔴' if r['level'] == '高' else '🟠',
                                    '同章内' if r['same_sec'] else '跨章', r['name']))
            w()
            w('| 数值 | 出现位置 |')
            w('|:--|:--|')
            for n, items in r['by_num'].items():
                for val, unit, b in items[:4]:
                    w('| %s%s | %s |' % (val, unit, fmt_pos(b)))
            w()
        if n_lo:
            w('> 另有 %d 个判为「低」的（范围表述 / 前后对照 / 指标名切分噪声）未展开。' % n_lo)
        for r in multi:
            if r['level'] == '低':
                continue
            flag(r['level'], '同一指标多值',
                 '「%s」%s出现 %d 个不同数值%s'
                 % (r['name'], '同章内' if r['same_sec'] else '跨章', r['n'],
                    '（%s）' % r['note'] if r['note'] else ''))
    w()

    # ③ 摘要 → 正文追溯
    w('## 三、摘要 → 正文追溯')
    w()
    ok, miss = check_abstract_vs_body(blocks, vals)
    if not ok:
        # 「未定位到摘要」属于**无法判断**，不是发现问题：不写进问题清单。
        # （空文件 / 尚未写摘要的草稿也会走到这里，报成「中等问题」是误报，实测踩过。）
        w('> ⚪ 未定位到中文摘要，**本项不适用**。')
        w('>    这是「没找到可核对的摘要」，不是「摘要数字有问题」。')
        w('>    若论文确有摘要，请确认摘要标题写法 —— 脚本按标题中含「摘要」二字识别。')
    elif not miss:
        w('> ✅ 摘要中的全部关键数值都能在正文或表格中找到相同值。')
    else:
        w('> 摘要中有 %d 个关键数值，**在正文与表格中找不到相同值**，请确认来源与口径：' % len(miss))
        w()
        w('| 摘要中的数值 | 类型 | 指标名（摘要中） |')
        w('|--:|:--|:--|')
        for val, unit, name in miss[:25]:
            w('| %s | %s | %s |' % (val, unit, name or '—'))
        w()
        flag('中', '摘要追溯', '摘要中 %d 个关键数值在正文/表格中找不到同值' % len(miss))
    w()

    # ④ 表格合计勾稽
    w('## 四、表格合计勾稽')
    w()
    tot = check_table_totals(tables)
    if not tables:
        w('> 未解析到表格。')
    elif not tot:
        w('> ✅ 比重列合计与「合计」行均未发现对不上（容差：比重 0.005、金额 1%）。')
    else:
        w('> 下列合计对不上，**未必是错的**：可能该表按首列分组（组内才应合计为 1），')
        w('> 或「合计」行实为均值/小计、占比分母与正文口径不同。请按位置核对口径：')
        w()
        for lv, item, msg in tot:
            w('- %s %s' % ({'高': '🔴', '中': '🟠', '低': '🟡'}.get(lv, '🟠'), msg))
            flag(lv, item, msg)
    w()

    # ⑤ 数值写法一致性
    w('## 五、数值写法一致性')
    w()
    style = check_number_style(blocks)
    if not style:
        w('> ✅ 百分号写法与小数位数未发现明显混用。')
    else:
        for lv, item, msg in style:
            w('- %s %s' % ('🟠' if lv == '中' else '🟡', msg.replace('%%', '%')))
            flag(lv, item, msg.replace('%%', '%'))
    w()

    # ⑥ 结论章新增数值
    w('## 六、结论章新增数值')
    w()
    found, new = check_conclusion_new_numbers(blocks, vals)
    if not found:
        w('> ⚠️ 未定位到「结论」章（标题未识别），本项未执行。')
    elif not new:
        w('> ✅ 结论章中的关键数值此前均已在正文出现（未引入新数字）。')
    else:
        w('> 结论章出现 %d 个**前文从未出现**的关键数值。结论应总结前文，'
          '若确有新数字，需回前文补来源：' % len(new))
        w()
        w('| 数值 | 类型 | 指标名 |')
        w('|--:|:--|:--|')
        for val, unit, name in new[:20]:
            w('| %s | %s | %s |' % (val, unit, name or '—'))
        w()
        flag('中', '结论越界', '结论章出现 %d 个前文未给出的关键数值' % len(new))
    w()

    # ⑦ 问题清单汇总
    w('## 七、问题清单汇总')
    w()
    if findings:
        order = {'高': 0, '中': 1, '低': 2}
        findings.sort(key=lambda x: order.get(x[0], 9))
        w('| 严重度 | 检查项 | 说明 |')
        w('|:--:|:--|:--|')
        for lv, item, msg in findings:
            mark = {'高': '🔴 高', '中': '🟠 中', '低': '🟡 低'}.get(lv, lv)
            w('| %s | %s | %s |' % (mark, item, msg))
    else:
        w('> ✅ 本次机械核查未发现问题。')
    w()
    w('---')
    w()
    w('**需人工确认的项**（脚本判不了的）：')
    w()
    w('- [ ] 同一指标的多值是否属「改进前/改进后」对照（对照是正常的，抄错不是）')
    w('- [ ] 摘要里那些找不到同值的数字，是否来自另一份口径的统计')
    w('- [ ] 表格比重列：分母是否与正文所述口径一致（样本量、项目数、题项数）')
    w('- [ ] 结论章的新数字是否真有前文支撑')
    w('- [ ] 四舍五入规则全文是否一致（先加后舍 vs 先舍后加）')
    w()
    w('> 报告由 `check_consistency.py` 生成，规则对应 `stages/07-正文章节辅导.md`')
    w('> 与 `stages/24-论文质量自检.md`。机械核查不能替代人工终审。')

    io.open(OUT, 'w', encoding='utf-8').write('\n'.join(lines))

    n_high = sum(1 for f in findings if f[0] == '高')
    n_mid = sum(1 for f in findings if f[0] == '中')
    n_low = sum(1 for f in findings if f[0] == '低')
    print('数字一致性核查报告已生成：%s' % OUT)
    print('发现问题 %d 项（高 %d / 中 %d / 低 %d）' % (len(findings), n_high, n_mid, n_low))
    return 1 if n_high else 0


if __name__ == '__main__':
    sys.exit(main())
