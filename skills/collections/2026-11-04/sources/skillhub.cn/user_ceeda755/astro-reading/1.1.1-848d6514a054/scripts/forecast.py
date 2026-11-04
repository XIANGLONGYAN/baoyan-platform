# -*- coding: utf-8 -*-
"""forecast.py — 运势推算层（本命盘的「当下」与「接下来」）

natal.py 算的是**静态**的盘：你出生那一刻天体的位置。那是「格局」。
本模块算的是**动态**的行运：天上现在的星走到你盘子里的哪一处、持续多久、
什么时候精确、影响哪个领域。这才是「运势」。

四层结构，从慢到快：

  1. 年运小限（Profection）——希腊化最古老也最正统的年运法。
     年龄每长一岁，小限宫顺移一宫，宫主星即「年主星」。
     尺度和「人生阶段」对齐，不需要任何行运数据。

  2. 行运过宫（transit houses）——外行星现在走过本命第几宫。
     土星过一宫约 2.5 年、木星约 1 年。这一层是「这几年的主题」。

  3. 行运窗口（transit windows）——行运星与**本命点**的相位，
     连同它「何时进入容许度、何时精确、何时离开」。
     这一层回答「什么时候」。

  4. 分领域（domains）——把上面三层按事业/财/感情/家庭/健康/学习/人际
     重新归拢。占星里「宫位」本来就是领域，这一步只是把已有的东西
     按人话重新排一遍，不新增任何判断。

设计立场（与同族技能一致）：
    * **只做计算与结构整理，不判吉凶。** 土星过境是「压力」还是「淬炼」，
      取决于看的人；本模块只如实报出「土星过境，持续约 X 个月，精确于 Y 日」。
    * **排序必须按「影响量级」，不能按容许度。** 月亮三分天王（几小时散）
      和土星合中天（几年一遇）在容许度上可能只差 3°，量级却差三个数量级。
      按容许度排会把最重要的信息埋到第 19 行——这是最初的实现犯过的错。
    * **时间尺度要实测，不靠感觉。** 窗口长度由逐日扫描算出来
      （土星的行运窗口动辄二百多天），而不是写死一个「约几个月」。
    * **缺输入就缺，不补。** 没有上升点（出生时间未知）就没有宫位，
      也就没有小限与分领域——如实说缺，不要拿太阳星座顶替。
"""
from __future__ import annotations

import math
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import astro  # noqa: E402

FILE_VERSION = "1.1.0"

# ------------------------------------------------------------------ 基本参数

# 参与「关键节点时间轴」的行星。只收外行星：
#   它们的行运以「月」到「年」为单位，才够格叫「节点」。
#   月亮一天走 13°，逐日扫描会整个跳过它；火星一天 0.5°，一年十几个相位，
#   放进时间轴只会把真正的大事冲淡。快行星的作用放在「当下快照」里看。
SLOW_PLANETS = ["木星", "土星", "天王", "海王"]

# 快行星：只出现在「当下」这一层
FAST_PLANETS = ["太阳", "水星", "金星", "火星", "月亮"]

ALL_TRANSIT_PLANETS = FAST_PLANETS + SLOW_PLANETS

# 行运的作用时长——把角度翻译成「这件事会持续多久」。
# 这是整套占星解读里最容易被忽略、却最影响体感的一条：
# 「月亮合本命太阳」睡一觉就过去了，「土星合本命太阳」要顶两年多。
DURATION = {
    "月亮": "数小时（睡一觉就过去）",
    "水星": "一两天",
    "金星": "一两天",
    "太阳": "两三天",
    "火星": "一两周",
    "木星": "数周至数月",
    "土星": "数月至一年以上",
    "天王": "一年以上（因逆行反复，常更久）",
    "海王": "一年以上（因逆行反复，常更久）",
}

