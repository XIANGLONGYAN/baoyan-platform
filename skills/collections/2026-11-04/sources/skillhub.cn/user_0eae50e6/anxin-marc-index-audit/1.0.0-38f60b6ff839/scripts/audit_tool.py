# -*- coding: utf-8 -*-
"""
审核修订工具 MVP（单文件，双击即用）
=====================================

给她本人用的一把螺丝刀：打开标引员交上来的 .mdb 数据包 → 逐条审 → 改 → 存回 .mdb
→ 随时看到「审了多少、改了多少」。

设计铁律（2026-09-08 逆向 Xwbj 后确立）
--------------------------------------
1. 留痕必须写进 Xwbj 认的列，否则她在日常工具里永远看不到。
     第四版分类号改前 / 关键词改前 / 标引员   ← Xwbj 认这 3 列
     加工状态 / 加工前分类号 / 加工前关键词   ← Xwbj 不认，本工具不再新增
2. 一个字节的新列都不加。
     · 审没审过 → 标引员 列（实测全空）写「审核人 日期」
     · 改没改过 → 比较「当前列」vs「改前列」，不等即已改
3. 绝不动原始包：打开时在同目录建 _审核工作区/<包名>_审核中.mdb，
   所有编辑只写工作副本。
4. 覆盖「关键词改前」前，先把论文原作者词备份成 CSV（安全网）。
5. 系统不自动改任何值，只提示。

启动：  python audit_tool.py [数据包所在目录]
"""

import os
import sys
import re
import csv
import io
import json
import time
import shutil
import datetime
import threading
import unicodedata
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import pyodbc

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    import index_engine as eng
except Exception:
    eng = None

# ---------------------------------------------------------------- 常量

MDB_PWD = "wanfang1234"
DRV = "Microsoft Access Driver (*.mdb, *.accdb)"
TABLE = "cddb"
KEY = "馆藏号"

F_TITLE, F_MAJOR, F_DEG, F_ORG = "正题名", "专业", "授予学位", "授予学位单位"
F_AUTHOR, F_TUTOR = "作者", "导师"
F_CLS_NOW, F_CLS_PRE = "第四版分类号", "第四版分类号改前"
F_KW_NOW, F_KW_PRE = "关键词", "关键词改前"
F_CLS_ERR, F_KW_ERR = "分类号错因", "关键词错因"
F_CLS_BY, F_KW_BY = "分类号标引员", "关键词标引员"
F_REVIEW = "标引员"
F_TAG2 = "tag2"
F_ABSTRACT = "文摘"

# ---- 交付给原单位标引客户端用的账号名（v11.13）----
# 为什么单独一个常量：那套客户端判断「这条标引完了」看的是
#   分类号标引员 / 关键词标引员 两列非空 + tag2=True，
# 而且它很可能会拿这两列去跟**当前登录用户**比对——写错名字，"刷新未完论文"
# 照样把记录算成"没标引完"。self.reviewer 是咱们自己的留痕（会带日期），
# 这两者不是一回事，别混用。
# 取值依据：老交付包（2026-05-001/002/008）里清一色是这个值，
# 工具左下角「用户：」也是同一个名字。换人/换号时改这一行即可。
TOOL_ACCOUNT = "包宇"

# 细则 2.3：关键词一般标 3-8 个。3 个是**下限**——任何写入（人工保存 / 单独处理 /
# 批量规则）都不允许把关键词改到少于 3 个；改前值本身不足 3 个的（规则 kw_lt3 命中），
# 是"要修的错"，不是"可以保留的状态"。撤销 / 还原是安全网，不受此限。
MIN_KW = 3
MAX_KW = 8

# ---- 交付标记（v11.11）----
# 为什么需要：审过但没改的记录，分类号/关键词都等于改前值，跟「还没审」的
# 记录长得一模一样。原工具只对比「现在值 vs 改前值」，数不出「审过且未改动」
# 有多少条。所以导出交付包时给每条记录打一个明标记，原工具按这一列
# 分组 / 筛选即可出数；未审的留空，不干扰「还有多少条没审」的统计。
MARK_COL = "审核结论"
MARK_UNCHANGED = "未改动"     # 审过，分类号和关键词都没改
MARK_CHANGED = "已改动"       # 审过，分类号或关键词改了
# 未审 = 留空（NULL）


def kw_parts(v):
    """关键词串 → 词列表（中英文分号都认）。"""
    return [x.strip() for x in re.split(r"[;；]", s(v)) if x.strip()]

READ_COLS = [KEY, F_TITLE, F_MAJOR, F_DEG, F_ORG, F_AUTHOR, F_TUTOR,
             F_CLS_NOW, F_CLS_PRE, F_KW_NOW, F_KW_PRE,
             F_CLS_ERR, F_KW_ERR, F_CLS_BY, F_KW_BY, F_REVIEW, F_ABSTRACT]

CLS_ERR_OPTIONS = ["", "类目错选", "分类过粗", "分类过细", "应为相关学科",
                   "双号冗余", "缺号", "其他"]
KW_ERR_OPTIONS = ["", "数量不足", "数量过多", "含动词性词语", "含套话",
                  "漏标核心词", "专指度不够", "用词不规范", "重复", "其他"]

PORT = 8765


# ---------------------------------------------------------------- 工具

def now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def s(v):
    return "" if v is None else str(v).strip()


# Access(.mdb) 同一时刻只允许一个写者：并发写会互相阻塞，直到把请求拖超时。
# 服务端是多线程的（ThreadingHTTPServer），所以**所有写库统一走这把锁串行化**，
# 避免「一条写卡住 → 全站写操作排队」。
_DB_WLOCK = threading.Lock()


class DBWriteError(Exception):
    pass


def connect(path):
    # 先按加密库（带密码）连；失败则回退无密码直连（现场生成的测试样例包、
    # 以及部分未加密的 .mdb 都属于这种情况）。
    try:
        return pyodbc.connect(
            "DRIVER={%s};DBQ=%s;PWD=%s;" % (DRV, path, MDB_PWD), autocommit=False)
    except pyodbc.Error:
        return pyodbc.connect(
            "DRIVER={%s};DBQ=%s;" % (DRV, path), autocommit=False)



def _col_exists(cur, table, col):
    """表里是否已有这一列（加列前先问，重复 ADD COLUMN 会报错）。"""
    try:
        for c in cur.columns(table=table):
            if c.column_name == col:
                return True
    except Exception:
        pass
    return False


def run_writes(path, jobs):
    """在一次连接、一次提交里跑完 jobs（每项 = (sql, params)）。

    这是所有写库的唯一入口：连接**一定会被释放**（finally），
    避免早先那种「写失败 → 连接泄漏 → 持有 .mdb 写锁 → 后面所有写永久阻塞」。
    返回执行过的语句数。
    """
    if not jobs:
        return 0
    with _DB_WLOCK:                     # 串行化：Access 只能单写
        cn = None
        try:
            cn = connect(path)
            cur = cn.cursor()
            for sql, params in jobs:
                cur.execute(sql, params)
            cn.commit()
            return len(jobs)
        except Exception as e:
            if cn is not None:
                try:
                    cn.rollback()
                except Exception:
                    pass
            raise DBWriteError(str(e))
        finally:
            if cn is not None:
                try:
                    cn.close()
                except Exception:
                    pass


def table_cols(cur):
    rows = [(r.ordinal_position, r.column_name) for r in cur.columns(TABLE)]
    rows.sort()
    return [c for _, c in rows]


def kw_parts(v):
    return [p.strip() for p in re.split(r"[;；]", s(v)) if p.strip()]


def keep_unchanged(new, old):
    """防呆（v11.16）：新旧值**只是分隔符形状不同**时，写回旧值。

    为什么要这么一道：保存流程会先把分类号/关键词拆成词、再用全角「；」拼回去，
    于是标引员原本写的半角 `;` 被换成全角 `；`——内容一个字没改，但「改前 vs 现在」
    是按字节比的，于是凭空多出一条「已改动」。
    实例：2026-09-17 的 D04542807（ID=110），关键词 `苯并[a]芘;妊娠期暴露;卵巢储备功能`
    被写成全角版本，Ui 口里它就从「未改动」跑去了「已改动」。

    放行原则：**只有拆开后逐项完全相同（顺序也一样）才回退**。
    真改了内容、换了顺序、增删了词，一律照写不误。
    """
    if new is None or old is None:
        return new
    a, b = kw_parts(new), kw_parts(old)
    if not a or a != b:
        return new
    return old


CLS_RE = re.compile(r"^[A-Z]{1,2}\d[\d.\-A-Z]*$")


# ------------------------------------------------- 从标题提取候选关键词
# 没有 jieba 之类的分词库，用规则实现：清洗 → 切分 → 打分 → 去重。
# 定位是「给候选让人工点选」，不是自动填——算法再准也有语义盲区。

TITLE_NOISE = re.compile(r"[《》〈〉\"'“”‘’\[\]（）()【】]")
TITLE_SPLIT = re.compile(r"[\s/、,，:：;；|]+")
# 只挑真正的连词做切分点。单字高频字（中/上/下/内/为/从/以/由/向）绝不能当切分点，
# 否则「中国」会被切成「国」、「老年男性合并」被切成「老年男性合」（实测踩过）。
TITLE_PART = re.compile(r"的|与|和|及|对|并|或|其")
EN_SPEC = re.compile(r"[A-Za-z][A-Za-z0-9\-]{1,}")
EN_STOP = {"the", "and", "of", "in", "on", "for", "to", "with", "by", "a", "an"}
# 结尾套话：要循环剥，否则「…优化研究」只剥掉「研究」，「优化」还留着
KW_TAIL = re.compile(
    r"(研究|分析|探讨|优化|应用|设计|实现|评价|测度|综述|进展|现状|对策|策略|"
    r"方法|技术|机制|影响|问题|体系|水平|因素|特征|规律|模型|实验|试验|"
    r"报告|实践|初探|浅析|探究|思考|展望|探索|建立|构建|制备|合成|提取|"
    r"机制研究|效应|效果|性能|能力|特性|有效性|安全性|可靠性|稳定性|"
    r"可行性|适应性|耐久性|一致性)$")
# 开头套话
KW_HEAD = re.compile(
    r"^(基于|关于|试论|浅析|初探|一类|一种|若干|面向|面向|论)")
# 整体就是套话，不做候选
KW_JUNK = re.compile(
    r"^(研究|分析|探讨|优化|应用|设计|实现|评价|测度|综述|进展|现状|对策|策略|"
    r"方法|技术|机制|影响|问题|体系|水平|因素|特征|规律|模型|实验|试验|"
    r"报告|实践|初探|浅析|探究|思考|展望|探索|建立|构建|制备|合成|提取|"
    r"一类|一种|若干|基于|关于|试论|有效性|安全性|可靠性|稳定性)$")


def _strip_affix(w):
    """循环剥掉首尾套话，直到剥不动。"""
    for _ in range(4):
        w2 = KW_TAIL.sub("", w)
        w2 = KW_HEAD.sub("", w2)
        if w2 == w:
            break
        w = w2
    return w


def _trim_by_existing(w, ex):
    """候选词里若含已有关键词，剥掉那部分，避免重复标引。"""
    for e in ex:
        if e and len(e) >= 2 and e in w:
            w2 = w.replace(e, "").strip("和与及其的之")
            if len(w2) >= 2 and not KW_JUNK.match(w2):
                return w2
            return ""
    return w


def suggest_from_title(title, existing, top=5):
    """从标题提取候选关键词（给人工点选用）。返回 list[str]。"""
    t = TITLE_NOISE.sub(" ", s(title))
    t = re.sub(r"\([^)]*\)|（[^）]*）|\[[^\]]*\]", " ", t)
    ex = set(w.strip() for w in (existing or []) if w and w.strip())
    cands = []
    for seg in TITLE_SPLIT.split(t):
        seg = seg.strip()
        if not seg:
            continue
        # 英文 / 数字专名：命中即高优先级（Ag85B、Cu3V、FTH1…）
        for m in EN_SPEC.finditer(seg):
            w = m.group().strip("-")
            if len(w) >= 2 and w.lower() not in EN_STOP:
                cands.append((w, 3))
        # 中文片段：按虚词再切
        for p in TITLE_PART.split(seg):
            p = p.strip()
            if len(p) < 2:
                continue
            p2 = KW_TAIL.sub("", p)
            if len(p2) < 2 or KW_JUNK.match(p2):
                continue
            cands.append((p2, 2 if len(p2) <= 6 else 1))
            # 超长片段（无分词库切不动）兜底：取前 4 字。
            # 中文标题前 4 字常是核心主体，如「漳泽水库水动力水质模拟」→「漳泽水库」
            if len(p2) > 10:
                cands.append((p2[:4], 0))
    ordered = sorted(cands, key=lambda x: (-x[1], -len(x[0])))
    out, seen = [], set()
    # 先只收正常候选；一个都收不到时，才动用「前 4 字截断」兜底（优先级 0）
    for pr_floor in (1, 0):
        if out:
            break
        for w, pr in ordered:
            if pr < pr_floor:
                continue
            w = _strip_affix(w)
            if len(w) > 10:                      # 太长的片段不像关键词
                continue
            # 纯字母碎片（Cu3V(S,Se)4 里的 Se / Cd）没检索价值
            if re.match(r"^[A-Za-z\-]+$", w) and len(w) < 3:
                continue
            w = _trim_by_existing(w, ex)
            if not w or w in ex or w in seen:
                continue
            if len(w) < 2 or re.match(r"^[\d\.\-\s]+$", w):
                continue
            seen.add(w)
            out.append(w)
            if len(out) >= top:
                break
    return out


# 从易混提示文案里提取「可换用的号」：形如「…应入 D638」「…入 TM28」；
# 「勿入 X」是反向告警（X 是不能去的号），必须排除。
SUG_RE = re.compile(r"(?<!勿)入\s*([A-Z][A-Z0-9.\-/]*)")


def hint_suggest(text, in_use=()):
    """返回提示文案里建议换用的分类号（去掉已在用的），无则 []。"""
    got = []
    for m in SUG_RE.finditer(text or ""):
        for no in re.split(r"[/、,，]", m.group(1)):
            no = no.strip(" .-")
            if no and no not in in_use and no not in got:
                got.append(no)
    return got


def inspect_row(rec):
    """机检：只提示，不改值。返回 {"cls":[(级别,文本[,建议号列表])...], "kw":[...]}"""
    out = {"cls": [], "kw": []}
    cls = s(rec.get(F_CLS_NOW))
    kw = s(rec.get(F_KW_NOW))
    title = s(rec.get(F_TITLE))

    # ---- 分类号 ----
    if not cls:
        out["cls"].append(("强", "分类号为空"))
    else:
        parts = [p for p in re.split(r"[;；]", cls) if p.strip()]
        for p in parts:
            if not CLS_RE.match(p):
                out["cls"].append(("强", "格式异常：%s" % p))
        if eng is not None:
            try:
                hint = eng.confusion_hint(cls)
                if hint:
                    # 双号时降级为弱提示：已经给了两个号，易混提示多半多余
                    lvl = "弱" if len(parts) > 1 else "中"
                    # 单号且文案里给出了目标号 → 附上「换用」建议（由人点按钮才生效）
                    sug = hint_suggest(hint, parts) if len(parts) == 1 else []
                    out["cls"].append((lvl, hint, sug) if sug else (lvl, hint))
            except Exception:
                pass
        # 20 条易混主题细则：命中也进 per-record 提示（级别「中」）
        try:
            for h in subject_hits(rec):
                out["cls"].append(("中", "【%s】%s" % (h["id"], h["msg"])))
        except Exception:
            pass

    # ---- 关键词 ----
    parts = kw_parts(kw)
    if not parts:
        out["kw"].append(("强", "关键词为空"))
    else:
        if len(parts) < 3:
            out["kw"].append(("强", "仅 %d 个词，少于 3 个下限" % len(parts)))
        if len(parts) > 8:
            out["kw"].append(("中", "共 %d 个词，超过 8 个上限" % len(parts)))
        if len(set(parts)) != len(parts):
            out["kw"].append(("中", "有重复词"))
        longs = [p for p in parts if len(p) > 30]
        if longs:
            out["kw"].append(("中", "词过长（>30 字）：%s" % "、".join(longs[:3])))
        joins = [p for p in parts if any(c in p for c in ("的", "和", "与"))]
        if joins:
            out["kw"].append(("弱", "含连接词：%s" % "、".join(joins[:3])))
        if eng is not None:
            try:
                _, _, problems, _ = eng.revise_keywords(
                    title, kw, max_n=8, min_n=3, auto_fix=False)
                if problems:
                    out["kw"].append(("弱", problems))
            except Exception:
                pass
        try:
            for _, m in kw_subject_hits(parts):
                out["kw"].append(("中", m))
        except Exception:
            pass
    return out


# ---------------------------------------------------------------- 批量规则
#
# 批量判的价值 = 把同类问题聚成一批，一次判/一次改，而不是逐条翻。
# 每条规则 = 筛选条件 + 动作。动作分两类：
#   auto_*  —— 确定性强，可批量自动改（改前留痕、整批可撤销）
#   review  —— 只圈出来给人看，系统不动手

QMARK = re.compile(r"[?？]")


# ------------------------------------------------ 细则内置（批量判的依据）
#
# 依据：《智库泉标引工作标准及细则 20250306》（下称"细则"）。
# 只收**机械可判**的条款——不读全文、不理解论文内容就能判的。
# 需要理解内容才能判的（如"概念标引严禁字面标引"）原则上不进规则；
# 但单字字面标引（"玻""棉"）可作廉价启发式并一键删除（kw_literal，auto）——单字关键词
# 在中文标引里几乎都是字面标引，误删风险极低；概念词由人工补或由「不足3个」从题名补。
#
# 【重要】细则推翻了两条旧规则，改判依据写在下面对应条目处：
#   · 关键词数量：细则 2.3「一般标 3-8 个」→ 多于 3 个**不是错**，超过 8 个才要处理。
#     旧规则「多于 3 个删到 3 个」违反细则，已废除，改为 kw_gt8。
#   · 分类号数量：细则「多主题文献…对各主题分别给号」「可用组配的方法」→
#     双号/多号**可能是正确标引**。旧规则「只留第一个号」违反细则，cls_multi 改为只提示。

# 细则 2.1(2)：不用无检索意义的虚词（泛指词），如"研究""发展""建立"
KW_STOP = (u"研究", u"发展", u"建立", u"探讨", u"浅析", u"初探", u"探析",
           u"展望", u"现状", u"对策", u"建议", u"思考", u"综述", u"探究")

# 细则 2.1(2)：词中不用"和""与""的"等字（如"商业计划与管理"应拆为两个词）
KW_CONN = u"和与的及或"

# 细则 2.9：关键词中不要出现特殊符号。书名号《》按 2.7 是**允许**的，不在此列。
KW_SYMBOL = u"/\\（）()[]【】·＊*&<>＋+～~"

# 细则 2.10：带引号的词，去掉引号（或不采纳该词）
KW_QUOTE = u"\"'“”「」『』"

# 细则 2.11：中文全称后跟括号英文缩写 → 去掉括号和缩写，保留中文全称
RE_PAREN_EN = re.compile(r"^(.+?)[（(]([A-Za-z][A-Za-z0-9\s\.\-]{0,12})[)）]$")

# 细则 5.3：关键词里的 / 与 - 的处理
#   · 通用缩写/复合写法（「三层C/S模式」「DVB-S2标准」「B/S」「SD-WAN」）保留，不拆也不当符号报
#   · 其余含 / - 的词（「图像/视频编码」「气相色谱-质谱法」「钢结构-混凝土」）按拆分处理
KW_SPLIT_CHARS = u"/-/／－"                       # 需要拆分的斜杠/短横（含全角）
KW_SPLIT_KEEP = re.compile(                       # 命中则整词保留
    r"^[一-鿿]*[A-Za-z0-9]+(?:[-/][A-Za-z0-9]+)+[一-鿿]*$")

# 细则5.3 拆分时的「公共后缀」：把最后一段的公共修饰词分配给前面各段，
# 使拆分结果是完整概念词而非字面碎片。
# 例：图像/视频编码→图像编码、视频编码；气相色谱-质谱法→气相色谱法、质谱法。
# 只收「单字/双字通用修饰词」，不收「色谱法/质谱法」这类复合词——否则会把
# 「气相色谱-质谱法」错配成「气相色谱质谱法」。按长度降序匹配，优先取更长的词。
KW_SPLIT_SUFFIX = (
    "编码","工艺","技术","系统","方法","模型","算法","理论","材料","设备",
    "装置","过程","分析","设计","控制","应用","研究","试验","标准","网络",
    "结构","性能","特性","机制","效应","反应","处理","制备","动力学","化合物",
    "数据库","传感器","处理器","控制器","可视化","自动化","智能化","稳定性",
    "可靠性","准确性","有效性","安全性","法",
)
KW_SPLIT_SUFFIX_SORTED = sorted(KW_SPLIT_SUFFIX, key=len, reverse=True)

# 细则 2.4.11：模式生物在关键词中不体现
MODEL_ORG = (u"斑马鱼", u"拟南芥", u"小鼠", u"大鼠", u"果蝇", u"线虫",
             u"酵母菌", u"酿酒酵母", u"小白鼠", u"裸鼠")

# 细则 2.1(1)：关键词是词或复合词，不能是词组、短语和句子。
# 只取「纯中文 ≥14 字」——专业术语本身就长（胰岛素样生长因子结合蛋白2 是 13 字），
# 带字母数字的更不算；阈值定 10 字会误报 4% 以上，全是真术语。
KW_LONG = 14
RE_ALL_HAN = re.compile(u"^[\\u4e00-\\u9fa5]+$")

# 细则 2.4.7：英文缩写最好加能表明属性的词（KPI → KPI指标）
RE_ENABBR = re.compile(r"^[A-Za-z][A-Za-z0-9\.\-]{1,7}$")

# 细则「常见问题」里的 主题词 → 指定分类号。
# 【用法注意】这张表**不做批量规则**，只做「选号」时的建议。
# 原因：做过实测——按字面匹配圈出 799 条，抽查 12 条有 8 条是误报。
#   例："制造业集聚对城市经济韧性的影响"（区域经济，原号 F127 是对的）被圈成"应入 F426"；
#       "小说《山羊同学的献礼》"（文学作品 I207.4）被圈成"校园欺凌应入 G474"。
#   字面匹配判不了论文主题，批量提示会误导。放在选号弹层里给建议，由人判断才安全。
# (主题词, 建议号, 依据原文)
TOPIC_CLS = [
    (u"制造业", "F426", u"制造业入F426"),
    (u"上市公司", "F279.246", u"上市公司 F279.246;F832.51"),
    (u"证券公司", "F832.39", u"证券公司 F832.39"),
    (u"期货", "F832.51", u"期货入F832.51"),
    (u"网络成瘾", "D669.5", u"网络成瘾 D669.5"),
    (u"同声传译", "H315.9", u"同声传译 H315.9"),
    (u"温泉", "P314.1", u"温泉 P314.1"),
    (u"物联网", "TN915.85", u"物联网 TN915.85"),
    (u"神经胶质瘤", "R730.264", u"神经胶质瘤 R730.264"),
    (u"3D打印", "TP391.73", u"3D打印入TP391.73"),
    (u"增材制造", "TP391.73", u"3D打印入TP391.73"),
    (u"云计算", "TP393.01", u"云计算 TP393.01"),
    (u"自动驾驶", "U471.1", u"自动驾驶 U471.1-39"),
    (u"人类命运共同体", "D820", u"人类命运共同体 D820"),
    (u"校园霸凌", "G474", u"校园霸凌看不出中小学的放G474"),
    (u"校园欺凌", "G474", u"校园霸凌看不出中小学的放G474"),
    (u"慢阻肺", "R563", u"慢阻肺 R563"),
    (u"慢性阻塞性肺疾病", "R563", u"慢阻肺 R563"),
    (u"肺栓塞", "R563.5", u"肺栓塞 R563.5"),
    (u"针灸", "R246", u"针灸治疗一般入R246"),
    (u"校外培训", "G522.72", u"中小学校外培训机构入G522.72私立"),
    (u"培训机构", "G522.72", u"中小学校外培训机构入G522.72私立"),
    (u"儿童糖尿病", "R725.8", u"儿童Ⅰ型糖尿病 R725.8"),
    (u"早产儿", "R722.6", u"超早产儿疾病 R722.6"),
    (u"混凝土结构", "TU375", u"混凝土结构入TU375（混凝土入TU528）"),
    (u"电热材料", "TM241.2", u"电热材料入TM241.2"),
    (u"热电材料", "TN304", u"热电材料入TN304下各类"),
    (u"水下光通信", "TN929.1", u"水下光通信入TN929.1光通信"),
    (u"电磁放射", "X591", u"放射性废物：电磁放射入X591"),
    (u"核放射", "TL94", u"放射性废物：核放射入TL94"),
    (u"电子医保支付", "R197.1", u"电子医保支付发展策略 R197.1"),
    (u"学校饮食卫生", "G478.5", u"G478.5 学校饮食卫生"),
    (u"惯性导航", "U666.12", u"惯性导航 U666.12 / V249.322"),
    (u"农村治理", "D638", u"农村治理是政治问题，入D638，不能入D669"),
    (u"社区治理", "D638", u"社区治理是政治问题，入D638，不能入D669"),
    (u"中医肿瘤", "R273", u"中医肿瘤入R273，可用:与R73组配"),
    (u"护理学", "R473", u"护理学R473，且必须是第一位"),
    # —— 以下由「20条易混主题细则(2026-09-15)」补充的 topic→class 映射 ——
    (u"中国企业", "F279.241", u"中国企业旧号F276.1，现按内容归F279.241(一般企业)"),
    (u"催化剂", "TQ426", u"催化剂：应用(如氨气制造)入TQ113.247；工业化生产入TQ426；分子结构与性能研究入O643.36"),
    (u"脑电", "TN911.7", u"脑电信号识别入TN911.7；研究体内生理信号入R318.04"),
    (u"小儿", "R72", u"小儿内外科疾病应入儿科R72/R73"),
    (u"外交", "D8", u"外交史按学科内容归类，勿入K1(世界史)；如美国对华政策入D871.29"),
    (u"人才", "C969", u"各学科专业人才入C969(:学科)；总论入C96"),
    (u"农民运动", "D422.7", u"D42农民运动理论最好不用，可入D422.7或F328"),
    (u"电热材料", "TM241.2", u"电热材料(电生热)入TM241.2"),
    (u"热电材料", "TN304", u"热电材料(热电转换)入TN304下各类/TN377"),
    (u"多重区分", "D8", u"多重区分先按学科内容再按国家/时代，勿入K1XX"),
    (u"电工陶瓷", "TQ174.75", u"电工陶瓷制造入TQ174.75，应用入TM28"),
    # —— 由「易混主题细则(二) 2026-09-15」补充的 topic→class 映射 ——
    # 注意：topic_hint 取首个命中，故「具体词」须排在「泛指词」之前
    (u"肿瘤诊断学", "R730.4", u"肿瘤诊断学 R730.4"),
    (u"微晶玻璃", "TQ171.733", u"微晶玻璃(铸石玻璃)入TQ171.733"),
    (u"铸石玻璃", "TQ171.733", u"微晶玻璃(铸石玻璃)入TQ171.733"),
    (u"水稻遗传育种", "S511.032", u"水稻遗传育种 S511.032 或 S511:S503.2"),
    (u"水稻", "S511", u"水稻遗传育种 S511.032 或 S511:S503.2"),
    (u"奏鸣曲", "J657.41", u"论各国器乐曲入J657(如钢琴奏鸣曲J657.41)，中国入J647"),
    (u"交响曲", "J647", u"器乐曲中国入J647，各国入J657"),
    (u"器乐曲", "J647", u"器乐曲中国作品入J647，各国入J657"),
    (u"作曲理论", "J614", u"作曲理论入J614，作词法入J614.9"),
    (u"戏剧音乐", "J617", u"戏剧音乐(强调音乐)入J617，戏剧艺术(表演)入J82/J83"),
    (u"翻译", "H315.9", u"英文翻译(含文学翻译)直接入H315.9"),
    (u"中小学", "G6", u"校园霸凌能看出中小学的放G6下对应各类"),
    # —— 由「第 27 条真实纠错样例(2026-09-15)」补充的 topic→class 映射 ——
    (u"银行信贷", "F832.4", u"银行信贷业务/信贷风险管理入 F832.4"),
    (u"信贷风险", "F832.4", u"银行信贷业务/信贷风险管理入 F832.4"),
    (u"保险", "F842.4", u"保险(含保险公司、商业保险)入 F842.4"),
    (u"项目管理", "F273.1", u"企业技术开发/项目管理入 F273.1"),
    (u"农产品流通", "F326.6", u"农产品流通组织入 F326.6"),
    (u"太阳能", "TM615", u"太阳能利用入 TM615(太阳能发电)或 TK512(太阳能热利用)"),
    (u"地基处理", "TU472", u"地基处理入 TU472(区别于 TU473 桩基)"),
    (u"离子渗氮", "TG174.4", u"离子渗氮/表面处理入 TG174.4"),
    (u"表面处理", "TG174", u"表面处理/覆层技术入 TG174 下各类"),
    (u"制氢", "TQ116.21", u"制氢/电解水入 TQ116.21"),
    (u"电解池", "TQ116.21", u"固体氧化物电解池/电解制氢入 TQ116.21"),
    (u"妇女保健", "R173", u"妇女保健/妇女病预防入 R173"),
    (u"医疗服务", "R197.1", u"医疗服务/卫生事业管理入 R197.1(非临床R71)"),
]


def clc_load():
    """加载《中图法》类号表（号→类目名）。优先第 5 版全量表。
    做两件修补：①展开范围号（D73/77 → D73…D77）②记下哪些号段表里有条目，
    表里整段缺失的（如 I7 各国文学）不参与"查不到"判定，避免整批误报。"""
    global CLC, CLC_PRE2
    if CLC is None:
        CLC = {}
        for fn in ("_中图法分类表_全.json", "_中图法分类表.json"):
            try:
                p = os.path.join(_HERE, fn)
                if os.path.exists(p):
                    with io.open(p, encoding="utf-8") as f:
                        CLC = json.load(f)
                    break
            except Exception:
                pass
        # ① 展开范围号
        for k in list(CLC):
            m = re.match(r"^([A-Z]{1,2})(\d{2,3})/(\d{2,3})$", k)
            if not m:
                continue
            a, b = int(m.group(2)), int(m.group(3))
            if a >= b or b - a > 40:
                continue
            for i in range(a, b + 1):
                CLC.setdefault("%s%0*d" % (m.group(1), len(m.group(2)), i),
                               CLC[k])
        # ② 记录有条目的号段（前 2 位）
        CLC_PRE2 = set(k[:2] for k in CLC if len(k) >= 2)
    return CLC


def clc_name(num):
    """类号 → 类目名；查不到就逐级缩短再查，还查不到返回空串。"""
    d = clc_load()
    n = s(num).strip()
    if not n or not d:
        return ""
    while n:
        if n in d:
            return s(d[n])
        if "." in n:
            n = n.rsplit(".", 1)[0]
        elif len(n) > 2:
            n = n[:-1]
        else:
            break
    return ""


def cls_in_table(num):
    """类号是否存在于类表中。组配号（A:B）、复分号（A-4）拆开逐级查。
    表没加载时一律放行，避免误报。"""
    d = clc_load()
    if not d:
        return True
    n = s(num).strip().upper()
    if not n:
        return True
    for seg in re.split(r"[:：]", n):
        if not _cls_seg_in_table(seg, d):
            return False
    return True


def _cls_seg_in_table(seg, d):
    seg = re.split(r"[-—(（=]", seg)[0].strip()
    if not seg:
        return True
    # 数据源整段缺失（如 I7 各国文学、D7 各国政治）→ 判不了，放行不误报
    if len(seg) >= 2 and seg[:2] not in CLC_PRE2:
        return True
    # I2-I7（中国文学、各国文学）在数据源里只有零星几个粗号，判了就是整批误报
    if re.match(r"^I[2-7]", seg):
        return True
    if seg in d:
        return True
    while "." in seg:                       # Q959.134.3 → Q959.134 → Q959
        seg = seg.rsplit(".", 1)[0]
        if seg in d:
            return True
    # 最短缩到 2 位（TU3 这种），不缩到单字母——否则任何号都能命中大类而漏报
    while len(seg) > 2:                     # TU375 → TU37 → TU3
        seg = seg[:-1]
        if seg in d:
            return True
    return False


def topic_hint(title, kw):
    """题名/关键词命中细则「常见问题」里的主题词，但分类号没用建议号 → 返回提示。
    只提示不动手：细则给的号也要结合文章内容判断。"""
    txt = (s(title) + ";" + s(kw)).upper()
    if not txt.strip(";"):
        return None
    for word, num, why in TOPIC_CLS:
        if word in txt:
            return (word, num, why)
    return None


def kw_stop_hit(parts):
    return [p for p in parts if p in KW_STOP]


def kw_conn_hit(parts):
    out = []
    for p in parts:
        if len(p) < 4:
            continue
        for i in range(1, len(p) - 1):      # 首尾位置不算
            if p[i] in KW_CONN:
                out.append(p)
                break
    return out


def kw_symbol_hit(parts):
    out = []
    for p in parts:
        # / - 交给 kw_split 处理（或属保留写法），不再被当成"特殊符号"误报
        if any(c in KW_SPLIT_CHARS for c in p):
            continue
        for ch in p:
            if ch in KW_SYMBOL:
                out.append(p)
                break
    return out


def kw_split_parts(p):
    """细则5.3：一个含 / - 的关键词要不要拆、拆成什么。
    返回 (changed, [part, ...])；changed=False 表示整词保留。
    拆分后做「公共后缀分配」：取最后一段的公共修饰词分配给前面各段，
    使结果是完整概念词。例：图像/视频编码→图像编码、视频编码。"""
    if KW_SPLIT_KEEP.match(p):
        return False, [p]
    frags = [f.strip() for f in re.split(r"[-/／－\u2010\u2212]", p) if f.strip()]
    if len(frags) < 2:
        return False, [p]
    # 公共后缀：取最后一段能匹配到的最长通用修饰词
    last = frags[-1]
    suffix = ""
    for s in KW_SPLIT_SUFFIX_SORTED:
        if last.endswith(s) and len(last) > len(s):
            suffix = s
            break
    if suffix:
        for i in range(len(frags) - 1):
            if not frags[i].endswith(suffix):
                frags[i] = frags[i] + suffix
    return True, frags


def kw_literal_hit(parts):
    """细则3(3) 字面标引提示（启发式·仅提示）：单字中文关键词疑似字面标引。
    例：「玻」「棉」应改为概念词「玻璃棉」。真正的概念/字面判断靠人，这里只圈疑似。"""
    out = []
    for p in parts:
        if len(p) == 1 and unicodedata.category(p).startswith("Lo"):
            out.append(p)
    return out


def kw_contain_hit(parts):
    """细则 2.4.6：重复的或包含关系的，保留一个即可。"""
    out = []
    uniq = []
    for p in parts:
        if p not in uniq:
            uniq.append(p)
    for a in uniq:
        if len(a) < 2:
            continue
        for b in uniq:
            if a != b and a in b:
                out.append((a, b))
                break
    return out


def kw_model_hit(parts):
    return [p for p in parts if p in MODEL_ORG]


def kw_long_hit(parts):
    return [p for p in parts if len(p) >= KW_LONG and RE_ALL_HAN.match(p)]


def kw_enabbr_hit(parts):
    out = []
    for p in parts:
        if RE_ENABBR.match(p) and re.search(r"[A-Z]", p):
            out.append(p)
    return out


def kw_purge_bad(parts):
    """「不合格词删除」要删的词（2026-09-17 安昕定的范围）：
      泛指虚词(研究/发展/建立…) + 单字(玻/棉) + 模式生物(斑马鱼/小鼠…) + 含问号噪声词。

    共同点：都是**整词精确命中才删**，判定确定，不会误伤专业术语。
    反过来，以下几类**不删**，因为细则是要求「改」不是「删」：
      纯英文缩写(KPI→KPI指标)、含和/与/的(应拆两个词)、过长短语、包含关系。
    返回保持原顺序、已去重的 list。"""
    bad = set(kw_stop_hit(parts)) | set(kw_model_hit(parts)) \
        | set(kw_literal_hit(parts)) | set(p for p in parts if QMARK.search(p))
    return [p for p in parts if p in bad]


def _add_ok(c, keep, bset):
    """从题名补进来的词是否够干净。两道卡：
      ① 不能是刚被删掉的词 —— 否则前脚删「斑马鱼」后脚又从题名补回来，等于白删；
         （题名里常出现模式生物，实测这条必踩）
      ② 不能跟保留的词互为子串 —— suggest_from_title 对长标题有「取前 4 字」的
         兜底，会造出「深层页岩气 → 深层页岩」这种残片，必须挡掉。"""
    if not c or c in keep or c in bset:
        return False
    for k in keep:
        if k and (c in k or k in c):
            return False
    return True


def kw_purge_plan(kw, title):
    """算「删除 + 补足」的方案，rule_match / rule_apply / 前端预览共用同一个出口。
    返回 (bad, keep, add, new_kw)；add=[] 表示无需补，new_kw='' 表示改不动。"""
    parts = kw_parts(kw)
    bad = kw_purge_bad(parts)
    if not bad:
        return ([], parts, [], "")
    bset = set(bad)
    keep = [p for p in parts if p not in bset]
    if len(keep) >= MIN_KW:
        return (bad, keep, [], ";".join(keep))
    # 补到 3 个（细则 2.3 硬下限）。候选池把 bad 也当 existing 传进去，
    # 让它一开始就不往被删的词上凑；再过一遍 _add_ok 挡残片和重复。
    need = MIN_KW - len(keep)
    add = []
    for c in suggest_from_title(title, keep + bad, top=8):
        if _add_ok(c, keep, bset):
            add.append(c)
            if len(add) >= need:
                break
    if len(keep) + len(add) < MIN_KW:
        # 补不出来 → 宁可这条不动，也不在库里留一个低于下限的值
        return (bad, keep, add, "")
    return (bad, keep, add, ";".join(keep + add))

# ------------------------------------------------- 自定义分类号替换表
# 用法：审核中发现「某号一律应改成另一号」（如 F426.4 → F426），记进表里，
# 之后每个包都能按这条批量执行，不必每次手工改。表里的内容可在界面上增删。
CLS_MAP_FILE = os.path.join(_HERE, "_cls_replace.json")
CLS_MAP_DEFAULT = {
    "F426.4": {"to": "F426",
               "why": "安昕 2026-09-09：F426.4 一律并入 F426"},
}


def cls_map_load():
    m = {}
    if os.path.exists(CLS_MAP_FILE):
        try:
            m = json.loads(io.open(CLS_MAP_FILE, encoding="utf-8").read())
        except Exception:
            m = {}
    if not isinstance(m, dict) or not m:
        m = dict(CLS_MAP_DEFAULT)
        cls_map_save(m)
    return m


def cls_map_save(m):
    try:
        io.open(CLS_MAP_FILE, "w", encoding="utf-8").write(
            json.dumps(m, ensure_ascii=False, indent=2))
        return True
    except Exception:
        return False


def cls_replace_hit(cls):
    """返回 [(旧号, 新号)...]，按分类号里出现的顺序。"""
    m = cls_map_load()
    out = []
    for p in [x.strip() for x in re.split(r"[;；]", s(cls)) if x.strip()]:
        v = m.get(p)
        if isinstance(v, dict) and s(v.get("to")):
            out.append((p, s(v.get("to"))))
        elif isinstance(v, str) and v.strip():   # 兼容 {号: 新号} 简写
            out.append((p, v.strip()))
    return out


RULES = [
    # (id, 名称, 动作, 说明, 分类)  分类：kw=关键词 cls=分类号 tt=题名
    # —— 可批量自动改（改前留痕、整批可撤销）——
    ("kw_trad", "关键词含繁体字", "auto", "整串繁转简（专业字噁/薹、扩展区字不转）", "kw"),
    ("kw_qmark", "关键词含问号/噪声", "auto", "直接删掉含 ? ？ 的词", "kw"),
    ("kw_quote", "关键词带引号", "auto", "细则2.10：去掉引号，保留词本身", "kw"),
    ("kw_paren", "中文后带英文缩写括号", "auto",
     "细则2.11：去掉括号和缩写，保留中文全称", "kw"),
    ("kw_dup", "关键词有重复", "auto", "细则2.4.6：去重，保留首次出现", "kw"),
    ("kw_lt3", "关键词不足 3 个", "auto", "细则2.3（3-8个）：从题名提取候选补到 3 个", "kw"),
    ("kw_split", "关键词含可拆分的斜杠/短横", "auto",
     "细则5.3：把\"图像/视频编码\"拆成\"图像编码\"\"视频编码\"、\"气相色谱-质谱法\"拆成\"气相色谱法\"\"质谱法\"；保留\"三层C/S模式\"\"DVB-S2标准\"等通用写法", "kw"),
    ("cls_map", "分类号按替换表改", "auto", "按自定义替换表批量改号（表可在下方增删）", "cls"),
    ("cls_econ_first", "经济类(F)多号只留首号", "auto",
     "经济类（F开头）的分类号若含多个号，只保留第一个号；其他大类多号原样不动", "cls"),
    # —— 只提示不改（需人工判）——
    ("cls_notable", "分类号不在类表中", "review",
     "类号在《中图法》里查不到，多半是错号或抄错", "cls"),
    ("cls_multi", "分类号不只一个", "review",
     "细则允许多主题分别给号/组配，不自动删；超过 3 个才需减（细则：一般1-3个）", "cls"),
    ("kw_gt8", "关键词多于 8 个", "review",
     "细则2.3 一般标 3-8 个，超出的建议删减", "kw"),
    ("kw_stop", "关键词是泛指虚词", "review",
     "细则2.1(2)：不用研究/发展/建立等无检索意义的词", "kw"),
    ("kw_symbol", "关键词含特殊符号", "review",
     "细则2.9：不要出现 / （） 等符号（书名号允许）", "kw"),
    ("kw_contain", "关键词有包含关系", "review",
     "细则2.4.6：重复或包含关系的保留一个（如 风险管理 / 风险）", "kw"),
    ("kw_conn", "关键词含和/与/的", "review",
     "细则2.1(2)：词中不用和、与、的，应拆成两个词", "kw"),
    ("kw_model", "关键词是模式生物", "review",
     "细则2.4.11：斑马鱼/拟南芥/小鼠等模式生物不体现", "kw"),
    ("kw_long", "关键词过长", "review",
     "细则2.1(1)：≥10 字可能是词组/短语，不是词", "kw"),
    ("kw_enabbr", "关键词是纯英文缩写", "review",
     "细则2.4.7：建议加属性词（KPI → KPI指标）", "kw"),
    ("kw_literal", "字面标引单字→删除", "auto",
     "细则3(3)：单字中文关键词（如\"玻\"\"棉\"）无检索意义、属字面标引，一键删除；概念词请手动补，或由「不足3个」从题名补", "kw"),
    ("kw_purge3", "不合格词删除＋补足3个", "auto",
     "一次做完两件事：①删掉四类不合格词——泛指虚词(研究/发展/建立/探讨/对策…)、"
     "单字(玻/棉)、模式生物(斑马鱼/小鼠/拟南芥…)、含问号噪声词；"
     "②删完不足 3 个的，从题名提炼补到 3 个。"
     "四类都是整词精确命中才删，不误伤专业术语；补了什么写进备注，可整批撤销", "kw"),
    ("kw_subject", "关键词规范(银行/细化)", "review",
     "标引细则举例：具体银行名(工商银行/建设银行)直接作关键词不必改商业银行；"
     "关键词应细化到具体术式/药名，避免只用上位泛称(如口服药物)", "kw"),
    ("cls_format", "分类号格式错误", "review",
     "细则1：字母+数字，主类号三位后加点", "cls"),
    ("cls_confuse", "分类号易混类目", "review", "中提示，需人工判", "cls"),
    ("cls_subject", "分类易混主题(67条细则)", "review",
     "内容相关标引细则(用户给出的易混主题全集)：中国/一般企业、建材/结构、疾病/护理、"
     "材料制造/应用、儿科、中医/西医、脑电/脑机接口、水下光通信、催化剂、疾病/手术、"
     "针灸、多重区分次序、上市公司/证券、病药同号、D42农民运动、农村/社区治理、"
     "电热/热电、人才、3D打印、放射性废物、翻译、并发症、中美语言对比、校外培训、"
     "油菜南北、新生儿、儿童糖尿病、早产儿、中医药/病、灸法、中医组配R259、"
     "C913全球问题、快递/邮政、湿地、采后保鲜、微晶玻璃、病理病因、水稻育种、"
     "中职课程、护理R473次序、器乐曲中外、作曲/作词、戏剧音乐、J类不常用号、"
     "多主题标引(P732;P444)等。命中即提示需按内容人工判", "cls"),
    ("title_trad", "题名含繁体字", "review",
     "只提示不改：题名是论文原始信息，转不转你说了算", "tt"),
]


# ---------------------------------------------------------------- 20 条易混主题细则
#
# 用户给定的 20 条「易混主题」标引细则（2026-09-15）。它们都依赖**文献内容**才能判
# 定，工具不读全文、不猜主题，所以一律做成 review（提示）规则：命中即把对应细则
# 文案推到审核人面前，由人结合题名/文摘判定。
# 结构：(id, 名称, 命中函数 hit(rec,cp,t), 提示文案 msg)
#   cp = 分类号分段列表(已转大写)；t = 题名(原始字符串)

def _cp(rec):
    return [x.strip().upper() for x in re.split(r"[;；]", s(rec.get(F_CLS_NOW)))
            if x.strip()]


def _cls_has(cp, prefix):
    return any(p.startswith(prefix.upper()) for p in cp)


def _cls_eq(cp, num):
    return any(p == num.upper() for p in cp)


def _title_has(t, kws):
    tl = s(t).lower()
    return any(k.lower() in tl for k in kws)


SUBJECT20 = [
    {"id": "s01", "name": "中国企业与一般企业",
     "hit": lambda rec, cp, t: _cls_eq(cp, "F276.1"),
     "msg": "F276.1(中国企业)与 F279.241(一般企业)易混：若文献并非专论中国企业，"
            "应改 F279.241。例「F276.1;F279.23」应审为「F279.241;F279.23」。"},
    {"id": "s02", "name": "建筑材料与建筑结构",
     "hit": lambda rec, cp, t: (
         _cls_has(cp, "TU528") and _title_has(t, ["结构", "构件", "梁", "柱", "框架", "抗震", "配筋"])
         or _cls_has(cp, "TU375") and _title_has(t, ["材料", "配比", "砂浆", "制备", "原料", "掺", "混凝土材料"])),
     "msg": "建筑材料与建筑结构易混：混凝土(材料)入 TU528，混凝土结构入 TU375。"
            "按文献讲『材料』还是『结构』判定。"},
    {"id": "s03", "name": "疾病与护理",
     "hit": lambda rec, cp, t: _cls_has(cp, "R47") and not _title_has(t, ["护理", "护", "护士"]),
     "msg": "疾病与护理易混：R473 护理学须为第一分类且主题确为护理；若文献讲某疾病本身"
            "(如肺癌)而非护理，不应入 R473(肺癌本身入 R734.2，肺癌护理才入 R473)。"},
    {"id": "s04", "name": "材料制造与应用",
     "hit": lambda rec, cp, t: (_cls_has(cp, "TQ174.75") or _cls_has(cp, "TM28"))
            and _title_has(t, ["陶瓷", "材料", "应用", "器件", "绝缘", "制备", "烧结", "配方", "电工"]),
     "msg": "材料制造与应用易混：以电工陶瓷为例，制造入 TQ174.75，应用入 TM28。"
            "按『制造』还是『应用』判定。"},
    {"id": "s05", "name": "小儿内外科入儿科",
     "hit": lambda rec, cp, t: _title_has(t, ["小儿", "儿童", "患儿", "婴幼儿", "儿科"])
            and any(p.startswith(("R5", "R6", "R73", "R74", "R77")) for p in cp)
            and not any(p.startswith("R72") for p in cp),
     "msg": "小儿内科、外科疾病应入儿科(R72/R73)，其他人群(成人)同名疾病才入相应各科。"
            "题名含『小儿/儿童』但分类在成人科室，请核对。"},
    {"id": "s06", "name": "中医与西医分开",
     "hit": lambda rec, cp, t: _cls_has(cp, "R73") and _title_has(t, ["中医", "中医药", "中药", "汤剂", "辨证"]),
     "msg": "中医与西医分开：中医肿瘤入 R273，可用『:』与 R73 组配；中西医结合入西医(R73)。"
            "当前含中医内容却只归西医 R73，请核对。"},
    {"id": "s07", "name": "脑电信号识别",
     "hit": lambda rec, cp, t: (_cls_has(cp, "TN911.7") and _title_has(t, ["脑电", "脑信号", "生理", "体内", "神经"]))
            or (_cls_has(cp, "R318.04") and _title_has(t, ["信号识别", "识别", "处理"])),
     "msg": "脑电信号识别：体外信号处理入 TN911.7；若研究体内生理信号入 R318.04。"
            "按『体外信号处理』还是『体内生理』判定。"},
    {"id": "s08", "name": "水下光通信",
     "hit": lambda rec, cp, t: _cls_has(cp, "TN929.3") and _title_has(t, ["光", "通信"]),
     "msg": "水下光通信应入 TN929.1(光通信)，不能入 TN929.3(水下通信)。"
            "当前含 TN929.3，请核对是否实为光通信。"},
    {"id": "s09", "name": "催化剂按角度给号",
     "hit": lambda rec, cp, t: _title_has(t, ["催化", "催化剂"])
            and not (_cls_has(cp, "TQ426") or _cls_has(cp, "TQ113.247") or _cls_has(cp, "O643.36")),
     "msg": "催化剂按研究角度给号：应用(如氨气制造的催化剂)入 TQ113.247；"
            "工业化生产入 TQ426；分子结构与性能研究入 O643.36。请核对角度。"},
    {"id": "s10", "name": "疾病与手术的归属",
     "hit": lambda rec, cp, t: _title_has(t, ["手术", "切除术", "外科治疗", "吻合", "植入", "微创"])
            and any(p.startswith(("R5", "R52", "R54", "R56", "R57", "R58", "R59", "R69", "R72")) for p in cp),
     "msg": "疾病与手术：一般疾病的手术治疗入外科(R6)；肿瘤(R73)、产科(R71)、口腔(R78)、"
            "眼科(R77)除外。请核对分类是否应为外科。"},
    {"id": "s11", "name": "针灸治疗",
     "hit": lambda rec, cp, t: _title_has(t, ["针灸", "电针", "针刺", "针法", "灸"])
            and not _cls_has(cp, "R246"),
     "msg": "针灸治疗一般入 R246(如电针预防性治疗偏头痛入 R246.6)。"
            "当前分类未归 R246，请核对。"},
    {"id": "s12", "name": "多重区分次序",
     "hit": lambda rec, cp, t: (_cls_eq(cp, "K152") or _cls_eq(cp, "K712"))
            and _title_has(t, ["政策", "外交", "对华", "关系"]),
     "msg": "多重区分次序：先按学科内容，再按国家/时代。如『二战时期美国对华政策』"
            "应入 D871.29 美国外交史，不入 K152(二战)或 K712(美国)。请核对。"},
    {"id": "s13", "name": "上市公司",
     "hit": lambda rec, cp, t: _title_has(t, ["上市公司"]) and not _cls_has(cp, "F279.246"),
     "msg": "上市公司应含 F279.246;F832.51。当前分类未含 F279.246，请核对。"},
    {"id": "s14", "name": "证券公司",
     "hit": lambda rec, cp, t: _title_has(t, ["证券公司", "券商", "证券经营"])
            and not _cls_has(cp, "F832.39"),
     "msg": "证券公司入 F832.39。当前分类未含 F832.39，请核对。"},
    {"id": "s15", "name": "病与药同号",
     "hit": lambda rec, cp, t: any(p.startswith("R9") for p in cp)
            and any(p.startswith(("R73", "R5")) for p in cp),
     "msg": "病与药同号：药物和疾病同现时按主要研究内容给一个号。例 R734.2(肺癌)与 "
            "R979.1(药)只保留主要研究对象的号。请核对以何为主。"},
    {"id": "s16", "name": "D42 农民运动理论",
     "hit": lambda rec, cp, t: any(p == "D42" or p.startswith("D421") for p in cp),
     "msg": "D42(农民运动理论)此号最好不用；特殊情况 D422.7(农民生活状况)可用，"
            "参见 F328。请核对是否改用 D422.7 或 F328。"},
    {"id": "s17", "name": "农村/社区治理",
     "hit": lambda rec, cp, t: _cls_has(cp, "D669") and _title_has(t, ["治理", "农村", "社区", "乡村", "基层"]),
     "msg": "农村治理、社区治理是政治问题，入 D638，不能入 D669(社会生活)。"
            "当前含 D669，请核对。"},
    {"id": "s18", "name": "电热与热电材料",
     "hit": lambda rec, cp, t: _title_has(t, ["电热", "热电", "材料", "半导体", "转换"])
            and (_cls_has(cp, "TM241.2") or _cls_has(cp, "TN304") or _cls_has(cp, "TN377")),
     "msg": "电热材料与热电材料不同：电热材料(电生热)入 TM241.2；热电材料(热电转换)"
            "入 TN304 下各类/TN377。勿混。"},
    {"id": "s19", "name": "人才问题",
     "hit": lambda rec, cp, t: _cls_eq(cp, "C96") and _title_has(t, ["人才"]),
     "msg": "人才问题：总论入 C96，各学科专业人才入 C969(:学科)。如农业人才应为 "
            "C969(软件过不去可写作 C969:S)。当前入 C96 且题为某学科人才，请核对。"},
    {"id": "s20", "name": "3D 打印",
     "hit": lambda rec, cp, t: _title_has(t, ["3D打印", "3d打印", "增材制造", "三维打印"])
            and not _cls_has(cp, "TP391.73"),
     "msg": "3D 打印/增材制造入 TP391.73。当前分类未归 TP391.73，请核对。"},
]

# ---------------------------------------------------------------- 易混主题细则(二)
#
# 用户给出的第 (22)～(67) 条标引细则（2026-09-15 续）。同样都是「依赖文献内容才能
# 判定」的，一律做成 review 提示；其中纯 topic→类号 的映射另入 TOPIC_CLS 查号表。
# 结构同 SUBJECT20：(id, name, hit(rec,cp,t), msg)。
SUBJECT_EXT = [
    {"id": "s22", "name": "放射性废物处理",
     "hit": lambda rec, cp, t: (_cls_has(cp, "X591") or _cls_has(cp, "TL94")
            or _title_has(t, ["放射性废物", "核废物", "电磁放射", "核放射"])),
     "msg": "放射性废物处理：电磁放射入 X591，核放射入 TL94。按废物是电磁源还是核源判定。"},
    {"id": "s23", "name": "翻译问题",
     "hit": lambda rec, cp, t: _title_has(t, ["翻译", "译"])
            and not _cls_has(cp, "H315.9"),
     "msg": "翻译问题：英文翻译(含文学翻译)直接入 H315.9，除非另有明确学科侧重。"},
    {"id": "s24", "name": "并发症归类",
     "hit": lambda rec, cp, t: _title_has(t, ["并发症", "并发"]),
     "msg": "并发症应按原发疾病归类(如糖尿病肾病入 R587.2、糖尿病眼病入 R587.1 眼并发症)，勿另立独立号。"},
    {"id": "s25", "name": "中美语言对比",
     "hit": lambda rec, cp, t: _title_has(t, ["对比", "比较"])
            and _title_has(t, ["中美", "中国", "美国", "外交部", "话语"])
            and (_cls_has(cp, "H1") or _cls_has(cp, "H3")),
     "msg": "中美语言对比需具体分析：若中国外交部发言人用中文，仍给 H1 和 H3 两号；若用英文则给 H315。勿机械给 H1;H3。"},
    {"id": "s26", "name": "校外培训机构",
     "hit": lambda rec, cp, t: _title_has(t, ["校外培训", "培训机构", "培训学校", "补习班", "课外辅导"])
            and _cls_has(cp, "F"),
     "msg": "中小学校外培训机构应入 G522.72(私立教育)，不应放在企业(F 类)下。"},
    {"id": "s27", "name": "油菜南北之别",
     "hit": lambda rec, cp, t: _title_has(t, ["油菜"])
            and (_cls_has(cp, "S565") or _cls_has(cp, "S634")),
     "msg": "油菜需辨南北：南方榨油用油菜(油菜籽)入 S565.4，北方食叶油菜(同白菜)入 S634.3。按文章判定。"},
    {"id": "s28", "name": "脑机接口/脑电",
     "hit": lambda rec, cp, t: _title_has(t, ["脑机接口", "脑电", "脑信号", "神经信号", "脑电波"])
            and (_cls_has(cp, "TN911.7") or _cls_has(cp, "R318.04")),
     "msg": "脑电/脑机接口：讲技术、信号处理的入 TN911.7；讲体内生理信号应用入 R318.04 或具体临床应用。"},
    {"id": "s29", "name": "新生儿疾病",
     "hit": lambda rec, cp, t: _title_has(t, ["新生儿", "早产儿", "婴儿", "婴幼儿"])
            and not _cls_has(cp, "R722") and not _cls_has(cp, "R72"),
     "msg": "新生儿疾病原则上入 R722.1 或其下；新生儿内/外/五官科疾病可入各专科，或都归 R722.1。请核对。"},
    {"id": "s30", "name": "儿童Ⅰ型糖尿病",
     "hit": lambda rec, cp, t: _title_has(t, ["儿童", "小儿", "患儿"])
            and _title_has(t, ["糖尿病"]) and not _cls_has(cp, "R725.8"),
     "msg": "儿童Ⅰ型糖尿病应入 R725.8(小儿内分泌与代谢病)。"},
    {"id": "s31", "name": "超早产儿支气管肺发育不良",
     "hit": lambda rec, cp, t: _title_has(t, ["早产儿", "早产"])
            and _title_has(t, ["支气管", "肺发育", "支气管肺", "肺"])
            and not _cls_has(cp, "R722.6"),
     "msg": "超早产儿支气管肺发育不良应入 R722.6(早产儿疾病)。"},
    {"id": "s32", "name": "中医分类(药/病)",
     "hit": lambda rec, cp, t: (_cls_has(cp, "R285") or _cls_has(cp, "R256")
            or (_cls_has(cp, "R25") and _title_has(t, ["中医", "中药", "失眠", "病"]))),
     "msg": "中医文献标引：侧重药给 R285.5(中药药理)，侧重病给 R256.23(中医病种)，或都给 R285.5;R256.23。"},
    {"id": "s33", "name": "灸法治疗",
     "hit": lambda rec, cp, t: _title_has(t, ["灸", "督灸", "艾灸", "温针灸", "电针"])
            and _title_has(t, ["失眠", "不寐", "症", "治疗"]),
     "msg": "灸法治疗：针灸疗法应用入 R246.1，中医病种入 R256.23，或都给 R246.1;R256.23。"},
    {"id": "s34", "name": "中医内科病证组配",
     "hit": lambda rec, cp, t: _cls_has(cp, "R259"),
     "msg": "中医内科病证(如 IBS-D 腹泻)宜用 R259 组配具体疾病号，如 R259:R574.4。R259 单独使用范围过大(细则54)。"},
    {"id": "s38", "name": "C913 全球问题",
     "hit": lambda rec, cp, t: _cls_eq(cp, "C913")
            and _title_has(t, ["中国", "美国", "日本", "英国", "德国", "法国", "俄罗斯", "各国", "本国"]),
     "msg": "C913 注释：全球问题入此；专论世界各国的著作入 D5/D7 有关各类。若论文专论某国，应改 D5/D7。"},
    {"id": "s39", "name": "快递业归属",
     "hit": lambda rec, cp, t: _title_has(t, ["快递", "快件", "寄递"])
            and (_cls_has(cp, "F61") or _cls_has(cp, "F63")
                 or _cls_has(cp, "F618") or _cls_has(cp, "F632")),
     "msg": "快递业一般入物流(如 F252/F259)；仅涉快递投诉/处理/处罚等监管问题才入邮政(F618/F632)。"},
    {"id": "s44", "name": "湿地资源",
     "hit": lambda rec, cp, t: _title_has(t, ["湿地"])
            and _cls_has(cp, "X"),
     "msg": "湿地资源：污染防治方面入 X52；其它方面(生态/资源/保护)按具体文献给号，勿笼统入 X 类。"},
    {"id": "s45", "name": "采后保鲜",
     "hit": lambda rec, cp, t: _title_has(t, ["采后", "保鲜", "贮藏", "储藏", "贮运"]),
     "msg": "蔬菜瓜果采后保鲜：有具体果蔬名用组配(如番茄 S641.2:S609.3)；无具体名称或多种，可直接给 S609.3。"},
    {"id": "s46", "name": "微晶玻璃",
     "hit": lambda rec, cp, t: _title_has(t, ["微晶玻璃", "微晶陶瓷", "铸石"])
            and not _cls_has(cp, "TQ171.7"),
     "msg": "微晶玻璃(铸石玻璃)、玻璃陶瓷入 TQ171.733。"},
    {"id": "s52", "name": "病理/病因研究",
     "hit": lambda rec, cp, t: _title_has(t, ["病理", "病因", "诱导", "发病机制", "机制研究", "铁死亡", "自噬"])
            and _cls_has(cp, "R"),
     "msg": "病理/病因研究可按具体病理号(如 R587.102)、疾病总论(R587.1)或病因(R994.6)给号，按论文主要角度选一个或组配。"},
    {"id": "s55", "name": "水稻遗传育种",
     "hit": lambda rec, cp, t: _title_has(t, ["水稻"])
            and _title_has(t, ["遗传", "育种", "基因", "品种"])
            and not _cls_has(cp, "S511"),
     "msg": "水稻遗传育种入 S511.032，或组配 S511:S503.2。当前未归 S511，请核对。"},
    {"id": "s56", "name": "中职教育课程",
     "hit": lambda rec, cp, t: _title_has(t, ["中职", "中等职业", "职教", "职业高中", "高职院校"])
            and _title_has(t, ["课程", "教学", "基础会计", "会计", "专业课"]),
     "msg": "中职教育与普高共有基础课入 G63 对应各科，专业课入相关类并用总论复分号 -4(如 F23-4 必须第一位)，高职/高教专业课也用 -4 分。"},
    {"id": "s57", "name": "护理学R473次序",
     "hit": lambda rec, cp, t: _cls_has(cp, "R473")
            and (cp and not cp[0].startswith("R473")),
     "msg": "护理学 R473 必须有且为第一分类号；如需更全面可搭配具体疾病号(如 R473.73;R735.7)。当前 R473 非第一位，请核对。"},
    {"id": "s64", "name": "器乐曲中外之分",
     "hit": lambda rec, cp, t: _title_has(t, ["奏鸣曲", "钢琴曲", "器乐曲", "交响曲", "小提琴曲", "乐曲"])
            and _cls_has(cp, "J6"),
     "msg": "器乐曲：中国作品入 J647(仿 J647 分)，各国作品入 J657。如论普罗科菲耶夫钢琴奏鸣曲入 J657.41。按是否中国作品判定。"},
    {"id": "s65", "name": "作曲与作词",
     "hit": lambda rec, cp, t: _title_has(t, ["作曲", "作曲法", "曲式", "配器", "和声"])
            and _cls_has(cp, "J"),
     "msg": "作曲理论入 J614；作词法/歌词写作技法入 J614.9(音乐文学)。按侧重作曲还是作词判定。"},
    {"id": "s66", "name": "戏剧音乐与戏剧艺术",
     "hit": lambda rec, cp, t: _title_has(t, ["戏剧音乐", "歌剧", "戏曲音乐", "音乐剧", "歌舞剧"])
            and _cls_has(cp, "J8"),
     "msg": "戏剧音乐(强调音乐)入 J617；中国戏剧艺术(强调表演)入 J82，各国戏剧艺术入 J83。按侧重音乐还是表演判定。"},
    {"id": "s67", "name": "J类不常用号核对",
     "hit": lambda rec, cp, t: _cls_has(cp, "J643") or _cls_has(cp, "J614.9"),
     "msg": "J643(音乐曲谱，如 J643.2)与 J614.9(作词法/音乐文学)相对不常用，请确认分类是否准确；常用类为 J617.2、J822、J832 等。"},
    # —— 由用户第 27 条真实纠错样例(2026-09-15)提炼的「题名/关键词指向某学科、
    #    但分类号不在该学科号段」型易混提示（均为 review，只提示不动手）——
    {"id": "s68", "name": "银行信贷业务",
     "hit": lambda rec, cp, t: _title_has(t, ["信贷", "信贷风险", "信贷业务", "信贷管理"])
            and not _cls_has(cp, "F83"),
     "msg": "银行信贷业务/信贷风险管理应入 F832.4(银行信贷)。当前分类不在 F83，"
            "请核对是否漏归 F832.4。"},
    {"id": "s69", "name": "保险业务",
     "hit": lambda rec, cp, t: _title_has(t, ["保险", "保险公司", "商业保险", "再保险"])
            and not _cls_has(cp, "F84"),
     "msg": "保险(含保险公司、商业保险)应入 F842(保险)，具体如 F842.4。当前分类不在 F84，请核对。"},
    {"id": "s70", "name": "企业项目管理",
     "hit": lambda rec, cp, t: _title_has(t, ["项目管理", "研发管理", "产品开发管理"])
            and not _cls_has(cp, "F27") and not _cls_has(cp, "TU"),
     "msg": "企业项目管理/技术开发管理应入 F273.1。当前分类不在 F27，请核对是否归入 F273.1。"},
    {"id": "s71", "name": "农产品流通",
     "hit": lambda rec, cp, t: _title_has(t, ["农产品流通", "农产品流通组织", "农副产品流通"])
            and not _cls_has(cp, "F32"),
     "msg": "农产品流通组织应入 F326.6。当前分类不在 F32，请核对是否漏归 F326.6。"},
    {"id": "s72", "name": "太阳能利用",
     "hit": lambda rec, cp, t: _title_has(t, ["太阳能", "光伏", "太阳光"])
            and not _cls_has(cp, "TM615") and not _cls_has(cp, "TK512"),
     "msg": "太阳能利用入 TM615(太阳能发电)或 TK512(太阳能热利用)。当前未归此类，请核对。"},
    {"id": "s73", "name": "地基处理",
     "hit": lambda rec, cp, t: _title_has(t, ["地基处理", "地基加固", "软基处理"])
            and not _cls_has(cp, "TU472"),
     "msg": "地基处理应入 TU472。当前未归 TU472，请核对(区别于 TU473 桩基)。"},
    {"id": "s74", "name": "表面处理/渗氮",
     "hit": lambda rec, cp, t: _title_has(t, ["离子渗氮", "渗氮", "表面处理", "表面改性", "覆层"])
            and not _cls_has(cp, "TG174"),
     "msg": "表面处理/渗氮/覆层技术应入 TG174 下(如 TG174.4)。当前未归 TG174，"
            "请核对(区别于 TG156 整体热处理)。"},
    {"id": "s75", "name": "制氢/电解池",
     "hit": lambda rec, cp, t: _title_has(t, ["制氢", "电解池", "电解水", "水电解"])
            and not _cls_has(cp, "TQ116"),
     "msg": "制氢/电解池(水电解)应入 TQ116.21。当前未归 TQ116，请核对。"},
    {"id": "s76", "name": "医疗服务管理",
     "hit": lambda rec, cp, t: _title_has(t, ["医疗服务", "医疗资源", "产科医疗服务", "卫生服务", "就医"])
            and not _cls_has(cp, "R19") and not _cls_has(cp, "R197"),
     "msg": "若论文侧重医疗服务/资源组织/卫生事业管理，应入 R197.1(卫生事业管理与保健组织)"
            "而非临床 R71。请核对。"},
]


def subject_hits(rec):
    """返回 rec 命中的易混主题细则条目列表（可为空）。覆盖 SUBJECT20 + SUBJECT_EXT。"""
    cp = _cp(rec)
    t = rec.get(F_TITLE)
    out = []
    for h in SUBJECT20 + SUBJECT_EXT:
        try:
            if h["hit"](rec, cp, t):
                out.append(h)
        except Exception:
            pass
    return out


subject20_hits = subject_hits  # 向后兼容旧测试


# ---- 关键词规范：银行名 / 上位泛称（细则 47、48 举例）----
KW_BANKS = (u"工商银行", u"建设银行", u"农业银行", u"中国银行", u"交通银行",
            u"招商银行", u"邮储银行", u"兴业银行", u"中信银行", u"民生银行",
            u"浦发银行", u"平安银行", u"光大银行", u"华夏银行", u"广发银行",
            u"北京银行", u"南京银行", u"宁波银行", u"浙商银行", u"恒丰银行")
KW_GENERIC = (u"口服药物", u"手术治疗", u"常规治疗", u"保守治疗", u"综合治疗",
              u"临床观察", u"疗效观察", u"治疗方法", u"临床疗效", u"临床效果")


def kw_subject_hits(parts):
    """关键词规范提示：(47)具体银行名不必改商业银行、多银行用商业银行统称；
    (48)关键词应细化到具体术式/药名，避免只用上位泛称。返回 [(sub_id, msg), ...]。"""
    out = []
    banks = [p for p in parts if p in KW_BANKS]
    if u"商业银行" in parts and banks:
        out.append(("k47", "具体银行(如工商银行/建设银行)可直接作关键词，不必改成"
                    "「商业银行」；若同时讲多个银行可用「商业银行」统称"))
    elif len(banks) >= 2:
        out.append(("k47", "若同时讲多个银行，关键词可用「商业银行」统称"))
    gp = [p for p in parts if p in KW_GENERIC]
    if gp:
        out.append(("k48", "关键词应细化到具体术式/药名(如「宫腔镜下子宫内膜息肉切除术」"
                    "「屈螺酮炔雌醇片」)，避免只用上位泛称(如「%s」)"
                    % "、".join(gp[:3])))
    return out


def rule_match(rule_id, rec):
    cls = s(rec.get(F_CLS_NOW))
    kw = s(rec.get(F_KW_NOW))
    parts = kw_parts(kw)
    cparts = [x for x in re.split(r"[;；]", cls) if x.strip()]
    if rule_id == "kw_trad":
        return has_trad(kw)
    if rule_id == "kw_qmark":
        return bool([p for p in parts if QMARK.search(p)])
    if rule_id == "kw_dup":
        return len(set(parts)) != len(parts)
    if rule_id == "kw_quote":
        return bool([p for p in parts if any(c in KW_QUOTE for c in p)])
    if rule_id == "kw_paren":
        return bool([p for p in parts if RE_PAREN_EN.match(p)])
    if rule_id == "kw_lt3":
        return len(parts) < 3
    if rule_id == "kw_gt8":
        return len(parts) > 8
    if rule_id == "kw_split":
        return bool([p for p in parts if kw_split_parts(p)[0]])
    if rule_id == "kw_literal":
        return bool(kw_literal_hit(parts))
    if rule_id == "kw_purge3":
        # 用与 rule_apply 同一个出口算：删完补不出 3 个的（题名也提不出来）
        # 不算命中，免得列表里出现「点应用却什么都没改」的条目。
        return bool(kw_purge_plan(kw, s(rec.get(F_TITLE)))[3])
    if rule_id == "kw_stop":
        return bool(kw_stop_hit(parts))
    if rule_id == "kw_symbol":
        return bool(kw_symbol_hit(parts))
    if rule_id == "kw_contain":
        return bool(kw_contain_hit(parts))
    if rule_id == "kw_conn":
        return bool(kw_conn_hit(parts))
    if rule_id == "kw_model":
        return bool(kw_model_hit(parts))
    if rule_id == "kw_long":
        return bool(kw_long_hit(parts))
    if rule_id == "kw_enabbr":
        return bool(kw_enabbr_hit(parts))
    if rule_id == "kw_subject":
        return bool(kw_subject_hits(parts))
    if rule_id == "cls_map":
        return bool(cls_replace_hit(cls))
    if rule_id == "cls_econ_first":
        return len(cparts) >= 2 and cparts[0].strip().upper().startswith("F")
    if rule_id == "cls_multi":
        return len(cparts) > 1
    if rule_id == "cls_notable":
        # 只查格式正确的号（格式错的归 cls_format，不重复报）
        return bool([p for p in cparts
                     if CLS_RE.match(p) and not cls_in_table(p)])
    if rule_id == "title_trad":
        return has_trad(s(rec.get(F_TITLE)))
    if rule_id == "cls_format":
        return bool(cparts) and any(not CLS_RE.match(p) for p in cparts)
    if rule_id == "cls_confuse":
        if not cls or len(cparts) > 1:
            return False
        try:
            return bool(eng and eng.confusion_hint(cls))
        except Exception:
            return False
    if rule_id == "cls_subject":
        return bool(subject_hits(rec))
    return False


def rule_apply(rule_id, rec):
    """返回 (new_cls, new_kw, note)；None = 这条规则对该行不产生改动。"""
    cls = s(rec.get(F_CLS_NOW))
    kw = s(rec.get(F_KW_NOW))
    title = s(rec.get(F_TITLE))
    parts = kw_parts(kw)
    cparts = [x for x in re.split(r"[;；]", cls) if x.strip()]

    if rule_id == "kw_trad":
        new_kw = to_simplified(kw)
        if new_kw == kw or not new_kw:
            return None
        bad = kw_trad_words(kw)
        return (cls, new_kw, "繁转简：" + "、".join(
            "%s→%s" % (w, to_simplified(w)) for w in bad[:5]))

    if rule_id == "kw_qmark":
        bad = [p for p in parts if QMARK.search(p)]
        if not bad:
            return None
        keep = [p for p in parts if p not in bad]
        return (cls, ";".join(keep), "删掉含问号的词：" + "、".join(bad))

    if rule_id == "kw_dup":
        seen, keep, dup = set(), [], []
        for p in parts:
            if p in seen:
                dup.append(p)
                continue
            seen.add(p)
            keep.append(p)
        if not dup:
            return None
        return (cls, ";".join(keep), "去掉重复词：" + "、".join(set(dup)))

    if rule_id == "kw_quote":
        bad = [p for p in parts if any(c in KW_QUOTE for c in p)]
        if not bad:
            return None
        keep = []
        for p in parts:
            q = "".join(c for c in p if c not in KW_QUOTE).strip()
            if q:
                keep.append(q)
        return (cls, ";".join(keep), "去引号：" + "、".join(bad))

    if rule_id == "kw_paren":
        bad = [p for p in parts if RE_PAREN_EN.match(p)]
        if not bad:
            return None
        keep = [RE_PAREN_EN.match(p).group(1).strip() if RE_PAREN_EN.match(p)
                else p for p in parts]
        keep = [x for x in keep if x]
        return (cls, ";".join(keep),
                "去括号缩写：" + "、".join("%s→%s" % (p, RE_PAREN_EN.match(p).group(1))
                                          for p in bad))

    if rule_id == "cls_map":
        hits = cls_replace_hit(cls)
        if not hits:
            return None
        mp = dict(hits)
        new = ";".join(mp.get(p, p) for p in cparts)
        if not new or new == cls:
            return None
        return (new, kw, "按替换表：" +
                "；".join("%s→%s" % (a, b) for a, b in hits))

    if rule_id == "cls_econ_first":
        # 仅经济类（F 开头）且含多个号时，只保留第一个号；其他大类多号原样不动
        if len(cparts) >= 2 and cparts[0].strip().upper().startswith("F"):
            new_cls = cparts[0].strip()
            return (new_cls, kw, "经济类多号只留首号：%s → %s" % (cls, new_cls))
        return None

    if rule_id == "cls_med_keep":
        # 医药类（R 开头）的分类号若含多个号，仅保留 R 开头的号，去掉其他类号
        if (len(cparts) >= 2
                and any(p.strip().upper().startswith("R") for p in cparts)):
            kept = [p.strip() for p in cparts
                    if p.strip().upper().startswith("R")]
            new_cls = ";".join(kept)
            if new_cls == cls or not kept:
                return None
            return (new_cls, kw, "医药类多号只留医药号：%s → %s" % (cls, new_cls))
        return None

    if rule_id == "cls_multi":
        # 细则允许多主题分别给号、允许组配 → 不自动删，只提示
        if len(cparts) <= 1:
            return None
        if len(cparts) > 3:
            return (cls, kw, "共 %d 个号，细则「一般标 1-3 个」，建议删减：%s"
                    % (len(cparts), "、".join(cparts[3:])))
        return (cls, kw, "共 %d 个号：%s。多主题/组配是允许的（细则），"
                         "确认不是错标即可标已审" % (len(cparts), "、".join(cparts)))

    if rule_id == "cls_notable":
        bad = [p for p in cparts if CLS_RE.match(p) and not cls_in_table(p)]
        if not bad:
            return None
        return (cls, kw, "类表中查不到：" + "、".join(bad) + "　（可能是错号/抄错）")

    if rule_id == "cls_subject":
        # 20 条易混主题细则（review）：只给对应文案提示，值一个不动
        hits = subject_hits(rec)
        if not hits:
            return None
        msgs = ["【%s】%s" % (h["id"], h["msg"]) for h in hits]
        return (cls, kw, "；".join(msgs))


    if rule_id == "title_trad":
        # 只给建议，值一个不动（题名是论文原始信息，不自动改）
        new_tt = to_simplified(title)
        if new_tt == title:
            return None
        return (cls, kw, "题名若转简：" + new_tt[:40] + ("…" if len(new_tt) > 40 else ""))

    if rule_id == "kw_lt3":
        if len(parts) >= 3:
            return None
        cands = suggest_from_title(title, parts, top=4)
        add = [c for c in cands if c not in parts][:3 - len(parts)]
        if not add:
            return None
        return (cls, ";".join(parts + add), "补足到 3 个，新增：" + "、".join(add))

    if rule_id == "kw_split":
        new, note_parts = [], []
        for p in parts:
            ch, frags = kw_split_parts(p)
            if ch:
                new.extend(frags)
                note_parts.append("%s→%s" % (p, "；".join(frags)))
            else:
                new.append(p)
        if len(new) == len(parts) and all(a == b for a, b in zip(new, parts)):
            return None
        return (cls, ";".join(new), "斜杠/短横拆分：" + "，".join(note_parts))

    if rule_id == "kw_literal":
        # 细则3(3)：单字中文关键词属字面标引、无检索意义，一键删除（auto）
        bad = kw_literal_hit(parts)
        if not bad:
            return None
        keep = [p for p in parts if p not in bad]
        return (cls, ";".join(keep),
                "删除字面标引单字：" + "、".join(bad) +
                "　（概念词请手动补，或由「不足3个」从题名补）")

    if rule_id == "kw_purge3":
        bad, keep, add, new_kw = kw_purge_plan(kw, title)
        if not new_kw or new_kw == kw:
            return None
        note = "删除不合格词：" + "、".join(bad)
        if add:
            # 补的词是从题名机器提炼的，必须标出来让她一眼看见（她对这个很敏感）
            note += "；不足 %d 个，从题名补足：%s" % (MIN_KW, "、".join(add))
        return (cls, new_kw, note)

    # ---- 以下为提示类：只给判断依据，值一个不动 ----
    if rule_id == "kw_gt8":
        if len(parts) <= 8:
            return None
        return (cls, kw, "共 %d 个，细则 2.3 一般标 3-8 个，建议删减：%s"
                % (len(parts), "、".join(parts[8:])))

    if rule_id == "kw_stop":
        bad = kw_stop_hit(parts)
        if not bad:
            return None
        return (cls, kw, "无检索意义的泛指词：" + "、".join(bad) + "　建议换成研究对象/方法")

    if rule_id == "kw_symbol":
        bad = kw_symbol_hit(parts)
        if not bad:
            return None
        return (cls, kw, "含特殊符号：" + "、".join(bad) + "　（细则2.9；书名号允许）")

    if rule_id == "kw_contain":
        bad = kw_contain_hit(parts)
        if not bad:
            return None
        return (cls, kw, "包含关系，留一个即可：" +
                "；".join("%s ⊂ %s" % (a, b) for a, b in bad[:4]))

    if rule_id == "kw_conn":
        bad = kw_conn_hit(parts)
        if not bad:
            return None
        return (cls, kw, "词中含和/与/的，建议拆开：" + "、".join(bad))

    if rule_id == "kw_model":
        bad = kw_model_hit(parts)
        if not bad:
            return None
        return (cls, kw, "模式生物一般不体现：" + "、".join(bad) + "　（细则2.4.11）")

    if rule_id == "kw_long":
        bad = kw_long_hit(parts)
        if not bad:
            return None
        return (cls, kw, "≥%d 字，可能是词组/短语：" % KW_LONG + "、".join(bad))

    if rule_id == "kw_enabbr":
        bad = kw_enabbr_hit(parts)
        if not bad:
            return None
        return (cls, kw, "纯英文缩写，建议加属性词：" + "、".join(bad) +
                "（如 KPI → KPI指标）")

    if rule_id == "kw_subject":
        hits = kw_subject_hits(parts)
        if not hits:
            return None
        return (cls, kw, "；".join(m for _, m in hits))

    return None   # 其余 review 类规则不自动改


def _rule_word(rule_id, kw):
    """按「出问题的那个词」给批量行分组用。"""
    parts = kw_parts(kw)
    if rule_id == "kw_stop":
        bad = kw_stop_hit(parts)
    elif rule_id == "kw_symbol":
        bad = kw_symbol_hit(parts)
    elif rule_id == "kw_model":
        bad = kw_model_hit(parts)
    elif rule_id == "kw_enabbr":
        bad = kw_enabbr_hit(parts)
    elif rule_id == "kw_subject":
        hits = kw_subject_hits(parts)
        return (hits[0][0] if hits else "")
    else:
        bad = []
    return ("命中词：" + bad[0]) if bad else ""


# ---------------------------------------------------------------- Store

class Store(object):
    """当前打开的包。所有编辑只写工作副本。"""

    def __init__(self):
        self.src = None
        self.work = None
        self.workdir = None
        self.name = ""
        self.rows = []          # list[dict]，保持原顺序
        self.by_id = {}
        self.reviewer = "安昕"
        self.notice = ""
        # 交付时用来同步「已完成」状态的列（打开包时按实际情况填充，见 _load）
        self.sync_cols = []
        self.backup_csv = ""
        self.batches = {}        # batch_id -> [改动记录]，供整批撤销
        self.last_batch = None

    # ---------- 打开 ----------
    def open(self, src):
        src = os.path.abspath(src)
        if not os.path.isfile(src):
            return {"ok": False, "msg": "文件不存在：%s" % src}
        base = os.path.splitext(os.path.basename(src))[0]
        self.workdir = os.path.join(os.path.dirname(src), "_审核工作区")
        os.makedirs(self.workdir, exist_ok=True)
        self.work = os.path.join(self.workdir, base + "_审核中.mdb")

        # 工作副本是刚建的 → 必然要初始化留痕
        fresh = not os.path.exists(self.work)
        if fresh:
            shutil.copy2(src, self.work)

        try:
            self._load()
        except Exception as e:
            return {"ok": False, "msg": "打开失败：%s" % e}

        self.src = src
        self.name = base
        # 状态文件按包名隔离：共用一份会让第二个包读到 initialized=true
        # 从而跳过初始化留痕（实测 2026-09-08：第二个包 500 条全被误判为"已改动"）
        st = os.path.join(self.workdir, "_审核状态_%s.json" % base)
        state = {}
        if os.path.exists(st):
            try:
                state = json.loads(io.open(st, encoding="utf-8").read())
            except Exception:
                state = {}
        self.reviewer = state.get("reviewer", self.reviewer)

        # ---- 初始化留痕 ----
        # 三重判定，宁可多判不能漏判：
        #   ① 工作副本刚建  ② 状态文件没标记  ③ 数据看着就是没初始化（改前列全空）
        if fresh or not state.get("initialized") or self._looks_uninitialized():
            # **安全闸**：已审过的包绝不重跑初始化，否则会把审后值当基准写进
            # 改前列，抹掉全部改动明细（2026-09-15 在 2026-26-012 上真实发生过）
            started, why = self._already_started()
            if started:
                self.notice = ("已跳过留痕初始化：检测到这个包已经在审（%s）。"
                               "　（重跑会把审后值当成基准写进改前列，"
                               "改动明细就没了）" % why)
            else:
                msg = self._init_trace(base)
                state["initialized"] = True
                state["src"] = src
                state["opened_at"] = now_str()
                self.notice = msg

        state["reviewer"] = self.reviewer
        state["last_open"] = now_str()
        try:
            io.open(st, "w", encoding="utf-8").write(
                json.dumps(state, ensure_ascii=False, indent=2))
        except Exception:
            pass

        return {"ok": True, "name": base, "work": self.work, "src": src,
                "fresh": fresh, "notice": self.notice, "stats": self.stats()}

    def _looks_uninitialized(self):
        """数据兜底：改前列全空、但当前列有值 → 说明留痕还没做。"""
        chk = self.rows[:200] or self.rows
        if not chk:
            return False
        has_now = any(s(r.get(F_CLS_NOW)) for r in chk)
        any_pre = any(s(r.get(F_CLS_PRE)) for r in chk)
        return has_now and not any_pre

    def _already_started(self):
        """安全闸：这个包是不是**已经在审了**？

        为什么必须有这道闸：留痕初始化干的事是「把现在值覆盖写进改前列」。
        对刚复制出来的新副本这么做是对的（那时现在值 == 标引员原值）；
        但对**已经审过**的包再跑一次，就等于把「审后值」当成基准写进改前列，
        后果是——现在值和改前值变得一模一样，任何「对比现在 vs 改前」的判断
        都会得出「全都没改动」，而且**这份改动明细永久丢失**。

        真实事故：2026-09-15，2026-26-012 因为状态文件缺失触发了重跑，
        147 条已审记录里 87 条分类号改动、24 条关键词改动的明细被抹平。
        所以这里宁可不初始化，也绝不能覆盖。三条判据任一命中即视为已审：
          ① 有已审标记　② 已有值偏离改前　③ 已有值偏离原始包
        """
        # ① 有已审标记 → 必然已经进入审核流程
        if any(s(r.get(F_REVIEW)) for r in self.rows):
            return True, "存在已审标记（%s 非空）" % F_REVIEW
        # ② 已经有值偏离改前 → 已经改过
        #    注意：**改前列为空 = 还没留痕，不是「改过」**。
        #    若不这样区分，全新包（改前列全空、现在列有值）会被误判成
        #    「已经改过」，结果永远无法完成留痕初始化（实测会卡死新建流程）。
        n = 0
        for r in self.rows:
            if s(r.get(F_CLS_PRE)) and (s(r.get(F_CLS_NOW))
                                        != s(r.get(F_CLS_PRE))):
                n += 1
            elif s(r.get(F_KW_PRE)) and (s(r.get(F_KW_NOW))
                                         != s(r.get(F_KW_PRE))):
                n += 1
        if n:
            return True, "分类号/关键词已偏离改前值（%d 条）" % n
        # ③ 拿原始包交叉校验（最可靠，且不依赖任何状态文件）
        try:
            if self.src and os.path.exists(self.src):
                ref = {}
                cn = connect(self.src)
                try:
                    cur = cn.cursor()
                    cur.execute("SELECT [%s],[%s],[%s] FROM [%s]"
                                % (KEY, F_CLS_NOW, F_KW_NOW, TABLE))
                    for k, c, kw_ in cur.fetchall():
                        ref[s(k)] = (s(c), s(kw_))
                finally:
                    try:
                        cn.close()
                    except Exception:
                        pass
                for r in self.rows:
                    pair = ref.get(s(r.get(KEY)))
                    if not pair:
                        continue
                    if (s(r.get(F_CLS_NOW)) != pair[0]
                            or s(r.get(F_KW_NOW)) != pair[1]):
                        return True, "分类号/关键词已与原始包不同"
        except Exception:
            pass
        return False, ""

    def _init_trace(self, base):
        """备份论文原词 → 改前列写入标引员原值。"""
        msgs = []
        # 1) 备份论文原词
        self.backup_csv = os.path.join(
            self.workdir, "论文原词备份_%s.csv" % base)
        if not os.path.exists(self.backup_csv):
            try:
                with io.open(self.backup_csv, "w", encoding="utf-8-sig",
                             newline="") as f:
                    w = csv.writer(f)
                    w.writerow(["馆藏号", "正题名", "论文原作者关键词"])
                    for r in self.rows:
                        w.writerow([r[KEY], s(r.get(F_TITLE))[:80],
                                    s(r.get(F_KW_PRE))])
                msgs.append("论文原词已备份 → %s" % os.path.basename(
                    self.backup_csv))
            except Exception as e:
                msgs.append("论文原词备份失败：%s" % e)

        # 2) 改前列写入标引员原值
        try:
            cn = connect(self.work)
            cur = cn.cursor()
            cur.execute("UPDATE [%s] SET [%s]=[%s]" % (TABLE, F_KW_PRE, F_KW_NOW))
            cn.commit()
            cur.execute("UPDATE [%s] SET [%s]=[%s]" % (TABLE, F_CLS_PRE, F_CLS_NOW))
            cn.commit()
            cn.close()
            self._load()
            msgs.append("留痕已初始化：改前列 = 标引员原值（原包未动）")
        except Exception as e:
            msgs.append("留痕初始化失败：%s" % e)

        return "；".join(msgs)

    def _load(self):
        cn = connect(self.work)
        cur = cn.cursor()
        cols = table_cols(cur)
        use = [c for c in READ_COLS if c in cols]
        sql = "SELECT %s FROM [%s]" % (", ".join("[%s]" % c for c in use), TABLE)
        cur.execute(sql)
        rows = []
        for n, t in enumerate(cur.fetchall()):
            d = {}
            for i, c in enumerate(use):
                v = t[i]
                d[c] = "" if v is None else (str(v) if not isinstance(v, str) else v)
            # 馆藏号为空时用行号兜底，避免多条撞同一个 id
            d["_id"] = s(d.get(KEY)) or ("__row%d" % n)
            rows.append(d)
        cn.close()
        # 原工具认得的「已完成」列，按这个包实际有哪些来定（缺列就不写）
        self.sync_cols = [c for c in (F_CLS_BY, F_KW_BY, F_TAG2) if c in cols]
        # 机检缓存
        for d in rows:
            d["_issue"] = inspect_row(d)
        self.rows = rows
        self.by_id = dict((r["_id"], r) for r in rows)

    # ---------- 派生 ----------
    def flags(self, r):
        f = []
        if s(r.get(F_CLS_NOW)) != s(r.get(F_CLS_PRE)):
            f.append("cls_changed")
        if s(r.get(F_KW_NOW)) != s(r.get(F_KW_PRE)):
            f.append("kw_changed")
        if s(r.get(F_REVIEW)):
            f.append("reviewed")
        iss = r.get("_issue") or {}
        if iss.get("cls") or iss.get("kw"):
            f.append("issue")
        return f

    def has_strong(self, r):
        iss = r.get("_issue") or {}
        for grp in (iss.get("cls") or []) + (iss.get("kw") or []):
            if grp[0] in ("强", "中"):
                return True
        return False

    def stats(self):
        tot = len(self.rows)
        reviewed = sum(1 for r in self.rows if s(r.get(F_REVIEW)))
        cc = sum(1 for r in self.rows
                 if s(r.get(F_CLS_NOW)) != s(r.get(F_CLS_PRE)))
        kc = sum(1 for r in self.rows
                 if s(r.get(F_KW_NOW)) != s(r.get(F_KW_PRE)))
        changed = sum(1 for r in self.rows
                      if s(r.get(F_CLS_NOW)) != s(r.get(F_CLS_PRE))
                      or s(r.get(F_KW_NOW)) != s(r.get(F_KW_PRE)))
        issue = sum(1 for r in self.rows if "issue" in self.flags(r))
        strong = sum(1 for r in self.rows if self.has_strong(r))
        return {"total": tot, "reviewed": reviewed, "unreviewed": tot - reviewed,
                "cls_changed": cc, "kw_changed": kc,
                "changed": changed, "unchanged": tot - changed,
                "issue": issue, "strong": strong}

    # ---------- 保存 ----------
    def save(self, rid, cls=None, kw=None, cls_err=None, kw_err=None,
             reviewed=None, reviewer=None, enforce_kw_min=True):
        r = self.by_id.get(rid)
        if not r:
            return {"ok": False, "msg": "找不到记录：%s" % rid}
        if reviewer:
            self.reviewer = reviewer
        # 只有分隔符变了（半角 ; ↔ 全角 ；）→ 写回原值，别制造虚假的「已改动」
        if cls is not None:
            cls = keep_unchanged(cls, s(r.get(F_CLS_NOW)))
        if kw is not None:
            kw = keep_unchanged(kw, s(r.get(F_KW_NOW)))
        if kw is not None and enforce_kw_min:
            n = len(kw_parts(kw))
            if n < MIN_KW:
                return {"ok": False, "msg":
                        "关键词至少 %d 个（细则 2.3：%d-%d 个），当前 %d 个"
                        % (MIN_KW, MIN_KW, MAX_KW, n)}

        sets, vals = [], []
        if cls is not None:
            sets.append("[%s]=?" % F_CLS_NOW); vals.append(s(cls))
            r[F_CLS_NOW] = s(cls)
        if kw is not None:
            sets.append("[%s]=?" % F_KW_NOW); vals.append(s(kw))
            r[F_KW_NOW] = s(kw)
        if cls_err is not None:
            sets.append("[%s]=?" % F_CLS_ERR); vals.append(s(cls_err)[:50])
            r[F_CLS_ERR] = s(cls_err)[:50]
        if kw_err is not None:
            sets.append("[%s]=?" % F_KW_ERR); vals.append(s(kw_err)[:50])
            r[F_KW_ERR] = s(kw_err)[:50]
        if reviewed is not None:
            v = ("%s %s" % (self.reviewer, datetime.date.today().isoformat())) \
                if reviewed else ""
            sets.append("[%s]=?" % F_REVIEW); vals.append(v)
            r[F_REVIEW] = v
            self._review_sync_sql(reviewed, sets, vals)
            self._review_sync_mem(r, reviewed)

        if not sets:
            return {"ok": True, "stats": self.stats()}

        vals.append(rid)
        try:
            run_writes(self.work, [("UPDATE [%s] SET %s WHERE [%s]=?" % (
                TABLE, ", ".join(sets), KEY), vals)])
        except DBWriteError as e:
            return {"ok": False, "msg": "写回失败：%s" % e}

        r["_issue"] = inspect_row(r)
        return {"ok": True, "affected": 1, "row": self.detail(rid),
                "stats": self.stats()}

    # ---------- 「已审」状态同步给原单位客户端（v11.13）----------
    # 那条链路判断「这条标引完了」看的是
    #   分类号标引员 / 关键词标引员 两列非空 + tag2=True，
    # 而**不看**「标引员」列。老包实测证据：2026-05-001 里 194 条完成 =
    # 分类号标引员'包宇'×194 = 关键词标引员'包宇'×194 = tag2 True×194，
    # 但「标引员」列从头到尾是全空的。
    # 以前我们只写「标引员」，于是对方点「刷新未完论文」会把 500 条
    # 一律当成"没标引完"。所以每次落盘 / 导出都要同步这几列。
    def _review_sync_sql(self, reviewed, sets, vals):
        """把同步列追加进一条 UPDATE（缺列自动跳过）。"""
        for c in self.sync_cols:
            sets.append("[%s]=?" % c)
            vals.append(bool(reviewed) if c == F_TAG2
                        else (TOOL_ACCOUNT if reviewed else ""))

    def _review_sync_mem(self, r, reviewed):
        """写库成功后同步内存；tag2 不进内存表，不影响界面。"""
        v = TOOL_ACCOUNT if reviewed else ""
        if F_CLS_BY in self.sync_cols:
            r[F_CLS_BY] = v
        if F_KW_BY in self.sync_cols:
            r[F_KW_BY] = v

    def sync_done_flags(self, dst, done_keys):
        """交付前在导出副本上补齐「已完成」标记（幂等）。

        done_keys = 已审记录的主键列表。返回实际同步的条数。
        为什么要单独做一遍：历史包可能是在旧版本下审的（只写了「标引员」），
        导出时统一兜底补一遍，保证交出去的每一包都符合对方约定。
        """
        if not self.sync_cols:
            return 0
        cn = None
        try:
            cn = connect(dst)
            cur = cn.cursor()
            cols = table_cols(cur)
            want = [c for c in (F_CLS_BY, F_KW_BY, F_TAG2) if c in cols]
            if not want:
                return 0
            done = sorted(set(k for k in done_keys if k))
            undone = sorted(set(s(r.get(KEY)) for r in self.rows
                                if s(r.get(KEY)) and s(r.get(KEY)) not in set(done)))
            n = 0
            for keys, flag in ((done, True), (undone, False)):
                if not keys:
                    continue
                head = [bool(flag) if c == F_TAG2
                        else (TOOL_ACCOUNT if flag else "") for c in want]
                sets = ", ".join("[%s]=?" % c for c in want)
                for i in range(0, len(keys), 150):
                    part = keys[i:i + 150]
                    cur.execute(
                        "UPDATE [%s] SET %s WHERE [%s] IN (%s)"
                        % (TABLE, sets, KEY, ",".join("?" * len(part))),
                        head + part)
                    n += len(part)
            cn.commit()
            return n
        except Exception:
            return 0
        finally:
            try:
                if cn:
                    cn.close()
            except Exception:
                pass

    def _row_sql(self, rid, cls=None, kw=None, reviewed=None):
        """拼一条 UPDATE（供 save_many 用；单条 save 走自己的分支）。"""
        sets, vals = [], []
        if cls is not None:
            sets.append("[%s]=?" % F_CLS_NOW)
            vals.append(s(cls))
        if kw is not None:
            sets.append("[%s]=?" % F_KW_NOW)
            vals.append(s(kw))
        if reviewed is not None:
            v = ("%s %s" % (self.reviewer, datetime.date.today().isoformat())) \
                if reviewed else ""
            sets.append("[%s]=?" % F_REVIEW)
            vals.append(v)
            self._review_sync_sql(reviewed, sets, vals)
        if not sets:
            return None
        vals.append(rid)
        return ("UPDATE [%s] SET %s WHERE [%s]=?" % (
            TABLE, ", ".join(sets), KEY), vals)

    def save_many(self, updates):
        """批量写库：updates = [(rid, cls|None, kw|None, reviewed|None), …]

        一次连接 + 一次提交跑完整批。原来逐条 save() 是**每条都新开一次 ODBC 连接并
        提交一次**，几十条就把请求拖到几十秒、批量按钮像失灵；几十条以上更会撞上
        超时。逻辑判定（关键词下限、补词）仍在调用方先做完，这里只管落盘。
        返回 {"ok":bool, "affected":n, "msg":…}
        """
        jobs, applied = [], []
        for rid, cls, kw, reviewed in updates:
            # 分隔符防呆：传给落盘和内存同步的都是同一个值，两边不会走偏
            old = self.by_id.get(rid)
            if old is not None:
                if cls is not None:
                    cls = keep_unchanged(cls, s(old.get(F_CLS_NOW)))
                if kw is not None:
                    kw = keep_unchanged(kw, s(old.get(F_KW_NOW)))
            job = self._row_sql(rid, cls, kw, reviewed)
            if job:
                jobs.append(job)
                applied.append((rid, cls, kw, reviewed))
        if not jobs:
            return {"ok": True, "affected": 0}
        try:
            run_writes(self.work, jobs)
        except DBWriteError as e:
            return {"ok": False, "msg": "写回失败：%s" % e}
        # 落盘成功后再同步内存（避免写失败却已改内存）
        for rid, cls, kw, reviewed in applied:
            r = self.by_id.get(rid)
            if not r:
                continue
            if cls is not None:
                r[F_CLS_NOW] = s(cls)
            if kw is not None:
                r[F_KW_NOW] = s(kw)
            if reviewed is not None:
                r[F_REVIEW] = ("%s %s" % (self.reviewer,
                                          datetime.date.today().isoformat())
                               ) if reviewed else ""
                self._review_sync_mem(r, reviewed)
            r["_issue"] = inspect_row(r)
        return {"ok": True, "affected": len(applied)}

    def revert(self, rid):
        """撤销本条改动：当前值还原为改前值（保留已审标记；错因字段不动）。
           enforce_kw_min=False：改前值可能本来就不足 3 个，撤销不该被下限拦住。"""
        r = self.by_id.get(rid)
        if not r:
            return {"ok": False, "msg": "找不到记录"}
        return self.save(rid, cls=s(r.get(F_CLS_PRE)), kw=s(r.get(F_KW_PRE)),
                         enforce_kw_min=False)

    def detail(self, rid):
        r = self.by_id.get(rid)
        if not r:
            return None
        iss = r.get("_issue") or {}
        return {
            "id": r["_id"],
            "title": s(r.get(F_TITLE)),
            "major": s(r.get(F_MAJOR)),
            "degree": s(r.get(F_DEG)),
            "org": s(r.get(F_ORG)),
            "author": s(r.get(F_AUTHOR)),
            "tutor": s(r.get(F_TUTOR)),
            "cls_now": s(r.get(F_CLS_NOW)),
            "cls_pre": s(r.get(F_CLS_PRE)),
            "kw_now": s(r.get(F_KW_NOW)),
            "kw_pre": s(r.get(F_KW_PRE)),
            "cls_err": s(r.get(F_CLS_ERR)),
            "kw_err": s(r.get(F_KW_ERR)),
            "cls_by": s(r.get(F_CLS_BY)),
            "kw_by": s(r.get(F_KW_BY)),
            "review": s(r.get(F_REVIEW)),
            "abstract": s(r.get(F_ABSTRACT))[:600],
            "issue": iss,
            "flags": self.flags(r),
        }

    def listing(self, mode="all", q=""):
        out = []
        q = q.strip().lower()
        for i, r in enumerate(self.rows):
            f = set(self.flags(r))
            if mode == "issue" and "issue" not in f:
                continue
            if mode == "strong" and not self.has_strong(r):
                continue
            if mode == "changed" and not (f & {"cls_changed", "kw_changed"}):
                continue
            if mode == "unchanged" and (f & {"cls_changed", "kw_changed"}):
                continue
            if mode == "reviewed" and "reviewed" not in f:
                continue
            if mode == "unreviewed" and "reviewed" in f:
                continue
            if q:
                hay = (s(r.get(KEY)) + s(r.get(F_TITLE)) + s(r.get(F_CLS_NOW))
                       + s(r.get(F_KW_NOW))).lower()
                if q not in hay:
                    continue
            out.append({
                "i": i, "id": r["_id"],
                "title": s(r.get(F_TITLE))[:46],
                "cls": s(r.get(F_CLS_NOW)),
                "kw": s(r.get(F_KW_NOW)),       # 整表模式编辑用
                "trad": has_trad(s(r.get(F_KW_NOW))),   # 关键词含繁体（整表标"繁"）
                "flags": sorted(f),
                "strong": self.has_strong(r),
            })
        return out

    # ---------- 导出 ----------
    def export(self):
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M")
        csv_path = os.path.join(self.workdir, "%s_审核明细_%s.csv" % (self.name, ts))
        txt_path = os.path.join(self.workdir, "%s_审核统计_%s.txt" % (self.name, ts))
        with io.open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["序号", "馆藏号", "正题名", "专业",
                        "分类号_改前", "分类号_现在", "分类号是否改",
                        "关键词_改前", "关键词_现在", "关键词是否改",
                        "分类号错因", "关键词错因", "审核标记"])
            n = 0
            for i, r in enumerate(self.rows):
                cc = s(r.get(F_CLS_NOW)) != s(r.get(F_CLS_PRE))
                kc = s(r.get(F_KW_NOW)) != s(r.get(F_KW_PRE))
                if not (cc or kc or s(r.get(F_REVIEW))):
                    continue
                n += 1
                w.writerow([i + 1, r["_id"], s(r.get(F_TITLE))[:60], s(r.get(F_MAJOR)),
                            s(r.get(F_CLS_PRE)), s(r.get(F_CLS_NOW)), "是" if cc else "",
                            s(r.get(F_KW_PRE)), s(r.get(F_KW_NOW)), "是" if kc else "",
                            s(r.get(F_CLS_ERR)), s(r.get(F_KW_ERR)), s(r.get(F_REVIEW))])
        st = self.stats()
        with io.open(txt_path, "w", encoding="utf-8") as f:
            f.write("审核统计报告  %s\n" % self.name)
            f.write("生成时间：%s\n" % now_str())
            f.write("工作副本：%s\n" % self.work)
            f.write("原始包　：%s（未修改）\n" % (self.src or "-"))
            f.write("-" * 56 + "\n")
            f.write("总记录　　　　：%d 条\n" % st["total"])
            f.write("已审　　　　　：%d 条（%.1f%%）\n" % (
                st["reviewed"], pct(st["reviewed"], st["total"])))
            f.write("未审　　　　　：%d 条\n" % st["unreviewed"])
            f.write("分类号已改　　：%d 条（%.1f%%）\n" % (
                st["cls_changed"], pct(st["cls_changed"], st["total"])))
            f.write("关键词已改　　：%d 条（%.1f%%）\n" % (
                st["kw_changed"], pct(st["kw_changed"], st["total"])))
            f.write("合计已改动　　：%d 条（%.1f%%）\n" % (
                st["changed"], pct(st["changed"], st["total"])))
            f.write("未改动　　　　：%d 条（%.1f%%）\n" % (
                st["unchanged"], pct(st["unchanged"], st["total"])))
            f.write("机检有提示　　：%d 条（其中强/中 %d 条）\n" % (
                st["issue"], st["strong"]))
            f.write("-" * 56 + "\n")
            f.write("说明：改动判定 = 当前列 ≠ 改前列；\n")
            f.write("　　　改前列存的是标引员原值，论文原作者词已备份为 CSV。\n")
        return {"csv": csv_path, "txt": txt_path, "rows": n}

    # ---------- 交付导出（v11.11）----------
    def deliver(self, outdir=None, add_mark=True):
        """导出交付包：复制工作副本，并给每条记录打「审核结论」标记。

        打标后的分包：
          未改动 = 审过 且 分类号、关键词都等于改前值
          已改动 = 审过 且 任一不等于改前值
          留　空 = 还没审
        原工具按「审核结论」这一列分组/筛选，就能直接数出各是多少条。
        工作副本不受影响（只在交付副本上写）。
        """
        if not self.work or not os.path.exists(self.work):
            return {"ok": False, "msg": "工作副本不存在，请先导入包"}
        outdir = outdir or self.workdir
        try:
            os.makedirs(outdir, exist_ok=True)
        except Exception as e:
            return {"ok": False, "msg": "无法创建目录：%s" % e}
        dst = os.path.join(outdir, "%s_标引完成.mdb" % self.name)

        try:
            if os.path.exists(dst):
                os.remove(dst)
            shutil.copy2(self.work, dst)
        except Exception as e:
            return {"ok": False, "msg": "生成交付包失败：%s" % e}

        # 口径与界面统计一致：已审 = 标引员字段非空
        # **判定一律在 Python 侧做**，不要用 SQL 的字符串比较：
        # Access 的排序规则会把全角／半角标点判为相等
        # （实证 D04542807：关键词改前用全角「；」、现在用半角「;」，
        #   SQL 的 = 认为两者相同，于是漏判成「未改动」）。
        groups = {}          # 标记值 -> set(主键)
        done = set()         # 已审记录主键（顺手给同步「已完成」标记用）
        n_rev = 0
        for r in self.rows:
            if not s(r.get(F_REVIEW)):
                continue
            k = s(r.get(KEY))
            if not k:
                continue
            n_rev += 1
            done.add(k)
            same = (s(r.get(F_CLS_NOW)) == s(r.get(F_CLS_PRE))
                    and s(r.get(F_KW_NOW)) == s(r.get(F_KW_PRE)))
            groups.setdefault(MARK_UNCHANGED if same else MARK_CHANGED,
                              set()).add(k)
        n_unch = len(groups.get(MARK_UNCHANGED, ()))
        n_chg = len(groups.get(MARK_CHANGED, ()))
        n_unrev = len(self.rows) - n_rev

        marked = 0
        if add_mark:
            cn = None
            try:
                cn = connect(dst)
                cur = cn.cursor()
                if not _col_exists(cur, TABLE, MARK_COL):
                    cur.execute("ALTER TABLE [%s] ADD COLUMN [%s] TEXT(20)"
                                % (TABLE, MARK_COL))
                    cn.commit()
                # 先清空，避免重复导出时留下上一版的值
                cur.execute("UPDATE [%s] SET [%s]=NULL" % (TABLE, MARK_COL))
                cn.commit()

                # 用主键定位，分块（避开 Access 的参数个数上限）
                for val, keys in groups.items():
                    ks = sorted(keys)
                    for i in range(0, len(ks), 150):
                        part = ks[i:i + 150]
                        cur.execute(
                            "UPDATE [%s] SET [%s]=? WHERE [%s] IN (%s)"
                            % (TABLE, MARK_COL, KEY,
                               ",".join("?" * len(part))),
                            [val] + part)
                    marked += len(ks)
                cn.commit()
            except Exception as e:
                return {"ok": False,
                        "msg": "写标记失败（交付包已生成但未打标）：%s" % e,
                        "path": dst}
            finally:
                try:
                    if cn:
                        cn.close()
                except Exception:
                    pass

        # 同步「已完成」标记给原单位客户端（v11.13，幂等）。
        # 不做这一步，对方点「刷新未完论文」会把整包都算成还没标引完。
        synced = self.sync_done_flags(dst, sorted(done))

        # 随包统计
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M")
        txt = os.path.join(outdir, "%s_交付统计_%s.txt" % (self.name, ts))
        try:
            with io.open(txt, "w", encoding="utf-8") as f:
                f.write("交付统计报告  %s\n" % self.name)
                f.write("生成时间：%s\n" % now_str())
                f.write("交付包　：%s\n" % dst)
                f.write("-" * 56 + "\n")
                f.write("总记录　　　　　：%d 条\n" % len(self.rows))
                f.write("已审　　　　　　：%d 条\n" % n_rev)
                f.write("　审过·未改动　：%d 条　← 原工具筛「%s=%s」\n"
                        % (n_unch, MARK_COL, MARK_UNCHANGED))
                f.write("　审过·已改动　：%d 条　← 原工具筛「%s=%s」\n"
                        % (n_chg, MARK_COL, MARK_CHANGED))
                f.write("未审　　　　　　：%d 条（%s 列为空）\n" % (n_unrev, MARK_COL))
                f.write("-" * 56 + "\n")
                if synced:
                    f.write("已同步「已完成」标记：%d 条\n" % n_rev)
                    f.write("　分类号标引员/关键词标引员 = %s ，tag2 = True\n"
                            % TOOL_ACCOUNT)
                    f.write("　→ 对方「刷新未完论文」应只列出 %d 条\n\n" % n_unrev)
                f.write("口径：已审 = 「%s」字段非空；\n" % F_REVIEW)
                f.write("　　　未改动 = 已审 且 分类号、关键词都等于各自的改前值；\n")
                f.write("　　　%r 列为空 = 还没审。\n" % MARK_COL)
                if not add_mark:
                    f.write("注意：本次未写入标记列。\n")
        except Exception:
            txt = ""

        return {"ok": True, "path": dst, "txt": txt, "marked": marked,
                "synced": synced,
                "stats": {"total": len(self.rows), "reviewed": n_rev,
                          "unchanged": n_unch, "changed": n_chg,
                          "unreviewed": n_unrev}}

    # ---------- 批量规则 ----------
    def rule_list(self):
        out = []
        for rid, name, act, desc, cat in RULES:
            if rid == "cls_map":
                # 说明里直接列出替换表内容，她一眼能看到当前有哪些
                m = cls_map_load()
                desc = ("自定义替换表（%d 条）：" % len(m)) + "、".join(
                    "%s→%s" % (k, (v.get("to", "") if isinstance(v, dict)
                                   else v)) for k, v in m.items())
            n = sum(1 for r in self.rows if rule_match(rid, r))
            out.append({"id": rid, "name": name, "action": act,
                        "desc": desc, "cat": cat, "count": n})
        return out

    def rule_rows(self, rule_id):
        """某规则命中的全部条目，带「动作后」预览。不动数据。"""
        act = dict((x[0], x[2]) for x in RULES).get(rule_id, "review")
        out = []
        for i, r in enumerate(self.rows):
            if not rule_match(rule_id, r):
                continue
            a = rule_apply(rule_id, r)
            cls_now = s(r.get(F_CLS_NOW))
            kw_now = s(r.get(F_KW_NOW))
            grp = ""
            if rule_id == "cls_confuse":
                # 按易混条款分组，她可以整组整组地判（如「制造业入此」一组）
                try:
                    grp = (eng.confusion_hint(cls_now) if eng else "") or "其他"
                except Exception:
                    grp = "其他"
            elif rule_id == "cls_format":
                bad = [p for p in
                       [x.strip() for x in re.split(r"[;；]", cls_now)]
                       if p and not CLS_RE.match(p)]
                grp = ("格式错：" + "、".join(bad[:2])) if bad else "格式错误"
            elif rule_id == "cls_notable":
                bad = [p.strip() for p in re.split(r"[;；]", cls_now)
                       if p.strip() and CLS_RE.match(p.strip())
                       and not cls_in_table(p.strip())]
                grp = ("查不到：" + "、".join(bad[:2])) if bad else "类表中无此号"
            elif rule_id == "cls_subject":
                # 按命中的细则条目分组，每条细则自成一组，可整组整组地判
                hits = subject_hits(r)
                grp = ((hits[0]["id"] + " " + hits[0]["name"]) if hits else "其他")
            elif rule_id in ("kw_stop", "kw_symbol", "kw_model", "kw_enabbr"):
                # 按出问题的那个词分组，同一个词的一起判
                grp = _rule_word(rule_id, kw_now) or "其他"
            elif rule_id == "kw_purge3":
                # 按第一个要删的词分组：同一类不合格词的凑一起整组判
                bad = kw_purge_bad(kw_parts(kw_now))
                grp = ("要删：" + bad[0]) if bad else "其他"
            elif rule_id == "kw_contain":
                bad = kw_contain_hit(kw_parts(kw_now))
                grp = ("被包含：" + bad[0][0]) if bad else "其他"
            elif rule_id == "kw_subject":
                grp = _rule_word("kw_subject", kw_now) or "其他"
            out.append({
                "i": i, "id": r["_id"],
                "grp": grp,
                "title": s(r.get(F_TITLE)),          # 全题名，前端展开时用
                "major": s(r.get(F_MAJOR)),
                "cls_now": cls_now, "kw_now": kw_now,
                "cls_pre": s(r.get(F_CLS_PRE)),      # 改前列，展开时核对用
                "kw_pre": s(r.get(F_KW_PRE)),
                "cls_after": (a[0] if a else cls_now),
                "kw_after": (a[1] if a else kw_now),
                "note": (a[2] if a else ""),
                # 提示类规则不改值，但可以批量标已审
                "can_apply": (bool(a) if act == "auto" else True),
            })
        return out

    def apply_rule(self, rule_id, ids):
        ids = set(ids or [])
        act = dict((x[0], x[2]) for x in RULES).get(rule_id, "review")
        bid = "%s_%d" % (rule_id, int(time.time()))
        log, n, skipped = [], 0, []
        updates = []          # 攒起来一次落盘：逐条 save() 会每条开一次连接，几百条必卡
        for r in self.rows:
            if r["_id"] not in ids or not rule_match(rule_id, r):
                continue
            old_cls = s(r.get(F_CLS_NOW))
            old_kw = s(r.get(F_KW_NOW))
            old_rev = s(r.get(F_REVIEW))
            if act == "review":
                # 提示类：一个值都不改，只批量标已审（她事后抽检）
                new_cls, new_kw = old_cls, old_kw
                note = "已标记为已审（值未改）"
                updates.append((r["_id"], None, None, True))
                res = {"ok": True}
                log.append({"id": r["_id"],
                            "title": s(r.get(F_TITLE))[:46],
                            "cls_before": old_cls, "cls_after": new_cls,
                            "kw_before": old_kw, "kw_after": new_kw,
                            "review_before": old_rev,
                            "note": note})
                n += 1
                continue
            else:
                a = rule_apply(rule_id, r)
                if not a:
                    continue
                new_cls, new_kw, note = a[0], a[1], a[2]
                # 删词类规则（含问号/重复/引号…）可能把关键词降到 3 个以下：
                # 先从题名补候选词补足到 3 个，补了什么写进备注；
                # 题名里也补不出来就跳过这条，退回给她手动补 —— 宁可少改一条，
                # 也不在库里留一个不合细则 2.3 的值。
                if len(kw_parts(new_kw)) < MIN_KW:
                    ps = kw_parts(new_kw)
                    add = [c for c in suggest_from_title(
                               s(r.get(F_TITLE)), ps, top=6)
                           if c not in ps][:MIN_KW - len(ps)]
                    if len(ps) + len(add) >= MIN_KW:
                        new_kw = ";".join(ps + add)
                        note += "；补足到 %d 个：%s" % (MIN_KW, "、".join(add))
                    else:
                        skipped.append({"id": r["_id"],
                                        "title": s(r.get(F_TITLE))[:46],
                                        "msg": "执行后不足 %d 个词，题名里也补不出候选，"
                                               "请手动补词" % MIN_KW})
                        continue
                # 批量改过 = 这条已判过，同时写审核标记（撤销时一并还原）
                updates.append((r["_id"], new_cls, new_kw, True))
            n += 1
            log.append({"id": r["_id"],
                        "title": s(r.get(F_TITLE))[:46],
                        "cls_before": old_cls, "cls_after": new_cls,
                        "kw_before": old_kw, "kw_after": new_kw,
                        "review_before": old_rev,
                        "note": note})
        # 整批一次落盘；失败则整批不认账（宁可不改，也不留半批改动）
        if updates:
            res = self.save_many(updates)
            if not res.get("ok"):
                return {"ok": False, "msg": res.get("msg", "批量写回失败"),
                        "affected": 0, "stats": self.stats()}
        self.batches[bid] = log
        self.last_batch = bid
        return {"ok": True, "batch_id": bid, "affected": n,
                "skipped": skipped[:20], "skipped_n": len(skipped),
                "changes": log[:80], "total": len(log),
                "stats": self.stats()}

    def fix_one(self, rid, cls=None, kw=None, note=""):
        """批量列表里对某一条单独处理（留痕、标已审、可随「撤销上一批」还原）。

        场景：批量判时发现某条不能按规则走——要单独重标、取第二个号、或单独改关键词。
        分类号 / 关键词 至少改一个；只改当前值，改前列（标引员原值）不动。
        """
        r = self.by_id.get(rid)
        if not r:
            return {"ok": False, "msg": "找不到记录"}
        old_cls = s(r.get(F_CLS_NOW))
        old_kw = s(r.get(F_KW_NOW))
        old_rev = s(r.get(F_REVIEW))
        if cls is None and kw is None:
            return {"ok": False, "msg": "分类号、关键词至少填一个"}
        new_cls = s(cls) if cls is not None else old_cls
        new_kw = s(kw) if kw is not None else old_kw
        if not new_cls:
            return {"ok": False, "msg": "分类号不能为空"}
        kw_n = len(kw_parts(new_kw))
        if kw_n < MIN_KW:
            return {"ok": False, "msg":
                    "关键词至少 %d 个（细则 2.3：%d-%d 个），当前 %d 个 —— "
                    "请从题名里补词后再保存" % (MIN_KW, MIN_KW, MAX_KW, kw_n)}
        res = self.save(rid, cls=new_cls, kw=new_kw, reviewed=True)
        if not res.get("ok"):
            return res
        bid = "fixone_%d" % int(time.time() * 1000)
        self.batches[bid] = [{
            "id": rid, "title": s(r.get(F_TITLE))[:46],
            "cls_before": old_cls, "cls_after": new_cls,
            "kw_before": old_kw, "kw_after": new_kw,
            "review_before": old_rev,
            "note": note or "单独处理"}]
        self.last_batch = bid
        return {"ok": True, "batch_id": bid,
                "row": self.detail(rid), "stats": self.stats()}

    def undo_batch(self, bid):
        log = self.batches.get(bid) or []
        # 还原走批量写（一次连接一次提交）：撤销几百条时不再逐条开连接
        res = self.save_many([(c["id"], c["cls_before"], c["kw_before"],
                               bool(c.get("review_before"))) for c in log])
        if not res.get("ok"):
            return {"ok": False, "msg": res.get("msg", "还原失败")}
        return {"ok": True, "affected": res.get("affected", 0), "batch_id": bid,
                "stats": self.stats()}


def pct(a, b):
    return (100.0 * a / b) if b else 0.0


# ------------------------------------------------- 《中图法》分类号检索选号
# 词表来自 _中图法分类表.json（号 → 类目名）。源表有少量脏值（单字"耀/或/第"等），
# 检索结果里过滤掉。定位是辅助录入：她记不清号时按类名搜、按号前缀搜。

# ------------------------------------------------------------ 繁体 → 简体
# 字典 _t2s_dict.json（9,149 条：单字 8,505 + 词组 644），来自 zhconv 的 zh2Hans。
# 只做"繁→简"，不做地区词规范化（不把"軟體"改成"软件"、"程式"改成"程序"），
# 避免误改作者本意。最长匹配优先，转完再校验一次确保没有繁体残留。

T2S = None
T2S_MAXLEN = 1


def _load_t2s():
    global T2S, T2S_MAXLEN
    if T2S is not None:
        return T2S
    T2S = {}
    try:
        p = os.path.join(_HERE, "_t2s_dict.json")
        if os.path.exists(p):
            with io.open(p, encoding="utf-8") as f:
                T2S = json.load(f)
    except Exception:
        T2S = {}
    T2S_MAXLEN = max([len(k) for k in T2S] or [1])
    return T2S


# 专业用字保护：这些字虽在繁简表里，但大陆专业规范仍保留原字形，不能转。
# 噁 —— 化学命名用字（噁唑、噁嗪、异噁草酮、磺胺甲噁唑），《化学命名原则》
#       规定 oxa- 译"噁"，转成"恶"就错了。
# 薹 —— 农学用字（蒜薹、菜薹、油菜薹、先期抽薹），《通用规范汉字表》收为规范字，
#       转成"苔"就错了（苔是苔藓，薹是花茎）。
T2S_KEEP = set(u"噁薹")

# 保护词组：整词照抄，一个字都不动。
# 乾 读 qián 时不简化（承乾宫、乾隆、乾坤），读 gān 时才作"干"（乾燥→干燥）。
# 词典没有这些专有名词的词条，逐字转就会把"承乾宫"错成"承干宫"。
T2S_KEEP_PHRASES = (u"承乾宫", u"乾隆", u"乾坤")


def _bmp_ok(v):
    """Access / Xwbj 对扩展 B 区汉字（U+20000 以上，如 鰤→𫚕、鎓→𬭩）支持很差，
    存进去大概率变问号。凡转换结果落到这些区，宁可不转。"""
    return all(ord(ch) <= 0xFFFF for ch in v)


def to_simplified(text):
    """繁体转简体，返回字符串（无变化则原样返回）。"""
    t = s(text)
    if not t:
        return t
    d = _load_t2s()
    if not d:
        return t
    out, i, n = [], 0, len(t)
    while i < n:
        guard = None
        for ph in T2S_KEEP_PHRASES:
            if t.startswith(ph, i):
                guard = ph
                break
        if guard:
            out.append(guard)
            i += len(guard)
            continue
        hit = None
        if t[i] not in T2S_KEEP:
            for L in range(min(T2S_MAXLEN, n - i), 0, -1):
                seg = t[i:i + L]
                v = d.get(seg)
                if v and _bmp_ok(v) and not (T2S_KEEP & set(seg)):
                    hit = (seg, v)
                    break
        if hit:
            out.append(hit[1])
            i += len(hit[0])
        else:
            out.append(t[i])
            i += 1
    return "".join(out)


def has_trad(text):
    """字符串里是否含繁体（或应被词典替换的异体写法）。"""
    t = s(text)
    return bool(t) and to_simplified(t) != t


def kw_trad_words(kw):
    """返回关键词里含繁体的那些词（原词）。"""
    return [p for p in kw_parts(kw) if has_trad(p)]


CLC = None
CLC_PRE2 = set()
CLC_JUNK = re.compile(r"^(等|之|的|与|和|或)$")


def clc_search_page(q, limit=100):
    """返回 (items, total)：items 最多 limit 条，total 为命中总数。

    v11.21：原先固定只返回前 20 条，导致「肺」这类宽查询里靠后的条目
    （如 R734.2 肺肿瘤，在 35 条中排第 34）被无声截断，
    看起来像"词表里没有"。现在提高上限并回传总数，前端显式提示。
    """
    global CLC
    if CLC is None:
        CLC = {}
        # 优先用第 5 版全量表（45,785 条，含 T 大类）；旧表兜底
        for fn in ("_中图法分类表_全.json", "_中图法分类表.json"):
            try:
                p = os.path.join(_HERE, fn)
                if os.path.exists(p):
                    with io.open(p, encoding="utf-8") as f:
                        CLC = json.load(f)
                    break
            except Exception:
                pass
    q = s(q)
    if not q:
        return ([], 0)
    ql = q.lower()
    pre, sub = [], []
    # 细则「常见问题」给的指定号优先——她搜"制造业"就能直接看到 F426
    for word, num, why in TOPIC_CLS:
        if ql in word.lower():
            pre.append({"num": num, "name": clc_name(num) or why,
                        "topic": True, "why": why, "word": word})
    for num, name in CLC.items():
        name = s(name)
        if len(name) < 2 or CLC_JUNK.match(name):
            continue
        if num.lower().startswith(ql):
            pre.append({"num": num, "name": name})
        elif ql in name:
            sub.append({"num": num, "name": name})
    allr = []
    _seen = set()
    for it in pre + sub:
        if it["num"] in _seen:      # 细则指定号与词表本身可能撞同一个号（如 R563），去重
            continue
        _seen.add(it["num"])
        allr.append(it)
    return (allr[:limit], len(allr))


def clc_search(q, limit=100):
    """兼容旧签名：只取结果列表。"""
    return clc_search_page(q, limit)[0]


def _cls_seg_has(n_seg, target):
    """判断 cls_now 里的单个号段和 target 号是不是「互为子号」。

    例：target='F426'   →  seg='F426' / 'F426.4' / 'F426.44' 都算
        target='F426.4' →  seg='F426.4' / 'F426.44' 算；'F426' 不算
        target='F426'   →  seg='F4265' 不算（不是显式下一级；宁可少算不误算）
    """
    a, b = s(n_seg).strip().upper(), s(target).strip().upper()
    if not a or not b:
        return False
    if a == b:
        return True
    if not a.startswith(b):
        return False
    nxt = a[len(b)]
    if nxt in "./：:-（(":
        return True          # 显式下一级：F426 → F426.4 / F426:xxx / F426-4 …
    # 纯数字继续加深层级：F426.4 → F426.44（b 本身已带小数点才算）
    return "." in b and a[len(b):].isdigit()


def clc_info(num, rid=None):
    """号 → 类名 + 父级路径 + 当前包命中统计 + 当前条目（如果有）。

    用途：审核员对某条记录的分类号不放心时反查，确认它实际代表什么、
    再跟当前条目关键词比对。
    """
    n = s(num).strip().upper()
    if not n:
        return {"ok": False, "msg": "类号为空"}

    d = clc_load() or {}

    # 完整路径（自下而上），含名字
    path, cur = [], n
    while cur and len(path) < 8:
        path.append({"num": cur, "name": s(d.get(cur, "") or ""),
                     "is_self": cur == n})
        if "." in cur:
            cur = cur.rsplit(".", 1)[0]
        elif len(cur) > 2:
            cur = cur[:-1]
        else:
            break

    # 找到的最近一个名字（向上回溯，直到命中表）
    name, direct = "", False
    for x in path:
        if x["name"]:
            name = x["name"]
            direct = (x["num"] == n)
            break

    # 跨所有已导入包命中：cls_now 任一段与 n 互为子号
    hit_total, sample, this_row = 0, [], None
    if PACKS:
        for _st in PACKS.values():
            for rid_x, row in _st.by_id.items():
                cnow = s(row.get(F_CLS_NOW))
                if not cnow:
                    continue
                segs = [x.strip().upper() for x in cnow.split(";") if x.strip()]
                if not any(_cls_seg_has(seg, n) for seg in segs):
                    continue
                hit_total += 1
                key = _st.name + SEP + rid_x
                if len(sample) < 12:
                    sample.append({
                        "id": key,
                        "pkg": _st.name,
                        "title": s(row.get(F_TITLE))[:80],
                        "kw_now": s(row.get(F_KW_NOW)),
                        "cls_now": cnow,
                        "reviewed": s(row.get(F_REVIEW)) == _st.reviewer,
                    })
                if rid and key == rid and this_row is None:
                    this_row = {"id": key, "pkg": _st.name,
                                "title": s(row.get(F_TITLE))[:80],
                                "kw_now": s(row.get(F_KW_NOW)),
                                "cls_now": cnow,
                                "reviewed": s(row.get(F_REVIEW)) == _st.reviewer}

    return {"ok": True, "no": n, "name": name, "direct": direct,
            "path": path, "hit_total": hit_total,
            "hit_sample": sample, "this_row": this_row,
            "pkg_has": bool(PACKS)}


# ---------------------------------------------------------------- 多包会话底座（v11）
# 从「单包」升级为「多包合并视图」：一次可导入 N 个 .mdb 数据包，
#   它们在界面上合并成一个总列表统一审 + 批量改，但底层互不接触——
#   每个包有自己的 Store、自己的工作副本 _审核工作区/<包>_审核中.mdb，
#   导出时各自回写各自的原始 .mdb。包与包永不合并。
#   · 复合主键 = "pkg_id␟orig_id"  （pkg_id = 包名 basename，SEP 不会出现在文件名/馆藏号）
#   · 所有写操作按 pkg_id 路由回对应 Store
SEP = "\x01"
PACKS = {}          # pkg_id -> Store
CURRENT = None      # 当前聚焦包（点包切换条设置；None = 全部/合并视图）
BID2PKG = {}        # batch_id -> pkg_id（跨包撤销用）
LAST_BATCH_ID = None
STAT_KEYS = ["total", "reviewed", "unreviewed", "cls_changed", "kw_changed",
             "changed", "unchanged", "issue", "strong"]


def pkg_of(rid):
    """复合主键 -> (store, orig_id)。兼容旧式纯 orig_id（落到 CURRENT 包）。"""
    if SEP in rid:
        pid, orig = rid.split(SEP, 1)
    else:
        pid, orig = CURRENT, rid
    return PACKS.get(pid), orig


def open_pack(src):
    """打开一个数据包（建/复用工作副本），登记进 PACKS。"""
    global CURRENT
    st = Store()
    res = st.open(src)
    if not res.get("ok"):
        return res
    PACKS[st.name] = st
    if CURRENT is None:
        CURRENT = st.name
    res["pkg"] = st.name
    return res


def _pids_of(scope):
    if scope and scope.startswith("pkg:"):
        return [scope[len("pkg:"):]]
    return list(PACKS.keys())


def agg_stats():
    tot = {k: 0 for k in STAT_KEYS}
    for st in PACKS.values():
        s = st.stats()
        for k in STAT_KEYS:
            tot[k] += s.get(k, 0)
    return tot


def list_rows(mode, q, scope):
    """合并视图：按 scope 过滤包，把每包 listing 的行用复合主键 prefix。"""
    out, idx = [], 0
    for pid in _pids_of(scope):
        st = PACKS.get(pid)
        if not st:
            continue
        for r in st.listing(mode, q):
            r = dict(r)
            r["id"] = pid + SEP + r["id"]
            r["pkg"] = pid
            r["i"] = idx
            idx += 1
            out.append(r)
    return out


def rules_merged(scope):
    acc = {}
    for pid in _pids_of(scope):
        st = PACKS.get(pid)
        if not st:
            continue
        for x in st.rule_list():
            d = acc.setdefault(x["id"], {
                "id": x["id"], "name": x["name"], "action": x["action"],
                "desc": x["desc"], "cat": x["cat"], "count": 0, "pkgs": set()})
            d["count"] += x["count"]
            d["pkgs"].add(pid)
    out = []
    for rid, name, act, desc, cat in RULES:
        if rid in acc:
            d = acc[rid]
            d["pkgs"] = sorted(d["pkgs"])
            out.append(d)
    return out


def rule_rows_merged(rule_id, scope):
    out = []
    for pid in _pids_of(scope):
        st = PACKS.get(pid)
        if not st:
            continue
        for x in st.rule_rows(rule_id):
            x = dict(x)
            x["id"] = pid + SEP + x["id"]
            x["pkg"] = pid
            out.append(x)
    return out


def apply_merged(rule_id, ids, scope):
    """ids 已是复合主键；按包分组 → 各包独立执行 → 聚合结果。"""
    global LAST_BATCH_ID
    by = {}
    for rid in (ids or []):
        st, orig = pkg_of(rid)
        if not st:
            continue
        by.setdefault(st, []).append(orig)
    agg = {"ok": True, "affected": 0, "skipped": [], "skipped_n": 0,
           "changes": [], "total": 0, "per_pack": {}, "batch_ids": []}
    for st, orig_ids in by.items():
        r = st.apply_rule(rule_id, orig_ids)
        agg["affected"] += r.get("affected", 0)
        agg["skipped"].extend((r.get("skipped") or [])[:10])
        agg["skipped_n"] += r.get("skipped_n", 0)
        agg["changes"].extend((r.get("changes") or [])[:40])
        agg["total"] += r.get("total", 0)
        agg["per_pack"][st.name] = {"affected": r.get("affected", 0),
                                    "total": r.get("total", 0)}
        if not r.get("ok"):
            # 整包写失败：如实报错，别让前端以为改成功了
            return {"ok": False, "msg": r.get("msg", "批量写回失败"),
                    "affected": 0, "stats": agg_stats()}
        bid = r.get("batch_id")
        if bid:
            BID2PKG[bid] = st.name
            LAST_BATCH_ID = bid
            agg["batch_ids"].append(bid)
    # 单包时前端只认 batch_id（撤销按钮用它）；跨包时给 batch_ids 逐个撤
    agg["batch_id"] = agg["batch_ids"][0] if agg["batch_ids"] else ""
    agg["stats"] = agg_stats()
    return agg


CLS_SPLIT_RE = re.compile(r"[;；]")


def cls_parts_of(v):
    """把分类号串拆成号列表（半角/全角分号都认）。"""
    return [x.strip() for x in CLS_SPLIT_RE.split(s(v)) if x.strip()]


def apply_keep(items, note=""):
    """多号记录「留哪一个」的一次点击落地：items = [{"id": 复合主键, "no": 要留的号}]。

    号对不对最终要看文献内容，工具替不了她判断；但「留哪一个」可以变成一次点击 ——
    批量面板上直接点这个号即留、其余删。每条仍走 save()：改前留痕、标已审，
    同一批可整批撤销（按包各自成批，撤销互不牵连）。
    """
    global LAST_BATCH_ID
    by = {}
    for it in (items or []):
        rid = s((it or {}).get("id"))
        no = s((it or {}).get("no"))
        if not rid or not no:
            continue
        st, orig = pkg_of(rid)
        if not st:
            continue
        by.setdefault(st, []).append((orig, no))
    agg = {"ok": True, "affected": 0, "skipped": [], "skipped_n": 0,
           "changes": [], "total": 0, "per_pack": {}, "batch_ids": []}
    for st, pairs in by.items():
        bid = "keep_%d" % int(time.time() * 1000)
        log, updates = [], []
        # 先全量校验（不写库），再把本包的所有改动一次落盘
        for orig, no in pairs:
            r = st.by_id.get(orig)
            if not r:
                agg["skipped"].append({"id": orig, "title": "",
                                       "msg": "找不到记录（数据包可能已重新导入）"})
                continue
            title = s(r.get(F_TITLE))[:46]
            old_cls = s(r.get(F_CLS_NOW))
            old_kw = s(r.get(F_KW_NOW))
            old_rev = s(r.get(F_REVIEW))
            parts = cls_parts_of(old_cls)
            if len(parts) <= 1:
                agg["skipped"].append({"id": orig, "title": title,
                                       "msg": "只有一个号，无需选留"})
                continue
            hit = [p for p in parts if p.upper() == no.upper()]
            if not hit:
                agg["skipped"].append({"id": orig, "title": title,
                                       "msg": "这个号不在当前号里（%s），可能已被改过，刷新后重试"
                                              % old_cls})
                continue
            new_cls = hit[0]
            if new_cls == old_cls:
                agg["skipped"].append({"id": orig, "title": title,
                                       "msg": "本来就只剩这一个号"})
                continue
            updates.append((orig, new_cls, None, True))
            log.append({"id": orig, "title": title,
                        "cls_before": old_cls, "cls_after": new_cls,
                        "kw_before": old_kw, "kw_after": old_kw,
                        "review_before": old_rev,
                        "note": note or ("多号只留：%s → %s" % (old_cls, new_cls))})
        if updates:
            res = st.save_many(updates)
            if not res.get("ok"):
                # 本包整体不认账：撤掉这批日志，把原因记进 skipped，别留半包改动
                agg["skipped"].append({"id": "", "title": st.name,
                                       "msg": res.get("msg", "写回失败")})
                log = []
            else:
                agg["affected"] += len(log)
        if log:
            st.batches[bid] = log
            st.last_batch = bid
            BID2PKG[bid] = st.name
            LAST_BATCH_ID = bid
            agg["batch_ids"].append(bid)
        agg["total"] += len(log)
        agg["changes"].extend(log[:40])
        agg["per_pack"][st.name] = {"affected": len(log), "total": len(pairs)}
    agg["skipped_n"] = len(agg["skipped"])
    agg["skipped"] = agg["skipped"][:20]
    # 单包时前端只认 batch_id；跨包时给 batch_ids，撤销要逐个包撤
    agg["batch_id"] = agg["batch_ids"][0] if agg["batch_ids"] else ""
    agg["stats"] = agg_stats()
    return agg


def apply_keep_many(items):
    """多号记录「一次留多个号」：items = [{"id": 复合主键, "cls": "留；下；的；号串"}]。

    为什么需要它：apply_keep 每条只认一个号（留一个、其余删）。但批量勾选时
    「保留第1个 + 保留第2个」这类组合会产生「留 2 个号」的结果，一个号参数
    表达不了。这里直接写入算好的整串，仍走 save_many：改前留痕、标已审、可整批撤销。

    安全约束：只接受「原号的子集」——不能凭空造号，也不能一条都不留。
    """
    global LAST_BATCH_ID
    by = {}
    for it in (items or []):
        rid = s((it or {}).get("id"))
        cls = s((it or {}).get("cls"))
        if not rid or not cls:
            continue
        st, orig = pkg_of(rid)
        if not st:
            continue
        by.setdefault(st, []).append((orig, cls))
    agg = {"ok": True, "affected": 0, "skipped": [], "skipped_n": 0,
           "changes": [], "total": 0, "per_pack": {}, "batch_ids": []}
    for st, pairs in by.items():
        bid = "keepmany_%d" % int(time.time() * 1000)
        log, updates = [], []
        for orig, cls in pairs:
            r = st.by_id.get(orig)
            if not r:
                agg["skipped"].append({"id": orig, "title": "",
                                       "msg": "找不到记录（数据包可能已重新导入）"})
                continue
            title = s(r.get(F_TITLE))[:46]
            old_cls = s(r.get(F_CLS_NOW))
            old_kw = s(r.get(F_KW_NOW))
            old_rev = s(r.get(F_REVIEW))
            parts = cls_parts_of(old_cls)
            if len(parts) <= 1:
                agg["skipped"].append({"id": orig, "title": title,
                                       "msg": "只有一个号，无需选留"})
                continue
            keep = cls_parts_of(cls)
            if not keep:
                agg["skipped"].append({"id": orig, "title": title,
                                       "msg": "一个号都没留，跳过"})
                continue
            up = set(p.upper() for p in parts)
            if any(p.upper() not in up for p in keep):
                agg["skipped"].append({"id": orig, "title": title,
                                       "msg": "要留的号不在原号里（%s），可能已被改过，刷新后重试"
                                              % old_cls})
                continue
            new_cls = "；".join(keep)
            if new_cls == old_cls:
                agg["skipped"].append({"id": orig, "title": title,
                                       "msg": "结果与原来相同"})
                continue
            updates.append((orig, new_cls, None, True))
            log.append({"id": orig, "title": title,
                        "cls_before": old_cls, "cls_after": new_cls,
                        "kw_before": old_kw, "kw_after": old_kw,
                        "review_before": old_rev,
                        "note": "多号保留多个：%s → %s" % (old_cls, new_cls)})
        if updates:
            res = st.save_many(updates)
            if not res.get("ok"):
                agg["skipped"].append({"id": "", "title": st.name,
                                       "msg": res.get("msg", "写回失败")})
                log = []
            else:
                agg["affected"] += len(log)
        if log:
            st.batches[bid] = log
            st.last_batch = bid
            BID2PKG[bid] = st.name
            LAST_BATCH_ID = bid
            agg["batch_ids"].append(bid)
        agg["total"] += len(log)
        agg["changes"].extend(log[:40])
        agg["per_pack"][st.name] = {"affected": len(log), "total": len(pairs)}
    agg["skipped_n"] = len(agg["skipped"])
    agg["skipped"] = agg["skipped"][:20]
    agg["batch_id"] = agg["batch_ids"][0] if agg["batch_ids"] else ""
    agg["stats"] = agg_stats()
    return agg


def export_merged(scope):
    res = []
    for pid in _pids_of(scope):
        st = PACKS.get(pid)
        if not st:
            continue
        r = st.export()
        r["pkg"] = pid
        res.append(r)
    return res


DEFAULT_DIR = os.path.join(os.path.expanduser("~"), "Desktop", "审核数据")   # 默认目录；不存在时自动回退到工具所在目录


def _default_dir():
    # 发布包会拷到其他电脑：默认目录不存在时回退到「工具所在文件夹」（那里通常放着测试样例包）
    if os.path.isdir(DEFAULT_DIR):
        return DEFAULT_DIR
    return os.path.dirname(os.path.abspath(__file__))


def scan_dir(d):
    d = d or _default_dir()
    if not os.path.isdir(d):
        return {"ok": False, "msg": "目录不存在：%s" % d}
    out = []
    for fn in sorted(os.listdir(d)):
        if not fn.lower().endswith(".mdb"):
            continue
        p = os.path.join(d, fn)
        if os.path.basename(p).startswith("~$"):
            continue
        try:
            sz = os.path.getsize(p)
        except Exception:
            sz = 0
        out.append({"name": fn, "path": p,
                    "size": "%.1f MB" % (sz / 1048576.0),
                    "mtime": time.strftime("%Y-%m-%d %H:%M",
                                           time.localtime(os.path.getmtime(p)))})
    wd = os.path.join(d, "_审核工作区")
    doing = []
    if os.path.isdir(wd):
        for fn in sorted(os.listdir(wd)):
            if fn.lower().endswith(".mdb"):
                doing.append({"name": fn, "path": os.path.join(wd, fn)})
    return {"ok": True, "dir": d, "files": out, "working": doing}


# ---------------------------------------------------------------- HTTP

class H(BaseHTTPRequestHandler):

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj):
        self._send(200, json.dumps(obj, ensure_ascii=False))

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        raw = self.rfile.read(n).decode("utf-8")
        try:
            return json.loads(raw)
        except Exception:
            return {}

    def do_GET(self):
        u = urlparse(self.path)
        p = u.path
        q = parse_qs(u.query)
        g = lambda k, d=None: (q.get(k) or [d])[0]

        if p in ("/", "/index.html"):
            self._send(200, HTML.replace("__BUILD__", BUILD),
                       "text/html; charset=utf-8")
            return
        if p == "/api/state":
            packs = [{"id": st.name, "name": st.name, "src": st.src,
                      "work": st.work, "stats": st.stats(),
                      "reviewer": st.reviewer} for st in PACKS.values()]
            self._json({"opened": bool(PACKS), "packs": packs,
                        "current": CURRENT, "stats": agg_stats() if PACKS else None,
                        "engine": eng is not None, "build": BUILD})
            return
        if p == "/api/scan":
            self._json(scan_dir(g("dir")))
            return
        if p == "/api/list":
            scope = g("scope", "all")
            self._json({"rows": list_rows(g("mode", "all"), g("q", ""), scope),
                        "stats": agg_stats(), "scope": scope,
                        "packs": [{"id": st.name, "name": st.name,
                                   "stats": st.stats()} for st in PACKS.values()]})
            return
        if p == "/api/row":
            rid = g("id")
            st, orig = pkg_of(rid)
            if not st:
                self._json({"ok": False, "msg": "找不到记录或包未导入：%s" % rid})
                return
            d = st.detail(orig)
            if not d:
                self._json({"ok": False, "msg": "not found"})
                return
            d["id"] = rid          # 回写复合主键，前端保存时才不会丢包信息
            self._json(d)
            return
        if p == "/api/stats":
            self._json(agg_stats())
            return
        if p == "/api/options":
            self._json({"cls_err": CLS_ERR_OPTIONS, "kw_err": KW_ERR_OPTIONS})
            return
        if p == "/api/rules":
            scope = g("scope", "all")
            self._json({"rules": rules_merged(scope),
                        "last_batch": LAST_BATCH_ID, "scope": scope})
            return
        if p == "/api/clc":
            try:
                lim = int(g("limit", "100") or 100)
            except Exception:
                lim = 100
            lim = max(1, min(lim, 500))
            items, total = clc_search_page(g("q", ""), limit=lim)
            self._json({"items": items, "total": total, "limit": lim})
            return
        if p == "/api/clc_names":
            # 批量「号 → 类目名」：号片悬停提示用。一次问一批，别一个号一个请求。
            nos = [x.strip() for x in re.split(r"[\x01,;；\s]+", g("nos", ""))
                   if x.strip()]
            out, seen = [], set()
            for n in nos[:400]:                 # 一次最多 400 个，防滥用
                if n in seen:
                    continue
                seen.add(n)
                nm = clc_name(n)
                out.append({"no": n, "name": nm,
                            "direct": bool(clc_load().get(n.upper()))})
            self._json({"items": out})
            return
        if p == "/api/clc_info":
            self._json(clc_info(g("no", ""), rid=g("rid", "")))
            return
        if p == "/api/clshint":
            # 按「当前编辑中的分类号」实时重算提示（换用建议号后刷新提示区）
            got = inspect_row({F_CLS_NOW: g("cls", "")}).get("cls", [])
            self._json({"issue": got})
            return
        if p == "/api/t2s":
            txt = g("text", "")
            self._json({"text": to_simplified(txt), "changed": has_trad(txt)})
            return
        if p == "/api/rule_rows":
            scope = g("scope", "all")
            self._json({"rows": rule_rows_merged(g("id", ""), scope)})
            return
        if p == "/api/clrmap":
            m = cls_map_load()
            self._json({"items": [{"frm": k,
                                   "to": (v.get("to", "") if isinstance(v, dict) else v),
                                   "why": (v.get("why", "") if isinstance(v, dict) else "")}
                                  for k, v in m.items()]})
            return
        self._json({"ok": False, "msg": "unknown"})

    def do_POST(self):
        global CURRENT
        p = urlparse(self.path).path
        b = self._body()
        # 守卫：服务重启后服务器端会话清空，但浏览器旧标签页还留着旧界面，
        # 写操作会静默作用 0 条（实测 2026-09-09「批操作失效」）。给出明确报错。
        if p not in ("/api/open", "/api/close", "/api/import") and not PACKS:
            self._json({"ok": False,
                        "msg": "尚未导入数据包（服务重启过会清空会话）。"
                               "请按 Ctrl+F5 刷新页面，重新导入工作副本；"
                               "已审核的内容都在各自的工作副本里，不会丢。"})
            return
        if p == "/api/open":
            r = open_pack(b.get("path", ""))
            if r.get("ok"):
                r["dir"] = os.path.dirname(r.get("src", "")) or DEFAULT_DIR
                r["packs"] = [st.name for st in PACKS.values()]
                r["current"] = CURRENT
            self._json(r)
            return
        if p == "/api/import":
            paths = b.get("paths") or []
            results = []
            for src in paths:
                # 已导入的包跳过，不重复开工作副本
                base = os.path.splitext(os.path.basename(src))[0]
                if base in PACKS:
                    results.append({"path": src, "status": "skip",
                                    "msg": "已导入，跳过"})
                    continue
                r = open_pack(src)
                if r.get("ok"):
                    results.append({"path": src, "status": "ok",
                                    "pkg": r.get("pkg"),
                                    "name": r.get("name"),
                                    "stats": r.get("stats")})
                else:
                    results.append({"path": src, "status": "err",
                                    "msg": r.get("msg", "打开失败")})
            self._json({"ok": True, "results": results,
                        "packs": [st.name for st in PACKS.values()],
                        "current": CURRENT})
            return
        if p == "/api/save":
            st, orig = pkg_of(b.get("id"))
            if not st:
                self._json({"ok": False, "msg": "找不到对应数据包"})
                return
            self._json(st.save(orig, b.get("cls"), b.get("kw"),
                               b.get("cls_err"), b.get("kw_err"),
                               b.get("reviewed"), b.get("reviewer")))
            return
        if p == "/api/revert":
            st, orig = pkg_of(b.get("id"))
            if not st:
                self._json({"ok": False, "msg": "找不到对应数据包"})
                return
            self._json(st.revert(orig))
            return
        if p == "/api/mark_all_reviewed":
            ids = b.get("ids") or []
            rv = b.get("reviewer")
            byp = {}
            for rid in ids:
                st, orig = pkg_of(rid)
                if st:
                    byp.setdefault(st, []).append(orig)
            ok = 0
            for st, origs in byp.items():
                if rv:
                    st.reviewer = rv
                r = st.save_many([(o, None, None, True) for o in origs])
                if r.get("ok"):
                    ok += r.get("affected", 0)
            self._json({"ok": True, "affected": ok, "stats": agg_stats()})
            return
        if p == "/api/export":
            scope = b.get("scope", "all")
            try:
                files = export_merged(scope)
                self._json({"ok": True, "files": files, "scope": scope})
            except Exception as e:
                self._json({"ok": False, "msg": "导出失败：%s" % e})
            return
        if p == "/api/deliver":
            # 导出交付包（复制 + 打「审核结论」标记）
            pack = b.get("pack")
            st = PACKS.get(pack)
            if not st:
                st = CURRENT[0] if CURRENT else None
                if not st and len(PACKS) == 1:
                    st = list(PACKS.values())[0]
            if not st:
                self._json({"ok": False, "msg": "请先导入数据包"})
                return
            try:
                self._json(st.deliver(outdir=b.get("outdir"),
                                      add_mark=b.get("add_mark", True)))
            except Exception as e:
                self._json({"ok": False, "msg": "导出失败：%s" % e})
            return
        if p == "/api/batch_apply":
            self._json(apply_merged(b.get("rule_id"), b.get("ids"),
                                    b.get("scope", "all")))
            return
        if p == "/api/batch_undo":
            bid = b.get("batch_id")
            pid = BID2PKG.get(bid)
            st = PACKS.get(pid) if pid else None
            if not st:
                self._json({"ok": False, "msg": "找不到该批次所属的数据包"})
                return
            self._json(st.undo_batch(bid))
            return
        if p == "/api/fixone":
            st, orig = pkg_of(b.get("id"))
            if not st:
                self._json({"ok": False, "msg": "找不到对应数据包"})
                return
            self._json(st.fix_one(orig, b.get("cls"),
                                  b.get("kw"), b.get("note", "")))
            return
        if p == "/api/keep_no":
            self._json(apply_keep(b.get("items") or [], b.get("note", "")))
            return
        if p == "/api/keep_many_nos":
            self._json(apply_keep_many(b.get("items") or []))
            return
        if p == "/api/clrmap_add":
            frm = s(b.get("frm")).upper()
            to = s(b.get("to")).upper()
            if not frm or not to:
                self._json({"ok": False, "msg": "原号和新号都要填"})
                return
            m = cls_map_load()
            m[frm] = {"to": to, "why": s(b.get("why"))}
            if not cls_map_save(m):
                self._json({"ok": False, "msg": "写入替换表失败"})
                return
            self._json({"ok": True, "item": {"frm": frm, "to": to}})
            return
        if p == "/api/clrmap_del":
            frm = s(b.get("frm")).upper()
            m = cls_map_load()
            if frm not in m:
                self._json({"ok": False, "msg": "替换表里没有：%s" % frm})
                return
            del m[frm]
            if not cls_map_save(m):
                self._json({"ok": False, "msg": "写入替换表失败"})
                return
            self._json({"ok": True, "frm": frm})
            return
        if p == "/api/close":
            # 两种意图要分开，别再靠「pkg 在不在」顺带决定关一个还是关全部：
            # 旧实现里 pkg 拼错 / 缺字段会**静默清空全部包**（实测踩过），
            # 界面上只表现为"包全没了"，很难查。现在：
            #   {all:true} 或 不带 pkg        → 清屏（关掉全部）
            #   {pkg:"存在的包名"}            → 只关这一个
            #   {pkg:"对不上的名字"}          → 报错，**一条都不关**
            pkg = b.get("pkg")
            if b.get("all") or not pkg:
                n = len(PACKS)
                PACKS.clear()
                CURRENT = None
                self._json({"ok": True, "closed": n, "left": 0})
                return
            if pkg in PACKS:
                del PACKS[pkg]
                if CURRENT == pkg:
                    CURRENT = None
                self._json({"ok": True, "closed": 1, "left": len(PACKS)})
                return
            self._json({"ok": False,
                        "msg": "没有这个包：%s（未做任何改动）" % pkg})
            return
        self._json({"ok": False, "msg": "unknown"})


# ---------------------------------------------------------------- 界面

# 版本号 + 构建时刻：页面据此自检。服务端换了新版而浏览器还是旧 DOM 时，
# 顶部会拉一条红提示让她点刷新——旧标签页是这个工具最顽固的坑。
BUILD = "11.22 · " + datetime.datetime.now().strftime("%H:%M")

HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>审核修订工具</title>
<style>
:root{
  --bg:#FAFAF8; --card:#FFFFFF; --bd:#E6E2DC; --bd2:#F0EDE8;
  --tx:#2B2825; --tx2:#8A837B; --tx3:#B3ACA3;
  --red:#B03A2E; --redbg:#FBF1EF; --amber:#A9741A; --amberbg:#FBF6EA;
  --green:#4A7C59; --blue:#3C5A78; --sel:#FBF1EF;
  --serif:Georgia,"Times New Roman","Songti SC","SimSun",serif;
  --sans:-apple-system,"Segoe UI","Microsoft YaHei","PingFang SC",sans-serif;
}
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{background:var(--bg);color:var(--tx);font-family:var(--sans);font-size:14px;
  -webkit-font-smoothing:antialiased;display:flex;flex-direction:column;overflow:hidden}
button{font-family:inherit;font-size:13px;cursor:pointer;border:1px solid var(--bd);
  background:#fff;color:var(--tx);border-radius:6px;padding:6px 12px;transition:.15s}
button:hover{border-color:var(--tx3);background:#FDFCFB}
button:disabled{opacity:.42;cursor:default}
button.pri{background:var(--red);border-color:var(--red);color:#fff}
button.pri:hover{background:#9A3227;border-color:#9A3227}
button.mini{font-size:11px;padding:2px 8px;border-radius:5px;color:var(--tx2)}
button.mini:hover{color:var(--red);border-color:var(--red);background:#fff}
input,select,textarea{font-family:inherit;font-size:13px;color:var(--tx);
  border:1px solid var(--bd);border-radius:6px;padding:7px 9px;background:#fff;outline:none;width:100%}
input:focus,select:focus,textarea:focus{border-color:var(--red);box-shadow:0 0 0 3px rgba(176,58,46,.08)}
textarea{resize:vertical;line-height:1.7}
svg{stroke-width:1.8;fill:none;stroke:currentColor;stroke-linecap:round;stroke-linejoin:round}
.ic{width:15px;height:15px;flex:none}

/* ── 顶栏 ── */
header{display:flex;align-items:center;gap:14px;padding:0 18px;height:54px;
  background:var(--card);border-bottom:1px solid var(--bd);flex:none}
.brand{display:flex;align-items:center;gap:9px;min-width:0}
.brand h1{font-family:var(--serif);font-size:18px;font-weight:600;margin:0;letter-spacing:.5px}
.brand .dot{width:7px;height:7px;border-radius:50%;background:var(--red);flex:none}
.pkg{font-size:12px;color:var(--tx2);padding-left:12px;border-left:1px solid var(--bd);
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:340px}
.spacer{flex:1}
.rvin{width:110px;padding:5px 8px;font-size:12px}
.hint{font-size:11px;color:var(--tx3)}

/* ── 包切换条（v11 多包） ── */
.pkgbar{display:flex;align-items:center;gap:6px;overflow-x:auto;max-width:46vw;
  padding:3px 4px;border:1px solid var(--bd2);border-radius:7px;background:#FCFBF9}
.pkgchip{display:flex;align-items:center;gap:6px;padding:3px 9px;border-radius:6px;
  font-size:11.5px;cursor:pointer;white-space:nowrap;border:1px solid transparent;
  color:var(--tx2);background:#fff}
.pkgchip:hover{border-color:var(--bd2)}
.pkgchip.on{background:var(--tx);color:#fff;border-color:var(--tx)}
.pkgchip .pc{font-family:var(--serif);font-weight:600}
.pkgchip .pdot{width:7px;height:7px;border-radius:50%;flex:none}
.pkgchip .pd{opacity:.7;font-size:10.5px}
.pkgchip.on .pd{opacity:.85}
.pkgchip .x{margin-left:2px;opacity:.55;font-size:13px;line-height:1}
.pkgchip .x:hover{opacity:1}
.pkgchip.all .pc{font-weight:600}
/* 列表里的包标签 */
.ptag{display:inline-flex;align-items:center;gap:3px;font-size:10px;line-height:1;
  padding:1px 5px;border-radius:3px;color:#fff;flex:none;max-width:120px;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ptag .pdot{width:5px;height:5px;border-radius:50%;background:rgba(255,255,255,.85)}
/* 详情/批量里的包标记 */
.pkgsig{display:inline-flex;align-items:center;gap:5px;font-size:11px;color:var(--tx2);
  margin-left:8px;padding:1px 7px;border-radius:4px;background:#F5F2ED}
.pkgsig .pdot{width:6px;height:6px;border-radius:50%}

/* ── 统计条 ── */
.stats{display:flex;align-items:center;gap:0;background:var(--card);
  border-bottom:1px solid var(--bd);padding:0 18px;height:46px;flex:none;overflow-x:auto}
.st{display:flex;flex-direction:column;justify-content:center;padding:0 20px;
  border-right:1px solid var(--bd2);min-width:78px}
.st:first-child{padding-left:0}
.st b{font-family:var(--serif);font-size:17px;font-weight:600;line-height:1.15}
.st span{font-size:10.5px;color:var(--tx2);letter-spacing:.4px;margin-top:2px}
.st.red b{color:var(--red)} .st.amber b{color:var(--amber)} .st.green b{color:var(--green)}
.bar{flex:1;min-width:20px}
.pbar{height:5px;background:var(--bd2);border-radius:3px;overflow:hidden;width:180px;min-width:120px}
.pbar i{display:block;height:100%;background:var(--red);width:0;transition:width .3s}
.pbar em{display:block;height:100%;background:var(--green)}

/* ── 主体 ── */
main{flex:1;display:flex;min-height:0}
aside{width:352px;flex:none;background:var(--card);border-right:1px solid var(--bd);
  display:flex;flex-direction:column;min-height:0}
.tabs{display:flex;gap:2px;padding:10px 12px 8px;border-bottom:1px solid var(--bd2);flex-wrap:wrap}
.tab{padding:5px 10px;font-size:12px;border-radius:5px;border:1px solid transparent;color:var(--tx2);cursor:pointer}
.tab:hover{background:var(--bd2)}
.tab.on{background:var(--tx);color:#fff}
.tab .n{opacity:.65;font-size:11px;margin-left:3px}
.sbox{padding:8px 12px;border-bottom:1px solid var(--bd2);position:relative}
.sbox .ic{position:absolute;left:21px;top:16px;color:var(--tx3)}
.sbox input{padding-left:30px;background:#FCFBF9}
ul{list-style:none;margin:0;padding:0;overflow-y:auto;flex:1}
li{padding:10px 14px;border-bottom:1px solid var(--bd2);cursor:pointer;display:flex;gap:9px;align-items:flex-start}
li:hover{background:#FCFBF9}
li.on{background:var(--sel);box-shadow:inset 2px 0 0 var(--red)}
li .idx{font-size:10.5px;color:var(--tx3);width:26px;flex:none;padding-top:2px;font-variant-numeric:tabular-nums}
li .bd{min-width:0;flex:1}
li .t{font-size:12.5px;line-height:1.45;color:var(--tx);display:-webkit-box;
  -webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
li .m{display:flex;align-items:center;gap:6px;margin-top:5px;flex-wrap:wrap}
.cls{font-size:11px;font-family:var(--serif);background:#F5F2ED;padding:1px 6px;border-radius:3px;color:var(--tx2)}
/* 单号记录：号片可点=反查；悬停时给一点"能点"的暗示 */
.cls.cn{cursor:pointer}
.cls.cn:hover{background:var(--redbg);color:var(--red)}
/* 多个分类号：行上把每个号做成可点的「选项」，点谁 = 只留谁（其余删掉） */
.clskeep{display:flex;align-items:center;gap:2px;flex:none;flex-wrap:wrap;
  justify-content:flex-end;max-width:46%}   /* 号多时换行，不挤掉题名 */
.clskeep .ck{font-size:11px;font-family:var(--serif);font-weight:600;background:#fff;border:1px solid var(--bd);
  padding:1px 6px;border-radius:3px;color:var(--tx2);cursor:pointer;line-height:1.5}
.clskeep .ck:hover{background:var(--redbg);border-color:var(--red);color:var(--red)}
.clskeep .ck.eco{border-style:dashed}
.clskeep .ckp{display:inline-flex;align-items:center;gap:0}
.clskeep .ckx{flex:none;font-size:9.5px;line-height:1;color:var(--tx3);cursor:pointer;
  padding:2px 1px 3px 1px;margin-left:-1px;user-select:none}
.clskeep .ckx:hover{color:var(--red)}
.clskeep .cp{font-style:normal;font-size:10px;color:var(--tx3)}
.clskeep .kfirst{font-size:10px;color:var(--tx3);margin-left:2px;white-space:nowrap}
.keepbar{display:flex;align-items:center;gap:6px;font-size:11px;color:var(--tx2);flex-wrap:wrap;
  width:100%;margin-top:7px;padding:7px 9px;background:#FBF9F6;border:1px solid var(--bd2);border-radius:6px}
.keepbar button{font-size:11px;padding:2px 7px}
.keepbar .warn{color:var(--amber)}
.keepbar .kbttl{white-space:nowrap}
.keepbar .kbttl b{font-family:var(--serif);font-size:12.5px;color:var(--tx)}
.keepbar .kbgrp{display:flex;align-items:center;gap:5px;white-space:nowrap;
  padding:2px 7px 2px 2px;border-left:1px solid var(--bd2);margin-left:2px}
.keepbar .kbgrp i{font-style:normal;font-size:10.5px;color:var(--tx3);letter-spacing:.5px}
.keepbar .kcb{display:inline-flex;align-items:center;gap:2px;cursor:pointer;font-size:11px;
  padding:1px 4px;border-radius:4px}
.keepbar .kcb:hover{background:var(--redbg)}
.keepbar .kbhint{font-size:10.5px;color:var(--tx3);margin-left:auto;white-space:nowrap}
.keepbar .kbk{color:var(--red);border-color:var(--red)}
.keepbar .kbk:hover:enabled{background:var(--redbg)}
.keepbar .kbd{color:var(--tx2)}
.keepbar .kbd:hover:enabled{background:#F5F2ED;border-color:var(--tx3);color:var(--tx)}
.keepbar button:disabled{opacity:.45;cursor:not-allowed}

/* ── 检索栏（多号页：按号/按文字筛，再整批留删） ── */
.sbar{background:#fff;border:1px solid var(--bd);border-radius:8px;padding:9px 11px;margin-bottom:10px}
.sbar .srow{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.sbar .srow+.srow{margin-top:8px}
.sbar label.smode{display:inline-flex;align-items:center;gap:4px;font-size:11.5px;cursor:pointer;
  padding:2px 8px;border:1px solid var(--bd);border-radius:14px;color:var(--tx2);user-select:none}
.sbar label.smode.on{border-color:var(--red);color:var(--red);background:var(--redbg)}
.sbar label.smode input{width:auto;margin:0}
.sbar .sin{flex:1;min-width:150px;font-size:12.5px;padding:5px 9px}
.sbar .scnt{font-size:11.5px;color:var(--tx2);white-space:nowrap}
.sbar .scnt b{font-family:var(--serif);font-size:14px;color:var(--tx)}
.sbar .sdrop{font-size:11.5px;color:var(--tx3);cursor:pointer;user-select:none;white-space:nowrap}
.sbar .sdrop:hover{color:var(--red)}
/* 按号筛选：每个号一个可勾选的片，勾了就是「这一批要处理的号」 */
.nums{display:flex;flex-wrap:wrap;gap:6px;margin-top:7px}
.numc{display:inline-flex;align-items:center;gap:4px;font-size:11.5px;cursor:pointer;
  border:1px solid var(--bd);border-radius:5px;padding:2px 7px;background:#FCFBF9;
  font-family:var(--serif);user-select:none}
.numc:hover{border-color:var(--red);background:#fff}
.numc.on{border-color:var(--red);background:var(--redbg);color:var(--red)}
.numc input.qnum{width:auto;margin:0;flex:none}
.numc em{font-style:normal;font-family:var(--sans);font-size:10px;color:var(--tx3)}
.numc.on em{color:var(--red)}
.nums .nmore{font-size:11px;color:var(--tx3);align-self:center}
/* 命中高亮（题名/关键词里搜到的字） */
mark{background:var(--amberbg);color:inherit;padding:0 1px;border-radius:2px}
.pill{font-size:10px;padding:1px 5px;border-radius:3px;white-space:nowrap}
.pill.c{background:var(--redbg);color:var(--red)} .pill.k{background:var(--redbg);color:var(--red)}
.pill.r{background:#EEF2F6;color:var(--blue)} .pill.i{background:var(--amberbg);color:var(--amber)}
.pill.s{background:var(--amberbg);color:var(--amber);font-weight:600}

/* ── 批量判 ── */
.modes{display:flex;border-bottom:1px solid var(--bd);flex:none}
.mode{flex:1;text-align:center;padding:9px 0;font-size:12.5px;color:var(--tx2);cursor:pointer;
  border-bottom:2px solid transparent;transition:.15s}
.mode:hover{background:#FCFBF9}
.mode.on{color:var(--tx);border-bottom-color:var(--red);font-weight:600}
.pane{flex:1;display:flex;flex-direction:column;min-height:0}
.pane.hide{display:none!important}
#paneBatch{display:block;overflow-y:auto}
.rsec{padding:9px 14px 4px;font-size:10.5px;color:var(--tx3);letter-spacing:.1em;
  border-bottom:1px solid var(--bd2);background:#FAF8F6}
.scobanner{padding:8px 14px;font-size:12px;color:var(--tx2);background:#F5F2ED;
  border-bottom:1px solid var(--bd2)}
.scobanner b{color:var(--tx);font-family:var(--serif)}
.rule{padding:11px 14px;border-bottom:1px solid var(--bd2);cursor:pointer;display:flex;
  gap:9px;align-items:center}
.rule:hover{background:#FCFBF9}
.rule.on{background:var(--sel);box-shadow:inset 2px 0 0 var(--red)}
.rule .nm{flex:1;font-size:12.5px;line-height:1.4;min-width:0}
.rule .nm em{display:block;font-style:normal;font-size:10.5px;color:var(--tx3);margin-top:2px}
.rule .ct{font-family:var(--serif);font-size:14px;min-width:24px;text-align:right}
.rule .ct.z{color:var(--tx3)}
.tag{font-size:9.5px;padding:1px 5px;border-radius:3px;white-space:nowrap}
.tag.auto{background:var(--redbg);color:var(--red)}
.tag.review{background:#EEF2F6;color:var(--blue)}
.brow{border:1px solid var(--bd);border-radius:7px;padding:11px 13px;margin-bottom:9px;background:#fff}
.brow.on{border-color:var(--red);background:#FDFBFB}
.brow.done{border-color:var(--green);background:#FBFDFB}
.brow.done .tt2{color:var(--tx2)}
.donepill{flex:none;font-size:10px;color:var(--green);border:1px solid var(--green);
  border-radius:3px;padding:0 5px;line-height:16px}
.fixbar .mini{white-space:nowrap}
.fixbar .fxs{color:var(--red);border-color:var(--red)}
.fixbar .fxs:hover{background:var(--redbg)}
.maprow{display:flex;align-items:center;gap:7px;padding:5px 8px;border:1px solid var(--bd2);
  border-radius:5px;margin-bottom:5px;background:#FBF9F6}
.maprow b{font-family:var(--serif);font-size:12.5px}
.maprow span{color:var(--tx3);font-size:11px}
.maprow em{font-style:normal;font-size:11px;color:var(--tx2);flex:1;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.brow .hd{display:flex;gap:9px;align-items:flex-start}
.brow .tt2{font-size:12.5px;line-height:1.45;flex:1;cursor:pointer;display:-webkit-box;
  -webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.brow .chg{margin-top:8px;font-size:11.5px;line-height:1.75;background:#FBF9F6;
  border-radius:5px;padding:7px 10px;font-family:var(--serif);word-break:break-all}
.brow .chg i{font-style:normal;color:var(--tx2);font-family:var(--sans);font-size:10.5px;
  display:inline-block;width:44px}
.brow .chg .a{color:var(--red);text-decoration:line-through;margin-right:6px}
.brow .chg .b{color:var(--green)}
.brow .nt{font-size:11px;color:var(--amber);margin-top:5px}
.ghd{display:flex;align-items:center;gap:10px;margin:16px 0 9px;padding:8px 13px;
  background:#F5F2ED;border-radius:6px;position:sticky;top:0;z-index:2;
  border:1px solid var(--bd)}
.ghd b{font-size:12.5px;font-weight:600;line-height:1.5}
.ghd .gn{font-size:11px;color:var(--tx3);font-family:var(--serif);white-space:nowrap}
.brow .cv{flex:none;width:15px;height:15px;color:var(--tx3);cursor:pointer;margin-top:3px;
  transition:transform .15s;user-select:none}
.brow .cv:hover{color:var(--tx)}
.brow.open .cv{transform:rotate(90deg)}
.brow .exp{display:none;margin-top:9px;border-top:1px dashed var(--bd);padding-top:8px}
.brow.open .exp{display:block}
.brow.open .tt2{-webkit-line-clamp:unset;display:block}   /* 展开时题名给全文，展开区不再重复题名 */
.brow .lab2{font-size:10.5px;color:var(--tx3);letter-spacing:.5px;margin:8px 0 4px;
  display:flex;align-items:baseline;gap:8px}
.brow .lab2 .sub{flex:1;text-align:right;font-size:10px;letter-spacing:0;color:var(--tx3)}
.brow .full{font-family:var(--serif);font-size:12.5px;line-height:1.6;word-break:break-all}
.brow .exp .pre{font-family:var(--serif);font-size:11.5px;color:var(--tx2);
  background:#FBF9F6;border-radius:4px;padding:5px 8px;word-break:break-all}
.brow .meta1{font-size:11.5px;color:var(--tx2);font-family:var(--serif);line-height:1.7}
.brow .meta1 i{font-style:normal;font-family:var(--sans);font-size:10.5px;
  color:var(--tx3);margin-right:3px}

/* ── 关键词竖排列表（单独处理 / 逐条审核共用） ── */
.kwv{border:1px solid var(--bd2);border-radius:6px;background:#FCFBF9;margin-top:3px;overflow:hidden}
.kwv.plain{background:#fff}
.kvr{display:flex;align-items:center;gap:9px;padding:2px 7px;border-bottom:1px solid var(--bd2);
  font-size:12.5px;font-family:var(--serif);line-height:1.45}
.kvr:last-child{border-bottom:0}
.kvr .kn{flex:none;width:18px;text-align:right;font-family:var(--sans);font-size:10px;
  color:var(--tx3);font-variant-numeric:tabular-nums}
.kvr .kt{flex:1;min-width:0;word-break:break-all}
.kvr .kmk{flex:none;font-family:var(--sans);font-size:9.5px;line-height:15px;padding:0 4px;
  color:var(--red);border:1px solid var(--red);border-radius:3px}
.kvr .kmk.g{color:var(--green);border-color:var(--green)}
.kvr.del .kt{color:var(--red);text-decoration:line-through}
.kvr.new .kt{color:var(--green)}
.kvr.ghost{background:#FBFDFB}
.kvr.ghost .kt{color:var(--green)}
.kvr.empty{font-family:var(--sans);font-size:11.5px;color:var(--tx3);padding:6px 9px}
.kvr .kx{flex:none;height:21px;line-height:19px;padding:0 6px;font-size:12px;border-radius:4px;
  border:1px solid transparent;background:none;color:var(--tx3)}
.kvr .kx:hover:not(:disabled){color:var(--red);border-color:var(--red);background:#fff}
.kvr .kx:disabled{opacity:.28;cursor:not-allowed}
/* 行内「插入 / 上移 / 下移」小按钮（v9.7：加减改移都在条目行上完成） */
.kvr .kop{flex:none;display:flex;align-items:center;gap:1px;margin-left:2px}
.kvr .kop button{width:20px;height:20px;line-height:18px;padding:0;font-size:11px;
  border:1px solid transparent;border-radius:4px;background:none;color:var(--tx3);
  font-family:var(--sans);transition:.1s ease}
.kvr .kop button:hover:not(:disabled){color:var(--red);border-color:var(--bd);background:#fff}
.kvr .kop button:disabled{opacity:.22;cursor:not-allowed}
.kvr .kop .kin{font-size:12.5px}
.kvr .kop .kin:hover:not(:disabled){color:var(--green);border-color:var(--green);background:#F0F7F2}
.kvr .knew{border:0;border-radius:0;background:transparent;padding:6px 2px;
  font-size:12.5px;font-family:var(--serif);flex:1;min-width:0}
.kvr .knew:focus{border:0;box-shadow:none}
.kvr.addrow .kn.hot{color:var(--green)}
.kvr .kadd{flex:none;font-size:11px;padding:1px 7px;border-radius:4px;background:none;
  color:var(--green);border-color:var(--green)}
.kvr .kadd:hover{color:var(--green);border-color:var(--green);background:#F0F7F2}
.kvr.addrow{padding:0;background:#fff}
.kvr.addrow input{border:0;border-radius:0;background:transparent;padding:6px 2px;
  font-size:12.5px;font-family:var(--serif);flex:1;min-width:0}
.kvr.addrow input:focus{border:0;box-shadow:none}
.kvr .konly{flex:none;height:21px;line-height:19px;padding:0 7px;font-size:11px;border-radius:4px;
  border:1px solid var(--bd);background:none;color:var(--tx2)}
.kvr .konly:hover{color:var(--red);border-color:var(--red);background:#fff}
/* 不在修订范围的信息：压成一行，占最小高度 */
.minfo{display:flex;flex-wrap:wrap;gap:1px 16px;font-size:12px;color:var(--tx2);
  font-family:var(--serif);line-height:1.5}
.minfo i{font-style:normal;font-family:var(--sans);font-size:10.5px;color:var(--tx3);margin-right:4px}
.fixbar{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:10px;
  padding-top:9px;border-top:1px dashed var(--bd)}
.fixbar .lb{flex:none;font-size:10.5px;color:var(--tx3);letter-spacing:.5px}
.xall{font-size:11.5px;color:var(--tx3);cursor:pointer;user-select:none;margin-left:10px}
.xall:hover{color:var(--tx)}
.bbar{position:sticky;bottom:0;background:#fff;border:1px solid var(--bd);border-radius:8px;
  padding:11px 14px;display:flex;align-items:center;gap:10px;margin-top:14px;
  box-shadow:0 -2px 12px rgba(0,0,0,.05)}

/* ── 详情 ── */
section{flex:1;overflow-y:auto;padding:12px 16px 88px;min-width:0}
.empty{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;
  color:var(--tx3);gap:12px}
.empty h2{font-family:var(--serif);font-size:19px;font-weight:500;color:var(--tx2);margin:0}
.card{background:var(--card);border:1px solid var(--bd);border-radius:8px;padding:11px 14px;margin-bottom:9px}
.card h3{font-family:var(--serif);font-size:13px;font-weight:600;margin:0 0 7px;
  color:var(--tx2);letter-spacing:.6px;display:flex;align-items:center;gap:7px}
.tt{font-family:var(--serif);font-size:15.5px;line-height:1.45;margin:0 0 5px;font-weight:600}

.fld{margin-bottom:0}
.fld:last-child{margin-bottom:0}
.lab{display:flex;align-items:center;gap:8px;margin-bottom:6px}
.lab b{font-size:12px;font-weight:600;letter-spacing:.4px}
.lab .pre{font-size:10.5px;color:var(--tx3);background:#F5F2ED;padding:1px 6px;border-radius:3px}
.lab .pre.warn{color:var(--red);background:var(--redbg);border:1px solid var(--red)}
.read{background:#FBF9F6;border:1px dashed var(--bd);border-radius:6px;padding:7px 10px;
  font-size:12.5px;line-height:1.65;color:var(--tx2);word-break:break-all;font-family:var(--serif);
  max-height:104px;overflow-y:auto}
.diff{font-size:11px;margin-top:5px;color:var(--tx2)}
.diff .a{color:var(--red);text-decoration:line-through;margin-right:6px}
.diff .b{color:var(--green)}
.msg{margin-top:6px;font-size:12px;line-height:1.55;border-radius:6px;padding:6px 10px;display:flex;gap:7px;align-items:flex-start}
.msg .ic{margin-top:2px}
.msg.q{background:var(--redbg);color:#8E2F25} .msg.q .ic{color:var(--red)}
.msg.m{background:var(--amberbg);color:#7A5512}  .msg.m .ic{color:var(--amber)}
.msg.w{background:#F7F6F4;color:var(--tx2)}      .msg.w .ic{color:var(--tx3)}
/* 提示块里的「换用建议号」按钮：一次把现在的号换成建议号、原号删掉 */
.msg .sugrow{margin-top:7px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.msg .sugcls{cursor:pointer;font-family:var(--serif);font-size:11.5px;padding:3px 10px;
  border-radius:5px;border:1px solid #C9A24A;background:#fff;color:#7A5512;transition:.12s ease}
.msg .sugcls:hover{background:#7A5512;border-color:#7A5512;color:#fff}
.msg .sugcls b{font-weight:600}
.msg .sugnote{font-size:11px;color:var(--tx3)}
.fold{font-size:11.5px;color:var(--tx3);cursor:pointer;margin-top:6px;display:inline-flex;align-items:center;gap:5px}
.fold:hover{color:var(--tx2)}
.row2{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.acts{display:flex;gap:9px;align-items:center;margin-top:4px;padding-top:14px;border-top:1px solid var(--bd2)}
.kbd{font-size:10.5px;color:var(--tx3);border:1px solid var(--bd);border-radius:3px;padding:0 4px;background:#FCFBF9}
.chk{display:inline-flex;align-items:center;gap:7px;font-size:12.5px;cursor:pointer;user-select:none}
.chk input{width:auto}

/* ── 整表模式 ── */
.gtool{display:flex;align-items:center;gap:10px;margin-bottom:10px;flex:none}
.gtool input{max-width:260px}
.gtbl{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--bd);flex:1}
.gtbl th{position:sticky;top:0;background:#F5F2ED;font-size:11px;color:var(--tx2);
  font-weight:600;text-align:left;padding:7px 9px;border-bottom:1px solid var(--bd);z-index:1}
.gtbl td{padding:5px 7px;border-bottom:1px solid var(--bd2);font-size:12.5px;vertical-align:middle}
.gtbl tr:hover td{background:#FCFBF9}
.gtbl .gi{color:var(--tx3);font-size:10.5px;font-variant-numeric:tabular-nums;width:38px}
.gtbl .gt{max-width:300px;line-height:1.4}
.gcell{width:100%;padding:4px 7px;font-size:12px;font-family:var(--serif);
  background:#fff;border:1px solid transparent;border-radius:4px}
.gcell:hover{border-color:var(--bd)}
.gcell:focus{border-color:var(--red);outline:none;background:#fff}
.gcell.mod{border-color:var(--amber);background:var(--amberbg)}
.gcell.trad{border-color:var(--blue);background:#F2F6FC}
.gtbl td{position:relative}
.tg{position:absolute;right:9px;top:50%;transform:translateY(-50%);font-size:9.5px;
  color:var(--blue);border:1px solid var(--blue);border-radius:3px;padding:0 3px;pointer-events:none}
.gwrap{display:flex;flex-direction:column;flex:1;min-height:0}
.gtbl th.sortable{cursor:pointer;user-select:none;white-space:nowrap}
.gtbl th.sortable:hover{color:var(--red)}
.gtbl tr.gsep td{background:#F5F2ED;font-size:11px;color:var(--tx2);
  border-bottom:1px solid var(--bd);padding:4px 9px;letter-spacing:.02em}
.gtbl tr.gsep b{color:var(--tx);font-family:var(--serif);font-size:12px}
.kchip{display:inline-flex;align-items:center;gap:7px;font-size:12px;color:var(--red);
  border:1px solid var(--red);border-radius:12px;padding:2px 11px;background:#FDFBFB}
.kchip b{font-weight:normal}
.kwpop{position:fixed;top:110px;right:26px;z-index:150;width:320px;max-height:68vh;
  background:#fff;border:1px solid var(--bd);border-radius:8px;
  box-shadow:0 8px 30px rgba(0,0,0,.12);display:flex;flex-direction:column}
.kwpop .kphead{display:flex;align-items:center;gap:8px;padding:9px 12px;border-bottom:1px solid var(--bd2)}
.kwpop .kphead input{flex:1;max-width:none;padding:5px 9px;font-size:12.5px;
  border:1px solid var(--bd);border-radius:5px;outline:none}
.kwpop .kphead input:focus{border-color:var(--red)}
.kwpop .kpnote{padding:6px 12px;font-size:11px;color:var(--tx3);border-bottom:1px solid var(--bd2)}
.kwpop .kpbody{overflow-y:auto;padding:5px}
.kwi{display:flex;justify-content:space-between;align-items:baseline;gap:10px;
  padding:6px 9px;font-size:12px;border-radius:5px;cursor:pointer;line-height:1.5}
.kwi:hover{background:#FDFBFB;color:var(--red)}
.kwi.on{color:var(--red);font-weight:600;background:#FDFBFB}
.kwi .t{word-break:break-all}
.kwi .n{flex:none;color:var(--tx3);font-variant-numeric:tabular-nums;font-size:11px}
.kwi:hover .n,.kwi.on .n{color:var(--red)}

/* ── 选号弹层 ── */
.clcres{max-height:320px;overflow-y:auto;margin-top:9px}
.clccount{position:sticky;top:0;z-index:1;background:#fff;padding:5px 9px 6px;
  font-size:11px;color:var(--tx3);font-family:var(--sans);border-bottom:1px solid var(--bd)}
.clcres .ci{display:flex;gap:10px;align-items:baseline;padding:7px 9px;
  border:1px solid var(--bd2);border-radius:6px;margin-bottom:6px;cursor:pointer}
.clcres .ci:hover{border-color:var(--red);background:#FDFBFB}
.clcres .ci b{font-family:var(--serif);font-size:13px;min-width:86px}
.clcres .ci span{font-size:12px;color:var(--tx2)}
.clcres .ci.tp{border-color:var(--red);background:#FDF7F6}
.clcres .ci.tp em{display:block;font-style:normal;font-size:10.5px;color:var(--red);
  margin-top:2px}

/* ── 选号 / 反查 tab + 反查面板 ── */
.clctabs{display:flex;align-items:center;gap:6px;border-bottom:1px solid var(--bd);
  padding:0 4px 0;margin-bottom:10px}
.clctab{padding:6px 14px;border:0;background:transparent;font-family:var(--sans);
  font-size:13px;color:var(--tx2);border-bottom:2px solid transparent;
  transition:.15s ease}
.clctab.on{color:var(--red);border-bottom-color:var(--red);font-weight:600}
.clctab:hover{color:var(--red)}
.clchint{flex:1;text-align:right;font-size:11px;color:var(--tx3);font-family:var(--sans)}
.clcsub{font-weight:400;font-size:11.5px;color:var(--tx3);margin-left:6px;font-family:var(--sans)}
.tabpane{padding:2px 4px}
.revhead{display:flex;align-items:center;gap:8px;margin-bottom:9px}
.revno{font-family:var(--serif);font-size:16px;line-height:1;font-weight:700;
  color:var(--red);background:#FCF4F4;padding:6px 10px;border-radius:5px;
  letter-spacing:.5px;min-width:80px;text-align:center}
.revbody{max-height:65vh;overflow-y:auto;padding-right:2px}
.revplaceholder{color:var(--tx3);font-size:12px;padding:14px;
  text-align:center;border:1px dashed var(--bd);border-radius:6px}
.revbox{margin-bottom:11px;border:1px solid var(--bd);border-radius:7px;
  background:#FCFBFA;padding:10px 12px}
.revbox h5{margin:0 0 6px;font-family:var(--serif);font-size:13.5px;font-weight:600;
  color:var(--tx1);display:flex;align-items:center;gap:6px}
.revbox h5 .pill{font-weight:400}
.revname{font-family:var(--serif);font-size:18px;line-height:1.45;font-weight:600;
  color:var(--red);margin:4px 0}
.revpath{font-family:var(--sans);font-size:12px;color:var(--tx2);line-height:1.7}
.revpath .sep{margin:0 4px;color:var(--tx3)}
.revpath .hv{color:var(--tx1)}
.revpath b{font-family:var(--serif);color:var(--tx1);font-weight:600}
.revpath .gone{color:var(--tx3);text-decoration:line-through;text-decoration-color:var(--bd2)}
.revcur{background:#FFF7E6;border-left:3px solid #C9961F;padding:9px 12px;border-radius:4px;
  margin-top:6px}
.revcur .lbl{font-size:10.5px;color:#855113;letter-spacing:.5px;font-weight:600}
.revcur .kw{font-family:var(--serif);font-size:13px;color:var(--tx1);line-height:1.55;
  word-break:break-all;margin-top:3px}
.revcur .ttl{font-family:var(--serif);font-size:12.5px;color:var(--tx2);margin-top:5px}
.revcur em{font-style:normal;color:var(--red);font-size:11px}
.revsample{display:flex;flex-direction:column;gap:1px;margin-top:5px}
.revsample .sr{padding:6px 9px;border-bottom:1px solid var(--bd2);
  display:flex;align-items:baseline;gap:7px;font-size:12px}
.revsample .sr:last-child{border-bottom:0}
.revsample .sr .id{font-family:var(--sans);font-size:10px;color:var(--tx3);
  width:96px;flex:none}
.revsample .sr .ttl{flex:1;font-family:var(--serif);color:var(--tx1);
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.revsample .sr .rv{font-family:var(--sans);font-size:10px;flex:none}
.revsample .sr.unmatched .ttl{opacity:.55}
.revsample .sr.matched{background:#F4F9F5;border-left:3px solid var(--green)}
.revsample .sr .kw{margin-top:3px;flex-basis:100%;font-family:var(--serif);font-size:11.5px;
  color:var(--tx2);line-height:1.55;padding-left:103px}
.revnote{font-size:11.5px;color:var(--tx2);line-height:1.6;margin-top:6px}

/* ── 类号行上的 ⓘ 反查按钮 ── */
.kvr .krev{flex:none;height:19px;line-height:17px;padding:0 6px;font-size:11px;
  border-radius:4px;border:1px solid var(--bd);background:#fff;color:var(--tx2);
  font-family:var(--serif);transition:.12s ease}
.kvr .krev:hover{color:var(--red);border-color:var(--red);background:#FFFEFE}
/* 类号行上的「改」按钮 + 行内编辑框（v11.3：直接改号，不用删了再加） */
.kvr .keditbtn{flex:none;height:19px;line-height:17px;padding:0 6px;font-size:11px;
  border-radius:4px;border:1px solid var(--bd);background:#fff;color:var(--blue);
  font-family:var(--serif);transition:.12s ease}
.kvr .keditbtn:hover{color:#fff;border-color:var(--blue);background:var(--blue)}
.kvr .keditin{flex:1 1 auto;min-width:96px;max-width:240px;height:21px;line-height:19px;
  padding:0 6px;margin:0 2px;font-family:var(--serif);font-size:13px;color:var(--tx);
  border:1px solid var(--blue);border-radius:4px;background:#FFFEFE;
  box-shadow:0 0 0 2px rgba(60,90,120,.12);outline:none}
.kvr .keditok{flex:none;height:21px;line-height:19px;padding:0 8px;font-size:11px;
  border-radius:4px;border:1px solid var(--blue);background:var(--blue);color:#fff;
  font-family:var(--serif);cursor:pointer}
.kvr .keditok:hover{opacity:.9}
/* 类号本体也能点：点这个号 → 反查它在中图法里代表什么（与 ⓘ 同一效果） */
.kvr .kt.cn{cursor:pointer;border-bottom:1px dashed transparent;transition:.12s ease}
.kvr .kt.cn:hover{color:var(--red);border-bottom-color:var(--red)}

/* ── v10.0 紧凑对比：改前原值压成一行 · 状态进标题 · 操作栏钉底 ── */
/* 改前原值一行显示：命中保留=灰、已删=红划掉、分类号可点反查 */
.preln{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;font-size:11.5px;line-height:1.55;
  color:var(--tx2);background:#F7F5F2;border-radius:5px;padding:3px 8px;margin-bottom:4px}
.preln .lb{flex:none;font-size:10px;letter-spacing:.5px;color:var(--tx3);
  border:1px solid var(--bd2);border-radius:3px;padding:0 4px;background:#fff}
.preln .w{font-family:var(--serif);word-break:break-all}
.preln .w.d{color:var(--red);text-decoration:line-through}
.preln .w.cn{cursor:pointer;border-bottom:1px dashed transparent;transition:.12s ease}
.preln .w.cn:hover{color:var(--red);border-bottom-color:var(--red)}
.preln .sep{color:#CFC7BC;font-size:10px}
.preln .none{color:var(--tx3);font-family:var(--sans)}
/* 标题行右侧的状态簇（不占额外高度） */
.hstat{margin-left:auto;display:flex;align-items:center;gap:6px;font-weight:normal;flex:none}
.hstat .same{font-size:10.5px;color:var(--green)}
.hstat .dt{font-size:10.5px;color:var(--red);font-variant-numeric:tabular-nums}
/* 操作栏卡片吸在滚动区底部：不必为了「保存并下一条」滚到底 */
.card.actcard{position:sticky;bottom:-1px;z-index:3;padding:8px 14px;margin-bottom:0;
  box-shadow:0 -3px 14px rgba(43,40,37,.10)}
@media (max-width:1180px){ .hstat .only-wide{display:none} }

/* ── 弹层 ── */
.mask{position:fixed;inset:0;background:rgba(43,40,37,.34);display:none;
  align-items:center;justify-content:center;z-index:50}
.mask.on{display:flex}
.dlg{background:#fff;border-radius:10px;width:min(680px,92vw);max-height:82vh;
  display:flex;flex-direction:column;box-shadow:0 18px 48px rgba(0,0,0,.2)}
.dlg h4{font-family:var(--serif);font-size:15px;margin:0;padding:16px 20px;border-bottom:1px solid var(--bd);font-weight:600}
.dlg .body{padding:14px 20px;overflow-y:auto;flex:1}
.dlg .foot{padding:12px 20px;border-top:1px solid var(--bd);display:flex;justify-content:flex-end;gap:9px}
.frow{display:flex;align-items:center;gap:10px;padding:9px 10px;border:1px solid var(--bd2);
  border-radius:6px;margin-bottom:7px;cursor:pointer}
.frow:hover{border-color:var(--red);background:#FDFBFB}
.frow .nm{flex:1;font-size:13px;font-family:var(--serif)}
.frow .sz{font-size:11px;color:var(--tx3)}
.note{background:var(--amberbg);border:1px solid #EBDFC2;color:#7A5512;
  border-radius:6px;padding:9px 12px;font-size:12px;line-height:1.65;margin-bottom:12px}
.note b{font-weight:600}
.sect{font-size:11px;color:var(--tx3);letter-spacing:.6px;margin:14px 0 7px}
.impfoot{display:flex;align-items:center;gap:10px;margin-top:12px;padding-top:12px;
  border-top:1px solid var(--bd2)}
</style>
</head>
<body>

<header>
  <div class="brand"><span class="dot"></span><h1>审核修订工具</h1><span style="font-size:10px;color:var(--red);border:1px solid var(--red);border-radius:3px;padding:0 4px;margin-left:8px">v__BUILD__</span>
    <span class="pkg" id="pkgbar"></span></div>
  <div class="spacer"></div>
  <span class="hint">审核人</span>
  <input class="rvin" id="rvin" value="安昕">
  <button id="bImport"><svg class="ic" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg> 导入数据包</button>
  <button id="bExport" disabled><svg class="ic" viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg> 导出</button>
  <button id="bDeliver" disabled><svg class="ic" viewBox="0 0 24 24"><rect x="1" y="3" width="15" height="13"/><polygon points="16 8 20 8 23 11 23 16 16 16 16 8"/><circle cx="5.5" cy="18.5" r="2.5"/><circle cx="18.5" cy="18.5" r="2.5"/></svg> 交付包</button>
  <!-- 清屏：一次关掉全部包，界面回到空状态。
       图标故意用「方框打叉」而不是垃圾桶 —— 这个动作不删任何数据，
       只是把屏幕腾空（工作副本、进度、已交付的包都原样留着），
       用垃圾桶会让她不敢点。 -->
  <button id="bClear" disabled title="关闭全部数据包，把界面腾空（不删任何数据）"><svg class="ic" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><line x1="9" y1="9" x2="15" y2="15"/><line x1="15" y1="9" x2="9" y2="15"/></svg> 清屏</button>
</header>

<div class="stats" id="stats"></div>

<main>
  <aside>
    <div class="modes">
      <div class="mode on" data-m="one">逐条审核</div>
      <div class="mode" data-m="grid">整表</div>
      <div class="mode" data-m="batch">批量判</div>
    </div>
    <div class="pane" id="paneOne">
      <div class="tabs" id="tabs"></div>
      <div class="sbox">
        <svg class="ic" viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
        <input id="q" placeholder="搜索 馆藏号 / 题名 / 分类号 / 关键词">
      </div>
      <ul id="list"></ul>
    </div>
    <div class="pane hide" id="paneBatch"><div id="rules"></div></div>
  </aside>
  <section id="detail">
    <div class="empty">
      <svg class="ic" style="width:34px;height:34px;opacity:.4" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
      <h2>先导入数据包</h2>
      <div style="font-size:12px">点右上角「导入数据包」，一次能选多个 .mdb；原始包不会被修改，工具会自动建各自的工作副本</div>
    </div>
  </section>
</main>

<div class="mask" id="maskClc">
  <div class="dlg" style="width:min(680px,94vw)">
    <h4>《中图法》查询<small class="clcsub">号 → 类名 + 包内命中 + 与当前条目关键词比对</small></h4>
    <div class="clctabs">
      <button class="clctab on" data-tab="find">选号</button>
      <button class="clctab" data-tab="rev" title="对不放心精准度的号反查验证">反查</button>
      <span class="clchint">点 ⓘ 立即反查当前焦点号</span>
    </div>
    <div class="body">
      <!-- 选号 tab -->
      <div class="tabpane" id="paneFind">
        <input id="clcQ" placeholder="输入类号前缀（如 TU37）或类名关键词（如 混凝土）" style="width:100%">
        <div class="clcres" id="clcRes"></div>
      </div>
      <!-- 反查 tab -->
      <div class="tabpane" id="paneRev" style="display:none">
        <div class="revhead">
          <span class="revno" id="revNo">—</span>
          <input id="revQ" placeholder="另查一个类号（如 F426.4），回车反查" style="flex:1">
          <button id="revGo">反查</button>
        </div>
        <div class="revbody" id="revBody">
          <div class="revplaceholder">点 ⓘ 或在上方输入类号开始反查</div>
        </div>
      </div>
    </div>
    <div class="foot"><button id="clcClose">关闭</button></div>
  </div>
</div>

<div class="mask" id="mask">
  <div class="dlg">
    <h4>打开数据包</h4>
    <div class="body" id="dlgBody"></div>
    <div class="foot"><button id="dlgClose">取消</button></div>
  </div>
</div>

<script>
const $ = s => document.querySelector(s);
const PAGE_BUILD='__BUILD__';   // 服务端注入「版本 · 构建时刻」，用于自检旧页面
const esc = s => (s||'').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const ICON = {
  check:'<polyline points="20 6 9 17 4 12"/>',
  warn:'<circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>',
  pencil:'<path d="M17 3a2.828 2.828 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5L17 3z"/>',
  edit:'<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>'
};
function ic(n,w){return '<svg class="ic" style="width:'+(w||15)+'px;height:'+(w||15)+'px" viewBox="0 0 24 24">'+ICON[n]+'</svg>';}

/* ── 关键词：解析 / 竖排渲染（全站统一，一行一个词） ── */
const MIN_KW=3, MAX_KW=8;   // 细则 2.3：一般标 3-8 个；3 是硬下限，任何保存都不许低于
function kwArr(v){return (v||'').split(/[;；]/).map(x=>x.trim()).filter(Boolean);}
// 词数徽标：不足 3 个 → 红字警示（她看一眼就知道还要补词）
function kwCntHtml(n,unit){
  const short=n<MIN_KW;
  return '<span class="pre'+(short?' warn':'')+'" title="细则 2.3：关键词一般标 '
    +MIN_KW+'-'+MAX_KW+' 个'+(short?'（不足，请从题名里补）':'')+'">'
    +n+' '+unit+(short?' · 不足 '+MIN_KW+' 个':'')+'</span>';
}
function splitWords(v){return (v||'').split(/[;；,，、]+/).map(x=>x.trim()).filter(Boolean);}

/* ── 行内操作按钮（v9.7）：加减改移都在词条行上完成，不再另开区域 ── */
// ix=第几条(0起) n=总数 min=删除下限 ins=是否给「＋ 在这条下面插入」
function rowOpsHtml(ix,n,min,ins){
  const first=ix<=0, last=ix>=n-1;
  return '<span class="kop">'+
    (ins?'<button type="button" class="kin" data-ix="'+ix+'" title="在这条下面插入一条">＋</button>':'')+
    '<button type="button" class="kup" data-ix="'+ix+'" title="上移一位"'+(first?' disabled':'')+'>↑</button>'+
    '<button type="button" class="kdn" data-ix="'+ix+'" title="下移一位"'+(last?' disabled':'')+'>↓</button>'+
    '</span>';
}
// 「＋」点开后长出来的那一行输入框（at=插到第几位，0 起）
function insRowHtml(at,ph,val){
  return '<div class="kvr addrow"><span class="kn hot">＋</span>'+
    '<input class="knew" data-at="'+at+'" value="'+esc(val||'')+'" placeholder="'+esc(ph||'输入一个词，回车插入')+'"></div>';
}
// ✕：到下限就禁用（少于 3 个词不能删，一眼看得出为什么）
function delBtnHtml(w,cnt,min,what){
  const off=cnt<=min;
  return '<button type="button" class="kx" data-w="'+esc(w)+'"'+(off?' disabled':'')+
    ' title="'+(off?('细则要求至少 '+min+' '+(what||'个')+'，这条不能删'):('从本条删除 '+w))+'">✕</button>';
}
// mark: 集合；命中该集合的词带标记（cls: del=将删 / new=新补）
// min=删除下限 / pd=「＋」插入框状态 {k:插到第几位, v:半截内容} / ins=是否给插入按钮
function kwRowsHtml(words, mark, markTxt, cls, min, pd, ins){
  const lo=(min==null?0:min), tip='输入一个词，回车插入';
  const pk=pd?pd.k:-1, pv=pd?pd.v:'';
  if(!words.length) return (pk===0?insRowHtml(0,tip,pv):'<div class="kvr empty">（关键词为空）</div>');
  return words.map((w,ix)=>{
    const hit=mark&&mark.has(w);
    return '<div class="kvr'+(hit&&cls?' '+cls:'')+'" data-ix="'+ix+'">'+
      '<span class="kn">'+(ix+1)+'</span><span class="kt">'+esc(w)+'</span>'+
      (hit&&markTxt?'<span class="kmk'+(cls==='new'?' g':'')+'">'+esc(markTxt)+'</span>':'')+
      rowOpsHtml(ix,words.length,lo,ins!==false)+delBtnHtml(w,words.length,lo,'个词')+'</div>'+
      (pk===ix+1?insRowHtml(ix+1,tip,pv):'');
  }).join('');
}
/* 把行内按钮绑到「当前数组」上：arrOf() 取 / setArr() 存 / rerender() 重绘
   pendOn(落点, 半截内容)：记下「＋」插入框的状态，重绘后不丢 */
function bindRowOps(scope,arrOf,setArr,rerender,pendOn){
  scope.querySelectorAll('.kup').forEach(b=>b.onclick=ev=>{
    ev.stopPropagation();
    const a=arrOf().slice(), i=+b.dataset.ix; if(i<=0)return;
    const t=a[i-1]; a[i-1]=a[i]; a[i]=t;
    setArr(a); pendOn(-1,''); rerender();
  });
  scope.querySelectorAll('.kdn').forEach(b=>b.onclick=ev=>{
    ev.stopPropagation();
    const a=arrOf().slice(), i=+b.dataset.ix; if(i>=a.length-1)return;
    const t=a[i+1]; a[i+1]=a[i]; a[i]=t;
    setArr(a); pendOn(-1,''); rerender();
  });
  scope.querySelectorAll('.kin').forEach(b=>b.onclick=ev=>{
    ev.stopPropagation();
    pendOn(+b.dataset.ix+1,''); rerender();
    const ni=scope.querySelector('.knew'); if(ni)ni.focus();
  });
  const inp=scope.querySelector('.knew');
  if(!inp)return;
  inp.oninput=()=>pendOn(+inp.dataset.at,inp.value);   // 半截内容留住，重绘不丢
  inp.onkeydown=ev=>{
    if(ev.key==='Escape'){ev.preventDefault();pendOn(-1,'');rerender();return;}
    if(ev.key!=='Enter')return;
    ev.preventDefault();
    const v=inp.value.trim();
    let at=+inp.dataset.at;              // 一次可插多个词：落点要往后挪，所以不能是 const
    if(!v){pendOn(-1,'');rerender();return;}
    const a=arrOf().slice();
    splitWords(v).forEach(w=>{if(!a.includes(w))a.splice(at++,0,w);});
    setArr(a); pendOn(-1,''); rerender();
  };
}

let S={mode:'all',q:'',rows:[],cur:null,sel:-1,d:null,stats:null,opts:{cls_err:[],kw_err:[]},
       scope:'all',packs:[]};
let TABS=[['all','全部'],['strong','重点疑点'],['issue','有提示'],['unreviewed','未审'],
          ['reviewed','已审'],['changed','已改动'],['unchanged','未改动']];
// 每个数据包一个稳定配色（按在 packs 里的顺序取），列表/标签统一
const PKG_COLORS=['#B23A48','#2E6F95','#3C8D5B','#9A6B1F','#6A4C9C','#1F8A8A','#B5651D','#8C5A2B'];
function pkgColor(pkg){const i=Math.max(0,S.packs.findIndex(p=>p.id===pkg));return PKG_COLORS[i%PKG_COLORS.length];}
function curStats(){
  if(S.scope&&S.scope.startsWith('pkg:')){
    const pk=S.packs.find(p=>p.id===S.scope.slice(4));
    if(pk) return pk.stats;
  }
  return S.stats||{};
}

async function api(u,o){const r=await fetch(u,o);return r.json();}
async function post(u,b){return api(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});}

/* ── 统计条 ── */
function drawStats(){
  const s=curStats(); if(!s||!s.total){$('#stats').innerHTML='<div class="bar"></div><span class="hint">尚未导入数据包</span>';return;}
  const pr=s.total?Math.round(100*s.reviewed/s.total):0;
  const pc=s.total?Math.round(100*s.changed/s.total):0;
  const cell=(c,b,t)=>'<div class="st '+c+'"><b>'+b+'</b><span>'+t+'</span></div>';
  $('#stats').innerHTML =
    cell('',s.total,'总记录') +
    cell('green',s.reviewed,'已审') +
    cell('',s.unreviewed,'未审') +
    cell('red',s.cls_changed,'分类号已改') +
    cell('red',s.kw_changed,'关键词已改') +
    cell('red',s.changed,'合计已改') +
    cell('',s.unchanged,'未改动') +
    '<div class="bar"></div>' +
    '<div style="display:flex;flex-direction:column;gap:5px;padding-right:4px">'+
      '<div style="display:flex;align-items:center;gap:8px;font-size:11px;color:var(--tx2)">'+
        '<span style="width:44px">审核进度</span><div class="pbar"><i style="width:'+pr+'%"></i></div><b style="font-family:var(--serif)">'+pr+'%</b></div>'+
      '<div style="display:flex;align-items:center;gap:8px;font-size:11px;color:var(--tx2)">'+
        '<span style="width:44px">改动占比</span><div class="pbar"><em style="width:'+pc+'%"></em></div><b style="font-family:var(--serif)">'+pc+'%</b></div>'+
    '</div>';
}

/* ── 列表 ── */
function drawTabs(){
  const s=S.stats||{};
  const n={all:s.total,strong:s.strong,issue:s.issue,unreviewed:s.unreviewed,
           reviewed:s.reviewed,changed:s.changed,unchanged:s.unchanged};
  $('#tabs').innerHTML=TABS.map(([k,t])=>
    '<div class="tab'+(S.mode===k?' on':'')+'" data-m="'+k+'">'+t+'<span class="n">'+(n[k]??'')+'</span></div>').join('');
  $('#tabs').querySelectorAll('.tab').forEach(e=>e.onclick=async ()=>{
    S.mode=e.dataset.m; S.sel=-1; drawTabs(); await load();
    syncDetailToList();      // 换标签页后右侧跟着走，避免左右对不上
  });
}
/* 右侧详情与左侧列表对齐：详情那条在列表里就高亮它，不在就打开第一条 */
function syncDetailToList(){
  if(MODE!=='one') return;
  if(!S.rows.length){ emptyDetail('没有符合条件的记录','换一个上方的标签页试试'); return; }
  const i=(S.d?S.rows.findIndex(x=>x.id===S.d.id):-1);
  openRow(i>=0?i:0);   // 一律重绘详情：右侧若被空状态清过，切回来才不会留白
}
function drawList(){
  const ul=$('#list');
  if(!S.rows.length){ul.innerHTML='<li style="color:var(--tx3);cursor:default;font-size:12px">没有符合条件的记录</li>';return;}
  ul.innerHTML=S.rows.map((r,i)=>{
    let p='';
    if(r.strong)p+='<span class="pill s">重点</span>';
    if(r.flags.includes('cls_changed'))p+='<span class="pill c">分类号改</span>';
    if(r.flags.includes('kw_changed'))p+='<span class="pill k">关键词改</span>';
    if(r.flags.includes('reviewed'))p+='<span class="pill r">已审</span>';
    else if(r.flags.includes('issue'))p+='<span class="pill i">提示</span>';
    const tag=r.pkg?'<span class="ptag" style="background:'+pkgColor(r.pkg)+'"><span class="pdot"></span>'+esc(r.pkg)+'</span>':'';
    return '<li data-i="'+i+'" class="'+(i===S.sel?'on':'')+'">'+
      '<span class="idx">'+(r.i+1)+'</span><div class="bd"><div class="t">'+esc(r.title||'(无题名)')+'</div>'+
      '<div class="m">'+tag+'<span class="cls">'+esc(r.cls||'—')+'</span>'+p+'</div></div></li>';
  }).join('');
  ul.querySelectorAll('li[data-i]').forEach(e=>e.onclick=()=>openRow(+e.dataset.i));
  const on=ul.querySelector('li.on'); if(on)on.scrollIntoView({block:'nearest'});
}

/* ── 包切换条（v11） ── */
function drawPkgBar(){
  const bar=$('#pkgbar'); if(!bar)return;
  if(!S.packs.length){bar.innerHTML='<span class="hint">尚未导入数据包</span>';return;}
  const chips=[];
  // 全部
  const allOn=(S.scope==='all');
  const tot=S.stats||{};
  chips.push('<span class="pkgchip all'+(allOn?' on':'')+'" data-scope="all">'+
    '<span class="pc">全部</span><span class="pd">'+(tot.total||0)+'</span></span>');
  // 各包
  S.packs.forEach(pk=>{
    const on=(S.scope==='pkg:'+pk.id);
    const c=pkgColor(pk.id);
    const st=pk.stats||{};
    chips.push('<span class="pkgchip'+(on?' on':'')+'" data-scope="pkg:'+esc(pk.id)+'" title="'+esc(pk.id)+'">'+
      '<span class="pdot" style="background:'+c+'"></span>'+
      '<span class="pc">'+esc(pk.id)+'</span>'+
      '<span class="pd">'+st.total+'</span>'+
      '<span class="x" data-close="'+esc(pk.id)+'" title="关闭这个包">×</span></span>');
  });
  bar.innerHTML=chips.join('');
  bar.querySelectorAll('.pkgchip').forEach(e=>e.onclick=()=>{
    if(e.target.dataset.close)return;          // 点 × 不触发切换
    S.scope=e.dataset.scope; S.sel=-1; load();
  });
  bar.querySelectorAll('.x').forEach(x=>x.onclick=ev=>{
    ev.stopPropagation();
    closePack(x.dataset.close);
  });
}
async function closePack(pkg){
  if(!confirm('关闭数据包「'+pkg+'」？\n该包的工作副本会保留在 _审核工作区 里，下次导入可继续。'))return;
  const r=await post('/api/close',{pkg});
  if(!r.ok){flash('关闭失败');return;}
  if(S.scope==='pkg:'+pkg)S.scope='all';
  await refreshState();
  await load();
}
async function refreshState(){
  const st=await api('/api/state');
  if(st.packs)S.packs=st.packs;
}

async function load(){
  const r=await api('/api/list?mode='+S.mode+'&q='+encodeURIComponent(S.q)+'&scope='+encodeURIComponent(S.scope));
  S.rows=r.rows||[]; S.stats=r.stats; S.packs=r.packs||[];
  $('#bExport').disabled=!S.packs.length;
  const bd=$('#bDeliver'); if(bd) bd.disabled=!S.packs.length;
  const bc=$('#bClear'); if(bc) bc.disabled=!S.packs.length;   // 没开包时「清屏」置灰
  drawPkgBar(); drawTabs(); drawList(); drawStats();
}

/* ── 详情 ── */
/* ── 差异表达（v10.0）：不再「改前一块 + 现在一块」上下对照 ──
   改前原值压成一行（删掉的划红线），「与改前一致 / 新增 x 删 y」进标题行右侧 */
function asArr(v){ return Array.isArray(v) ? v : kwArr(v); }   // 兼容「分号串」与「已切好的数组」两种入参
function preInner(pre,cur,click){
  const a=asArr(pre), b=new Set(asArr(cur));
  if(!a.length) return '<span class="lb">改前</span><span class="none">（原值为空）</span>';
  return '<span class="lb" title="标引员原值，只读">改前</span>'+a.map((w,ix)=>
    (ix?'<span class="sep">·</span>':'')+
    '<span class="w'+(b.has(w)?'':' d')+(click?' cn':'')+'"'+
    // ⚠️ 属性到这里要用 '">'+ 收尾（收引号 + 收标签）：
    // 漏了那个引号，浏览器会一路吞掉后面的 DOM（连 <input id=iCls> 都会没），
    // 症状是「某个 id 突然取不到 null」，很难往回找。
    (click?clcAttrs(w,'pre'):'')+'>'+esc(w)+'</span>'
  ).join('');
}
function preLineHtml(pre,cur,click,id){
  return '<div class="preln"'+(id?' id="'+id+'"':'')+'>'+preInner(pre,cur,click)+'</div>';
}
function cmpStat(pre,cur){
  const a=asArr(pre), c=asArr(cur), sa=new Set(a), sc=new Set(c);
  const ad=c.filter(w=>!sa.has(w)), rm=a.filter(w=>!sc.has(w));
  if(!rm.length&&!ad.length) return '<span class="same">与改前一致</span>';
  const t=[];
  if(ad.length) t.push('新增 '+ad.length);
  if(rm.length) t.push('删 '+rm.length);
  return '<span class="dt" title="对比标引员原值：'+t.join(' / ')+'">'+t.join(' · ')+'</span>';
}
function issueHtml(list,key){
  if(!list||!list.length)return '';
  const strong=list.filter(x=>x[0]!=='弱'), weak=list.filter(x=>x[0]==='弱');
  let h='';
  strong.forEach(a=>{
    const lv=a[0], t=a[1], sug=a[2];
    const cls=lv==='强'?'q':'m';
    // 分类号提示若带了目标号 → 长出一键「换用」按钮（点一下才改，不自动）
    let row='';
    if(sug&&sug.length&&key==='cls'){
      row='<div class="sugrow">'+sug.map(n=>
        '<button type="button" class="sugcls" data-sug="'+esc(n)+'" '+
        'title="把现在的号换成 '+esc(n)+'（原来的号会被删除，可撤销）">换用 <b>'+esc(n)+'</b></button>'
      ).join('')+'<span class="sugnote">一键替换，仅建议</span></div>';
    }
    h+='<div class="msg '+cls+'">'+(lv==='强'?ic('warn'):ic('pencil'))+'<div>'+esc(t)+row+'</div></div>';
  });
  if(weak.length){
    h+='<div class="fold" onclick="this.nextElementSibling.style.display=this.nextElementSibling.style.display===\'none\'?\'block\':\'none\'">'+
       ic('warn',13)+'另有 '+weak.length+' 条弱提示（多为术语，仅供参考）· 点击展开</div><div style="display:none">'+
       weak.map(([lv,t])=>'<div class="msg w">'+ic('pencil')+'<div>'+esc(t)+'</div></div>').join('')+'</div>';
  }
  return h;
}
function sel(name,opts,cur){
  return '<select id="'+name+'">'+opts.map(o=>
    '<option value="'+esc(o)+'"'+(o===cur?' selected':'')+'>'+(o||'（无）')+'</option>').join('')+'</select>';
}
function drawDetail(d){
  S.d=d;
  const SEP="\u0001";
  const pkg=d.id.includes(SEP)?d.id.split(SEP)[0]:'';
  const orig=d.id.includes(SEP)?d.id.split(SEP)[1]:d.id;
  const PK={k:-1,v:''}, PC={k:-1,v:''}, PE={k:-1};   // 关键词/分类号「＋」插入框 / 分类号「直接改」编辑态（重开条目即重置）
  const cpre=kwArr(d.cls_pre), cnow=kwArr(d.cls_now);
  const crows=numRowsHtml(cnow,null,null,true,1,PC,true,PE);
  const pksig=pkg?('<span class="pkgsig"><span class="pdot" style="background:'+pkgColor(pkg)+'"></span>'+esc(pkg)+'</span>'):'';
  const minfo=metaLineHtml([['馆藏号',orig],['专业',d.major],['学位',d.degree],
    ['单位',d.org],['作者',d.author],['导师',d.tutor]]);
  const cc=d.flags.includes('cls_changed'), kc=d.flags.includes('kw_changed');
  const pre=kwArr(d.kw_pre), now=kwArr(d.kw_now);
  const drows=kwRowsHtml(now,new Set(now.filter(w=>!pre.includes(w))),'新','new',MIN_KW,PK,true);
  $('#detail').innerHTML=
   '<div class="card"><h3>'+ic('edit')+'文献信息'+pksig+'<span class="sub" style="margin-left:auto;font-size:10px;color:var(--tx3);font-weight:normal">不在修订范围</span></h3>'+
     '<div class="tt">'+esc(d.title||'(无题名)')+'</div>'+minfo+'</div>'+

   '<div class="card"><h3>'+ic('pencil')+'分类号 '+(cc?'<span class="pill c">已改动</span>':'')+
     '<span class="hstat"><span class="pre" id="clsN">'+cnow.length+' 个号</span>'+
       (d.cls_by?'<span class="pre">'+esc(d.cls_by)+'</span>':'')+
       '<span id="clsStat">'+cmpStat(d.cls_pre,d.cls_now)+'</span>'+
       '<span class="pre only-wide" title="点号本体或 ⓘ → 反查它在中图法里代表什么">点号反查</span>'+
       '<button id="bClc" class="mini" title="从《中图法》检索选号">选号</button></span></h3>'+
     '<div class="fld"><div class="preln" id="clsPre">'+preInner(cpre,cnow,true)+'</div>'+
       '<input type="hidden" id="iCls" value="'+esc(d.cls_now)+'">'+
       '<div class="kwv"><div id="clist">'+crows+'</div></div></div>'+
     '<div id="clsIss">'+issueHtml(d.issue.cls,'cls')+'</div></div>'+

   '<div class="card"><h3>'+ic('pencil')+'关键词 '+(kc?'<span class="pill k">已改动</span>':'')+
     '<span class="hstat"><span id="kwN">'+kwCntHtml(now.length,'个词')+'</span>'+
       (d.kw_by?'<span class="pre">'+esc(d.kw_by)+'</span>':'')+
       '<span id="kwStat">'+cmpStat(d.kw_pre,d.kw_now)+'</span>'+
       '<button id="bT2s" class="mini" title="关键词整串繁体转简体（不替换地區習慣用詞，如 軟體/程式 不动）">繁转简</button></span></h3>'+
     '<div class="fld"><div class="preln" id="kwPre">'+preInner(pre,now,false)+'</div>'+
       '<input type="hidden" id="iKw" value="'+esc(d.kw_now)+'">'+
       '<div class="kwv"><div id="dlist">'+drows+'</div></div></div>'+
     issueHtml(d.issue.kw)+'</div>'+

   (d.abstract?'<div class="card"><h3>'+ic('edit')+'摘要'+
      '<span class="hstat"><button class="mini" id="bAb" title="摘要只作判断参考，不参与修订">展开全文</button></span></h3>'+
      '<div class="read" id="abBox">'+esc(d.abstract)+'</div></div>':'')+

   '<div class="card actcard"><div class="acts">'+
     '<button class="pri" id="bSave">'+ic('check')+' 保存并下一条</button>'+
     '<button id="bSaveStay">仅保存</button>'+
     '<button id="bRevert" '+(cc||kc?'':'disabled')+'>撤销本条改动</button>'+
     '<div class="spacer" style="flex:1"></div>'+
     '<label class="chk"><input type="checkbox" id="iRev"'+(d.review?' checked':'')+'> 标记为已审</label>'+
     '<span class="hint"><span class="kbd">J</span>/<span class="kbd">K</span> 切换 · <span class="kbd">Enter</span> 保存并下一条</span>'+
   '</div></div>';

  /* 关键词：加减改移都在条目行上（＋ 就地插入 / ↑↓ 调序 / ✕ 删除；少于 3 个不能删） */
  const renderKwNow=()=>{
    const ps=kwArr($('#iKw').value), pset=new Set(kwArr(S.d.kw_pre));
    $('#kwN').innerHTML=kwCntHtml(ps.length,'个词');
    if(!ps.length&&PK.k<0)PK.k=0;      // 一个词都没有 → 直接把插入框亮出来
    const box=$('#dlist');
    box.innerHTML=kwRowsHtml(ps,new Set(ps.filter(w=>!pset.has(w))),'新','new',MIN_KW,PK,true);
    box.querySelectorAll('.kx').forEach(b=>b.onclick=()=>{
      if(b.disabled)return;
      $('#iKw').value=kwArr($('#iKw').value).filter(x=>x!==b.dataset.w).join('；');
      PK.k=-1; PK.v=''; renderKwNow();
    });
    bindRowOps(box,()=>kwArr($('#iKw').value),
                    a=>{$('#iKw').value=a.join('；');},
                    renderKwNow,
                    (k,v)=>{PK.k=k;PK.v=v;});
    $('#kwPre').innerHTML=preInner(S.d.kw_pre,$('#iKw').value,false);
    $('#kwStat').innerHTML=cmpStat(S.d.kw_pre,$('#iKw').value);
  };
  $('#iKw').addEventListener('input',renderKwNow);
  /* 分类号：同一套行内操作 + 反查 ⓘ / 只留它 / 直接改 / 选号；至少留一个号 */
  const renderClsNow=()=>{
    const ps=kwArr($('#iCls').value), pset=new Set(kwArr(S.d.cls_pre));
    $('#clsN').textContent=ps.length+' 个号';
    if(!ps.length&&PC.k<0)PC.k=0;
    const box=$('#clist');
    box.innerHTML=numRowsHtml(ps,new Set(ps.filter(x=>!pset.has(x))),'新',true,1,PC,true,PE);
    box.querySelectorAll('.kx').forEach(b=>b.onclick=()=>{
      if(b.disabled)return;
      $('#iCls').value=kwArr($('#iCls').value).filter(x=>x!==b.dataset.w).join('；');
      PC.k=-1; PC.v=''; renderClsNow();
    });
    box.querySelectorAll('.konly').forEach(b=>b.onclick=()=>{
      $('#iCls').value=kwArr($('#iCls').value)[+b.dataset.ix]||'';
      PC.k=-1; PC.v=''; renderClsNow();
    });
    bindRowOps(box,()=>kwArr($('#iCls').value),
                    a=>{$('#iCls').value=a.join('；');},
                    renderClsNow,
                    (k,v)=>{PC.k=k;PC.v=v;});
    // 直接改号：点「改」→ 本行变输入框；回车/失焦提交，Esc 或留空还原（不删）
    box.querySelectorAll('.keditbtn').forEach(b=>b.onclick=()=>{
      PE.k=+b.dataset.ix; renderClsNow();
    });
    const ip=box.querySelector('.keditin');
    if(ip){
      const k=PE.k;                       // 当前编辑位（renderClsNow 不会改 PE.k）
      let done=false;
      const finish=()=>{
        if(done) return; done=true;
        const arr=kwArr($('#iCls').value);
        const parts=kwArr(ip.value);
        PE.k=-1;
        if(!parts.length){ renderClsNow(); return; }   // 留空=还原本号
        arr.splice(k, 1, ...parts);                    // 这一位替换为新值（可一次填多个号）
        $('#iCls').value=arr.join('；');
        renderClsNow();
      };
      ip.focus(); ip.select();
      ip.addEventListener('keydown',e=>{
        if(e.key==='Enter'){ e.preventDefault(); finish(); }
        else if(e.key==='Escape'){ e.preventDefault(); PE.k=-1; renderClsNow(); }
      });
      ip.addEventListener('blur',finish);
      ip.addEventListener('click',e=>e.stopPropagation());
    }
    $('#clsPre').innerHTML=preInner(S.d.cls_pre,$('#iCls').value,true);
    $('#clsStat').innerHTML=cmpStat(S.d.cls_pre,$('#iCls').value);
    // 新增/改过的号也要能悬停看到类目名（这里会重建 DOM，旧的号片已经不在了）
    prefetchClcNames();
  };
  $('#bClc').onclick=()=>openClc(n=>{
    const ws=kwArr($('#iCls').value);
    if(!ws.includes(n))ws.push(n);
    $('#iCls').value=ws.join('；');
    renderClsNow(); flash('已加入 '+n+'（记得保存）');
  });
  $('#bSave').onclick=()=>save(true);
  $('#bSaveStay').onclick=()=>save(false);
  $('#bRevert').onclick=revert;
  $('#bT2s').onclick=async ()=>{
    const v=$('#iKw').value;
    const r=await api('/api/t2s?text='+encodeURIComponent(v));
    if(!r.changed){ alert('这串关键词里没有检测到繁体字，无需转换。'); return; }
    $('#iKw').value=r.text;
    $('#iKw').dispatchEvent(new Event('input'));
  };
  renderClsNow(); renderKwNow();      // 首屏也要挂上 ✕ / 只留它（否则要先编辑一次才生效）

  /* 「换用建议号」：一次把现在的号换成提示里给的号（原号删除），再按新值刷新提示区 */
  const bindSug=()=>{
    document.querySelectorAll('#clsIss .sugcls').forEach(b=>{
      b.onclick=async ()=>{
        const n=b.dataset.sug, old=kwArr($('#iCls').value);
        if(old.length===1&&old[0]===n){ flash('现在就是 '+n+' 了'); return; }
        $('#iCls').value=n;                 // 换用建议号，原号一并删除
        PC.k=-1; PC.v='';
        renderClsNow();
        try{
          const r=await api('/api/clshint?cls='+encodeURIComponent($('#iCls').value));
          $('#clsIss').innerHTML=issueHtml(r.issue||[],'cls');
        }catch(e){ $('#clsIss').innerHTML=''; }
        bindSug();
        flash('已换用 '+n+'（原 '+old.join('、')+' 已删 · 记得保存）');
      };
    });
  };
  bindSug();
}

/* ── 《中图法》选号 ── */
let CLC_PICK=null;                       // 选中后回填的回调（分类号列表 / 条目详情都走它）
function openClc(cb){
  CLC_PICK=cb||null;
  $('#maskClc').classList.add('on');
  $('#clcQ').value='';
  $('#clcRes').innerHTML='<div style="color:var(--tx3);font-size:12px;padding:6px">输入类号前缀或类名关键词开始检索</div>';
  $('#clcQ').focus();
}
let CLC_SEQ=0;                           // 防竞态：快速输入时只认最后一次请求
$('#clcQ').addEventListener('input',async e=>{
  const q=e.target.value.trim();
  const seq=++CLC_SEQ;
  if(!q){$('#clcRes').innerHTML='';return;}
  const r=await api('/api/clc?q='+encodeURIComponent(q));
  if(seq!==CLC_SEQ) return;
  const items=r.items||[];
  const total=(typeof r.total==='number')?r.total:items.length;
  if(!items.length){
    $('#clcRes').innerHTML='<div style="color:var(--tx3);font-size:12px;padding:6px">没有匹配的类目</div>';
    return;
  }
  const head='<div class="clccount">命中 '+total+' 条'+
    (total>items.length
      ? '，仅显示前 '+items.length+' 条 · 输入更精确的词（如“肺肿瘤”）可缩小范围'
      : '')+'</div>';
  $('#clcRes').innerHTML=head+items.map(x=>
    '<div class="ci'+(x.topic?' tp':'')+'" data-n="'+esc(x.num)+'">'+
      '<b>'+esc(x.num)+'</b><span>'+esc(x.name)+
      (x.topic?'<em>细则：'+esc(x.why)+'</em>':'')+'</span></div>').join('');
  $('#clcRes').querySelectorAll('.ci').forEach(c=>c.onclick=()=>{
    const n=c.dataset.n;
    $('#maskClc').classList.remove('on');
    if(CLC_PICK) CLC_PICK(n); else flash('已选 '+n);
  });
});
$('#clcClose').onclick=()=>$('#maskClc').classList.remove('on');

/* ── 反查：号 → 类名 + 包内命中 + 当前条目比对 ── */
function switchClcTab(name){
  document.querySelectorAll('#maskClc .clctab').forEach(b=>b.classList.toggle('on',b.dataset.tab===name));
  document.querySelectorAll('#maskClc .tabpane').forEach(p=>p.style.display='none');
  $('#pane'+name[0].toUpperCase()+name.slice(1)).style.display='';
  if(name!=='rev') return;
  $('#revQ').focus();   // 进入反查 tab 时把光标放进输入框
}
document.querySelectorAll('#maskClc .clctab').forEach(b=>b.onclick=()=>switchClcTab(b.dataset.tab));

function revHtml(info){
  if(!info.ok){
    return '<div class="revplaceholder" style="color:var(--red)">反查失败：'+esc(info.msg||'')+'</div>';
  }
  if(!info.pkg_has){
    return '<div class="revbox"><h5>类号 '+esc(info.no)+'</h5>'+
      '<div class="revname">'+esc(info.name||'（表里查无此号）')+'</div>'+
      '<div class="revnote">请先打开一个数据包，再反查能看包内命中与当前条目比对。</div></div>';
  }
  const cur=info.this_row;
  const recs=info.hit_sample, total=info.hit_total;
  const curId=cur?cur.id:'';
  let s='';
  // 1. 类号 + 类名
  s+='<div class="revbox"><h5>类号 / 类名 <span class="pill r">'+(info.direct?'表里有完整名字':'仅查父级回溯到名字')+'</span></h5>'+
    '<div class="revname">'+esc(info.name||'（逐级回溯都未命中名字）')+'</div>';
  // 2. 父级路径
  if(info.path&&info.path.length){
    s+='<div class="revpath">'+(info.path.slice().reverse().map((p,ix,arr)=>{
      if(p.is_self){
        return '<span class="gone" title="表里没这个号的完整名字，已向上回溯">'+esc(p.num)+(p.name?'（'+esc(p.name)+'）':'')+'</span>';
      }
      return '<span class="hv"><b>'+esc(p.num)+'</b>'+(p.name?' '+esc(p.name):'')+'</span>';
    }).reduce((a,b,ix)=>a+'<span class="sep">→</span>'+b,''))+'</div>';
  }
  s+='</div>';
  // 3. 当前条目比对（关键词 + 题名）—— 反查的核心
  if(cur){
    s+='<div class="revcur"><div class="lbl">当前条目 '+esc(curId)+' · 关键词（请与上面「'+esc(info.name||info.no)+'」比对）</div>'+
      '<div class="kw">'+esc(cur.kw_now||'（未填关键词）').replace(/[;；]\s*/g, ' · ')+'</div>'+
      (cur.title?'<div class="ttl">题名：'+esc(cur.title)+'</div>':'')+
      '<em>如果关键词里没有出现这条路名的关键词 → 这个号可能不对。</em></div>';
  }else{
    s+='<div class="revnote" style="padding:6px 10px;background:#FAFAFA;border-radius:5px;color:var(--tx3)">当前未选中条目，无法比对关键词 —— 仍在批量展开里逐条反查时请打开对应的条目。</div>';
  }
  // 4. 包内命中统计 + 样例
  s+='<div class="revbox"><h5>当前包命中统计 <span class="pill r">共 '+total+' 条</span> <small style="font-weight:400;font-size:11px;color:var(--tx3)">（cls_now 含此号或其下级号，已拆分多号比对）</small></h5>';
  if(!total){
    s+='<div class="revnote">当前包里没有条目用这个号。</div>';
  }else{
    s+='<div class="revsample">';
    recs.forEach(r=>{
      const matched=r.id===curId;
      s+='<div class="sr '+(matched?'matched':'')+'">'+
        '<span class="id">'+esc(r.id)+'</span>'+
        '<span class="ttl" title="'+esc(r.title)+'">'+esc(r.title)+'</span>'+
        '<span class="rv '+(r.reviewed?'done':'todo')+'">'+(r.reviewed?'已审':'未审')+'</span>'+
        '<div class="kw">关键词：'+esc((r.kw_now||'').replace(/[;；]\s*/g,' · '))+'</div>'+
      '</div>';
    });
    if(total>recs.length) s+='<div class="revnote">仅显示前 '+recs.length+' 条，另有 '+(total-recs.length)+' 条未列出</div>';
    s+='</div>';
  }
  s+='</div>';
  return s;
}
async function openRev(num, rid){
  if(!num) return;
  num=(''+num).trim().toUpperCase();
  if(!num) return;
  if(rid===undefined||rid===null) rid=curRidOf(null);   // 没显式给就猜一个
  switchClcTab('rev');
  $('#maskClc').classList.add('on');
  $('#revNo').textContent=num;
  $('#revBody').innerHTML='<div class="revplaceholder">反查中…</div>';
  const r=await api('/api/clc_info?no='+encodeURIComponent(num)+'&rid='+encodeURIComponent(rid||''));
  $('#revBody').innerHTML=revHtml(r);
}
// 判断"当前是哪条"：逐条审核详情 → S.d；批量判展开某条 → 该条的 id
function curRidOf(el){
  if(el){
    const z=el.closest('[id^="clszone"]');
    if(z){
      const i=+z.id.replace('clszone','');
      if(B.rows[i]) return B.rows[i].id;
    }
    const b=el.closest('.brow[data-rid]');
    if(b) return b.dataset.rid;
  }
  return (S&&S.d&&S.d.id)||'';
}
// ⓘ 全局事件委托：点 ⓘ / 类号本体（.kt.cn）/ 「改前」行里的号（.preln .w.cn）都触发反查
document.addEventListener('click',e=>{
  const b=e.target.closest('.krev, .kt.cn, .preln .w.cn');
  if(!b||!b.dataset.no) return;
  e.preventDefault(); e.stopPropagation();
  openRev(b.dataset.no, curRidOf(b));
});
// 批量页号片悬停 → 补类目名（委托在 document 上，重绘多少次都不会掉绑定）
document.addEventListener('mouseover',e=>{ clcHover(e); });

// 反查 tab 的"另查一个号"输入框：回车或点按钮都反查
$('#revQ').addEventListener('keydown',e=>{
  if(e.key!=='Enter') return;
  e.preventDefault();
  openRev(e.target.value);
});
$('#revGo').onclick=()=>openRev($('#revQ').value);
$('#revQ').addEventListener('input',e=>{
  // 只在用户开始输入时把顶部 revNo 也跟着更新（不调 API，等他回车）
  e.target.value=e.target.value.trim().toUpperCase();
});

async function openRow(i){
  S.sel=i;
  document.querySelectorAll('#list li').forEach(e=>e.classList.remove('on'));
  const li=document.querySelector('#list li[data-i="'+i+'"]');
  if(li){li.classList.add('on');li.scrollIntoView({block:'nearest'});}
  const d=await api('/api/row?id='+encodeURIComponent(S.rows[i].id));
  if(d&&d.id)drawDetail(d);
}

async function save(next){
  const d=S.d; if(!d)return;
  if(!kwArr($('#iCls').value).length){ flash('分类号不能为空，至少留一个号'); return; }
  const kn=kwArr($('#iKw').value).length;
  if(kn<MIN_KW){ flash('关键词至少 '+MIN_KW+' 个（细则 2.3：'+MIN_KW+'-'+MAX_KW+' 个），当前 '+kn+' 个 —— 请从题名里补词'); return; }
  const preIdx=S.rows.findIndex(x=>x.id===d.id);   // 保存前在当前列表的位置
  const r=await post('/api/save',{id:d.id,cls:$('#iCls').value,kw:$('#iKw').value,
    reviewed:$('#iRev').checked,reviewer:$('#rvin').value});
  if(!r.ok){alert('保存失败：'+r.msg);return;}
  S.stats=r.stats; drawStats(); drawTabs();
  const keep=S.mode, qi=S.q;
  await load(); S.mode=keep;
  const idx=S.rows.findIndex(x=>x.id===d.id);
  if(next){
    // 下一条 = 保存后列表里的"原来那条的后面"。
    // 该条若因勾了已审/已改动从当前标签页消失（idx=-1），原位置 preIdx 上
    // 现在站的正是原来的下一条（后面的条前移了一位），不能跳回列表开头。
    let nx;
    if(idx>=0) nx=idx+1;
    else nx=(preIdx>=0?preIdx:0);
    if(S.rows.length&&nx<S.rows.length){ openRow(nx); flash('已保存 · 下一条 '+(nx+1)+'/'+S.rows.length); }
    else {S.sel=-1;drawList();flash('已保存 · 已到列表末尾');}
  }else{
    if(idx>=0){S.sel=idx;drawList();openRow(idx);flash('已保存');}
    else {syncDetailToList();flash('已保存（该条已从当前标签页移出）');}
  }
}
async function revert(){
  if(!confirm('撤销本条改动？分类号与关键词将还原为改前值。'))return;
  const r=await post('/api/revert',{id:S.d.id});
  if(!r.ok){alert('撤销失败：'+r.msg);return;}
  await load(); const i=S.rows.findIndex(x=>x.id===S.d.id); if(i>=0)openRow(i);
}
function flash(t){
  let e=$('#flash');
  if(!e){e=document.createElement('div');e.id='flash';
    e.style.cssText='position:fixed;bottom:22px;left:50%;transform:translateX(-50%);background:#2B2825;color:#fff;padding:9px 18px;border-radius:6px;font-size:12.5px;z-index:99';
    document.body.appendChild(e);}
  e.textContent=t;e.style.display='block';clearTimeout(e._t);e._t=setTimeout(()=>e.style.display='none',1600);
}

/* ── 批量判 ── */
let MODE='one';
let B={rule:null,rows:[],sel:new Set(),lastBatch:null,lastBatchIds:[],meta:[],open:new Set(),fixed:new Set(),ed:{},pend:{},
  q:'',                    // 检索关键词（题名 / 分类号 / 关键词 里找子串）
  qmode:'text',            // 'text' 普通检索 | 'num' 按分类号筛选
  qnums:new Set(),         // 按号筛选时，选中的号（等号匹配，非子串）
  qnumsAll:false,          // 按号筛选：「全选号」开关
  clcN:new Map()};           // 号 → 类目名（悬停提示用）。先取一次缓存住，
                             // 不然鼠标一掠上去要等接口回来，提示会空一下

/* 嗅探本页出现的所有分类号，一次性取回类目名（号 → 名）。
   悬停提示是"掠过就看"的交互，不能每次 hover 都等网络；所以 drawBatch 后预取。
   取不到的号（表里没有）不缓存，下次换个批次还能再试。 */
let _clcBusy=null;
/* 收集本页要解释的号：**直接扫 DOM 上所有带 data-no 的元素**，而不是再从 B.rows 里拆一遍。
   这样无论以后在哪个页面（多号页、明细页、改前对照行）多画一种号片，
   都不用回头记得「这里也得补一次预取」；号片自己带 data-no 就等于登记过了。 */
function clcNumbersOnPage(){
  const all=new Set();
  document.querySelectorAll('[data-no]').forEach(b=>{
    const w=(b.dataset&&b.dataset.no)||'';
    if(w) all.add(w);
  });
  return all;
}
async function prefetchClcNames(){
  const need=[...clcNumbersOnPage()].filter(w=>!B.clcN.has(w));
  if(!need.length) return;
  if(_clcBusy) return _clcBusy;                  // 同时只跑一个，防抖
  _clcBusy=(async()=>{
    try{
      const r=await api('/api/clc_names?nos='+encodeURIComponent(need.join('\u0001')));
      let got=false;
      (r.items||[]).forEach(x=>{ if(x.name){ B.clcN.set(x.no,x.name); got=true; } });
      // ⚠️ 拿到名字后必须回头刷新**页面已渲染**的号片 title：
      // 首屏是"先渲染、后拿到名字"，不回头刷就永远是「中图法表里未收此号」。
      if(got) refreshClcTitles();
    }catch(e){}
    _clcBusy=null;
  })();
  return _clcBusy;
}

/* 把本页所有号片的 title 按最新缓存重算一遍（不动 DOM 结构、不重绘列表）。 */
function refreshClcTitles(){
  document.querySelectorAll('[data-no][data-role]').forEach(b=>{
    const role=b.dataset.role;
    b.title=clcTip(b.dataset.no, ROLE_TIP[role]||'');
  });
}
/* 号片悬停提示：号 + 对应类目名。表里查不到就明说，不编。 */
const ROLE_TIP={chip:'点它 = 只留这个号', x:'点它 = 只删这个号，其余保留',
                multi:'点它 = 反查这个号', single:'点它 = 反查这个号',
                kvr:'点它 = 反查，跟关键词比对', rev:'点它 = 反查，跟关键词比对',
                pre:'改前原值，点它 = 反查这个号'};
function clcTip(w,extra){
  const nm=B.clcN.get(w);
  return w+(nm?('　→　'+nm):'　→　（中图法表里未收此号）')+(extra?('　·　'+extra):'');
}
/* 号片的三个属性一把梭 ← 集中在这里拼，别在各处手拼 title="…"：
   手拼最容易漏掉收尾的那个引号，而浏览器碰到未闭合的属性会**静默吞掉后面一大段 DOM**
   （2026-09-17 就这么丢过整个 <input id=iCls> 和号列表，症状是 id 取不到变 null）。 */
function clcAttrs(w,role,extra){
  return ' data-no="'+esc(w)+'" data-role="'+esc(role)+'" title="'+
         esc(clcTip(w,extra===undefined?(ROLE_TIP[role]||''):extra))+'"';
}

function setMode(m){
  MODE=m;
  document.querySelectorAll('.mode').forEach(e=>e.classList.toggle('on',e.dataset.m===m));
  $('#paneOne').classList.toggle('hide', m!=='one');
  $('#paneBatch').classList.toggle('hide', m!=='batch');
  if(m==='batch'){
    loadRules();
    if(B.rule) openRule(B.rule);        // 重新拉命中行：逐条模式里可能刚改过
    else emptyDetail('从左侧选一条规则','命中条目会列在这里，勾选后批量执行；某条特殊可展开单独处理');
  }
  else if(m==='grid'){ drawGrid(); }
  else { // 逐条审核：左侧列表、右侧详情都要回到逐条状态（右侧不残留批量面板）
    (async()=>{
      await load();                       // 重新拉列表与统计，批量刚改过的会体现
      if(S.rows.length) openRow(S.sel>=0&&S.rows[S.sel]?S.sel:0);
      else emptyDetail('没有符合条件的记录','换一个上方的标签页试试');
    })();
  }
}
function emptyDetail(t,d){
  $('#detail').innerHTML='<div class="empty">'+
    '<svg class="ic" style="width:34px;height:34px;opacity:.4" viewBox="0 0 24 24">'+ICON.check+'</svg>'+
    '<h2>'+esc(t)+'</h2>'+(d?'<div style="font-size:12px">'+esc(d)+'</div>':'')+'</div>';
}
document.querySelectorAll('.mode').forEach(e=>e.onclick=()=>setMode(e.dataset.m));

/* ── 整表模式 ── */
let G={q:'',rows:[],all:[],sort:'',kwf:''};   // sort:'cls'=按分类号排序  kwf=关键词筛选值
const kwTokens=s=>(s||'').split(/[;；]/).map(x=>x.trim()).filter(Boolean);
function closeKwPop(){const p=$('#kwpop');if(p)p.remove();}
function toggleKwPop(){const p=$('#kwpop');if(p){p.remove();return;}buildKwPop();}
function buildKwPop(){
  closeKwPop();
  const m={};
  G.all.forEach(x=>kwTokens(x.kw).forEach(w=>{m[w]=(m[w]||0)+1;}));
  const arr=Object.keys(m).sort((a,b)=>m[b]-m[a]||a.localeCompare(b,'zh'));
  if(!arr.length){flash('还没有可筛选的关键词');return;}
  const d=document.createElement('div');d.id='kwpop';d.className='kwpop';
  d.innerHTML='<div class="kphead"><input id="kwq" placeholder="搜关键词…">'+
    '<span style="color:var(--tx3);font-size:11px;flex:none">'+arr.length+' 个词</span>'+
    '<b id="kwpc" title="关闭" style="cursor:pointer;color:var(--tx3);font-weight:normal">×</b></div>'+
    '<div class="kpnote">按条数从多到少；点一个词，列表只显示含它的记录</div>'+
    '<div class="kpbody" id="kwlb"></div>';
  document.body.appendChild(d);
  const drawList=q=>{
    const f=arr.filter(w=>!q||w.toLowerCase().includes(q.toLowerCase()));
    $('#kwlb').innerHTML=f.slice(0,400).map(w=>
      '<div class="kwi'+(G.kwf===w?' on':'')+'" data-w="'+esc(w)+'"><span class="t">'+esc(w)+'</span><span class="n">'+m[w]+' 条</span></div>').join('')+
      (f.length>400?'<div style="padding:8px;color:var(--tx3);font-size:11px">还有 '+(f.length-400)+' 个词，请继续输入缩小范围</div>':'')+
      (!f.length?'<div style="padding:12px;color:var(--tx3);font-size:12px">没有匹配的词</div>':'');
    $('#kwlb').querySelectorAll('.kwi').forEach(el=>el.onclick=()=>{
      G.kwf=(G.kwf===el.dataset.w?'':el.dataset.w);
      closeKwPop();drawGrid();
    });
  };
  drawList('');
  $('#kwq').addEventListener('input',e=>drawList(e.target.value.trim()));
  $('#kwpc').onclick=closeKwPop;
  $('#kwq').focus();
  setTimeout(()=>{                                   // 点弹层外面自动关闭
    const h=ev=>{const p=$('#kwpop');
      if(!p){document.removeEventListener('click',h);return;}
      if(!p.contains(ev.target)){p.remove();document.removeEventListener('click',h);}};
    document.addEventListener('click',h);
  },0);
}

async function drawGrid(){
  const r=await api('/api/list?mode=all&q='+encodeURIComponent(G.q||''));
  if(!S.stats&&r.stats){S.stats=r.stats;drawStats();drawTabs();}
  G.all=r.rows||[];                                   // 全部行（关键词弹层据此计数）
  let rows=G.all.slice();
  if(G.kwf) rows=rows.filter(x=>kwTokens(x.kw).includes(G.kwf));
  if(G.sort==='cls')
    rows.sort((a,b)=>{
      const ca=(a.cls||'').trim(), cb=(b.cls||'').trim();
      return ((ca?0:1)-(cb?0:1))||ca.localeCompare(cb,'zh',{numeric:true});
    });
  G.rows=rows;
  const cnt={};                                       // 排序后分组计数用
  rows.forEach(x=>{const c=(x.cls||'').trim();cnt[c]=(cnt[c]||0)+1;});
  const nTrad=rows.filter(x=>x.trad).length;
  const pills=f=>{
    let p='';
    if(f.includes('cls_changed'))p+='<span class="pill c">分类号改</span>';
    if(f.includes('kw_changed'))p+='<span class="pill k">关键词改</span>';
    if(f.includes('reviewed'))p+='<span class="pill r">已审</span>';
    return p;
  };
  let html=
   '<div class="gwrap">'+
   '<div class="gtool">'+
     '<input id="gq" placeholder="搜索 馆藏号 / 题名 / 分类号 / 关键词" value="'+esc(G.q||'')+'">'+
     '<span class="hint">分类号、关键词两列可直接改，失焦即保存（改前留痕）</span>'+
     (G.kwf?'<span class="kchip">关键词 = '+esc(G.kwf)+'　<b id="kwx" title="清除关键词筛选" style="cursor:pointer">×</b></span>':'')+
     '<div style="flex:1"></div>'+
     (nTrad?'<button id="gT2s" class="mini" style="font-size:12px;padding:5px 10px" title="把下面含繁体的关键词批量转简体（可整批撤销）">繁转简 ('+nTrad+')</button>':'')+
     (B.lastBatch?'<button id="gUndo">撤销上一批</button>':'')+
     '<button id="gOne">返回逐条审</button>'+
   '</div>'+
   '<table class="gtbl"><thead><tr><th>#</th><th>题名</th>'+
   '<th style="width:150px" class="sortable" id="thCls" title="点击按分类号排序，相同分类号归到一起并显示条数">分类号'+(G.sort==='cls'?' ▼':'')+'</th>'+
   '<th style="width:260px" class="sortable" id="thKw" title="点击筛选：看同一关键词有多少条">关键词'+(G.kwf?' <span style="color:var(--red)">·筛选中</span>':' ▾')+'</th>'+
   '<th style="width:130px">状态</th></tr></thead><tbody>';
  let prev=null;
  rows.forEach(x=>{
    if(G.sort==='cls'){
      const c=(x.cls||'').trim();
      if(c!==prev){
        prev=c;
        html+='<tr class="gsep"><td colspan="5">分类号 <b>'+esc(c||'（空）')+'</b> · '+cnt[c]+' 条</td></tr>';
      }
    }
    html+=
     '<tr data-id="'+esc(x.id)+'">'+
     '<td class="gi">'+(x.i+1)+'</td>'+
     '<td class="gt" title="'+esc(x.id)+'">'+esc(x.title||'(无题名)')+'</td>'+
     '<td><input class="gcell" data-f="cls" data-id="'+esc(x.id)+'" value="'+esc(x.cls)+'" title="改前：'+esc(x.cls)+'"></td>'+
     '<td><input class="gcell'+(x.trad?' trad':'')+'" data-f="kw" data-id="'+esc(x.id)+'" value="'+esc(x.kw)+'" title="改前：'+esc(x.kw)+'">'+
       (x.trad?'<span class="tg">繁</span>':'')+'</td>'+
     '<td>'+pills(x.flags)+'</td>'+
     '</tr>';
  });
  $('#detail').innerHTML=html+'</tbody></table>'+
   (G.kwf&&!rows.length?'<div style="padding:30px;text-align:center;color:var(--tx3);font-size:12.5px">没有含「'+esc(G.kwf)+'」这个关键词的记录</div>':'')+
   '</div>';
  $('#gq').addEventListener('input',e=>{G.q=e.target.value;window._gRefocus=true;clearTimeout(window._gt);window._gt=setTimeout(drawGrid,300);});
  if(window._gRefocus){const g=$('#gq');g.focus();g.selectionStart=g.selectionEnd=g.value.length;window._gRefocus=false;}
  $('#gOne').onclick=()=>setMode('one');
  const tc=$('#thCls');
  if(tc) tc.onclick=()=>{G.sort=(G.sort==='cls'?'':'cls');closeKwPop();drawGrid();};
  const tk=$('#thKw');
  if(tk) tk.onclick=e=>{e.stopPropagation();toggleKwPop();};
  const kx=$('#kwx');
  if(kx) kx.onclick=()=>{G.kwf='';drawGrid();};
  const kc=document.querySelector('.kchip');
  if(kc) kc.querySelector('b').onclick=()=>{G.kwf='';drawGrid();};
  const gT=$('#gT2s');
  if(gT) gT.onclick=async ()=>{
    const ids=G.rows.filter(x=>x.trad).map(x=>x.id);
    if(!ids.length) return;
    const prev=await api('/api/rule_rows?id=kw_trad');
    const map={}; (prev.rows||[]).forEach(x=>map[x.id]=x);
    const lines=ids.slice(0,10).map(id=>map[id]?('  '+map[id].kw_now+'\n   → '+map[id].kw_after):('  '+id));
    if(!confirm('将把下面 '+ids.length+' 条的关键词繁转简：\n\n'+lines.join('\n')+
                (ids.length>10?'\n  …… 共 '+ids.length+' 条':''))) return;
    const r=await post('/api/batch_apply',{rule_id:'kw_trad',ids});
    if(!r.ok){alert('执行失败：'+(r.msg||'未知'));return;}
    B.lastBatch=r.batch_id; B.lastBatchIds=[];
    S.stats=r.stats; drawStats(); drawTabs(); drawGrid();
    flash('已繁转简 '+r.affected+' 条');
  };
  const gU=$('#gUndo');
  if(gU) gU.onclick=async ()=>{
    if(!B.lastBatch) return;
    const r=await post('/api/batch_undo',{batch_id:B.lastBatch});
    if(!r.ok){alert('撤销失败：'+(r.msg||'未知'));return;}
    B.lastBatch=null; S.stats=r.stats; drawStats(); drawTabs(); drawGrid();
    flash('已撤销 '+r.affected+' 条');
  };
  $('#detail').querySelectorAll('.gcell').forEach(c=>{
    c.addEventListener('change',async e=>{
      const id=e.target.dataset.id, f=e.target.dataset.f, v=e.target.value;
      const orig=G.rows.find(x=>x.id===id);
      const oldv=(f==='cls'?orig.cls:orig.kw);
      if(v===oldv){e.target.classList.remove('mod');return;}
      if(f==='kw'&&kwArr(v).length<MIN_KW){
        flash('关键词至少 '+MIN_KW+' 个（细则 2.3：'+MIN_KW+'-'+MAX_KW+' 个），当前 '
          +kwArr(v).length+' 个 —— 已还原，请在「逐条审核」里补词');
        e.target.value=oldv; e.target.classList.remove('mod'); return;
      }
      const b={id}; b[f]=v;
      const r=await post('/api/save',b);
      if(!r.ok){flash('保存失败：'+r.msg);e.target.value=oldv;return;}
      if(f==='cls')orig.cls=v; else orig.kw=v;
      e.target.classList.add('mod');
      S.stats=r.stats; drawStats(); drawTabs();
      flash('已保存（'+id+'）');
    });
  });
}

async function loadRules(){
  const r=await api('/api/rules?scope='+encodeURIComponent(S.scope));
  B.meta=r.rules||[]; B.lastBatch=r.last_batch; B.scope=S.scope;
  const SEC=[['cls','分类号'],['kw','关键词'],['tt','题名']];
  const one=x=>
    '<div class="rule'+(B.rule===x.id?' on':'')+'" data-r="'+x.id+'">'+
      '<span class="tag '+x.action+'">'+(x.action==='auto'?'自动':'提示')+'</span>'+
      '<span class="nm">'+x.name+'<em>'+esc(x.desc)+'</em></span>'+
      '<span class="ct'+(x.count?'':' z')+'">'+x.count+'</span></div>';
  let h='';
  SEC.forEach(function(sp){
    const arr=B.meta.filter(x=>(x.cat||'kw')===sp[0]);
    if(!arr.length) return;
    h+='<div class="rsec">'+sp[1]+'</div>'+arr.map(one).join('');
  });
  const scopeTxt=(S.scope==='all')?'全部已导入包（合并视图）':('仅包「'+S.scope.slice(4)+'」');
  $('#rules').innerHTML='<div class="scobanner">批量作用范围：<b>'+scopeTxt+'</b>'+
    '<span class="hint" style="margin-left:6px">切到上方「全部 / 某个包」可改范围</span></div>'+h;
  $('#rules').querySelectorAll('.rule').forEach(e=>e.onclick=()=>openRule(e.dataset.r));
}

async function openRule(rid,keep){
  B.rule=rid;
  const prevSel=keep?new Set(B.sel):null;      // 单独保存后刷新：保留勾选与展开、编辑状态
  if(!keep){B.sel=new Set(); B.open=new Set(); B.ed={};}
  // 换规则 = 换一批数据，检索条件跟着清掉（否则会莫名显示 0 条）
  // keep=true（保存后刷新）时保留检索，动作连贯。
  if(B.rule!==B._qRule){ B.q=''; B.qnums=new Set(); B.qnumsAll=false; B.qmode='text'; }
  B._qRule=rid;
  const r=await api('/api/rule_rows?id='+rid+'&scope='+encodeURIComponent(S.scope));
  B.rows=r.rows||[];
  const ids=new Set(B.rows.map(x=>x.id));
  Object.keys(B.ed).forEach(k=>{if(!ids.has(k))delete B.ed[k];});
  if(prevSel)[...prevSel].forEach(id=>{if(!ids.has(id))prevSel.delete(id);});
  B.rows.forEach(x=>{
    if(x.can_apply&&(!prevSel||prevSel.has(x.id))) B.sel.add(x.id);  // 默认全选可改的
    if(B.fixed.has(x.id)){ x.done=true; B.sel.delete(x.id); }        // 单独处理过：不再进本批
  });
  loadRules(); drawBatch();
}

// 分类号竖排列表：一行一个号（反查 ⓘ / 只留它 / 直接改 / ＋↑↓✕ 都在行上）
// min=删除下限（分类号至少留一个）/ pd=插入框状态 / ins=是否给插入按钮
// ed=「直接改」编辑态 {k:正在改第几位}；传了 ed 才显示「改」按钮 + 支持行内输入框
function numRowsHtml(nums, mark, markTxt, only, min, pd, ins, ed){
  const lo=(min==null?0:min), tip='输入一个分类号，回车插入';
  const pk=pd?pd.k:-1, pv=pd?pd.v:'';
  if(!nums.length) return (pk===0?insRowHtml(0,tip,pv):'<div class="kvr empty">（分类号为空）</div>');
  return nums.map((w,ix)=>{
    const hit=mark&&mark.has(w);
    if(ed && ed.k===ix){
      // 编辑态：本行换成输入框，可直接改写这个号（其余号不动；留空=还原、不删）
      return '<div class="kvr" data-ix="'+ix+'"><span class="kn">'+(ix+1)+'</span>'+
        '<input class="keditin" value="'+esc(w)+
          '" title="直接改写这个号，回车或失焦保存，Esc 取消（留空不删、还原本号）">'+
        '<button type="button" class="keditok" title="完成（回车同效）">完成</button></div>';
    }
    return '<div class="kvr" data-ix="'+ix+'"><span class="kn">'+(ix+1)+'</span>'+
      '<span class="kt cn"'+clcAttrs(w,'kvr')+'>'+esc(w)+'</span>'+
      '<button type="button" class="krev"'+clcAttrs(w,'rev')+'>ⓘ</button>'+
      (hit&&markTxt?'<span class="kmk g">'+esc(markTxt)+'</span>':'')+
      (only&&nums.length>1?'<button type="button" class="konly" data-ix="'+ix+'" title="只留这个号，其余删掉">只留它</button>':'')+
      (ed?'<button type="button" class="keditbtn" data-ix="'+ix+'" title="直接改写这个号（其余号不变）">改</button>':'')+
      rowOpsHtml(ix,nums.length,lo,ins!==false)+delBtnHtml(w,nums.length,lo,'个号')+'</div>'+
      (pk===ix+1?insRowHtml(ix+1,tip,pv):'');
  }).join('');
}
// 不在修订范围的信息（专业/学位/单位/作者/导师/馆藏号）→ 压成一行，占最小高度
function metaLineHtml(pairs){
  const t=pairs.filter(x=>x[1]).map(x=>'<i>'+x[0]+'</i>'+esc(x[1])).join('');
  return t?'<div class="minfo">'+t+'</div>':'';
}

// 行上的分类号展示：一个号 → 灰片只读；两个及以上 → 每个号做成可点「选项」
// 多号记录：每个号都是可点的 —— 点它 = 只留它（其余删掉）；号后面那个小 ✕ = 只删它。
// 号对不对要看内容，工具判不了；但「留哪一个 / 删哪一个」就是一次点击的事。
// 经济类（F 开头）另有批量规则「经济类多号只留首号」，给虚线提示。
function clsChipsHtml(r,i){
  const raw=r.cls_now||'';
  if(!raw) return '<span class="cls">—</span>';
  const nums=kwArr(raw);
  // 单个号也要能看到它代表什么
  if(nums.length<2)
    return '<span class="cls cn"'+clcAttrs(nums[0]||raw,'single')+'>'+esc(raw)+'</span>';
  const eco=/^F/i.test(nums[0]);
  return '<span class="clskeep" data-i="'+i+'" title="多个号：点号=只留它；点号后的 ✕ = 只删它">'+
    nums.map((w,k)=>'<span class="ckp">'+
      '<b class="ck'+(k===0&&eco?' eco':'')+'" data-i="'+i+'" data-k="'+k+'"'+
      clcAttrs(w,'chip','点它 = 只留这个号，删掉其余 '+(nums.length-1)+' 个'+
        (k===0&&eco?'（经济类可用「经济类多号只留首号」批量一键）':''))+'>'+esc(w)+'</b>'+
      '<b class="ckx" data-i="'+i+'" data-k="'+k+'"'+clcAttrs(w,'x')+'>✕</b></span>')
      .join('<i class="cp">|</i>')+
    (eco?'<span class="kfirst" title="经济类(F)多号：可用批量规则「经济类多号只留首号」一键处理">经济类可批量</span>':'')+
    '</span>';
}

/* 单条编辑状态：cls=分类号数组、kw=关键词数组、cadd/add=添加框里的半截内容 */
function edOf(r){
  let e=B.ed[r.id];
  if(!e) e=B.ed[r.id]={cls:kwArr(r.cls_now),kw:kwArr(r.kw_now),cadd:'',add:''};
  return e;
}
/* 「＋」行内插入框状态（按条目 + 关键词/分类号分开记），重绘不丢 */
function pendOf(r,kind){
  const k=r.id+':'+kind;
  if(!B.pend[k])B.pend[k]={k:-1,v:''};
  return B.pend[k];
}
function clsZoneHtml(r,e){
  return '<div class="clslist">'+numRowsHtml(e.cls,null,null,true,1,pendOf(r,'c'),true,pendOf(r,'cedit'))+'</div>';
}
function renderClsZone(i){
  const r=B.rows[i], z=document.getElementById('clszone'+i);
  if(!r||!z) return;
  const e=edOf(r), pd=pendOf(r,'c'), ce=pendOf(r,'cedit');
  z.innerHTML=clsZoneHtml(r,e);
  z.querySelectorAll('.kx').forEach(b=>b.onclick=ev=>{
    ev.stopPropagation();
    if(b.disabled)return;
    const k=e.cls.indexOf(b.dataset.w); if(k>=0)e.cls.splice(k,1);
    pd.k=-1; pd.v='';
    renderClsZone(i); flash('已删 '+b.dataset.w+'（记得点「保存这条」）');
  });
  z.querySelectorAll('.konly').forEach(b=>b.onclick=ev=>{
    ev.stopPropagation();
    e.cls=[e.cls[+b.dataset.ix]];
    pd.k=-1; pd.v='';
    renderClsZone(i); flash('只留 '+e.cls[0]+'（记得点「保存这条」）');
  });
  bindRowOps(z,()=>e.cls, a=>{e.cls=a;}, ()=>renderClsZone(i), (k,v)=>{pd.k=k;pd.v=v;});
  // 直接改号：点「改」→ 本行变输入框；回车/失焦提交，Esc 或留空还原（不删）
  z.querySelectorAll('.keditbtn').forEach(b=>b.onclick=ev=>{
    ev.stopPropagation();
    ce.k=+b.dataset.ix; renderClsZone(i);
  });
  const ip=z.querySelector('.keditin');
  if(ip){
    const k=ce.k;
    let done=false;
    const finish=()=>{
      if(done) return; done=true;
      const parts=kwArr(ip.value);
      ce.k=-1;
      if(!parts.length){ renderClsZone(i); return; }   // 留空=还原本号
      e.cls.splice(k, 1, ...parts);                     // 这一位替换为新值
      renderClsZone(i);
    };
    ip.focus(); ip.select();
    ip.addEventListener('keydown',ev=>{
      if(ev.key==='Enter'){ ev.preventDefault(); finish(); }
      else if(ev.key==='Escape'){ ev.preventDefault(); ce.k=-1; renderClsZone(i); }
    });
    ip.addEventListener('blur',finish);
    ip.addEventListener('click',ev=>ev.stopPropagation());
  }
}
function kwZoneHtml(r,e,del,toAdd){
  return '<div class="kwlist">'+kwRowsHtml(e.kw,del,'规则将删','del',MIN_KW,pendOf(r,'w'),true)+'</div>'+
    (toAdd||[]).map(w=>'<div class="kvr ghost"><span class="kn">＋</span>'+
      '<span class="kt">'+esc(w)+'</span><span class="kmk g">规则将补</span>'+
      '<button class="mini kadd" data-w="'+esc(w)+'" title="把规则要补的词加进本条">采纳</button></div>').join('');
}
function kwBind(scope,i){
  const pd=pendOf(B.rows[i],'w');
  scope.querySelectorAll('.kx').forEach(b=>b.onclick=ev=>{
    ev.stopPropagation();
    if(b.disabled)return;
    const e=edOf(B.rows[i]);
    const k=e.kw.indexOf(b.dataset.w); if(k>=0)e.kw.splice(k,1);
    pd.k=-1; pd.v='';
    renderKwZone(i); flash('已删「'+b.dataset.w+'」（记得点保存这条）');
  });
  scope.querySelectorAll('.kadd').forEach(b=>b.onclick=ev=>{
    ev.stopPropagation();
    const e=edOf(B.rows[i]);
    if(!e.kw.includes(b.dataset.w))e.kw.push(b.dataset.w);
    renderKwZone(i);
  });
  bindRowOps(scope,()=>edOf(B.rows[i]).kw, a=>{edOf(B.rows[i]).kw=a;},
             ()=>renderKwZone(i), (k,v)=>{pd.k=k;pd.v=v;});
}
function renderKwZone(i){
  const r=B.rows[i], e=edOf(r), z=document.getElementById('kwzone'+i);
  if(!r||!z) return;
  const aft=kwArr(r.kw_after);
  const del=new Set(e.kw.filter(w=>!aft.includes(w)));
  z.innerHTML=kwZoneHtml(r,e,del,aft.filter(w=>!e.kw.includes(w)));
  const c=document.getElementById('kwzN'+i);
  if(c) c.innerHTML=kwCntHtml(e.kw.length,'个词');   // 词数实时跟着走
  kwBind(z,i);
}
function browHtml(r,i){
  const on=B.sel.has(r.id), op=B.open.has(r.id), done=!!r.done;
  let chg='';
  if(r.cls_after!==r.cls_now)
    chg+='<div><i>分类号</i><span class="a">'+esc(r.cls_now)+'</span><span class="b">→ '+esc(r.cls_after)+'</span></div>';
  if(r.kw_after!==r.kw_now)
    chg+='<div><i>关键词</i><span class="a">'+esc(r.kw_now)+'</span><span class="b">→ '+esc(r.kw_after)+'</span></div>';
  let exp='';
  if(op){
    const e=edOf(r);                                        // 本条编辑状态：重绘不丢
    const aft=kwArr(r.kw_after);
    const del=new Set(e.kw.filter(w=>!aft.includes(w)));    // 规则将删的词
    const toAdd=aft.filter(w=>!e.kw.includes(w));           // 规则将补的词
    const meta=[['专业',r.major],['学位',r.degree],['单位',r.org],['导师',r.tutor]]
      .filter(x=>x[1]).map(x=>'<i>'+x[0]+'</i>'+esc(x[1])).join('　·　');
    exp='<div class="exp">'+
      '<div class="lab2" style="margin-top:0">分类号<span class="sub">一行一个号 · 只留它 / ✕ 删除 · 底部可添加</span></div>'+
      '<div class="kwv"><div id="clszone'+i+'">'+clsZoneHtml(r,e)+'</div>'+
        '<div class="kvr addrow"><span class="kn">＋</span>'+
        '<input class="clsaddin" id="clsadd'+i+'" data-i="'+i+'" value="'+esc(e.cadd)+'" '+
          'placeholder="输入分类号，回车添加（用 ; 可一次加多个）">'+
        '<button class="mini fxc" data-i="'+i+'" title="从《中图法》检索选号">选号</button></div></div>'+
      '<div class="lab2" style="margin-top:9px">关键词<span class="sub">一行一个词 · ✕ 删除 · 底部可添加</span>'+
        '<span id="kwzN'+i+'">'+kwCntHtml(e.kw.length,'个词')+'</span></div>'+
      '<div class="kwv"><div id="kwzone'+i+'">'+kwZoneHtml(r,e,del,toAdd)+'</div>'+
        '<div class="kvr addrow"><span class="kn">＋</span>'+
        '<input class="kwaddin" id="kwadd'+i+'" data-i="'+i+'" value="'+esc(e.add)+'" '+
          'placeholder="输入一个词，回车添加（用 ; 可一次加多个）"></div></div>'+
      (r.kw_pre&&r.kw_pre!==r.kw_now
        ? '<div class="lab2">标引员原值<span class="sub">改前列已留痕</span></div><div class="pre">'+esc(r.kw_pre)+'</div>'
        : '')+
      (meta?'<div class="lab2">其他信息<span class="sub">不在修订范围</span></div><div class="meta1">'+meta+'</div>':'')+
      '<div class="fixbar"><span class="sub" style="flex:1;font-size:10.5px">改完点右侧「保存这条」，本条标为已审、可撤销</span>'+
        '<button class="mini fxs" data-i="'+i+'" title="保存这条的分类号与关键词（改前留痕、标为已审）">保存这条</button>'+
      '</div></div>';
  }
  return '<div class="brow'+(on?' on':'')+(op?' open':'')+(done?' done':'')+'" data-rid="'+esc(r.id)+'">'+
         '<div class="hd">'+
           (r.can_apply&&!done?'<input type="checkbox" data-i="'+i+'"'+(on?' checked':'')+' style="width:auto;margin-top:2px">'
                       :'<span style="width:13px;flex:none"></span>')+
           '<div class="tt2" data-i="'+i+'">'+(qMark(r.title)||'(无题名)')+'</div>'+
           (done?'<span class="donepill">已单独处理</span>':'')+
           '<span class="cv" data-x="'+i+'" title="展开 / 收起">▸</span>'+
           clsChipsHtml(r,i)+
         '</div>'+
         (chg?'<div class="chg">'+chg+'</div>':'')+
         (r.note?'<div class="nt">'+esc(r.note)+'</div>':'')+
         exp+
         '</div>';
}

/* ── 检索（多号页批量处理的前提：先筛，再整批处理） ──
   两种模式：
     text —— 在 题名 / 分类号 / 关键词 里找子串（不分大小写）
     num  —— 按分类号「等号」筛选：列出本规则所有出现过的号，勾哪些就只看含这些号的记录
   筛完不影响 B.rows（原命中集），只是渲染时过一道；所以清空检索就回到全量。 */
function qNums(){                       // 本规则里出现过的所有分类号 + 各自出现在几条里
  const m=new Map();
  B.rows.forEach(r=>{
    kwArr(r.cls_now).forEach(w=>{
      if(!m.has(w)) m.set(w,{no:w,n:0});
      m.get(w).n++;
    });
  });
  return [...m.values()].sort((a,b)=> b.n-a.n || a.no.localeCompare(b.no));
}

function qHit(r){                       // 这条是否命中当前检索
  // 按号模式先判：它不靠 B.q（打字框在按号模式下是禁用的），只看勾了哪些号。
  // 注意顺序——先判 qmode，再判 B.q 是否为空。
  if(B.qmode==='num'){
    if(B.qnumsAll) return true;         // 全选号 = 不过滤
    if(!B.qnums.size) return true;      // 一个号都没勾 = 不过滤
    const nums=kwArr(r.cls_now);
    return nums.some(w=>B.qnums.has(w));
  }
  const q=B.q.trim();
  if(!q) return true;
  const s=q.toLowerCase();
  return (r.title||'').toLowerCase().includes(s)
      || (r.cls_now||'').toLowerCase().includes(s)
      || (r.kw_now||'').toLowerCase().includes(s)
      || (r.major||'').toLowerCase().includes(s);
}

function qRows(){                       // 当前可见行 [{r, i}]，i 是它在 B.rows 里的原始下标
  const out=[];
  B.rows.forEach((r,i)=>{ if(qHit(r)) out.push({r:r,i:i}); });
  return out;
}

/* 命中高亮：把检索词包成 <mark>；先 esc 再替换，避免注入 */
function qMark(txt){
  const t=esc(txt||'');
  const q=B.q.trim();
  if(!q||B.qmode==='num') return t;
  try{
    return t.replace(new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),'gi'),
                     m=>'<mark>'+m+'</mark>');
  }catch(e){ return t; }
}

/* 检索栏 HTML */
function sBarHtml(vis,total){
  const nums=qNums();
  const modes='<label class="smode'+(B.qmode==='text'?' on':'')+
    '" title="在题名 / 分类号 / 关键词里找子串"><input type="radio" name="qm" value="text"'+
    (B.qmode==='text'?' checked':'')+'>文字检索</label>'+
    '<label class="smode'+(B.qmode==='num'?' on':'')+
    '" title="列出本页出现过的分类号，勾哪些就只看含这些号的记录"><input type="radio" name="qm" value="num"'+
    (B.qmode==='num'?' checked':'')+'>按分类号筛选</label>';
  let h='<div class="sbar"><div class="srow">'+modes+
    '<input class="sin" id="qIn" value="'+esc(B.q)+'" placeholder="'+
    (B.qmode==='text'?'输入文字，在题名/分类号/关键词里找…':'（按号筛选不用打字，勾下方号即可）')+'"'+
    (B.qmode==='num'?' disabled':'')+'>'+
    '<span class="scnt" id="qCnt">显示 <b>'+vis+'</b> / '+total+' 条</span>'+
    ((B.q||B.qnums.size||B.qnumsAll)
      ? '<span class="sdrop" id="qClr">清空检索</span>' : '')+
    '</div>';
  if(B.qmode==='num'){
    const shown=B.qnumsAll?nums:nums;
    const chips=shown.slice(0,200).map(x=>
      '<label class="numc'+(B.qnumsAll||B.qnums.has(x.no)?' on':'')+'" title="勾上=只看含这个号的记录">'+
      '<input type="checkbox" class="qnum" data-no="'+esc(x.no)+'"'+
      (B.qnumsAll||B.qnums.has(x.no)?' checked':'')+'>'+esc(x.no)+
      '<em>'+x.n+'</em></label>').join('');
    h+='<div class="srow" style="gap:6px">'+
      '<span class="sdrop" id="qAllN">'+(B.qnumsAll?'取消全选号':'全选号')+'</span>'+
      '<span class="sdrop" id="qInvN">反选</span>'+
      '<span class="hint">共 '+nums.length+' 个号　·　勾上要处理的号，再点下方「按勾选的号筛选」</span>'+
      '<div style="flex:1"></div>'+
      '<button class="mini" id="qNumSel" title="把含已勾选号的记录全部勾选（便于整批留/删）">选中这些记录</button>'+
      '</div><div class="nums">'+chips+
      (nums.length>200?'<span class="nmore">…还有 '+(nums.length-200)+' 个号，用文字检索更合适</span>':'')+
      '</div>';
  }
  h+='</div>';
  return h;
}

/* 检索栏事件绑定（在 drawBatch 里 document 更新后调用）
   打字用 input 事件即时筛，不重绘整个列表 —— 只重画列表区和计数，避免输入框失焦。 */
function sBarBind(){
  const qi=document.getElementById('qIn');
  if(qi){
    qi.oninput=()=>{ B.q=qi.value; reDrawRows(); };
    qi.onkeydown=ev=>{
      ev.stopPropagation();
      if(ev.key==='Escape'){ qi.value=''; B.q=''; reDrawRows(); }
    };
  }
  document.querySelectorAll('input[name=qm]').forEach(r=>r.onchange=()=>{
    B.qmode=r.value; drawBatch();
  });
  const qc=document.getElementById('qClr');
  if(qc) qc.onclick=()=>{
    B.q=''; B.qnums=new Set(); B.qnumsAll=false; drawBatch();
  };
  document.querySelectorAll('.qnum').forEach(c=>c.onchange=()=>{
    const no=c.dataset.no;
    if(c.checked) B.qnums.add(no); else B.qnums.delete(no);
    if(B.qnumsAll) B.qnumsAll=false;          // 手动改了就以手动为准
    drawBatch();
  });
  const qa=document.getElementById('qAllN');
  if(qa) qa.onclick=()=>{
    B.qnumsAll=!B.qnumsAll;
    if(B.qnumsAll) B.qnums=new Set();
    drawBatch();
  };
  const qv=document.getElementById('qInvN');
  if(qv) qv.onclick=()=>{
    const all=qNums().map(x=>x.no);
    const cur=B.qnumsAll?new Set(all):new Set(B.qnums);
    B.qnums=new Set(all.filter(w=>!cur.has(w)));
    B.qnumsAll=false;
    drawBatch();
  };
  const qs=document.getElementById('qNumSel');
  if(qs) qs.onclick=()=>{
    // 把「含已勾选号」的记录全部勾选，方便接着用底部「保留/删除」栏整批处理
    const hit=qRows().filter(x=>x.r.can_apply);
    if(!hit.length){ flash('没有可勾选的记录'); return; }
    B.sel=new Set(hit.map(x=>x.r.id));
    drawBatch();
    flash('已勾选 '+hit.length+' 条（含所选号的记录）');
  };
}

/* 打字时用的轻量重绘：只换行列表 + 计数，保留输入框焦点与滚动位置。
   为什么不全量 drawBatch：重绘会把 <input> 重建，光标就飞了。
   做法：把行都塞进一个 #rowBox 容器，只更新它的 innerHTML。 */
function reDrawRows(){
  const box=document.getElementById('rowBox');
  const cnt=document.getElementById('qCnt');
  if(!box){ drawBatch(); return; }        // 找不到容器（旧 DOM）就退回全量重绘
  const vis=qRows();
  if(cnt) cnt.innerHTML='显示 <b>'+vis.length+'</b> / '+B.rows.length+' 条';
  let h='';
  if(!vis.length){
    h='<div class="card" style="text-align:center;color:var(--tx2);font-size:12.5px;line-height:1.9">'+
      '没有记录命中当前检索<br><span class="hint">换个词，或点右上「清空检索」回到全部 '+B.rows.length+' 条</span></div>';
  }else{
    vis.forEach(x=>{h+=browHtml(x.r,x.i);});
  }
  box.innerHTML=h;
  browBind();
  // 同步检索栏右上角的「清空检索」：打字走的是轻量重绘，sbar 不重画，
  // 不同步就会出现「空列表提示让你点清空检索、但按钮压根没渲染」的死角。
  // 只往 .srow 末尾增删一个兄弟节点，不去动 #qIn，所以焦点不会丢。
  const srow=document.querySelector('.sbar .srow');
  if(srow){
    const has=!!document.getElementById('qClr');
    const need=!!(B.q||B.qnums.size||B.qnumsAll);
    if(need&&!has){
      const sp=document.createElement('span');
      sp.className='sdrop'; sp.id='qClr'; sp.textContent='清空检索';
      sp.onclick=()=>{ B.q=''; B.qnums=new Set(); B.qnumsAll=false; drawBatch(); };
      srow.appendChild(sp);
    }else if(!need&&has){
      document.getElementById('qClr').remove();
    }
  }
  prefetchClcNames();                 // 轻量重绘后也补一次（新出现的号也要能悬停看类目）
}

/* 号片悬停 → 补齐类目名（预取还没回来的号，掠过时才去取）。
   取回来后就地刷新本页所有同号的 title，不用重绘整页、也不打断鼠标。
   拿不到名字的号也要给个明确交代——不能让她以为"没提示"是工具坏了。 */
function clcHover(e){
  const el=e.target.closest&&e.target.closest('[data-no]');
  if(!el||!el.dataset||!el.dataset.no) return;
  const w=el.dataset.no;
  if(B.clcN.has(w)) return;
  api('/api/clc_names?nos='+encodeURIComponent(w)).then(r=>{
    (r.items||[]).forEach(x=>{ if(x.name) B.clcN.set(x.no,x.name); });
    // 用 data-role 记住这枚号片是干嘛的，名字到手后整串重算，不做字符串手术
    document.querySelectorAll('[data-no="'+w+'"]').forEach(b=>{
      const role=b.dataset.role||'chip';
      b.title=clcTip(w, ROLE_TIP[role]||'');
    });
    if(!B.clcN.get(w))
      flash('中图法表里没有 '+w+' 的名字（号过细或写法不同）');
  }).catch(()=>{});
}

/* 行上的点击绑定（点号=留它 / ✕=删它 / 展开 / 勾选 / 题名切换勾选）
   reDrawRows 会重建行 DOM，所以必须能重复绑定 —— 单独抽出来。 */
function browBind(){
  const box=document.getElementById('rowBox')||$('#detail');
  box.querySelectorAll('input[type=checkbox][data-i]').forEach(c=>c.onchange=e=>{
    const r=B.rows[+e.target.dataset.i];
    if(e.target.checked) B.sel.add(r.id); else B.sel.delete(r.id);
    drawBatch();
  });
  box.querySelectorAll('.tt2').forEach(t=>t.onclick=()=>{
    const r=B.rows[+t.dataset.i];
    if(!r||!r.can_apply) return;
    if(B.sel.has(r.id)) B.sel.delete(r.id); else B.sel.add(r.id);
    drawBatch();
  });
  box.querySelectorAll('.cv').forEach(c=>c.onclick=ev=>{
    ev.stopPropagation();
    const r=B.rows[+c.dataset.x];
    if(B.open.has(r.id)) B.open.delete(r.id); else B.open.add(r.id);
    drawBatch();
  });
  box.querySelectorAll('.clskeep .ck').forEach(b=>b.onclick=async ev=>{
    ev.stopPropagation();
    const r=B.rows[+b.dataset.i];
    if(r) await keepNo(r,b.dataset.no);
  });
  box.querySelectorAll('.clskeep .ckx').forEach(b=>b.onclick=async ev=>{
    ev.stopPropagation();
    const r=B.rows[+b.dataset.i];
    if(r) await dropNo(r,b.dataset.no);
  });
  // 只有一个号的记录：号片可点 = 反查（看看它到底代表什么）
  box.querySelectorAll('.cls.cn').forEach(b=>b.onclick=ev=>{
    ev.stopPropagation();
    openRev(b.dataset.no, (b.closest('.brow[data-rid]')||{}).dataset
            ? b.closest('.brow[data-rid]').dataset.rid : '');
  });
}

function drawBatch(){
  const meta=B.meta.find(x=>x.id===B.rule)||{};
  const vis=qRows();                                  // 当前检索后可见的行
  const visIds=new Set(vis.map(x=>x.r.id));
  const app=B.rows.filter(r=>r.can_apply);
  let h='';
  if(!B.rows.length){
    h='<div class="empty"><svg class="ic" style="width:30px;height:30px;opacity:.4" viewBox="0 0 24 24">'+ICON.check+'</svg>'+
      '<h2>这条规则当前没有命中</h2></div>';
  }else{
    h+='<div class="card"><h3>'+ic('pencil')+esc(meta.name||B.rule)+
       ' <span class="tag '+(meta.action||'review')+'">'+
       (meta.action==='auto'?'可批量自动改':'只提示 · 需人工判')+'</span></h3>'+
       '<div style="font-size:12px;color:var(--tx2);line-height:1.8">'+esc(meta.desc||'')+
       '<br>命中 <b style="font-family:var(--serif);font-size:14px">'+B.rows.length+'</b> 条'+
       (meta.action==='auto'?('　·　其中 <b style="font-family:var(--serif);font-size:14px">'+app.length+'</b> 条可自动改'):'')+
       '　·　某条不想按规则走？点 <span class="cv" style="display:inline-block">▸</span> 展开，下方可单独改号（选号）'+
       '<br><b>先筛再批</b>：顶部检索栏可按 <b>文字</b>（题名/分类号/关键词）或 <b>分类号</b> 筛出同一类问题的一批，'+
       '再「只选检索结果」整批处理 —— 这是把几百条拆成几小批的推荐用法'+
       '<br><b>多个分类号</b>：行上每个号都可点 —— <b>点号=只留它</b>，<b>点号后的 ✕ = 只删它</b>；'+
       '<b>鼠标停在任何号上都能看到它代表什么类目</b>（号 → 类目名，不用去点选号面板查）；'+
       '勾选多条后，底部「保留 / 删除」栏勾好号位，点一下批量确认（保存即生效，可撤销）'+
       '<span class="xall" id="xAll">'+(B.open.size?'收起全部':'展开全部')+'</span>'+
       (B.rule==='cls_map'?'<div id="clrmapBox"></div>':'')+
       '</div></div>';
    // 检索栏：筛出「同一类问题」的一批，再整批留/删（多号页的核心前置步骤）
    h+=sBarHtml(vis.length,B.rows.length);
    h+='<div id="rowBox">';
    if(!vis.length){
      h+='<div class="card" style="text-align:center;color:var(--tx2);font-size:12.5px;line-height:1.9">'+
         '没有记录命中当前检索<br><span class="hint">换个词，或点右上「清空检索」回到全部 '+B.rows.length+' 条</span></div>';
    }
    // 有分组信息的规则（如易混类目按条款）：按组渲染，组头可整组勾选
    // 分组只在“未检索”时生效——检索本来就是重新分组，两者叠加会让人看不出漏了什么
    const noQ = (B.qmode==='num') ? (!B.qnums.size && !B.qnumsAll) : !B.q.trim();
    const grouped=noQ&&B.rows.some(r=>r.grp);
    let G={order:[],map:{}};
    if(grouped){
      B.rows.forEach((r,i)=>{
        const g=r.grp||'其他';
        if(!(g in G.map)){G.map[g]=[];G.order.push(g);}
        G.map[g].push(i);
      });
      G.order.forEach((g,gi)=>{
        const idxs=G.map[g];
        const allIn=idxs.every(i=>B.sel.has(B.rows[i].id));
        const allOpen=idxs.every(i=>B.open.has(B.rows[i].id));
        h+='<div class="ghd">'+
           '<input type="checkbox" data-gi="'+gi+'"'+(allIn?' checked':'')+' style="width:auto">'+
           '<b>'+esc(g)+'</b><span class="gn">'+idxs.length+' 条</span>'+
           '<div style="flex:1"></div>'+
           '<span class="xall" data-gxi="'+gi+'">'+(allOpen?'收起该组':'展开该组')+'</span>'+
           '</div>';
        idxs.forEach(i=>{h+=browHtml(B.rows[i],i);});
      });
    }else{
      vis.forEach(x=>{h+=browHtml(x.r,x.i);});
    }
    h+='</div>';
    // 勾选里的多号记录 → 底部可「勾号位 → 留它们 / 删它们」（不够 k+1 个号的自动跳过）
    // 交互：先在「留」或「删」那一栏勾几个号位，再点对应的执行按钮；也可点「行上点号=留它」逐条快速处理。
    const multiSel=B.rows.filter(r=>B.sel.has(r.id)&&kwArr(r.cls_now).length>1);
    const multiVis=multiSel.filter(r=>visIds.has(r.id)).length;   // 其中在检索结果里的
    const maxN=multiSel.reduce((m,r)=>Math.max(m,kwArr(r.cls_now).length),0);
    const kbox=[0,1,2,3].map(k=>k<maxN
      ? '<label class="kcb" title="勾上表示：这次要处理「第 '+(k+1)+
        ' 个号」这一列（不足 '+(k+1)+' 个号的记录会自动跳过）"><input type="checkbox" class="kin" data-k="'+k+
        '" data-mode="keep" style="width:auto">留'+(k+1)+'</label>'
      : '').join('');
    const dbox=[0,1,2,3].map(k=>k<maxN
      ? '<label class="kcb" title="勾上表示：这次要把「第 '+(k+1)+
        ' 个号」删掉（不足 '+(k+1)+' 个号的记录会自动跳过）"><input type="checkbox" class="kin" data-k="'+k+
        '" data-mode="drop" style="width:auto">删'+(k+1)+'</label>'
      : '').join('');
    const kbar=multiSel.length?(
      '<div class="keepbar">'+
        '<span class="kbttl">多号 <b>'+multiSel.length+'</b> 条'+
        (multiSel.length!==multiVis?('（检索结果里 '+multiVis+' 条）'):'')+
        ' · 勾选要保留/删除的号位</span>'+
        '<span class="kbgrp"><i>保留</i>'+kbox+
          '<button class="mini pri kbk" id="bKeep">确认保留</button></span>'+
        '<span class="kbgrp"><i>删除</i>'+dbox+
          '<button class="mini kbd" id="bDrop">确认删除</button></span>'+
        '<span class="kbhint">行上点号=只留它 · 号后 ✕=只删它</span>'+
      '</div>'):'';
    h+='<div class="bbar">'+
       '<label class="chk"><input type="checkbox" id="selAll" style="width:auto"> 全选</label>'+
       '<span class="hint">已选 '+B.sel.size+' 条</span>'+
       '<div style="flex:1"></div>'+
       '<button class="mini" id="bSelVis" title="只勾选当前检索出来的 '+vis.length+' 条">只选检索结果</button>'+
       (B.lastBatch?'<button id="bUndo">撤销上一批</button>':'')+
       '<button class="pri" id="bRun"'+(app.length?'':'disabled')+'>'+
         (meta.action==='auto'?'批量执行':'批量标记为已审')+'</button>'+
       '</div>'+
       kbar;
    B._groups=G; B._grouped=grouped;
  }
  const _sc=$('#detail').scrollTop;              // 重绘前后保持滚动位置
  $('#detail').innerHTML=h;
  sBarBind();
  const sa=$('#selAll');
  if(sa){
    sa.checked = vis.length>0 && vis.every(x=>B.sel.has(x.r.id));
    sa.onchange=e=>{
      // 「全选」只作用于当前检索出来的行：筛完再全选，就能整批处理这一批
      // 同样要现算 qRows()：轻量重绘后闭包里的 vis 是过期的
      qRows().forEach(x=>{
        if(!x.r.can_apply) return;
        if(e.target.checked) B.sel.add(x.r.id); else B.sel.delete(x.r.id);
      });
      drawBatch();
    };
  }
  const bsv=$('#bSelVis');
  if(bsv) bsv.onclick=()=>{
    // 注意：必须现算 qRows()，不能用 drawBatch 里闭包的 vis ——
    // 打字走的是轻量重绘（reDrawRows），那时 vis 已经过期了。
    const cur=qRows().filter(x=>x.r.can_apply);
    B.sel=new Set(cur.map(x=>x.r.id));
    drawBatch();
  };
  browBind();                       // 行上的勾选 / 展开 / 点号 / ✕（统一在这里绑，避免重复绑定）
  prefetchClcNames();               // 号 → 类目名：悬停提示用的，先取好再放鼠标上去
  const xa=$('#xAll');
  if(xa) xa.onclick=()=>{
    if(B.open.size) B.open=new Set();
    else B.rows.forEach(r=>B.open.add(r.id));
    drawBatch();
  };
  if(B._grouped){
    $('#detail').querySelectorAll('input[data-gi]').forEach(c=>c.onchange=e=>{
      const g=B._groups.order[+e.target.dataset.gi];
      B._groups.map[g].forEach(i=>{
        const r=B.rows[i];
        if(e.target.checked) B.sel.add(r.id); else B.sel.delete(r.id);
      });
      drawBatch();
    });
    $('#detail').querySelectorAll('[data-gxi]').forEach(x=>x.onclick=()=>{
      const g=B._groups.order[+x.dataset.gxi];
      const idxs=B._groups.map[g];
      const allOpen=idxs.every(i=>B.open.has(B.rows[i].id));
      idxs.forEach(i=>{
        const r=B.rows[i];
        if(allOpen) B.open.delete(r.id); else B.open.add(r.id);
      });
      drawBatch();
    });
  }
  const br=$('#bRun'); if(br) br.onclick=runBatch;
  const bu=$('#bUndo'); if(bu) bu.onclick=undoBatch;
  const bk=$('#bKeep'); if(bk) bk.onclick=()=>keepBarRun('keep');
  const bd=$('#bDrop'); if(bd) bd.onclick=()=>keepBarRun('drop');
  $('#detail').querySelectorAll('.kin').forEach(c=>c.onchange=()=>syncKeepBar());
  syncKeepBar();
  if(B.rule==='cls_map') drawClrMap();
  // 展开的条目：分类号 / 关键词 竖排列表（渲染 + 绑定 ✕ / 只留它 / 采纳）
  B.open.forEach(id=>{
    const i=B.rows.findIndex(x=>x.id===id);
    if(i<0)return;
    renderClsZone(i); renderKwZone(i);
  });
  $('#detail').querySelectorAll('.clsaddin').forEach(inp=>{
    const i=+inp.dataset.i;
    inp.onclick=ev=>ev.stopPropagation();
    inp.oninput=()=>{edOf(B.rows[i]).cadd=inp.value;};
    inp.onkeydown=ev=>{
      ev.stopPropagation();
      if(ev.key!=='Enter')return;
      ev.preventDefault();
      const e=edOf(B.rows[i]);
      splitWords(inp.value).forEach(w=>{if(!e.cls.includes(w))e.cls.push(w);});
      inp.value=''; e.cadd='';
      renderClsZone(i);
      const nx=document.getElementById('clsadd'+i); if(nx)nx.focus();
    };
  });
  // 单独处理：从《中图法》选号 → 追加到本条分类号列表（重复的不再加）
  $('#detail').querySelectorAll('.fxc').forEach(b=>b.onclick=ev=>{
    ev.stopPropagation();
    const i=+ev.currentTarget.dataset.i;
    openClc(n=>{
      const e=edOf(B.rows[i]);
      if(!e.cls.includes(n)) e.cls.push(n);
      renderClsZone(i);
      flash('已加入 '+n+'（记得点「保存这条」）');
    });
  });
  $('#detail').querySelectorAll('.kwaddin').forEach(inp=>{
    const i=+inp.dataset.i;
    inp.onclick=ev=>ev.stopPropagation();
    inp.oninput=()=>{edOf(B.rows[i]).add=inp.value;};
    inp.onkeydown=ev=>{
      ev.stopPropagation();
      if(ev.key!=='Enter')return;
      ev.preventDefault();
      const e=edOf(B.rows[i]);
      splitWords(inp.value).forEach(w=>{if(!e.kw.includes(w))e.kw.push(w);});
      inp.value=''; e.add='';
      renderKwZone(i);
      const nx=document.getElementById('kwadd'+i); if(nx)nx.focus();
    };
  });
  // 单独处理：保存这条（分类号 + 关键词，哪个改了存哪个）
  $('#detail').querySelectorAll('.fxs').forEach(b=>b.onclick=async ev=>{
    ev.stopPropagation();
    const i=+ev.currentTarget.dataset.i, r=B.rows[i], e=edOf(r);
    const cls=e.cls.join('；'), kv=e.kw.join('；');
    if(!e.cls.length){ flash('分类号不能为空，至少留一个号'); return; }
    if(e.kw.length<MIN_KW){ flash('关键词至少 '+MIN_KW+' 个（细则 2.3：'+MIN_KW+'-'+MAX_KW+' 个），当前 '+e.kw.length+' 个 —— 请从题名里补词'); return; }
    const parts=[];
    if(cls!==r.cls_now) parts.push('分类号 '+r.cls_now+' → '+cls);
    if(kv!==r.kw_now) parts.push('关键词改为「'+kv+'」');
    if(!parts.length){ flash('分类号、关键词都没变，无需保存'); return; }
    // 保存就是保存：不再弹确认框。改前值已留痕，撤销上一批随时可回退。
    await fixOne(r,{cls:cls,kw:kv},'单独处理：'+parts.join('；'));
  });
  $('#detail').scrollTop=_sc;
}

async function runBatch(){
  const ids=[...B.sel];
  if(!ids.length){ flash('还没选条目'); return; }
  const meta=B.meta.find(x=>x.id===B.rule)||{};
  const scopeTxt=(S.scope==='all')?'全部已导入包':('包「'+S.scope.slice(4)+'」');
  if(!confirm('将对 '+ids.length+' 条执行「'+meta.name+'」\n作用范围：'+scopeTxt+'\n\n改前会留痕，且可整批撤销。确定执行？')) return;
  const r=await post('/api/batch_apply',{rule_id:B.rule,ids,scope:S.scope});
  if(!r.ok){ flash('执行失败：'+(r.msg||'')); return; }
  B.lastBatch=r.batch_id; B.lastBatchIds=r.batch_ids||[];
  S.stats=r.stats; drawStats(); drawTabs();
  if(r.skipped_n)
    flash('已改 '+r.affected+' 条；另有 '+r.skipped_n+' 条执行后会不足 '+MIN_KW
      +' 个词，已跳过 —— 请展开这几条补词后「保存这条」');
  else
    flash('已改 '+r.affected+' 条'+(r.per_pack&&Object.keys(r.per_pack).length>1?('（跨 '+Object.keys(r.per_pack).length+' 个包）'):''));
  await loadRules(); await openRule(B.rule);
}

async function undoBatch(){
  const ids=(B.lastBatchIds&&B.lastBatchIds.length)?B.lastBatchIds.slice()
            :(B.lastBatch?[B.lastBatch]:[]);
  if(!ids.length) return;
  if(!confirm('撤销这一批的全部改动？会还原成执行前的值。'+
              (ids.length>1?('\n（跨 '+ids.length+' 个包，逐个包还原）'):''))) return;
  let n=0, stat=null;
  for(const bid of ids){
    const r=await post('/api/batch_undo',{batch_id:bid});
    if(!r.ok){ alert('撤销失败：'+(r.msg||'')); return; }
    n+=r.affected||0; stat=r.stats||stat;
  }
  if(stat){ S.stats=stat; drawStats(); drawTabs(); }
  flash('已撤销 '+n+' 条');
  await loadRules(); if(B.rule) await openRule(B.rule);
}

/* ── 分类号替换表（自定义批量改号依据） ── */
async function drawClrMap(){
  const box=$('#clrmapBox'); if(!box) return;
  const r=await api('/api/clrmap');
  const items=r.items||[];
  box.innerHTML='<div class="lab2" style="margin-top:9px">替换表（批量改号依据）</div>'+
    (items.length?items.map(x=>
      '<div class="maprow"><b>'+esc(x.frm)+'</b><span>→</span><b>'+esc(x.to)+'</b>'+
      (x.why?'<em>'+esc(x.why)+'</em>':'')+'<button class="mini" data-d="'+esc(x.frm)+'">删除</button></div>').join('')
      :'<div style="font-size:11.5px;color:var(--tx3)">（替换表为空）</div>')+
    '<button class="mini" id="mapAdd" style="margin-top:6px">＋ 加一条替换</button>';
  box.querySelectorAll('[data-d]').forEach(b=>b.onclick=async ()=>{
    const frm=b.dataset.d;
    if(!confirm('从替换表删除「'+frm+'」？'))return;
    const rr=await post('/api/clrmap_del',{frm});
    if(!rr.ok){alert('删除失败：'+(rr.msg||''));return;}
    flash('已删除 '+frm);
    await loadRules(); await openRule('cls_map');
  });
  const ad=$('#mapAdd');
  if(ad) ad.onclick=async ()=>{
    const frm=(prompt('要替换的原分类号（如 F426.4）')||'').trim();
    if(!frm) return;
    const to=(prompt('改成哪个号（如 F426）')||'').trim();
    if(!to) return;
    const why=(prompt('记一句依据/备注（可留空）')||'').trim();
    const rr=await post('/api/clrmap_add',{frm,to,why});
    if(!rr.ok){alert('保存失败：'+(rr.msg||''));return;}
    flash('已加入替换表：'+frm+'→'+to);
    await loadRules(); await openRule('cls_map');
  };
}

/* 批量列表里单条单独处理（分类号 / 关键词） ── */
/* 多号记录：只留行上点的那个号（其余删掉）—— 一次点击、改前留痕、可撤销 */
/* 保存就是保存：单条操作不弹确认框，靠「撤销上一批」兜底 */
async function keepNo(r,no){
  const nums=kwArr(r.cls_now);
  const rest=nums.filter(w=>w!==no);
  if(!rest.length){ flash('这条本来就只有「'+no+'」一个号'); return; }
  const rr=await post('/api/keep_no',{items:[{id:r.id,no:no}],
                                     note:'多号选留：'+r.cls_now+' → '+no});
  if(!rr.ok){ flash('这条没保存：'+(rr.msg||'')); return; }
  B.lastBatch=rr.batch_id; B.lastBatchIds=rr.batch_ids||[];
  B.fixed.add(r.id); delete B.ed[r.id];
  S.stats=rr.stats; drawStats(); drawTabs();
  flash('已只留「'+no+'」（可「撤销上一批」还原）');
  await loadRules(); if(B.rule) await openRule(B.rule,true);
}

/* 多号记录：只删掉点的那个号（其余号保留）—— 删到只剩 1 个号是允许的 */
async function dropNo(r,no){
  const nums=kwArr(r.cls_now);
  if(nums.length<2){ flash('这条只有一个号，删掉就空了'); return; }
  const keep=nums.filter(w=>w!==no);
  if(!keep.length){ flash('不能把分类号删空，至少留一个'); return; }
  const rr=await post('/api/keep_no',{items:[{id:r.id,no:keep[0]}],
                                     note:'多号删一个：'+r.cls_now+' → '+keep.join('；')});
  if(!rr.ok){ flash('这条没保存：'+(rr.msg||'')); return; }
  B.lastBatch=rr.batch_id; B.lastBatchIds=rr.batch_ids||[];
  B.fixed.add(r.id); delete B.ed[r.id];
  S.stats=rr.stats; drawStats(); drawTabs();
  flash('已删「'+no+'」，留下 '+keep.join('、')+'（可「撤销上一批」还原）');
  await loadRules(); if(B.rule) await openRule(B.rule,true);
}

/* 顶部「保留 / 删除」栏：两个按钮各自只认自己那一组勾选，互不干扰 */
function syncKeepBar(){
  const bx=document.getElementById('bKeep'), dx=document.getElementById('bDrop');
  const kn=[...document.querySelectorAll('.kin[data-mode="keep"]:checked')].length;
  const dn=[...document.querySelectorAll('.kin[data-mode="drop"]:checked')].length;
  if(bx){ bx.textContent='确认保留'+(kn?'('+kn+')':''); bx.disabled=!kn; }
  if(dx){ dx.textContent='确认删除'+(dn?'('+dn+')':''); dx.disabled=!dn; }
}

/* 勾号位批量处理：kind='keep' 留这几列 / kind='drop' 删这几列。
   逐条按自己实际有几个号算：勾中的号位在条内同时生效。
     keep：只留下勾中的号位（其余删），勾的号位这条没有就跳过
     drop：删掉勾中的号位（其余保留），删空则跳过 */
async function keepBarRun(kind){
  const ks=[...document.querySelectorAll('.kin[data-mode="'+kind+'"]:checked')]
           .map(c=>+c.dataset.k).sort((a,b)=>a-b);
  if(!ks.length){ flash(kind==='keep'?'先勾要保留第几个号':'先勾要删除第几个号'); return; }
  const sel=B.rows.filter(r=>B.sel.has(r.id));
  const one=[], many=[], skip=[];
  sel.forEach(r=>{
    const nums=kwArr(r.cls_now);
    if(nums.length<2) return;                          // 本来就不是多号，不管
    let keep;
    if(kind==='keep'){
      keep=ks.filter(k=>k<nums.length).map(k=>nums[k]);
    }else{
      keep=nums.filter((w,k)=>!ks.includes(k));
    }
    if(!keep.length){ skip.push(r.cls_now); return; }  // 勾的号位这条没有 / 会删空
    if(keep.join('；')===nums.join('；')) return;       // 没变化
    if(keep.length===1) one.push({id:r.id,no:keep[0]});
    else many.push({id:r.id,cls:keep.join('；')});
  });
  if(!one.length&&!many.length){
    flash('没有可执行的记录'+(skip.length?('（'+skip.length+' 条勾选的号位不存在，已跳过）'):''));
    return;
  }
  let n=0, last=null;
  if(many.length){
    const rr=await post('/api/keep_many_nos',{items:many});
    if(!rr.ok){ flash('执行失败：'+(rr.msg||'')); return; }
    n+=rr.affected||0; last=rr;
  }
  if(one.length){
    const rr=await post('/api/keep_no',{items:one,
      note:(kind==='keep'?'批量留号位 ':'批量删号位 ')+ks.map(k=>k+1).join(',')});
    if(!rr.ok){ flash('执行失败：'+(rr.msg||'')); return; }
    n+=rr.affected||0; if(!last) last=rr;
  }
  if(last){ B.lastBatch=last.batch_id; B.lastBatchIds=last.batch_ids||[]; S.stats=last.stats; }
  one.concat(many).forEach(x=>{B.fixed.add(x.id); delete B.ed[x.id];});
  drawStats(); drawTabs();
  flash('已改 '+n+' 条'+(skip.length?('；'+skip.length+' 条已跳过'):'')+
        '（可「撤销上一批」还原）');
  await loadRules(); if(B.rule) await openRule(B.rule,true);
}

async function fixOne(r,patch,note){
  const rr=await post('/api/fixone',{id:r.id,cls:patch.cls,kw:patch.kw,note:note||''});
  if(!rr.ok){ flash('这条没保存：'+(rr.msg||'')); return; }
  B.lastBatch=rr.batch_id; B.lastBatchIds=[];
  B.fixed.add(r.id);
  delete B.ed[r.id];                     // 该条已落库，编辑状态作废
  S.stats=rr.stats; drawStats(); drawTabs();
  flash('已单独保存（可「撤销上一批」还原）');
  await loadRules();
  if(B.rule) await openRule(B.rule,true);   // 刷新命中行，但保留其他条的勾选/展开/编辑
}

/* ── 导入多个数据包（v11 多包） ── */
let _importDir = null;
async function showImport(dir){
  const r=await api('/api/scan?dir='+encodeURIComponent(dir||_importDir||''));
  if(!r.ok){
    const d0=dir||_importDir||'';
    $('#dlgBody').innerHTML='<div class="note">'+esc(r.msg)+'</div>'+
      '<div style="display:flex;gap:8px;margin:10px 0 4px;align-items:center">'+
      '<input id="impDir" value="'+esc(d0)+'" style="flex:1;padding:6px 9px;font-size:12px" placeholder="改成 .mdb 所在文件夹的完整路径">'+
      '<button id="impScan" class="mini">扫描该目录</button></div>'+
      '<div style="color:var(--tx3);font-size:12px">把上面路径改成数据包所在文件夹再点扫描。第一次用直接<b>清空路径点「扫描该目录」</b>，会自动定位到工具所在文件夹（里面有测试样例包）。</div>';
    $('#impScan').onclick=()=>showImport($('#impDir').value.trim());
    $('#mask').classList.add('on');
    return;
  }
  _importDir=r.dir;
  const imported=new Set(S.packs.map(p=>p.id));
  let h='';
  h+='<div class="note">原始包<b>不会被修改</b>：工具会在每个包的目录下建各自的 <b>_审核工作区\\&lt;包名&gt;_审核中.mdb</b>，'+
     '所有编辑只写各自副本。导入后可合并成一个总列表统一审 + 批量改，导出时<b>各自回写原包</b>，互不合并。</div>';
  h+='<div style="display:flex;gap:8px;margin:10px 0 4px;align-items:center">'+
     '<input id="impDir" value="'+esc(r.dir)+'" style="flex:1;padding:6px 9px;font-size:12px">'+
     '<button id="impScan" class="mini">扫描该目录</button></div>';
  // 进行中的工作副本（可继续审核）
  let files=r.files.slice();
  if(r.working&&r.working.length){
    h+='<div class="sect">进行中的工作副本（点勾选可继续审核）</div>';
    h+=r.working.map(f=>impRowHtml(f,'working',imported)).join('');
  }
  h+='<div class="sect">'+esc(r.dir)+' 下的数据包（勾选后一次性导入）</div>';
  h+=files.map(f=>impRowHtml(f,'file',imported)).join('');
  if(!files.length&&!(r.working&&r.working.length))
    h+='<div style="color:var(--tx3);font-size:12px">该目录下没有 .mdb 文件</div>';
  h+='<div class="impfoot"><label class="chk"><input type="checkbox" id="selAllImp" checked style="width:auto"> 全选上方未导入的</label>'+
     '<div style="flex:1"></div><button id="impGo" class="pri">导入选中</button></div>';
  $('#dlgBody').innerHTML=h;
  $('#impScan').onclick=()=>showImport($('#impDir').value.trim());
  $('#impDir').onkeydown=e=>{if(e.key==='Enter')showImport($('#impDir').value.trim());};
  $('#selAllImp').onchange=e=>{
    $('#dlgBody').querySelectorAll('input[data-imp]:not(:disabled)').forEach(c=>c.checked=e.target.checked);
  };
  $('#impGo').onclick=doImport;
  $('#mask').classList.add('on');
}
function impRowHtml(f,kind,imported){
  const pid=osBase(f.path);
  // 工作副本（_审核工作区 里的 *_审核中.mdb）永远不可再导入，只用于"继续审核"提示
  const done=(kind==='working')||imported.has(pid);
  const cb=done?'<input type="checkbox" disabled checked style="width:auto">'
                :'<input type="checkbox" data-imp="'+esc(f.path)+'" checked style="width:auto">';
  const tag=kind==='working'?'<span class="pd">进行中（续审请勾选上面的原包）</span>':'<span class="pd">'+f.size+' · '+f.mtime+'</span>';
  return '<div class="frow'+(done?' done':'')+'">'+cb+
    '<span class="nm">'+esc(f.name)+'</span><span class="sz">'+tag+(done&&kind!=='working'?' · 已导入':'' )+'</span></div>';
}
function osBase(p){const n=p.split(/[\\/]/).pop();return n.replace(/\.mdb$/i,'');}
async function doImport(){
  const paths=[...$('#dlgBody').querySelectorAll('input[data-imp]:checked')].map(c=>c.dataset.imp);
  if(!paths.length){ flash('没有勾选要导入的文件'); return; }
  $('#impGo').disabled=true; $('#impGo').textContent='导入中…';
  const r=await post('/api/import',{paths});
  $('#mask').classList.remove('on');
  const ok=r.results.filter(x=>x.status==='ok').length;
  const skip=r.results.filter(x=>x.status==='skip').length;
  const err=r.results.filter(x=>x.status==='err');
  S.scope='all'; S.mode='all';S.q='';$('#q').value='';S.sel=-1;
  B.rule=null;B.rows=[];B.sel=new Set();B.lastBatch=null;B.lastBatchIds=[];B.open=new Set();B.ed={};B.pend={};
  S.opts=await api('/api/options');
  await refreshState(); await load();
  if(S.rows.length)openRow(0);
  let msg='已导入 '+ok+' 个包'+(skip?('（'+skip+' 个已导入跳过）'):'');
  if(err.length)msg+='；'+err.length+' 个失败：'+err.map(e=>e.msg).join(' / ');
  flash(msg);
}
$('#bImport').onclick=()=>showImport();
$('#dlgClose').onclick=()=>$('#mask').classList.remove('on');
$('#mask').onclick=e=>{if(e.target===$('#mask'))$('#mask').classList.remove('on');};
$('#bExport').onclick=async()=>{
  const scopeTxt=(S.scope==='all')?'全部已导入包':('包「'+S.scope.slice(4)+'」');
  if(!confirm('导出并回写 '+scopeTxt+'？\n每个包会各自生成审核明细 CSV + 统计 TXT（在各自的 _审核工作区 里）。'))return;
  const r=await post('/api/export',{scope:S.scope});
  if(!r.ok){alert('导出失败：'+r.msg);return;}
  const lines=r.files.map(f=>
    '【'+f.pkg+'】\n  '+f.csv+'\n  '+f.txt+'（改动 '+f.rows+' 条）').join('\n\n');
  flash('已导出 '+r.files.length+' 个包');
  alert('已导出（各包独立回写，原始 .mdb 未动）：\n\n'+lines);
};
$('#bDeliver').onclick=async()=>{
  const names=(S.packs||[]).map(p=>p.name);
  if(!names.length){alert('请先导入数据包');return;}
  let tgt=names[0];
  if(names.length>1){
    tgt=prompt('要导出哪个包的交付包？\n（可选：'+names.join('、')+'）',names[0]);
    if(!tgt) return;
    if(names.indexOf(tgt)<0){alert('没有这个包：'+tgt);return;}
  }
  if(!confirm('生成「'+tgt+'」的交付包？\n\n'+
      '会复制一份 .mdb 并加上「审核结论」列：\n'+
      '　未改动　= 审过，分类号和关键词都没改\n'+
      '　已改动　= 审过，改了分类号或关键词\n'+
      '　（空）　= 还没审\n\n'+
      '这样你用原来的审核工具打开，按「审核结论」分组就能数出各多少条。\n'+
      '你正在审核的工作副本不受影响。'))return;
  const r=await post('/api/deliver',{pack:tgt,add_mark:true});
  if(!r.ok){alert('生成失败：'+r.msg);return;}
  const st=r.stats||{};
  flash('交付包已生成');
  alert('交付包已生成：\n\n'+r.path+'\n\n'+
    '总记录 '+st.total+' 条\n'+
    '已审 '+st.reviewed+' 条\n'+
    '　未改动 '+st.unchanged+' 条\n'+
    '　已改动 '+st.changed+' 条\n'+
    '未审 '+st.unreviewed+' 条\n\n'+
    (r.txt?('统计文件：\n'+r.txt+'\n\n'):'')+
    (names.length>1
      ? '提示：还有 '+(names.length-1)+' 个包没出交付包。\n全部出完以后，点右上角「清屏」可以一次关掉所有包。'
      : '提示：全部包都出完了，点右上角「清屏」可以一次关掉所有包，界面回到空白。'));
};
/* 清屏（v11.19）：她做完交付后要"退出界面"，但界面还撑着 5 个包的数据，
   只能一个包一个 × 地关。这里给一个一键腾空的入口。
   刻意只关包、**不删任何文件**，确认框里把这一点写清楚，她才敢点。 */
$('#bClear').onclick=async()=>{
  const names=(S.packs||[]).map(p=>p.name);
  if(!names.length){alert('界面已经是空的（没有打开的数据包）。');return;}
  if(!confirm('清屏：关闭全部 '+names.length+' 个数据包？\n\n'+
      names.join('、')+'\n\n'+
      '· 不会删任何文件：每个包的工作副本和审核进度都留在 _审核工作区 里\n'+
      '· 界面回到空白状态，下次要用重新「导入数据包」就能接着审\n'+
      '· 已经生成的交付包（*_标引完成.mdb）不受影响'))return;
  const r=await post('/api/close',{all:true});
  if(!r.ok){alert('清屏失败：'+(r.msg||'未知错误'));return;}
  // 最干净、最不容易漏的复位方式就是刷一次页面：
  // 服务端此刻已经没包了，刷新后所有面板（列表/详情/整表/批量）自然回到初始态，
  // 不用挨个去重置前端状态（漏一处就会留下幽灵数据）。
  location.reload();
};
$('#q').addEventListener('input',e=>{S.q=e.target.value;clearTimeout(window._qt);window._qt=setTimeout(async ()=>{S.sel=-1;await load();syncDetailToList();},220);});

document.addEventListener('keydown',e=>{
  if($('#mask').classList.contains('on')){if(e.key==='Escape')$('#mask').classList.remove('on');return;}
  if(MODE!=='one') return;    // 整表/批量模式不抢键盘
  const t=e.target.tagName;
  if(t==='INPUT'||t==='TEXTAREA'||t==='SELECT'){
    if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();save(false);}
    return;
  }
  if(e.key==='j'||e.key==='ArrowDown'){e.preventDefault();if(S.sel<S.rows.length-1)openRow(S.sel+1);}
  else if(e.key==='k'||e.key==='ArrowUp'){e.preventDefault();if(S.sel>0)openRow(S.sel-1);}
  else if(e.key==='Enter'){e.preventDefault();if(S.d)save(true);}
  else if(e.key==='/'){e.preventDefault();$('#q').focus();}
  else if(e.key==='o'){e.preventDefault();showImport();}
});

(async function init(){
  const st=await api('/api/state');
  S.packs=st.packs||[];
  if(st.opened){
    $('#rvin').value=st.reviewer||'安昕';
    S.opts=await api('/api/options');
    await load(); if(S.rows.length)openRow(0);
  }else{
    drawPkgBar(); drawTabs(); drawStats();
  }
  checkBuild(); setInterval(checkBuild,30000);   // 旧页面自检：服务端换了新版就提示刷新
})();

/* ── 版本自检：避免一直用旧 DOM 干活（改动没生效多半是这个） ── */
function checkBuild(){
  api('/api/state').then(r=>{
    if(!r||!r.build||r.build===PAGE_BUILD) return;
    if($('#upBar')) return;
    const d=document.createElement('div'); d.id='upBar';
    d.style.cssText='position:fixed;top:0;left:0;right:0;z-index:200;background:var(--red);color:#fff;'+
      'font-size:12.5px;padding:7px 14px;display:flex;gap:12px;align-items:center;justify-content:center';
    d.innerHTML='工具已更新到 <b>'+esc(r.build)+'</b>，你现在这页还是旧的（'+esc(PAGE_BUILD)+'）——新改动没生效'+
      '<button onclick="location.reload()" style="background:#fff;color:#A32B23;border:0;padding:3px 12px;'+
      'border-radius:4px;cursor:pointer;font-size:12.5px">点此刷新</button>';
    document.body.appendChild(d);
  }).catch(()=>{});
}
</script>
</body>
</html>
"""


# ---------------------------------------------------------------- main

def main():
    global DEFAULT_DIR
    port, open_browser = PORT, True
    for a in sys.argv[1:]:
        if a == "--no-browser":
            open_browser = False
        elif a.startswith("--port="):
            try:
                port = int(a.split("=", 1)[1])
            except Exception:
                pass
        elif os.path.isdir(a):
            DEFAULT_DIR = os.path.normpath(a)

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    url = "http://127.0.0.1:%d/" % port
    print("=" * 56)
    print("  审核修订工具 MVP")
    print("=" * 56)
    print("  地址：%s" % url)
    print("  默认目录：%s" % DEFAULT_DIR)
    print("  机检引擎：%s" % ("已加载" if eng else "未加载（基础规则）"))
    print("  注意：原始包不会被修改，自动建工作副本")
    print("=" * 56)
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出")


if __name__ == "__main__":
    main()
