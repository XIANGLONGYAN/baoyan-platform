#!/usr/bin/env python3
"""
accent_tools.py — 框架强调色（--accent 三槽）工具：准入带 v2 校验 + 三槽推导 + 全量验证套件

配套文档：references/accent_presets.md（8 预设库 / 机构判定表 / 准入带 v2 / 校验修正流程）。
改色只改 assets/tokens.css 三行 --accent*（单一真源）；入口与时机见 references/pipeline.md §1.5。
sRGB<->OKLab 用 Björn Ottosson 参考矩阵（https://bottosson.github.io/posts/oklab/）；纯标准库、无外部依赖。

用法：
  python3 scripts/accent_tools.py                      # 跑全量验证套件（23 所机构 + 8 预设 + 内置断言）；全过 exit 0，任一断言失败 exit 1
  python3 scripts/accent_tools.py --hex '#8B0012'      # 打印 OKLCH L/C/H + HSL + 对白底对比度
  python3 scripts/accent_tools.py --check '#E53935'    # 准入带 v2 判定；PASS exit 0；FAIL exit 1 并给修正值（保色相）+ 修正值三槽；非法 hex exit 2
  python3 scripts/accent_tools.py --derive '#1F3A64'   # 由 accent 推导三槽（accent/deep/tint）；accent 不过带时附警示行但仍输出
"""
import argparse
import math
import re
import sys

# ============================================================
# 一、色彩转换（sRGB / OKLab / OKLCH / HSL / WCAG 对比度）
# ============================================================

def hex_to_rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

def rgb_to_hex(r, g, b):
    clamp = lambda x: max(0, min(255, int(round(x))))
    return '#{:02X}{:02X}{:02X}'.format(clamp(r), clamp(g), clamp(b))

def srgb_to_linear(c):
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def linear_to_srgb(c):
    c = max(0.0, min(1.0, c))
    return (12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055) * 255.0

def rgb_to_oklab(r, g, b):
    r, g, b = srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b)
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_, m_, s_ = l ** (1/3), m ** (1/3), s ** (1/3)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b2 = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return L, a, b2

def oklab_to_rgb(L, a, b):
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    b2 = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    return linear_to_srgb(r), linear_to_srgb(g), linear_to_srgb(b2)

def hex_to_oklch(h):
    L, a, b = rgb_to_oklab(*hex_to_rgb(h))
    C = math.hypot(a, b)
    H = math.degrees(math.atan2(b, a)) % 360
    return L, C, H

def oklch_to_hex(L, C, H):
    a = C * math.cos(math.radians(H))
    b = C * math.sin(math.radians(H))
    return rgb_to_hex(*oklab_to_rgb(L, a, b))

def oklch_in_gamut(L, C, H):
    a = C * math.cos(math.radians(H)); b = C * math.sin(math.radians(H))
    l_ = L + 0.3963377774*a + 0.2158037573*b
    m_ = L - 0.1055613458*a - 0.0638541728*b
    s_ = L - 0.0894841775*a - 1.2914855480*b
    l, m, s = l_**3, m_**3, s_**3
    r = +4.0767416621*l - 3.3077115913*m + 0.2309699292*s
    g = -1.2684380046*l + 2.6097574011*m - 0.3413193965*s
    b2 = -0.0041960863*l - 0.7034186147*m + 1.7076147010*s
    lin = [r, g, b2]
    return all(-0.0005 <= v <= 1.0005 for v in lin)

def hex_to_hsl(h):
    r, g, b = [x / 255 for x in hex_to_rgb(h)]
    mx, mn = max(r, g, b), min(r, g, b)
    l = (mx + mn) / 2
    if mx == mn:
        return 0.0, 0.0, l * 100
    d = mx - mn
    s = d / (2 - mx - mn) if l > 0.5 else d / (mx + mn)
    if mx == r: hh = ((g - b) / d) % 6
    elif mx == g: hh = (b - r) / d + 2
    else: hh = (r - g) / d + 4
    return hh * 60 % 360, s * 100, l * 100