# 评分三因子：影响量级 = 行运星 × 相位 × 本命受点 × 紧密程度
#
#   RATE_W —— 行运星的量级。按「作用持续时间」给分，不按「吉凶」。
#             土星权重最高（10）不是因为它坏，而是因为它慢：
#             一次土星行运可以覆盖两年多的人生，量级天然最大。
#   ASP_W  —— 相位强度。合相最强（两股力合并）；对分/刑相是「事件型」，
#             强度高但性质紧张；三分/六分是「顺遂型」，力量反而弱。
#   PT_W   —— 本命受点的权重。太阳/月亮/上升/中天是盘的骨架，
#             打在它们身上和打在外行星身上的意义完全不同。
RATE_W = {
    "月亮": 1.0, "水星": 2.0, "金星": 2.0, "太阳": 2.5, "火星": 4.0,
    "木星": 8.0, "土星": 10.0, "天王": 7.0, "海王": 6.0,
}
ASP_W = {"合相": 1.00, "对分": 0.95, "刑相": 0.90, "三分": 0.78, "六分": 0.58}
PT_W = {
    "太阳": 1.00, "月亮": 0.90, "上升": 0.95, "中天": 0.95,
    "水星": 0.62, "金星": 0.70, "火星": 0.70,
    "木星": 0.72, "土星": 0.72, "天王": 0.55, "海王": 0.55,
}

# 量级分级阈值（由实际样本的分数分布标定，见 README）
GRADE_STRONG = 4.5     # ★★★ 人生级
GRADE_MID = 1.8        # ★★ 值得留意

# 分领域：宫位 → 人话。宫位本身就是占星的领域划分，这里不新增判断，
# 只把「第 2 宫」翻译成「财富」以便阅读。
DOMAINS = [
    ("事业与社会地位", [10, 6, 2], ["中天", "太阳"],
     "职位、事业方向、社会评价、谋生方式"),
    ("财富与资源", [2, 8], [],
     "收入、储蓄、他人之财、投资与债务"),
    ("感情与伴侣", [7, 5], ["金星", "月亮"],
     "婚恋、亲密关系、合作与契约、恋爱的乐趣"),
    ("家庭与居所", [4], ["月亮"],
     "家宅、父母、居住地、内在的根基"),
    ("健康与日常", [6, 1], ["上升"],
     "体质、作息、慢性问题、日常劳作"),
    ("学习与远行", [9, 3], ["水星"],
     "学业、考试、长途旅行、进修、文书"),
    ("人际与团体", [11], [],
     "朋友、同侪、社团、贵人、愿望"),
    ("内在与隐忧", [12], [],
     "需要独处与放下的部分、幕后之事、消耗"),
]


# ------------------------------------------------------------------ 小工具

def _signed_diff(a, b):
    """a − b 折算到 (−180, 180]。用于判断顺逆行、算有符号角距。"""
    d = (a - b) % 360.0
    return d - 360.0 if d > 180.0 else d


def _angdist(a, b):
    """两天体的角距离（0–180°），不带方向。"""
    return abs(_signed_diff(a, b))


def _jd_to_dt(jd):
    return datetime(1970, 1, 1) + timedelta(days=jd - 2440587.5)


def _dt_to_jd(dt):
    return 2440587.5 + (dt - datetime(1970, 1, 1)).total_seconds() / 86400.0


def _d(jd):
    """JD → 'YYYY-MM-DD'。"""
    return _jd_to_dt(jd).strftime("%Y-%m-%d")


def _retrograde(name, jd):
    """顺逆行：用前后各半天位置的差判断，比查表稳。"""
    try:
        a = astro.planet_longitude(name, jd - 0.5)
        b = astro.planet_longitude(name, jd + 0.5)
    except KeyError:
        return False
    return _signed_diff(b, a) < 0


def _orb_cap(tr_name, natal_name):
    """该组合的容许度上限。取两端的较小值——这是通行的保守做法。"""
    orbs = getattr(astro, "DEFAULT_ORBS", None) or {}
    return min(orbs.get(tr_name, 6.0), orbs.get(natal_name, 6.0))


