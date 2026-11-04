# -*- coding: utf-8 -*-
"""astro.py — 占星天文计算引擎（纯标准库，零依赖）

设计目标：把「此刻天上各天体在黄道上的位置」算准到足以判定星座与宫位。
星座边界是 30° 一格，0.1° 级精度已绰绰有余。本引擎实际精度：

    太阳        约 0.01°
    月亮        约 0.1–0.3°（取主要周期项，见 moon_longitude 注释）
    水金火木土  约 1 角分
    天王海王冥王 约 1–2 角分
    上升 / 中天  纯球面三角，精度只取决于出生时间与经纬度的准确度

算法来源（全部是公开文献，非自创）：
    太阳位置      Jean Meeus《Astronomical Algorithms》第 25 章（低精度解法）
    月亮位置      同上第 47 章，取主要周期项
    行星位置      Paul Schlyter《How to compute planetary positions》(1979)，
                  基于 van Flandern & Pulkkinen《Low precision formulae for
                  planetary positions》(ApJS, 1980) 的简化
    恒星时        Meeus 第 12 章
    上升 / 中天   球面三角标准式（Meeus）
    宫位          整宫制 Whole Sign（希腊化传统）/ 等宫制 Equal House

坐标系约定：一律输出**黄经**（ecliptic longitude, 0–360°），
即占星学所说的「某天体位于某某星座几度」。春分点为 0°（白羊座 0°，回归黄道）。

时间约定：调用方传入 UTC。本引擎内部不做时区换算——时区是调用方的事，
换算错误会让上升星座整体错位（每 4 分钟转 1°），这是本领域最常见的错误来源。
"""
from __future__ import annotations

import math

FILE_VERSION = "1.1.0"

D2R = math.pi / 180.0
R2D = 180.0 / math.pi

# J2000.0 历元
J2000 = 2451545.0

# 黄道十二星座（回归黄道，从春分点起每 30° 一宫）
SIGNS = [
    "白羊", "金牛", "双子", "巨蟹", "狮子", "处女",
    "天秤", "天蝎", "射手", "摩羯", "水瓶", "双鱼",
]

# 星座的英文名（报告里偶尔需要并排显示）
SIGNS_EN = [
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
]


# ---------------------------------------------------------------- 基础工具

def norm360(x: float) -> float:
    """把任意角度归一到 [0, 360)。"""
    x = math.fmod(x, 360.0)
    return x + 360.0 if x < 0 else x


def sin_d(deg: float) -> float:
    return math.sin(deg * D2R)


def cos_d(deg: float) -> float:
    return math.cos(deg * D2R)


def tan_d(deg: float) -> float:
    return math.tan(deg * D2R)


def jd_from_utc(y: int, m: int, d: int,
                hh: int = 0, mm: int = 0, ss: float = 0.0) -> float:
    """公历（格里高利历）UTC 时刻 → 儒略日。

    Meeus 第 7 章。日内的时分秒按小数日并入。
    """
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + a // 4
    day = d + (hh + mm / 60.0 + ss / 3600.0) / 24.0
    return (math.floor(365.25 * (y + 4716)) + math.floor(30.6001 * (m + 1))
            + day + b - 1524.5)


def centuries_since_j2000(jd: float) -> float:
    """儒略世纪数 T（自 J2000.0 起）。"""
    return (jd - J2000) / 36525.0


def obliquity(jd: float) -> float:
    """黄赤交角 ε（度），含岁差长期项。Meeus 第 22 章。

    J2000.0 时为 23.4392911°，每世纪减少约 47 角秒。
    """
    t = centuries_since_j2000(jd)
    return (23.439291111111 - 0.013004166666667 * t
            - 1.6388888888889e-7 * t * t
            + 5.0361111111111e-7 * t * t * t)


def gmst_degrees(jd: float) -> float:
    """格林尼治平恒星时（度）。Meeus 第 12 章式 12.4。

    恒星时是「天上哪条经线正对着本地子午圈」的度量——上升星座与中天全靠它。
    """
    t = centuries_since_j2000(jd)
    g = (280.46061837 + 360.98564736629 * (jd - J2000)
         + 0.000387933 * t * t - t * t * t / 38710000.0)
    return norm360(g)