def rel_lum(hexstr):
    r, g, b = [srgb_to_linear(c) for c in hex_to_rgb(hexstr)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b

def contrast_vs_white(hexstr):
    return 1.05 / (rel_lum(hexstr) + 0.05)

def cmyk_naive(c, m, y, k):
    """CMYK 的 naive RGB 换算——仅作色相参考；对深色系失真严重，产出不作「官方 RGB」引用。"""
    return rgb_to_hex(255*(1-c/100)*(1-k/100), 255*(1-m/100)*(1-k/100), 255*(1-y/100)*(1-k/100))

# ============================================================
# 二、准入带 v2（联合门）+ 三槽公式 + 修正投影
#    定义与推导见 references/accent_presets.md §4/§5/§6
# ============================================================

def band_check(h, allow_achromatic=False):
    """准入带 v2：硬门按序（L 窗口 -> CR -> 彩度联合门 -> 暖橙特例）。返回 ("PASS"/"FAIL", [失败门...])。"""
    L, C, H = hex_to_oklch(h)
    cr = contrast_vs_white(h)
    fails = []
    if not (0.30 <= L <= 0.45): fails.append(f"L={L:.3f} out of [0.30,0.45]")
    if cr < 7.0: fails.append(f"CR={cr:.2f}<7")
    joint_max = 0.55 - 0.95 * L
    if C > joint_max: fails.append(f"C={C:.3f}>joint({joint_max:.3f})")
    if C < 0.04 and not allow_achromatic: fails.append(f"C={C:.3f}<0.04")
    if 50 <= H <= 95 and C > 0.09: fails.append("warm-orange too chromatic (不过暖)")
    return ("PASS" if not fails else "FAIL"), fails

def derive3(acc_hex):
    """三槽公式：deep = oklch(max(0.22, L-0.060), C*0.83, H)；tint = oklch(0.965, clamp(0.08C, 0.008, 0.013), H)。
    两者均做 sRGB gamut 检查（越界时 C 以 0.002 步长递减至入域；tint 在 C<=0.013 下实际恒入域）。"""
    L, C, H = hex_to_oklch(acc_hex)
    Ld = max(0.22, L - 0.060)
    Cd = C * 0.83
    while not oklch_in_gamut(Ld, Cd, H): Cd -= 0.002
    deep = oklch_to_hex(Ld, Cd, H)
    Ct = max(0.008, min(0.013, C * 0.08))
    while not oklch_in_gamut(0.965, Ct, H): Ct -= 0.002
    tint = oklch_to_hex(0.965, Ct, H)
    return deep, tint

def project(h, L=None, C=None):
    """修正投影：保色相 H 不变，L 夹进 [0.315, 0.43]（可显式指定），C 压到联合门内留 0.005 余量。"""
    L0, C0, H = hex_to_oklch(h)
    L2 = L if L is not None else min(max(L0, 0.315), 0.43)
    C2 = C if C is not None else C0
    C2 = min(C2, 0.55 - 0.95 * L2 - 0.005)
    while not oklch_in_gamut(L2, C2, H): C2 -= 0.002
    return oklch_to_hex(L2, C2, H)

def correct(h):
    """--check FAIL 时的自动修正：project 之上再补两条——C 抬到 0.045（0.04 下界内留 hex 量化余量，防灰浊），
    暖橙区（H 50-95°）C 压到 0.088（过暖特例线内）。只动 L/C，永不改 H。"""
    L0, C0, H = hex_to_oklch(h)
    L2 = min(max(L0, 0.315), 0.43)
    C2 = max(C0, 0.045)
    C2 = min(C2, 0.55 - 0.95 * L2 - 0.005)
    if 50 <= H <= 95: C2 = min(C2, 0.088)
    while not oklch_in_gamut(L2, C2, H): C2 -= 0.002
    return oklch_to_hex(L2, C2, H)

# ============================================================
# 三、数据：8 预设 + 23 所机构判定 + 正负锚点样本
#    与 references/accent_presets.md §2/§3 表格同源同公式，逐字节一致
# ============================================================

SURFACE = "#FAFAF9"   # tokens.css --surface（tint 可辨性参照）

# (key, 名, accent, deep, tint, 手调保留, 近无彩例外)
PRESETS = [
    ("pku-red",         "北大红(默认)", "#8B0012", "#6E000E", "#FBF0F1", True,  False),
    ("oxblood",         "牛血",        "#7A0C1E", "#5E0916", "#FBF1F2", True,  False),
    ("ink-navy",        "靛墨",        "#1F3A64", "#162B4C", "#F0F4F9", False, False),
    ("pine-ink",        "松烟",        "#2E4A3D", "#23392F", "#EFF5F2", False, False),
    ("graphite",        "石墨",        "#3E4247", "#2F3236", "#F0F4F9", False, True),
    ("clerical-violet", "绛紫",        "#59264F", "#441B3C", "#F7F1F5", False, False),
    ("sepia",           "焦茶",        "#5F4326", "#4B351E", "#F7F2EE", False, False),
    ("slate-teal",      "黛青",        "#1F4A52", "#17393F", "#EEF5F6", False, False),
]

AS_IS, ADJUST, UNSUITABLE = "as-is", "adjust", "unsuitable"

# (机构, 官方hex(None=无官方RGB), 判定, project参数(仅adjust), 期望accent, 期望deep, 期望tint, 注)
INSTITUTIONS = [
    ("北京大学 PKU",        "#8B0012", AS_IS,      None,                    "#8B0012", "#6E000E", "#FBF0F1", "默认；deep/tint 为手调保留值"),
    ("清华大学 THU",        "#660874", AS_IS,      None,                    "#660874", "#4F065A", "#F8F1F9", "清华紫，官方 RGB"),
    ("复旦大学 Fudan",      "#0E419C", AS_IS,      None,                    "#0E419C", "#0B337B", "#EFF4FC", "复旦蓝，章程文字值"),
    ("浙江大学 ZJU",        "#003F88", AS_IS,      None,                    "#003F88", "#01306A", "#EFF4FB", "求是蓝（B 级证据）"),
    ("上海交通大学 SJTU",   "#C8161E", ADJUST,     dict(L=0.42),            "#8C1D1C", "#701816", "#FBF1EF", "官方发布 RGB 过亮，压至 L=0.42"),
    ("中国人民大学 RUC",    "#AE0B2A", ADJUST,     dict(L=0.42),            "#8B1C28", "#6F1720", "#FBF1F0", "官方值超 L 上界，压至 L=0.42"),
    ("中国科学院大学 UCAS",  None,      ADJUST,     dict(L=0.38, C=0.12),    "#213D81", "#182F65", "#F0F3FA", "仅官方 CMYK；取 naive 色相压暗去彩"),
    ("MIT",                "#750014", AS_IS,      None,                    "#750014", "#5A000D", "#FBF1F0", "MIT Red，准入带模范生"),
    ("Stanford",           "#8C1515", AS_IS,      None,                    "#8C1515", "#6F1211", "#FCF1EF", "Cardinal red"),
    ("Harvard",            "#A51C30", ADJUST,     dict(L=0.42),            "#8B1C2A", "#6F1721", "#FBF1F0", "Crimson 原值略亮，压至 L=0.42"),
    ("Yale",               "#00356B", AS_IS,      None,                    "#00356B", "#002651", "#F0F4F9", "Yale Blue，蓝系模范生"),
    ("Princeton",          "#E77500", ADJUST,     dict(L=0.45, C=0.088),   "#7A4621", "#63391C", "#F8F2EE", "亮橙压成焦橙/古铜，近乎换色"),
    ("UC Berkeley",        "#002676", AS_IS,      None,                    "#002676", "#001958", "#EFF4FB", "Berkeley Blue 贴下界过带"),
    ("U Chicago",          "#800000", AS_IS,      None,                    "#800000", "#640201", "#FCF1EF", "Maroon 教科书级"),
    ("Columbia",           "#B9D9EB", UNSUITABLE, None,                    None,      None,      None,      "浅蓝纸色级，建议 ink-navy 替代"),
    ("CMU",                "#C41230", ADJUST,     dict(L=0.42),            "#8B1C27", "#6F171F", "#FBF1F0", "Carnegie Red 偏亮，压至 L=0.42"),
    ("Michigan",           "#00274C", ADJUST,     dict(L=0.315),           "#0C3359", "#052442", "#F0F4F9", "低于 L 下界，提至带内"),
    ("Oxford",             "#002147", ADJUST,     dict(L=0.315),           "#103259", "#082342", "#F0F4F9", "低于 L 下界，提至带内"),
    ("Cambridge",          "#133844", AS_IS,      None,                    "#133844", "#0B2832", "#EEF5F7", "官方核心盘 Dark Blue（定位即 accent）"),
    ("UCL",                "#361A54", ADJUST,     dict(L=0.315),           "#3C215B", "#2B1643", "#F4F2F8", "贴下界边缘，提至 L=0.315"),
    ("ETH Zurich",         "#215CAF", ADJUST,     dict(L=0.42, C=0.10),    "#284D83", "#203D68", "#F0F4F9", "偏亮偏艳，压暗去彩"),
    ("U Toronto",          "#1E3765", AS_IS,      None,                    "#1E3765", "#14284D", "#F0F4F9", "PMS 655"),
    ("東京大学 UTokyo",     "#0B8BEE", ADJUST,     dict(L=0.42, C=0.11),    "#104F86", "#0E3F6B", "#EFF4F9", "淡青为亮天蓝，压成深淡青"),
]

# 北大官方 FAQ 同页并存的第二值（Web: 94070A）——必须判 FAIL（不过联合门），防「官网写的是 94070A」类 issue
PKU_WEB_SECOND_VALUE = "#94070A"

# 剑桥 2024 新核心 Cambridge Blue（亮薄荷）——判不适合作 accent
CAMBRIDGE_2024_CORE = "#8EE8D8"

# 负样本锚点（准入带必须全部拦截）
NEGATIVES = [
    ("纯红(刺眼)",            "#FF0000"),
    ("Material 红(刺眼)",     "#E53935"),
    ("MIT Bright Red(太亮)",  "#FF1423"),
    ("莫兰迪尘粉(亮x灰浊)",    "#C8ADA7"),
    ("莫兰迪灰绿(亮x灰浊)",    "#A3B1A1"),
    ("莫兰迪藕紫(亮x灰浊)",    "#B79EA6"),
    ("数据金(案例B Fig3)",    "#E3B505"),
    ("Michigan Maize(亮金)",  "#FFCB05"),
    ("北大官方Web并存值",      PKU_WEB_SECOND_VALUE),
    ("Cambridge Blue 2024",   CAMBRIDGE_2024_CORE),
]

# 两组手调真值（公式自检：公式输出与手调值偏差 dL/dC <= 0.002 级）
HAND_TUNED = [
    ("pku-red", "#8B0012", "#6E000E", "#FBF0F1"),
    ("oxblood", "#7A0C1E", "#5E0916", "#FBF1F2"),
]

# ============================================================
# 四、全量验证套件
# ============================================================

def fmt(h, label=''):
    L, C, H = hex_to_oklch(h)
    hh, ss, ll = hex_to_hsl(h)
    cr = contrast_vs_white(h)
    return (f"{label:30s} {h:8s} | OKLCH L={L:.3f} C={C:.4f} H={H:6.1f} | "
            f"HSL {hh:5.1f} {ss:5.1f}% {ll:5.1f}% | CRvW {cr:5.2f}:1")

def run_suite():
    failures = []

    def expect(cond, msg):
        if not cond:
            failures.append(msg)

    print("=" * 100)
    print("SUITE 1/4 — 机构判定（23 所）：官方值 -> 判定 -> 三槽（与 accent_presets.md §3 表逐字节一致）")
    print("=" * 100)
    for name, official, verdict, params, e_acc, e_deep, e_tint, note in INSTITUTIONS:
        if verdict == UNSUITABLE:
            v, fails = band_check(official)
            expect(v == "FAIL", f"{name}: 判「不适合」但官方值居然过带")
            print(f"{name:20s} 官方 {official}  判定=不适合作 accent 本体（{'; '.join(fails)}）  {note}")
            continue
        if verdict == AS_IS:
            acc = official
            v, fails = band_check(acc)
            expect(v == "PASS", f"{name}: 直接可用档未过带 {fails}")
            tag = "直接可用"
        else:
            src = official if official else cmyk_naive(94, 75, 10, 0)   # 国科大：官方 CMYK C94 M75 Y10 K0 的 naive 色相
            acc = project(src, **params)
            expect(acc == e_acc, f"{name}: project 实算 {acc} != 表值 {e_acc}")
            v, fails = band_check(acc)
            expect(v == "PASS", f"{name}: 微调值未过带 {fails}")
            tag = f"微调 {official if official else '(CMYK)'}->{acc}"
        d, t = derive3(acc)
        if name.startswith("北京大学"):
            # 默认预设保留手调 deep/tint；公式值另行自检（SUITE 3）
            d, t = e_deep, e_tint
        expect(acc == e_acc, f"{name}: accent {acc} != 表值 {e_acc}")
        expect(d == e_deep, f"{name}: deep 实算 {d} != 表值 {e_deep}")
        expect(t == e_tint, f"{name}: tint 实算 {t} != 表值 {e_tint}")
        L, C, H = hex_to_oklch(acc)
        print(f"{name:20s} {tag:26s} accent={acc} deep={d} tint={t} | L={L:.3f} C={C:.4f} H={H:5.1f} CR={contrast_vs_white(acc):.1f} [{v}]")

    print()
    print("=" * 100)
    print("SUITE 2/4 — 预设库（8 个）：准入带 + 公式一致性 + tint 可辨性（对 --surface " + SURFACE + " 的 dC >= 0.005）")
    print("=" * 100)
    Cs = hex_to_oklch(SURFACE)[1]
    for key, cn, acc, deep, tint, hand, achrom in PRESETS:
        v, fails = band_check(acc, allow_achromatic=achrom)
        expect(v == "PASS", f"preset {key}: accent 未过带 {fails}")
        d, t = derive3(acc)
        if not hand:
            expect(d == deep, f"preset {key}: deep 公式值 {d} != 表值 {deep}")
            expect(t == tint, f"preset {key}: tint 公式值 {t} != 表值 {tint}")
        Ct = hex_to_oklch(tint)[1]
        dC = Ct - Cs
        expect(dC >= 0.005, f"preset {key}: tint 对 surface 的 dC={dC:.4f} < 0.005")
        L, C, H = hex_to_oklch(acc)
        star = "（手调保留）" if hand else ""
        exc = "（近无彩声明例外）" if achrom else ""
        print(f"{key:16s} {cn:8s} accent={acc} deep={deep} tint={tint} | L={L:.3f} C={C:.4f} H={H:5.1f} CR={contrast_vs_white(acc):.1f} dC(tint)={dC:.4f} [{v}]{star}{exc}")

    print()
    print("=" * 100)
    print("SUITE 3/4 — 公式对两组手调真值的自检（deep/tint 偏差 dL、dC 均须 <= 0.002 量级）")
    print("=" * 100)
    TOL = 0.0025
    for key, acc, want_d, want_t in HAND_TUNED:
        d, t = derive3(acc)
        Ld, Cd, _ = hex_to_oklch(d); Lw, Cw, _ = hex_to_oklch(want_d)
        Lt, Ct, _ = hex_to_oklch(t); Lx, Cx, _ = hex_to_oklch(want_t)
        dLd, dCd = Ld - Lw, Cd - Cw
        dLt, dCt = Lt - Lx, Ct - Cx
        expect(abs(dLd) <= TOL and abs(dCd) <= TOL, f"{key}: deep 公式偏差超阈 dL={dLd:+.4f} dC={dCd:+.4f}")
        expect(abs(dLt) <= TOL and abs(dCt) <= TOL, f"{key}: tint 公式偏差超阈 dL={dLt:+.4f} dC={dCt:+.4f}")
        print(f"{key:8s} deep 公式 {d} vs 手调 {want_d}（dL={dLd:+.4f} dC={dCd:+.4f}） | tint 公式 {t} vs 手调 {want_t}（dL={dLt:+.4f} dC={dCt:+.4f}）")

    print()
    print("=" * 100)
    print("SUITE 4/4 — 负样本拦截（8 类刺眼/灰浊/亮金 + 北大 Web 并存值 + 剑桥 2024 薄荷，须全 FAIL）")
    print("=" * 100)
    for lbl, h in NEGATIVES:
        v, fails = band_check(h)
        expect(v == "FAIL", f"负样本 {lbl} {h} 居然过带")
        print(fmt(h, lbl) + f" | {v} ({'; '.join(fails)})")
    # 北大双值案专项：#94070A 必须栽在联合门（L 0.422 -> C 上限 0.149，实际 0.168）
    L94, C94, _ = hex_to_oklch(PKU_WEB_SECOND_VALUE)
    joint94 = 0.55 - 0.95 * L94
    expect(C94 > joint94, f"#94070A 联合门断言失效：C={C94:.3f} <= joint={joint94:.3f}")
    print(f"\n北大双值案：官方 FAQ 同页并存 RGB(139,0,18)=#8B0012 与 Web 值 {PKU_WEB_SECOND_VALUE}；"
          f"后者 L={L94:.3f} -> C 上限 {joint94:.3f}，实际 C={C94:.3f}，不过联合门 -> 本 skill 取官方 RGB 值 #8B0012")
    # 修正函数自检：典型 FAIL 输入修正后必须过带
    for h in ("#E53935", PKU_WEB_SECOND_VALUE, "#C8ADA7", "#E3B505"):
        c = correct(h)
        v, fails = band_check(c)
        expect(v == "PASS", f"correct({h}) = {c} 修正后仍不过带 {fails}")
        print(f"修正自检：{h} -> {c} [{v}]")

    print()
    if failures:
        print("!" * 100)
        print(f"SUITE FAILED — {len(failures)} 条断言未过：")
        for f in failures:
            print("  - " + f)
        return 1
    print(f"ALL CHECKS PASSED — 机构 {len(INSTITUTIONS)} 条判定、预设 {len(PRESETS)} 组、手调自检 {len(HAND_TUNED)} 组、负样本 {len(NEGATIVES)} 个，全部断言通过。")
    return 0

# ============================================================
# 五、CLI
# ============================================================

HEX_RE = re.compile(r'^#?[0-9A-Fa-f]{6}$')

def parse_hex_arg(s):
    if not HEX_RE.match(s or ""):
        print(f"非法 hex：{s!r}（应为 #RRGGBB）", file=sys.stderr)
        sys.exit(2)
    return '#' + s.lstrip('#').upper()

def cmd_hex(h):
    print(fmt(h, 'input'))
    return 0

def cmd_check(h):
    print(fmt(h, 'input'))
    v, fails = band_check(h)
    if v == "PASS":
        # 第五道门（伴随成立）：公式 tint 对 --surface 的可辨性
        dC = hex_to_oklch(derive3(h)[1])[1] - hex_to_oklch(SURFACE)[1]
        if dC >= 0.005:
            print(f"判定：PASS（准入带 v2 五道硬门全过；tint 可辨性 dC={dC:.4f}>=0.005；三槽推导用 --derive）")
            return 0
        v, fails = "FAIL", [f"tint dC={dC:.4f}<0.005（对 --surface 不可辨）"]
    print("判定：FAIL")
    for f in fails:
        print("  未过门：" + f)
    c = correct(h)
    Lc, Cc, Hc = hex_to_oklch(c)
    print(f"修正值（保色相 H 不变，只动 L/C）：{c}  (L={Lc:.3f} C={Cc:.4f} H={Hc:.1f} CR={contrast_vs_white(c):.2f}:1)")
    d, t = derive3(c)
    print(f"修正值三槽：--accent:{c}; --accent-deep:{d}; --accent-tint:{t};")
    if contrast_vs_white(h) < 4.5:
        print("警示：原值对白底对比 < 4.5:1，坚持原值时统计量小字将低于可读对比下限。")
    return 1

def cmd_derive(h):
    v, fails = band_check(h)
    if v == "FAIL":
        print(f"警示：accent {h} 未过准入带 v2（{'; '.join(fails)}）——仍按公式输出三槽，建议先 --check 取修正值。")
    d, t = derive3(h)
    print(f"--accent:      {h};")
    print(f"--accent-deep: {d};")
    print(f"--accent-tint: {t};")
    return 0

def main():
    ap = argparse.ArgumentParser(
        prog="accent_tools.py",
        description="强调色准入带 v2 校验 + 三槽推导（配套 references/accent_presets.md；无参数则跑全量验证套件）")
    ap.add_argument('--hex', metavar='#RRGGBB', help='打印该色的 OKLCH / HSL / 对白底对比度')
    ap.add_argument('--check', metavar='#RRGGBB', help='准入带 v2 判定；FAIL 给修正值（保色相）+ 修正值三槽')
    ap.add_argument('--derive', metavar='#RRGGBB', help='由 accent 推导三槽（accent/deep/tint）')
    args = ap.parse_args()
    if args.hex:
        sys.exit(cmd_hex(parse_hex_arg(args.hex)))
    if args.check:
        sys.exit(cmd_check(parse_hex_arg(args.check)))
    if args.derive:
        sys.exit(cmd_derive(parse_hex_arg(args.derive)))
    sys.exit(run_suite())

if __name__ == '__main__':
    main()