def natal_points(chart):
    """本命盘上可作为行运受点的黄经表。"""
    pts = {}
    for n, b in (chart.get("points") or {}).items():
        if isinstance(b, dict) and "lon" in b:
            pts[n] = b["lon"]
    ang = chart.get("angles") or {}
    for k, label in (("ASC", "上升"), ("MC", "中天")):
        if k in ang and "lon" in ang[k]:
            pts[label] = ang[k]["lon"]
    return pts


def house_of_longitude(chart, lon):
    """给定黄经，落在本命第几宫。无宫位（缺出生时间）返回 None。

    不假设分宫制：直接读 houses 里的宫头黄经，找 30° 区间。
    整宫制与等宫制的区间宽度都是 30°，所以同一段代码通用。
    """
    h = chart.get("houses")
    if not h or not h.get("list"):
        return None
    for item in h["list"]:
        c = item["cusp"]
        cusp_lon = c["lon"] if isinstance(c, dict) else float(c)
        if astro.norm360(lon - cusp_lon) < 30.0:
            return item["no"]
    return None


def _score(tr_name, aspect, natal_name, orb):
    """影响量级评分。orb 越紧分越高，但量级由行星与相位主导。"""
    cap = _orb_cap(tr_name, natal_name)
    tight = max(0.0, 1.0 - orb / cap) if cap > 0 else 0.0
    return (RATE_W.get(tr_name, 3.0)
            * ASP_W.get(aspect, 0.6)
            * PT_W.get(natal_name, 0.6)
            * (0.35 + 0.65 * tight))


def grade(score):
    if score >= GRADE_STRONG:
        return "★★★"
    if score >= GRADE_MID:
        return "★★"
    return "★"


# ------------------------------------------------------------------ 一、年运小限

def annual_profection(chart, now_date=None):
    """年运小限（Annual Profection）——希腊化占星最核心的年运工具。

    规则极简：第 1 宫管 1 岁，第 2 宫管 2 岁……第 12 宫管 12 岁，
    13 岁回到第 1 宫，如此循环。当年的那一宫称为「小限宫」，
    该宫宫头的**守护星**即当年的「年主星」（Lord of the Year）。

    传统读法：年主星在本命盘里的位置与状态，就是这一年的主旋律 ——
    它落在哪一宫，事情就发生在哪个领域；它得庙旺则顺、落陷则吃力。

    需要上升点（即需要出生时间）。没有就返回 None，不拿太阳星座顶替 ——
    太阳星座推年运是另一套东西（太阳返照盘），混淆比缺失更坏。
    """
    now = now_date or datetime.now()
    if isinstance(now, str):
        now = datetime.strptime(now, "%Y-%m-%d")

    inp = chart.get("input") or {}
    try:
        by, bm, bd = [int(v) for v in inp["date"].split("-")]
    except (KeyError, ValueError):
        return None

    asc = (chart.get("angles") or {}).get("ASC")
    if not asc or "sign" not in asc:
        return None

    age = now.year - by
    if (now.month, now.day) < (bm, bd):
        age -= 1                       # 今年生日还没到
    if age < 0:
        return None

    house_no = (age % 12) + 1
    signs = list(astro.SIGNS)
    asc_idx = signs.index(asc["sign"])
    sign = signs[(asc_idx + house_no - 1) % 12]

    # 年主星用的是传统（Dorothean）守护关系。天王/海王/冥王是 18 世纪后
    # 才发现的，年主星是古典技法，必须用传统守护星，否则技法内部就不自洽。
    from natal import SIGN_META, DIGNITY            # 延迟导入，避免循环依赖
    ruler = SIGN_META[sign]["ruler"]

    out = {
        "age": age,
        "house": house_no,
        "sign": sign,
        "ruler": ruler,
        "ruler_modern": SIGN_META[sign]["ruler_mod"],
        "from_birthday": (now.month, now.day) >= (bm, bd),
    }

    # 年主星在本命盘的状态
    rb = (chart.get("points") or {}).get(ruler)
    if rb:
        out["ruler_pos"] = rb.get("text")
        out["ruler_house"] = rb.get("house")
        out["ruler_house_name"] = rb.get("house_name")
        out["ruler_dignity"] = rb.get("dignity") or ""
        out["ruler_retro"] = bool(rb.get("retrograde"))
    else:
        out["ruler_pos"] = None

    # 小限宫里本来就坐着哪些本命星（传统上这是「这一年你的资源」）
    sitting = []
    for n, b in (chart.get("points") or {}).items():
        if isinstance(b, dict) and b.get("house") == house_no:
            sitting.append(n)
    out["occupants"] = sitting

    # 小限宫宫头的传统宫主星（与年主星同一颗，此处显式说明以便阅读）
    hl = ((chart.get("houses") or {}).get("list") or [])
    for item in hl:
        if item.get("no") == house_no:
            out["house_name"] = item.get("name")
            out["house_key"] = item.get("key")
            out["house_desc"] = item.get("desc")
            out["kind"] = item.get("kind")
            break
    return out