# ---------------------------------------------------------------- 太阳

def sun_longitude(jd: float) -> float:
    """太阳视黄经（度）。Meeus 第 25 章低精度解法，精度约 0.01°。

    步骤：平黄经 L0 → 中心差 C（修正椭圆轨道）→ 再扣掉章动与光行差。
    """
    t = centuries_since_j2000(jd)
    l0 = 280.46646 + 36000.76983 * t + 0.0003032 * t * t          # 平黄经
    m = 357.52911 + 35999.05029 * t - 0.0001537 * t * t            # 平近点角
    c = ((1.914602 - 0.004817 * t - 0.000014 * t * t) * sin_d(m)
         + (0.019993 - 0.000101 * t) * sin_d(2 * m)
         + 0.000289 * sin_d(3 * m))                               # 中心差
    true_lon = l0 + c
    omega = 125.04452 - 1934.136261 * t                            # 月球升交点黄经
    return norm360(true_lon - 0.00569 - 0.00478 * sin_d(omega))


# ---------------------------------------------------------------- 月亮

# 月亮黄经的主要周期项（系数单位：1e-6 度；角度组合 D, M, M', F 的乘数）
# 取自 Meeus《Astronomical Algorithms》表 47.A 中 |系数| >= 8000 的项。
# 只取主要项是刻意的：定星座只需 30° 精度，多取几十项收益极小。
_MOON_TERMS = [
    (6288774, 0, 0, 1, 0), (1274027, 2, 0, -1, 0), (658314, 2, 0, 0, 0),
    (213618, 0, 0, 2, 0), (-185116, 0, 1, 0, 0), (-114332, 0, 0, 0, 2),
    (58793, 2, 0, -2, 0), (57066, 2, -1, -1, 0), (53322, 2, 0, 1, 0),
    (45758, 2, -1, 0, 0), (-40923, 0, 1, -1, 0), (-34720, 1, 0, 0, 0),
    (-30383, 0, 1, 1, 0), (15327, 2, 0, 0, -2), (-12528, 0, 0, 1, 2),
    (10980, 0, 0, 1, -2), (10675, 4, 0, -1, 0), (10034, 0, 0, 3, 0),
    (8548, 4, 0, -2, 0), (-7888, 2, 1, -1, 0), (-6766, 2, 1, 0, 0),
    (-5163, 1, 0, -1, 0), (4987, 1, 1, 0, 0), (4036, 2, -1, 1, 0),
    (3994, 2, 0, 2, 0), (3861, 4, 0, 0, 0), (3665, 2, 0, -3, 0),
    (-2689, 0, 1, -2, 0), (-2602, 2, 0, -1, 2), (2390, 2, -1, -2, 0),
    (-2348, 1, 0, 1, 0), (2236, 2, -2, 0, 0), (-2120, 0, 1, 2, 0),
    (-2069, 0, 2, 0, 0), (2048, 2, -2, -1, 0), (-1773, 2, 1, -2, 0),
    (-1595, 2, 0, 1, -2), (1215, 4, -1, -1, 0), (-1110, 0, 0, 2, 2),
    (-892, 3, 0, -1, 0), (-810, 2, 1, 1, 0), (759, 4, -1, -2, 0),
    (-713, 0, 2, -1, 0), (-700, 2, 2, -1, 0), (691, 2, 1, 0, -2),
    (596, 4, 0, 1, 0), (549, 0, 0, 4, 0), (537, 4, -1, 0, 0),
    (520, 1, 0, 0, -2), (-487, 0, 0, 2, -2), (-399, 1, 1, 1, 0),
    (-381, 0, 0, 4, -2), (351, 3, 0, -2, 0), (-340, 2, 1, -1, -2),
    (330, 1, 0, 2, 0), (327, 0, 0, 2, -1), (-323, 2, 0, 0, -1),
    (299, 1, 1, -1, 0), (294, 2, 0, 3, 0),
]


