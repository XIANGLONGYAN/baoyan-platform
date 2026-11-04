# -*- coding: utf-8 -*-
"""selfcheck.py — 占星引擎的对照实测（随技能分发，换机后可就地自证）

原则：**每个计算环节都要有一个外部的、可独立核对的锚点**，
不能只用「看起来合理」判断对错。

为什么不用瑞士星历（swisseph）对照：本机没有 C 编译器，pyswisseph 装不上；
而且星座判定只要 30° 精度，用「物理硬约束」自证更直接、更不依赖外部数据。
四类锚点分别锁住四个层次：

  A 天文事件锚点 —— 春分/秋分（太阳黄经恒为 0°/180°）、新月（日月黄经相同）。
                     锁「太阳与月亮」这两条独立算法。
  B 球面三角锚点 —— 一个公开的出生盘样例，给出 ASC/MC/GMST 的准确度数。
                     锁「上升/中天」这条与星历完全无关的链路。
  C 轨道要素自检 —— ① 反算恒星周期比天文常数；② 用开普勒第三定律 T² = a³
                     做**内部互证**（a 与 dM 是两个独立的表列）。
                     锁「表数据本身」，且能一击识别列序错位。
  D 引擎行为验证 —— 会合周期、内行星最大距角、木土大合、水星逆行统计。
                     锁「地心坐标转换」，也就是行星到底落在哪个星座。

用法：
    python selfcheck.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # 引擎就在同目录
sys.stdout.reconfigure(encoding="utf-8")

import astro  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want, tol, unit="°"):
    ok = abs(got - want) <= tol
    (PASS if ok else FAIL).append(name)
    print("  %s %-40s 实算 %12.4f%s  期望 %12.4f%s  (容差 %.4f)"
          % ("✓" if ok else "✗", name, got, unit, want, unit, tol))
    return ok


def ok_if(name, cond, detail):
    (PASS if cond else FAIL).append(name)
    print("  %s %-40s %s" % ("✓" if cond else "✗", name, detail))
    return cond


def angle_diff(a, b):
    """两个黄经之间的最小夹角（度）。"""
    d = abs(a - b) % 360.0
    return 360.0 - d if d > 180.0 else d


def norm180(x):
    """归一到 (-180, 180]，用于判断「谁在前谁在后」。"""
    x = x % 360.0
    return x - 360.0 if x > 180.0 else x


def fine_min(f, a, b):
    """在 [a, b] 内三分法求 f 的极小点（f 必须单峰）。"""
    for _ in range(70):
        m1 = a + (b - a) / 3.0
        m2 = b - (b - a) / 3.0
        if f(m1) < f(m2):
            b = m2
        else:
            a = m1
    return (a + b) / 2.0


def scan_extrema(g, lo, hi, step, want_max=False):
    """逐点扫描找 g 的局部极值时刻，逐个细化为高精度值。

    调用方自己决定要极大还是极小 —— 本函数**不对 g 做任何取绝对值**，
    这个坑踩过：内部再取一次 abs 会把「求极大」悄悄变回「求极小」，
    结果是找到距角 0° 的合相点，看起来还像个正经数字。
    """
    xs = []
    x = lo
    while x <= hi:
        xs.append(x)
        x += step
    ys = [g(v) for v in xs]

    hits = []
    for i in range(1, len(xs) - 1):
        y0, y1, y2 = ys[i - 1], ys[i], ys[i + 1]
        hit = (y1 >= y0 and y1 > y2) if want_max else (y1 <= y0 and y1 < y2)
        if not hit:
            continue
        a, b = xs[i - 1], xs[i + 1]
        xm = fine_min((lambda v: -g(v)) if want_max else g, a, b)
        hits.append(xm)
    return hits


print("=" * 100)
print("A. 天文事件锚点")
print("=" * 100)

# 太阳过春分点：此刻太阳视黄经恰为 0°
for label, (y, m, d, hh, mm) in [
    ("春分 2026-03-20 14:46 UTC", (2026, 3, 20, 14, 46)),
    ("春分 2025-03-20 09:01 UTC", (2025, 3, 20, 9, 1)),
    ("春分 2024-03-20 03:06 UTC", (2024, 3, 20, 3, 6)),
]:
    jd = astro.jd_from_utc(y, m, d, hh, mm)
    check("太阳 " + label, astro.sun_longitude(jd), 0.0, 0.02)

# 秋分：太阳视黄经恰为 180°
jd = astro.jd_from_utc(2024, 9, 22, 12, 44)
check("太阳 秋分 2024-09-22 12:44 UTC", astro.sun_longitude(jd), 180.0, 0.02)

# 新月：日月黄经相同（取公开的朔时刻）
for label, (y, m, d, hh, mm) in [
    ("新月 2024-01-11 11:57 UTC", (2024, 1, 11, 11, 57)),
    ("新月 2025-01-29 12:36 UTC", (2025, 1, 29, 12, 36)),
    ("新月 2026-08-12 17:30 UTC", (2026, 8, 12, 17, 30)),
]:
    jd = astro.jd_from_utc(y, m, d, hh, mm)
    s, mo = astro.sun_longitude(jd), astro.moon_longitude(jd)
    check(label + " 日月黄经差", angle_diff(s, mo), 0.0, 0.35)

print()
print("=" * 100)
print("B. 球面三角锚点（公开出生盘样例）")
print("=" * 100)
# 圣保罗（南纬 23.55°，西经 46.63°），2000-07-15 09:30 本地 = 12:30 UTC
# 公开样例给出：ASC = 9°26′ 处女 = 159.44°，MC = 15°45′ 双子 = 75.76°
jd = astro.jd_from_utc(2000, 7, 15, 12, 30)
asc, mc = astro.ascendant_mc(jd, longitude=-46.63, latitude=-23.55)
check("圣保罗样例 ASC", asc, 159.44, 0.35)
check("圣保罗样例 MC", mc, 75.76, 0.35)
print("     实算：ASC = %s    MC = %s"
      % (astro.format_position(asc), astro.format_position(mc)))
print("     期望：ASC = 处女 9°26′    MC = 双子 15°45′")

gmst = astro.gmst_degrees(jd)
check("圣保罗样例 GMST", gmst, 121.1625, 0.05)
print("     实算：%.4f°    期望：121.1625° = 8h04m39s" % gmst)

gap = (asc - mc) % 360.0
ok_if("ASC 与 MC 的次序关系", 0.0 < gap < 180.0,
      "ASC − MC = %.2f°（几何上必须落在 (0,180)）" % gap)

print()
print("=" * 100)
print("C. 轨道要素自检")
print("=" * 100)
print("  这一段要抓的不是「精度不够」，而是**表读错**：列序一旦错位，")
print("  M / N / w 三者循环移位，行星黄经整体偏几度到一百多度。")
print()

# C1 与已知恒星周期比对（外部锚点）
print("  C1 反算恒星周期 T = 360 / dM，比公开天文常数")
SIDEREAL = {
    "水星": 87.9691, "金星": 224.701, "地球": 365.2564, "火星": 686.980,
    "木星": 4332.589, "土星": 10759.22, "天王": 30688.5, "海王": 60182.0,
}
worst = 0.0
for name, want in SIDEREAL.items():
    got = 360.0 / astro._ORBITAL[name][1]
    rel = abs(got - want) / want * 100.0
    worst = max(worst, rel)
    ok_if("%s 恒星周期" % name, rel <= 0.50,
          "实算 %9.2f 天  期望 %9.2f 天  相对差 %.3f%%" % (got, want, rel))

# C2 开普勒第三定律内部互证 T² = a³（a 与 dM 是两个独立的表列，
#    错位会让它们来自不同行星，这条立刻崩掉）
print("\n  C2 开普勒第三定律 T² = a³（用表内两列互相验证，不依赖任何外部数据）")
for name in astro._PLANET_NAMES:
    row = astro._ORBITAL[name]
    a = row[2]
    t_years = (360.0 / row[1]) / 365.25
    want = a ** 1.5
    rel = abs(t_years - want) / want * 100.0
    ok_if("%s 开普勒互证" % name, rel <= 1.5,
          "a = %8.5f AU → T 应 %7.4f 年，实算 %7.4f 年，差 %.3f%%"
          % (a, want, t_years, rel))

print("\n  说明：土星/海王星的 0.2% 级别偏差来自 a 取的是平均轨道半径，属正常。")
print("  真正的列序错位会让这里差出几十到几千个百分点，一眼可辨。")

print()
print("=" * 100)
print("D. 引擎行为验证（地心坐标转换，也就是「行星落在哪个星座」）")
print("=" * 100)

def linreg_slope(ys):
    """对序列做最小二乘拟合，返回斜率（= 平均步长）。比首尾两点相减稳得多。"""
    n = len(ys)
    idx = list(range(n))
    im = sum(idx) / n
    ym = sum(ys) / n
    num = sum((i - im) * (y - ym) for i, y in zip(idx, ys))
    den = sum((i - im) ** 2 for i in idx)
    return num / den


base = astro.jd_from_utc(2000, 1, 1, 12, 0)

# D1 会合周期。
#    判据取「距角的极值点间隔」，**不能取「黄经差过零」**——这两处都走过弯路：
#
#    ① 黄经差过零：水星逆行时行星黄经在减、太阳黄经在增，两者之差在一次
#       会合周期里会两次穿过零点，量出来只有半个周期（45.6 天 vs 115.88 天）。
#
#    ② 内行星的距角极小点也有两个：上合（行星在太阳外侧，距角恒接近 0）
#       与下合（行星在地日之间，因轨道倾角距角可到 0–7°）。两者相隔恰好
#       半个会合周期 —— 金星实测 291.80 天，正是 583.92 的一半。
#       区分办法是看行星在该点是否**逆行**：下合必逆行，上合必顺行。
#
#    另外用最小二乘拟合整串极值点求平均周期，而不是拿首尾两点相减：
#    行星轨道有偏心率，相邻两次会合本来就会差几天（火星尤甚）。
#
#    ③ 采样窗口必须足够长，否则会误判。这是一个真实的坑：用 25 年窗口测，
#       火星得 780.64 天（偏差 +0.70），看着像引擎算错了；把窗口拉到
#       100/200 年，实测 779.885 / 779.947，与公认值 779.94 收敛到 0.001%。
#       原因：火星 e = 0.093，会合周期在 764–810 天之间周期性波动，
#       波动周期约 15.8 年，25 年样本刚够一个半周期，平均不掉。
#       凡是用「多次事件平均」测周期，窗口至少覆盖 3 个以上的波动周期。
print("\n  D1 会合周期（内行星：距角极小且逆行 = 下合；外行星：距角极大 = 冲日）")
SPAN_YEARS, SCAN_STEP, TOL = 100, 5.0, 0.10
SYNODIC = [("水星", 115.88, True), ("金星", 583.92, True),
           ("火星", 779.94, False), ("木星", 398.88, False), ("土星", 378.09, False)]
print("     跨度 %d 年、粗扫步长 %.0f 天，容差 %.2f 天" % (SPAN_YEARS, SCAN_STEP, TOL))
for name, want, inner in SYNODIC:
    span = int(SPAN_YEARS * 365.25)
    elong = lambda jd, nm=name: angle_diff(astro.planet_longitude(nm, jd),
                                           astro.sun_longitude(jd))

    def retro(jd, nm=name):
        return norm180(astro.planet_longitude(nm, jd + 0.5)
                       - astro.planet_longitude(nm, jd - 0.5)) < 0

    hits = scan_extrema(elong, base, base + span, SCAN_STEP, want_max=not inner)
    if inner:
        hits = [h for h in hits if retro(h)]
    if len(hits) < 4:
        FAIL.append("%s 会合周期" % name)
        print("  ✗ %-40s 只找到 %d 个可用极值点，不足以测周期"
              % ("%s 会合周期" % name, len(hits)))
        continue
    check("%s 会合周期（%d 个样本拟合）" % (name, len(hits)),
          linreg_slope(hits), want, TOL, " 天")

# D2 内行星最大距角：纯几何硬约束，不需要任何外部日期。
#    水星永远跑不出 28°、金星永远跑不出 48° —— 这是轨道半径比决定的，
#    地心转换只要错一点，这个范围马上就不对了。
#    注意要的是「最大」距角，所以传 -elong 去求极小，再取负还原。
print("\n  D2 内行星最大距角（几何硬约束，不依赖任何外部日期）")
for name, lo, hi, span in (("水星", 17.9, 27.8, 400), ("金星", 45.4, 47.3, 1200)):
    elong = lambda jd, nm=name: angle_diff(astro.planet_longitude(nm, jd),
                                           astro.sun_longitude(jd))
    when = fine_min(lambda jd: -elong(jd), base, base + span)
    val = elong(when)
    ok_if("%s 最大距角落在 (%.1f, %.1f)°" % (name, lo, hi),
          lo <= val <= hi,
          "实算最大距角 %6.2f°（出现在起点后 %.0f 天）" % (val, when - base))

# D3 木星-土星大合 2020-12-21：两颗外行星同时定位，是很好的绝对位置锚点
print("\n  D3 木星-土星大合（2020-12-21，著名的「圣诞星」）")
sep_f = lambda jd: abs(norm180(astro.planet_longitude("木星", jd)
                               - astro.planet_longitude("土星", jd)))
when = fine_min(sep_f, astro.jd_from_utc(2020, 12, 1, 0, 0),
                astro.jd_from_utc(2021, 1, 10, 0, 0))
sep = sep_f(when)
ok_if("木土最小角距 < 0.25°", sep < 0.25, "实算最小角距 %.4f°" % sep)
ref = astro.jd_from_utc(2020, 12, 21, 18, 0)
check("木土大合时刻", when, ref, 1.5, " 天")
print("     所落星座：木星 %s   土星 %s"
      % (astro.format_position(astro.planet_longitude("木星", when)),
         astro.format_position(astro.planet_longitude("土星", when))))

# D4 水星逆行：地心黄经变化率为负的时段，十年约 30–40 段、每段约 21 天。
#    逆行周期与会合周期同源，是地心视角的产物 —— 这条同时验证了
#    「引擎能正确再现地心视运动」这一层。
print("\n  D4 水星逆行统计（逆行 = 地心黄经日变化率为负）")
lo = base
n_seg, seg_len, cur = 0, [], 0
prev = astro.planet_longitude("水星", lo)
for i in range(1, 3653):                     # 十年
    now = astro.planet_longitude("水星", lo + i)
    if norm180(now - prev) < 0:
        cur += 1
    else:
        if cur:
            seg_len.append(cur)
            n_seg += 1
        cur = 0
    prev = now
avg = sum(seg_len) / len(seg_len) if seg_len else 0
ok_if("水星十年逆行段数在 28–42 之间", 28 <= n_seg <= 42, "实算 %d 段" % n_seg)
ok_if("水星逆行平均段长在 18–24 天", 18.0 <= avg <= 24.0, "实算平均 %.1f 天" % avg)

print()
print("=" * 100)
print("结论：%d 项通过，%d 项失败" % (len(PASS), len(FAIL)))
for fo in FAIL:
    print("   失败：%s" % fo)
print("=" * 100)
sys.exit(1 if FAIL else 0)