# ------------------------------------------------------------------ 二、当下快照

def transit_snapshot(chart, jd):
    """当下天象：每颗星的落座、是否逆行、落在本命第几宫。"""
    rows = []
    for name in ALL_TRANSIT_PLANETS:
        try:
            lon = astro.planet_longitude(name, jd)
        except KeyError:
            continue
        rows.append({
            "name": name,
            "lon": lon,
            "pos": astro.format_position(lon),
            # 注意 astro.sign_of() 返回的是 dict（含 sign/index/deg/lon），
            # 不是字符串——曾经直接把它当星座名用，输出里出现整坨字典。
            "sign": astro.sign_of(lon)["sign"],
            "retro": _retrograde(name, jd),
            "house": house_of_longitude(chart, lon),
            "duration": DURATION.get(name, ""),
        })
    return rows


def current_aspects(chart, jd):
    """当下生效的行运相位，**按影响量级排序**（不是按容许度）。

    这是最初版本最要命的一处错：按 orb 排，于是「月亮三分天王」（当天就散）
    排在「土星合中天」（几年一遇）前面，读者看到的第一行是最不重要的一条。
    """
    natal = natal_points(chart)
    out = []
    for name in ALL_TRANSIT_PLANETS:
        try:
            tl = astro.planet_longitude(name, jd)
        except KeyError:
            continue
        for nn, nl in natal.items():
            diff = _angdist(tl, nl)
            for asp, deg in astro.ASPECTS:
                orb = abs(diff - deg)
                if orb <= _orb_cap(name, nn):
                    out.append({
                        "transit": name, "natal": nn, "aspect": asp,
                        "angle": round(diff, 2), "orb": round(orb, 2),
                        "score": round(_score(name, asp, nn, orb), 2),
                        "duration": DURATION.get(name, ""),
                        "transit_retro": _retrograde(name, jd),
                    })
                    break
    out.sort(key=lambda x: -x["score"])
    return out


# ------------------------------------------------------------------ 三、行运窗口（时间轴）

def _daily_lons(name, jd0, days):
    return [astro.planet_longitude(name, jd0 + i) for i in range(days + 1)]