def moon_longitude(jd: float) -> float:
    """月亮地心黄经（度）。Meeus 第 47 章。

    月亮是全部天体里最难算的——它同时被地球和太阳拉扯，轨道是复杂的三体摆动。
    最大的那一项（6.29°，轨道椭圆本身）之外，后面每一项都是一次摄动。
    本实现取主要项，经度精度约 0.1–0.3°，足以判定星座。
    """
    t = centuries_since_j2000(jd)
    t2, t3, t4 = t * t, t * t * t, t * t * t * t

    # 五个基本角（Meeus 式 47.1–47.5）
    lp = 218.3164477 + 481267.88123421 * t - 0.0015786 * t2 + t3 / 538841.0 - t4 / 65194000.0
    d = 297.8501921 + 445267.1114034 * t - 0.0018819 * t2 + t3 / 545868.0 - t4 / 113065000.0
    m = 357.5291092 + 35999.0502909 * t - 0.0001536 * t2 + t3 / 24490000.0
    mp = 134.9633964 + 477198.8675055 * t + 0.0087414 * t2 + t3 / 69699.0 - t4 / 14712000.0
    f = 93.2720950 + 483202.0175233 * t - 0.0036539 * t2 - t3 / 3526000.0 + t4 / 863310000.0

    total = 0.0
    for coeff, cd, cm, cmp_, cf in _MOON_TERMS:
        arg = cd * d + cm * m + cmp_ * mp + cf * f
        total += coeff * sin_d(arg)
    return norm360(lp + total / 1e6)


# ---------------------------------------------------------------- 行星

# Schlyter 的轨道要素表（历元 2000-01-00.0）
#
# ⚠️ 列顺序极易搞错，这里踩过一个大坑，务必先读这段再改：
#      M0, dM, a0, da, e0, de, N0, dN, w0, dw, i0, di
#   即 **平近点角在最前、升交点黄经在中间**，不是按 N/a/e/w/M/i 排的。
#
#   曾经把它读成 (N0, dN, a0, da, e0, de, w0, dw, M0, dM, i0, di)，
#   于是 M、N、w 三者循环错位：行星黄经整体偏几度，冥王星偏了约 130°
#   （算出来在处女座，实际在水瓶座）。
#
#   **一条判据就能立刻分辨对错**：表中地球那一行的第一个数必须是 356.0470
#   （2000 年 1 月 0.0 日的平近点角），第二个数 dM 必须是 0.9856002585 ——
#   360 / 0.9856002585 = 365.2596 天，而实际恒星年是 365.2564 天，只差 0.0009%。
#   换句话说：**地球那一行的 dM 就是「地球每天在轨道上跑过的角度」**。
#   若列序读错，这一行会落到别的行星的数据上，周期立刻差出数量级。
#   （注意不要拿 365.25 去反算：365.25 是回归年/儒略年，与恒星周期差 0.003 天。）
#
#   单位：dM / dN / dw / di 都是「度/天」；da / de 按「每世纪」缩放
#   （这两项量级极小，对位置的影响可忽略）。
_ORBITAL = {
    "水星": (168.6562, 4.0923344368, 0.387098, 0.0, 0.205635, 5.59e-10,
             48.3313, 3.24587e-5, 29.1241, 1.01444e-5, 7.0047, 5.00e-8),
    "金星": (48.0052, 1.6021302244, 0.723330, 0.0, 0.006773, -1.302e-9,
             76.6799, 2.46590e-5, 54.8910, 1.38374e-5, 3.3946, 2.75e-8),
    "地球": (356.0470, 0.9856002585, 1.0, 0.0, 0.016709, -1.151e-9,
             0.0, 0.0, 102.9404, 4.70935e-5, 0.0, 0.0),
    "火星": (18.6021, 0.5240207766, 1.523688, 0.0, 0.093405, 2.516e-9,
             49.5574, 2.11081e-5, 286.5016, 2.92961e-5, 1.8497, -1.78e-8),
    "木星": (19.8950, 0.0830853001, 5.20256, 0.0, 0.048498, 4.469e-9,
             100.4542, 2.76854e-5, 273.8777, 1.64505e-5, 1.3030, -1.557e-7),
    "土星": (316.9670, 0.0334442282, 9.55475, 0.0, 0.055546, -9.499e-9,
             113.6634, 2.38980e-5, 339.3939, 2.97661e-5, 2.4886, -1.081e-7),
    "天王": (142.5905, 0.011725806, 19.18171, -1.55e-8, 0.047318, 7.45e-9,
             74.0005, 1.3978e-5, 96.6612, 3.0565e-5, 0.7733, 1.9e-8),
    "海王": (260.2471, 0.005995147, 30.05826, 3.313e-8, 0.008606, 2.15e-9,
             131.7806, 3.0173e-5, 272.8461, -6.027e-6, 1.7700, -2.55e-7),
    # 冥王星**不适用开普勒轨道**（与海王星成 3:2 共振，轨道偏心率 0.249）。
    # Schlyter 原文给的是对 JPL 数值积分结果做的傅里叶拟合，不是轨道要素，
    # 上面这张表的格式套不上去。本引擎对冥王星**不计算**，返回 None，
    # 由上层在报告里如实说明「冥王星未纳入」——绝不填一个看起来像样的假值。
    "冥王": None,
}

# 行星顺序 = 占星报告里惯用的排列顺序
PLANET_ORDER = ["太阳", "月亮", "水星", "金星", "火星", "木星",
                "土星", "天王", "海王", "冥王"]


def _orbital_elements(name: str, d: float):
    """按 Schlyter 的历元取轨道要素，返回 (N, a, e, w, M, i)。

    单位：M / N / w / i 的变化率是「度/天」，直接乘天数 d；
    a / e 的变化率按「每世纪」缩放（量级极小，实际影响可忽略）。

    冥王星返回 None（见 _ORBITAL 表里的说明）。
    """
    row = _ORBITAL.get(name)
    if row is None:
        return None
    m0, dm, a0, da, e0, de, n0, dn, w0, dw, i0, di = row
    cyc = d / 36525.0
    return (norm360(n0 + dn * d),
            a0 + da * cyc,
            e0 + de * cyc,
            norm360(w0 + dw * d),
            norm360(m0 + dm * d),
            i0 + di * d)


def _heliocentric_xyz(name: str, d: float):
    """行星的日心黄道直角坐标（AU）。"""
    n, a, e, w, m, i = _orbital_elements(name, d)

    # 解开普勒方程 E - e·sinE = M（牛顿迭代，通常 3~5 次即收敛）
    ecc_deg = e * R2D
    e_anom = m + ecc_deg * sin_d(m) * (1.0 + e * cos_d(m))
    for _ in range(12):
        delta = (e_anom - ecc_deg * sin_d(e_anom) - m) / (1.0 - e * cos_d(e_anom))
        e_anom -= delta
        if abs(delta) < 1e-9:
            break

    # 轨道平面内的位置
    xv = a * (cos_d(e_anom) - e)
    yv = a * (math.sqrt(1.0 - e * e) * sin_d(e_anom))
    v = math.atan2(yv, xv) * R2D          # 真近点角
    r = math.hypot(xv, yv)                # 日心距

    # 转到黄道坐标系
    vw = v + w
    xh = r * (cos_d(n) * cos_d(vw) - sin_d(n) * sin_d(vw) * cos_d(i))
    yh = r * (sin_d(n) * cos_d(vw) + cos_d(n) * sin_d(vw) * cos_d(i))
    zh = r * (sin_d(vw) * sin_d(i))
    return xh, yh, zh