def transit_windows(chart, jd_now, months=12, back_days=200):
    """扫描行运窗口：某行运星与某本命点的相位，从进容许度到出容许度的整段。

    为什么要「窗口」而不只是「精确时刻」：
      * 精确时刻只告诉你「哪一天」，窗口告诉你「哪几个月」——
        后者才是人真正需要的（「这段时间要注意」而非「这天要注意」）。
      * 窗口长度是**实测**的，不是写死的经验值。土星的行运窗口动辄两百多天，
        木星几十天，这个数量级差异本身就是最重要的信息。
      * 逆行会让同一组相位**三次经过**，表现为一个长窗口里的多个精确点。
        这是传统里的重点（反复打磨），必须如实呈现，不能被去重掉。
    """
    days = int(months * 30.44) + int(back_days)
    jd0 = jd_now - back_days
    natal = natal_points(chart)
    # 只扫骨架点，避免 4 星 × 10 点 × 5 相位 = 200 组把时间轴淹没
    KEY_NATAL = [n for n in ("太阳", "月亮", "上升", "中天", "金星", "火星", "水星")
                 if n in natal]

    windows = []
    for name in SLOW_PLANETS:
        try:
            lons = _daily_lons(name, jd0, days)
        except KeyError:
            continue
        for nn in KEY_NATAL:
            nl = natal[nn]
            cap = _orb_cap(name, nn)
            for asp, deg in astro.ASPECTS:
                h = [abs(_angdist(l, nl) - deg) for l in lons]
                # 先切出「h <= 容许度」的连续区段
                i = 0
                while i < len(h):
                    if h[i] > cap:
                        i += 1
                        continue
                    j = i
                    while j + 1 < len(h) and h[j + 1] <= cap:
                        j += 1
                    seg = h[i:j + 1]
                    if len(seg) >= 3:
                        peaks = []
                        for k in range(1, len(seg) - 1):
                            if seg[k] <= seg[k - 1] and seg[k] < seg[k + 1]:
                                peaks.append(i + k)
                        if peaks:
                            best = min(seg)
                            sc = _score(name, asp, nn, best)
                            windows.append({
                                "transit": name, "natal": nn, "aspect": asp,
                                "start": _d(jd0 + i), "end": _d(jd0 + j),
                                "start_jd": jd0 + i, "end_jd": jd0 + j,
                                "days": j - i,
                                "exact": [_d(jd0 + k) for k in peaks],
                                "passes": len(peaks),
                                "closest": round(best, 2),
                                "score": round(sc, 2),
                                "grade": grade(sc),
                                "active": (jd0 + i) <= jd_now <= (jd0 + j),
                            })
                    i = j + 1
    windows.sort(key=lambda w: -w["score"])
    return windows