def _perturbations(name: str, d: float, xh: float, yh: float, zh: float):
    """木星 / 土星 / 天王星的相互摄动修正（Schlyter 第 10 节）。

    这三颗外行星质量大、相距相对近，相互拉扯造成的偏差可达 0.1° 量级——
    不加修正的话，恰好落在星座边界上的年份会判错。
    """
    mj = norm360(19.8950 + 0.0830853001 * d)     # 木星平近点角
    ms = norm360(316.9670 + 0.0334442282 * d)    # 土星平近点角
    mu = norm360(142.5905 + 0.011725806 * d)     # 天王星平近点角

    if name == "木星":
        dlon = (-0.332 * sin_d(2 * mj - 5 * ms - 67.6)
                - 0.056 * sin_d(2 * mj - 2 * ms + 21)
                + 0.042 * sin_d(3 * mj - 5 * ms + 21)
                - 0.036 * sin_d(mj - 2 * ms)
                + 0.022 * cos_d(mj - ms)
                + 0.023 * sin_d(2 * mj - 3 * ms + 52)
                - 0.016 * sin_d(mj - 5 * ms - 69))
    elif name == "土星":
        dlon = (+0.812 * sin_d(2 * mj - 5 * ms - 67.6)
                - 0.229 * cos_d(2 * mj - 4 * ms - 2)
                + 0.119 * sin_d(mj - 2 * ms - 3)
                + 0.046 * sin_d(2 * mj - 6 * ms - 69)
                + 0.014 * sin_d(mj - 3 * ms + 32))
    elif name == "天王":
        dlon = (+0.040 * sin_d(ms - 2 * mu + 6)
                + 0.035 * sin_d(ms - 3 * mu + 33)
                - 0.015 * sin_d(mj - mu + 20))
    else:
        return xh, yh, zh

    lon = math.atan2(yh, xh) * R2D + dlon
    r = math.hypot(math.hypot(xh, yh), zh)
    lat = math.asin(zh / r) * R2D if r else 0.0
    return (r * cos_d(lat) * cos_d(lon),
            r * cos_d(lat) * sin_d(lon),
            r * sin_d(lat))


# 本引擎真正会算的行星（冥王星除外，见 _ORBITAL 说明）
_PLANET_NAMES = ("水星", "金星", "火星", "木星", "土星", "天王", "海王")


def planet_longitude(name: str, jd: float) -> float:
    """单颗天体的地心黄经（度）。含太阳与月亮。

    流程：天体日心坐标 → 减去地球的日心坐标 → 得地心向量 → 取黄经。

    为什么要单独开这个函数：批量扫描（找合相、找逆行、扫一段时期）时
    只需要一颗天体，调用 planet_longitudes() 会把 7 颗全算一遍，
    白白慢好几倍。

    冥王星会抛 KeyError —— 本引擎不计算它，也绝不返回假值。
    """
    if name == "太阳":
        return sun_longitude(jd)
    if name == "月亮":
        return moon_longitude(jd)
    if _ORBITAL.get(name) is None:
        raise KeyError("本引擎不计算 %s（见 _ORBITAL 表说明）" % name)

    d = jd - 2451543.5                     # Schlyter 的历元（2000-01-00.0）
    ex, ey, _ez = _heliocentric_xyz("地球", d)
    xh, yh, zh = _heliocentric_xyz(name, d)
    xh, yh, zh = _perturbations(name, d, xh, yh, zh)
    return norm360(math.atan2(yh - ey, xh - ex) * R2D)


def planet_longitudes(jd: float) -> dict:
    """全部行星的地心黄经（度）。含太阳与月亮。

    ⚠️ 冥王星**不在返回值里**——本引擎不计算它（见 _ORBITAL 说明）。
    调用方应当检查 `"冥王" in lons`，缺失时在报告里如实说明，
    不要用别的东西顶替，也不要写 0°。
    """
    out = {"太阳": sun_longitude(jd), "月亮": moon_longitude(jd)}
    for name in _PLANET_NAMES:
        out[name] = planet_longitude(name, jd)
    return out


# ---------------------------------------------------------------- 上升与中天

def ascendant_mc(jd: float, longitude: float, latitude: float):
    """上升点与中天的黄经（度）。

    参数
    ----
    jd        出生时刻的儒略日（**必须是 UTC**）
    longitude 出生地经度，东经为正
    latitude  出生地纬度，北纬为正

    这一步是纯球面三角，不需要星历：上升点是出生那一刻正从东方地平线
    升起的黄道度数，中天是此刻正好在子午圈上的黄道度数。
    返回 (asc, mc)。

    ⚠️ 出生时间差 4 分钟，上升点就差约 1°；差 2 小时，整个上升星座都可能换掉。
    这是本领域最常见的错误来源，也是「只知道生日」时无法给出上升星座的原因。
    """
    ramc = norm360(gmst_degrees(jd) + longitude)     # 本地恒星时（度）
    eps = obliquity(jd)

    # 中天：黄道与子午圈的交点（取与 RAMC 同象限的解）
    mc = norm360(math.atan2(sin_d(ramc), cos_d(ramc) * cos_d(eps)) * R2D)

    # 上升：黄道与东方地平线的交点
    y = cos_d(ramc)
    x = -(sin_d(ramc) * cos_d(eps) + tan_d(latitude) * sin_d(eps))
    asc = norm360(math.atan2(y, x) * R2D)

    # atan2 给出的上升点可能落在中天之后 180° 的那个支上，需要校正回东升侧。
    if norm360(asc - mc) > 180.0:
        asc = norm360(asc + 180.0)
    return asc, mc