def _sign_house_changes(chart, jd0, days):
    """外行星的换座 / 换本命宫事件。

    整宫制下「换座」与「换宫」必然同时发生（宫头恒在星座 0°），
    所以合并成一条事件；等宫制下两者会错开，故分开判定再按日期合并。
    """
    events = []
    for name in SLOW_PLANETS:
        try:
            lons = _daily_lons(name, jd0, days)
        except KeyError:
            continue
        prev_idx = None
        prev_house = None
        for i, lon in enumerate(lons):
            # 比较**星座序号**而不是 sign_of() 的返回对象：
            # 后者每天都是新造的 dict，即使星座没变也永不相等，
            # 于是每天都在报「换座」——踩过一次。
            sg_idx = int(astro.norm360(lon) // 30)
            sg = astro.SIGNS[sg_idx]
            hs = house_of_longitude(chart, lon)
            jd = jd0 + i
            if prev_idx is not None and sg_idx != prev_idx:
                events.append({
                    "jd": jd, "date": _d(jd), "star": name, "kind": "换座",
                    "text": "%s进入%s" % (name, sg),
                    "detail": "由 %s 进入 %s" % (astro.SIGNS[prev_idx], sg),
                    "score": RATE_W.get(name, 3.0) * 0.55,
                    "grade": grade(RATE_W.get(name, 3.0) * 0.55),
                })
            if prev_house is not None and hs is not None and hs != prev_house:
                events.append({
                    "jd": jd, "date": _d(jd), "star": name, "kind": "换宫",
                    "text": "%s进入本命第%d宫" % (name, hs),
                    "detail": "由第 %d 宫进入第 %d 宫" % (prev_house, hs),
                    "score": RATE_W.get(name, 3.0) * 0.6,
                    "grade": grade(RATE_W.get(name, 3.0) * 0.6),
                })
            prev_idx, prev_house = sg_idx, hs
    return events


def timeline(chart, jd_now, months=12, windows=None):
    """未来 N 个月的关键节点（换座 / 换宫 / 行运相位精确点）。

    `windows` 可由调用方传入以复用扫描结果——同一批逐日位置序列
    算两遍没有意义（原本就是这么写的，白跑一次 2000+ 次位置求解）。
    """
    days = int(months * 30.44)
    natal = natal_points(chart)
    KEY_NATAL = [n for n in ("太阳", "月亮", "上升", "中天", "金星", "火星", "水星")
                 if n in natal]

    events = _sign_house_changes(chart, jd_now, days)

    # 相位精确点：取自窗口扫描（那里已经算过精确点，不必重算）
    if windows is None:
        windows = transit_windows(chart, jd_now, months=months)
    for w in windows:
        for d in w["exact"]:
            try:
                dt = datetime.strptime(d, "%Y-%m-%d")
            except ValueError:
                continue
            jd = _dt_to_jd(dt)
            if jd < jd_now - 1:
                continue
            events.append({
                "jd": jd, "date": d, "star": w["transit"], "kind": "相位",
                "text": "行运%s %s 本命%s" % (w["transit"], w["aspect"], w["natal"]),
                "detail": "窗口 %s 至 %s，共约 %d 天%s"
                          % (w["start"], w["end"], w["days"],
                             "，逆行致 %d 次经过" % w["passes"] if w["passes"] > 1 else ""),
                "score": w["score"],
                "grade": w["grade"],
                "aspect": w["aspect"], "natal": w["natal"],
            })

    # 合并同一天的事件（整宫制下换座与换宫同日，若不合并会出现两条重复）
    merged = {}
    for e in events:
        key = (e["date"], e["star"])
        if key in merged:
            m = merged[key]
            if e["kind"] != m["kind"]:
                m["text"] = m["text"] + "，" + e["text"]
                m["detail"] = m["detail"] + "；" + e["detail"]
                m["kind"] = "换座+换宫"
                m["score"] = max(m["score"], e["score"])
        else:
            merged[key] = dict(e)
    out = sorted(merged.values(), key=lambda x: x["jd"])
    return out


# ------------------------------------------------------------------ 四、分领域

def by_domain(chart, jd, windows, aspects):
    """把行运按领域归拢。宫位即领域，这里只做归类，不新增判断。"""
    houses = ((chart.get("houses") or {}).get("list") or [])
    snap = transit_snapshot(chart, jd)
    natal = chart.get("points") or {}

    out = []
    for label, hnos, pts, desc in DOMAINS:
        # 本命：这些宫里坐着哪些星（带宫号，因为一个领域常含多宫）
        sitting = ["%s（第%d宫）" % (n, b["house"]) for n, b in natal.items()
                   if isinstance(b, dict) and b.get("house") in hnos]
        # 本命：这些宫的宫主星是谁（宫主星 = 该领域的「代言人」）
        rulers = []
        for item in houses:
            if item.get("no") in hnos:
                r = item.get("ruler")
                rb = natal.get(r) or {}
                rulers.append({
                    "house": item["no"], "ruler": r,
                    "pos": rb.get("text"), "house_of_ruler": rb.get("house"),
                })
        # 当下：哪些行运星正走在这一区
        active = [s for s in snap if s.get("house") in hnos]
        # 行运相位：打在本领域关联点 或 该区宫主星身上的
        ruler_names = [r["ruler"] for r in rulers]
        hits = [a for a in aspects
                if a["natal"] in pts or a["natal"] in ruler_names]
        # 未来节点：取**基准日之后**最近的那个精确点。
        # 不能写 events[0] —— 那按量级排序，可能是一段已经结束的窗口：
        # 外行星逆行会把同一组相位切成前后两段（土星合中天就有 2026-04
        # 与 2026-12 两段），直接取第一条，会在「往后看」的表里
        # 冒出一个过去的日期，读者第一眼就会觉得算错了。
        evs = [w for w in windows
               if w["natal"] in pts or w["natal"] in ruler_names]
        today = _d(jd)
        nxt, nxt_w = None, None
        for w in evs:
            for dt in w["exact"]:
                if dt >= today and (nxt is None or dt < nxt):
                    nxt, nxt_w = dt, w
        out.append({
            "label": label, "desc": desc, "houses": hnos,
            "sitting": sitting, "rulers": rulers,
            "active": active, "hits": hits[:6], "events": evs[:5],
            "next_event": ({"date": nxt, "transit": nxt_w["transit"],
                            "aspect": nxt_w["aspect"], "natal": nxt_w["natal"]}
                           if nxt else None),
        })
    return out


# ------------------------------------------------------------------ 总入口

def build_forecast(chart, now_date=None, months=12):
    """组装完整运势数据。返回 dict，供 interpret / report 渲染。"""
    now = now_date or datetime.now()
    if isinstance(now, str):
        now = datetime.strptime(now, "%Y-%m-%d")
    jd_now = _dt_to_jd(now.replace(hour=12, minute=0, second=0, microsecond=0))

    has_houses = bool((chart.get("houses") or {}).get("list"))
    out = {
        "as_of": now.strftime("%Y-%m-%d"),
        "months": months,
        "has_houses": has_houses,
        "profection": annual_profection(chart, now),
        "snapshot": transit_snapshot(chart, jd_now),
        "aspects": current_aspects(chart, jd_now),
    }
    out["windows"] = transit_windows(chart, jd_now, months=months)
    out["timeline"] = timeline(chart, jd_now, months=months, windows=out["windows"])
    out["domains"] = by_domain(chart, jd_now, out["windows"], out["aspects"])
    return out


# ------------------------------------------------------------------ CLI

def _print_forecast(f):
    print("=" * 74)
    print("运势推算   基准日 %s   未来 %d 个月" % (f["as_of"], f["months"]))
    print("=" * 74)

    pf = f["profection"]
    if pf:
        print("【年运小限】%d 岁 → 第 %d 宫（%s）　年主星：%s"
              % (pf["age"], pf["house"],
                 pf.get("house_key") or pf.get("house_name", ""), pf["ruler"]))
        if pf.get("ruler_pos"):
            print("            年主星本命位置：%s（第 %s 宫）%s"
                  % (pf["ruler_pos"], pf.get("ruler_house"),
                     ("，" + pf["ruler_dignity"]) if pf.get("ruler_dignity") else ""))
        if pf.get("occupants"):
            print("            小限宫内本命星：" + "、".join(pf["occupants"]))
    else:
        print("【年运小限】缺上升点（需出生时间），本次不计算。")

    print("-" * 74)
    print("【当下行运相位】按影响量级排序（不是按容许度）")
    for a in f["aspects"][:18]:
        print("  %-3s 行运%-4s%s %-4s 本命%-4s  容许度 %4.2f°  %s"
              % (grade(a["score"]), a["transit"],
                 "逆" if a["transit_retro"] else "  ",
                 a["aspect"], a["natal"], a["orb"], a["duration"]))

    print("-" * 74)
    print("【正在生效的慢行星行运】（窗口横跨今日）")
    act = [w for w in f["windows"] if w["active"]]
    if act:
        for w in act[:10]:
            print("  %-3s 行运%-4s %-4s 本命%-4s  %s → %s（%d 天，精确点 %s）"
                  % (w["grade"], w["transit"], w["aspect"], w["natal"],
                     w["start"], w["end"], w["days"], "、".join(w["exact"])))
    else:
        print("  无")

    print("-" * 74)
    print("【未来 %d 个月关键节点】" % f["months"])
    for e in f["timeline"]:
        g = e.get("grade") or grade(e["score"])
        print("  %s  %-3s %-22s %s" % (e["date"], g, e["text"], e["detail"]))
    print("=" * 74)


def main():
    import argparse
    import json
    ap = argparse.ArgumentParser(description="星座运势推算（行运 / 小限 / 时间轴）")
    ap.add_argument("--chart", required=True, help="natal.py --out 产出的 json")
    ap.add_argument("--date", default=None, help="基准日 YYYY-MM-DD，默认今天")
    ap.add_argument("--months", type=int, default=12, help="向前推算的月数")
    ap.add_argument("--json", action="store_true", help="另存 JSON")
    args = ap.parse_args()

    with open(args.chart, "r", encoding="utf-8") as fp:
        chart = json.load(fp)
    f = build_forecast(chart, args.date, args.months)
    _print_forecast(f)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fp:
            json.dump(f, fp, ensure_ascii=False, indent=1)
        print("JSON 已写入 %s" % args.json)


if __name__ == "__main__":
    main()