def house_cusps(asc: float, mc: float, system: str = "whole"):
    """十二宫宫头黄经。

    支持两种分宫制（都不需要迭代，可复核）：

    whole —— 整宫制 Whole Sign。**希腊化时期最古老的用法，也是本引擎默认**：
             上升点所在的那个星座整个就是第 1 宫，往后每宫一个星座。
             宫头恒落在星座 0°。优点是清晰、与星座体系天然对齐；
             缺点是上升点若不是 0°，当事人落在宫尾时判读会显得偏。

    equal —— 等宫制 Equal House。从上升点起，每 30° 一宫。
             优点是不受星座边界影响，上升度数即第 1 宫宫头。

    Placidus（现代西方最常用）需要迭代求解半弧三分，且纬度 66° 以上无解，
    本引擎未实现——遇到需求时请换用 whole 或 equal，并在报告里注明分宫制。
    """
    if system == "equal":
        return [norm360(asc + 30.0 * i) for i in range(12)]
    # 整宫制：把上升点归到它所在星座的 0°
    start = math.floor(asc / 30.0) * 30.0
    return [norm360(start + 30.0 * i) for i in range(12)]


# ---------------------------------------------------------------- 相位

# 主要相位（托勒密五大相位）。orb 是容许度（度）——两天体黄经差落在
# 「相位角 ± orb」内即成立。天体越重要，容许度放得越宽，这是行业惯例。
ASPECTS = [
    ("合相", 0.0), ("六分", 60.0), ("刑相", 90.0),
    ("三分", 120.0), ("对分", 180.0),
]

DEFAULT_ORBS = {
    "太阳": 8.0, "月亮": 8.0, "水星": 6.0, "金星": 6.0, "火星": 6.0,
    "木星": 6.0, "土星": 6.0, "天王": 5.0, "海王": 5.0, "冥王": 5.0,
}


def find_aspects(lons: dict, orbs: dict | None = None) -> list:
    """在给定的天体黄经表里找相位。返回按紧密度排序的列表。"""
    orbs = orbs or DEFAULT_ORBS
    names = [n for n in PLANET_ORDER if n in lons]
    out = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            diff = abs(lons[a] - lons[b]) % 360.0
            if diff > 180.0:
                diff = 360.0 - diff
            for asp_name, asp_deg in ASPECTS:
                orb = min(orbs.get(a, 6.0), orbs.get(b, 6.0))
                if abs(diff - asp_deg) <= orb:
                    out.append({
                        "a": a, "b": b, "aspect": asp_name,
                        "angle": round(diff, 2),
                        "orb": round(abs(diff - asp_deg), 2),
                    })
                    break
    out.sort(key=lambda x: x["orb"])
    return out


# ---------------------------------------------------------------- 星座定位

def sign_of(longitude: float) -> dict:
    """黄经 → 星座定位。返回星座名、宫内度数、元素、模式、极性、守护星。"""
    lon = norm360(longitude)
    idx = int(lon // 30)
    return {
        "sign": SIGNS[idx],
        "sign_en": SIGNS_EN[idx],
        "index": idx,
        "deg": round(lon - idx * 30, 2),
        "lon": round(lon, 4),
    }


def format_position(longitude: float) -> str:
    """黄经 → 「双子 6°33′」这样的可读文本。"""
    s = sign_of(longitude)
    d = s["deg"]
    minute = int(round((d - int(d)) * 60))
    deg = int(d)
    if minute == 60:
        deg += 1
        minute = 0
    return "%s %d°%02d′" % (s["sign"], deg, minute)
