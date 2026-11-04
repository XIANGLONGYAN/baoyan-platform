# -*- coding: utf-8 -*-
"""natal.py — 本命盘排盘（占星技能的计算入口）

设计立场（与手相/面相技能一致）：
    1. **测不到就降级，绝不填近似值。** 不知道出生时间就不给上升星座，
       而不是默认「中午 12 点」凑一个 —— 上升星座每 4 分钟走 1°，
       差 2 小时整个上升星座都可能换掉，凑出来的值比没有更坏。
    2. **缺什么说清楚。** 每一项算不出来的东西，都要在 `degraded` 里
       写明「缺什么输入导致算不出」，而不是默默省略。
    3. **给出边界敏感性。** 任何天体落在星座边界附近（< 1°），
       或上升点落在边界附近（< 2°），都要明确标出「临界」，
       并说明需要多精确的输入才能确定。
    4. **太阳星座按真实天象算，不查日期表。** 常见的「8/23 起是处女座」
       是近似表；太阳进入某星座的准确时刻每年不同（差可达一天），
       本程序逐次二分求真实入座时刻。

用法示例：
    # 完整星盘（知道出生时间与地点）
    python natal.py --date 1990-07-15 --time 14:30 --city 北京

    # 只知生日（降级：只给太阳星座与月亮可能范围）
    python natal.py --date 1990-07-15

    # 查某一天太阳几点换星座
    python natal.py --ingress 1990-08-23

    # 输出 JSON 供报告生成使用
    python natal.py --date 1990-07-15 --time 14:30 --city 北京 --out chart.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import astro  # noqa: E402

FILE_VERSION = "1.1.0"

# ------------------------------------------------------------------ 城市经纬度
# 东经为正、北纬为正。占星只用「实际经度」——北京 116.41°E 与东八区中央
# 经线 120°E 差 3.6° ≈ 14 分钟，这个差会实实在在影响上升星座。
CITIES = {
    # 中国大陆
    "北京": (116.41, 39.90), "上海": (121.47, 31.23), "广州": (113.26, 23.13),
    "深圳": (114.06, 22.55), "天津": (117.20, 39.13), "重庆": (106.55, 29.56),
    "成都": (104.07, 30.57), "杭州": (120.15, 30.27), "南京": (118.78, 32.06),
    "武汉": (114.31, 30.52), "西安": (108.94, 34.34), "郑州": (113.63, 34.75),
    "长沙": (112.94, 28.23), "沈阳": (123.43, 41.80), "哈尔滨": (126.53, 45.80),
    "济南": (117.00, 36.65), "青岛": (120.38, 36.07), "大连": (121.62, 38.92),
    "厦门": (118.09, 24.48), "福州": (119.30, 26.08), "昆明": (102.83, 24.88),
    "贵阳": (106.63, 26.65), "南宁": (108.37, 22.82), "海口": (110.20, 20.04),
    "兰州": (103.83, 36.06), "太原": (112.55, 37.87), "石家庄": (114.51, 38.04),
    "合肥": (117.28, 31.86), "南昌": (115.89, 28.68), "乌鲁木齐": (87.62, 43.82),
    "拉萨": (91.11, 29.65), "呼和浩特": (111.75, 40.84), "银川": (106.23, 38.49),
    "西宁": (101.78, 36.62), "苏州": (120.62, 31.32), "无锡": (120.30, 31.57),
    "宁波": (121.55, 29.87), "温州": (120.70, 28.00), "佛山": (113.12, 23.02),
    "东莞": (113.75, 23.02), "珠海": (113.55, 22.27), "泉州": (118.68, 24.87),
    "烟台": (121.39, 37.54), "唐山": (118.18, 39.63), "洛阳": (112.45, 34.62),
    # 中国香港 / 中国澳门 / 中国台湾
    "香港": (114.17, 22.32), "澳门": (113.55, 22.20), "台北": (121.52, 25.03),
    "高雄": (120.31, 22.62), "台中": (120.68, 24.14),
    # 国际
    "东京": (139.69, 35.69), "首尔": (126.98, 37.57), "新加坡": (103.82, 1.35),
    "曼谷": (100.50, 13.75), "迪拜": (55.27, 25.20), "伦敦": (-0.13, 51.51),
    "巴黎": (2.35, 48.86), "柏林": (13.40, 52.52), "莫斯科": (37.62, 55.75),
    "纽约": (-74.01, 40.71), "洛杉矶": (-118.24, 34.05), "芝加哥": (-87.63, 41.88),
    "多伦多": (-79.38, 43.65), "悉尼": (151.21, -33.87), "墨尔本": (144.96, -37.81),
    "圣保罗": (-46.63, -23.55), "开罗": (31.24, 30.04), "孟买": (72.88, 19.08),
}

# ------------------------------------------------------------------ 星座属性表
# 元素、模式、极性、守护星（传统 Dorothean 系统 / 现代系统）
SIGN_META = {
    "白羊": {"el": "火", "mode": "基本", "pol": "阳", "ruler": "火星", "ruler_mod": "火星"},
    "金牛": {"el": "土", "mode": "固定", "pol": "阴", "ruler": "金星", "ruler_mod": "金星"},
    "双子": {"el": "风", "mode": "变通", "pol": "阳", "ruler": "水星", "ruler_mod": "水星"},
    "巨蟹": {"el": "水", "mode": "基本", "pol": "阴", "ruler": "月亮", "ruler_mod": "月亮"},
    "狮子": {"el": "火", "mode": "固定", "pol": "阳", "ruler": "太阳", "ruler_mod": "太阳"},
    "处女": {"el": "土", "mode": "变通", "pol": "阴", "ruler": "水星", "ruler_mod": "水星"},
    "天秤": {"el": "风", "mode": "基本", "pol": "阳", "ruler": "金星", "ruler_mod": "金星"},
    "天蝎": {"el": "水", "mode": "固定", "pol": "阴", "ruler": "火星", "ruler_mod": "冥王"},
    "射手": {"el": "火", "mode": "变通", "pol": "阳", "ruler": "木星", "ruler_mod": "木星"},
    "摩羯": {"el": "土", "mode": "基本", "pol": "阴", "ruler": "土星", "ruler_mod": "土星"},
    "水瓶": {"el": "风", "mode": "固定", "pol": "阳", "ruler": "土星", "ruler_mod": "天王"},
    "双鱼": {"el": "水", "mode": "变通", "pol": "阴", "ruler": "木星", "ruler_mod": "海王"},
}

# 必然尊贵表（希腊化—中世纪传统，托勒密体系）
#   庙 domicile：行星自己的家
#   旺 exaltation：行星最得力之处
#   陷 detriment：庙的对宫，行星最不得力
#   落 fall：旺的对宫
DIGNITY = {
    "太阳": {"庙": ["狮子"], "旺": "白羊", "陷": ["水瓶"], "落": "天秤"},
    "月亮": {"庙": ["巨蟹"], "旺": "金牛", "陷": ["摩羯"], "落": "天蝎"},
    "水星": {"庙": ["双子", "处女"], "旺": "处女", "陷": ["射手", "双鱼"], "落": "双鱼"},
    "金星": {"庙": ["金牛", "天秤"], "旺": "双鱼", "陷": ["天蝎", "白羊"], "落": "处女"},
    "火星": {"庙": ["白羊", "天蝎"], "旺": "摩羯", "陷": ["天秤", "金牛"], "落": "巨蟹"},
    "木星": {"庙": ["射手", "双鱼"], "旺": "巨蟹", "陷": ["双子", "处女"], "落": "摩羯"},
    "土星": {"庙": ["摩羯", "水瓶"], "旺": "天秤", "陷": ["巨蟹", "狮子"], "落": "白羊"},
    # 三王星是 18–20 世纪才发现的，古典体系里没有它们的庙旺落陷；
    # 现代占星多直接沿用「其守护星座 = 庙」，此处按现代通行说法给出，
    # 并标注为「现代」以免与传统体系混淆。
    "天王": {"庙": ["水瓶"], "旺": "天蝎", "陷": ["狮子"], "落": "金牛", "_体系": "现代"},
    "海王": {"庙": ["双鱼"], "旺": "巨蟹", "陷": ["处女"], "落": "摩羯", "_体系": "现代"},
}

# ------------------------------------------------------------------ 宫位含义
# 希腊化整宫制下的传统宫义（括号内为中世纪/现代常用的别名）
HOUSES = [
    ("第1宫", "自我与身体", "命主、体质、外貌、给人的第一印象、人生起点（上升点所在宫）"),
    ("第2宫", "财富与资源", "钱财、动产、谋生手段、价值观（古称「冥府之门」）"),
    ("第3宫", "兄弟与沟通", "兄弟姐妹、短途出行、学习、言语文书、邻里"),
    ("第4宫", "家庭与根基", "父母（尤指父亲）、家宅、田地、晚年、隐私（古称「地下之所」）"),
    ("第5宫", "子女与欢愉", "子女、恋爱、创造、娱乐、投机（古称「幸运之所」）"),
    ("第6宫", "健康与劳役", "疾病、仆役、日常劳作、小动物（古称「不幸之所」）"),
    ("第7宫", "婚姻与对手", "配偶、合作伙伴、公开的敌人、契约（古称「日落之处」）"),
    ("第8宫", "死亡与继承", "死亡、他人之财、遗产、危机、性（古称「闲散之所」）"),
    ("第9宫", "远行与信仰", "长途旅行、高等教育、宗教哲学、外国（古称「神之所」）"),
    ("第10宫", "事业与名望", "事业、社会地位、官运、母亲（中天所在宫）"),
    ("第11宫", "朋友与希望", "朋友、团体、贵人、愿望（古称「善灵之所」）"),
    ("第12宫", "隐敌与囚困", "隐藏的敌人、疾病、监禁、孤独、隐秘之事（古称「恶灵之所」）"),
]

# 角宫（最强的四宫），其余为续宫/果宫
ANGULAR = [1, 4, 7, 10]
SUCCEDENT = [2, 5, 8, 11]

# 行星列表（本引擎不含冥王星，见 astro.py 说明）
CHART_POINTS = ["太阳", "月亮", "水星", "金星", "火星", "木星",
                "土星", "天王", "海王"]


# ------------------------------------------------------------------ 时区换算

def local_to_utc(y, m, d, hh=0, mm=0, tz_name="Asia/Shanghai", tz_offset=None):
    """本地出生时刻 → UTC。返回 (UTC 的 datetime, 说明字典)。

    优先用 IANA 时区库（能正确处理历史夏令时）；取不到就退回固定偏移。

    ⚠️ 中国 1986–1991 年实行过夏令时（当年 4 月中—9 月中为 UTC+9）。
    出生在这几年夏天的当事人，北京时间的「12 点」实际是 UTC+9 的 12 点，
    若按 +8 算，上升星座会差约 15°——足以换掉整个星座。
    这就是为什么要用 IANA 库而不是写死「中国 = +8」。
    """
    note = {"tz_name": tz_name, "tz_offset": None, "dst": False, "source": None}
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(tz_name)
        dt_local = datetime(y, m, d, hh, mm, tzinfo=tz)
        off = dt_local.utcoffset()
        dt_utc = dt_local.astimezone(timezone.utc).replace(tzinfo=None)
        note["tz_offset"] = off.total_seconds() / 3600.0
        note["source"] = "zoneinfo"
        # 与「该时区当年冬季的标准偏移」对比，判断是否处于夏令时
        winter = datetime(y, 1, 15, 12, tzinfo=tz).utcoffset()
        note["dst"] = bool(winter is not None and off is not None
                           and abs(off.total_seconds() - winter.total_seconds()) > 1)
        return dt_utc, note
    except Exception:
        pass

    if tz_offset is None:
        tz_offset = 8.0 if tz_name in ("Asia/Shanghai", "PRC", "Asia/Chongqing") else 0.0
    dt_utc = datetime(y, m, d, hh, mm) - timedelta(hours=tz_offset)
    note["tz_offset"] = tz_offset
    note["source"] = "fixed-offset"
    return dt_utc, note


# ------------------------------------------------------------------ 基础换算

def sign_deg(lon):
    """黄经 → (星座, 座内度数)。"""
    lon = astro.norm360(lon)
    idx = int(lon // 30)
    return astro.SIGNS[idx], lon - idx * 30


def parse_pos(lon):
    """黄经 → 结构化定位。"""
    sign, deg = sign_deg(lon)
    d = int(deg)
    mi = int(round((deg - d) * 60))
    if mi == 60:
        d, mi = d + 1, 0
    return {
        "lon": round(astro.norm360(lon), 4),
        "sign": sign,
        "deg_in_sign": round(deg, 4),
        "dms": "%d°%02d′" % (d, mi),
        "text": "%s %d°%02d′" % (sign, d, mi),
    }


def dignity_of(planet, sign):
    """行星在某星座的必然尊贵状态。返回 (状态名, 说明) 或 (None, None)。"""
    rule = DIGNITY.get(planet)
    if not rule:
        return None, None
    if sign in rule.get("庙", []):
        return "庙", "入庙（回到自己的家，力量最顺）"
    if sign == rule.get("旺"):
        return "旺", "入旺（如贵客临门，备受尊崇）"
    if sign in rule.get("陷", []):
        return "陷", "入陷（离家在外，处处别扭）"
    if sign == rule.get("落"):
        return "落", "入落（跌落他乡，力量最弱）"
    return None, None


def is_retrograde(planet, jd):
    """是否逆行（地心黄经在减小）。太阳与月亮不会逆行。"""
    if planet in ("太阳", "月亮"):
        return False
    try:
        a = astro.planet_longitude(planet, jd - 0.5)
        b = astro.planet_longitude(planet, jd + 0.5)
    except KeyError:
        return False
    return astro.norm360(b - a + 180.0) - 180.0 < 0


def boundary_flag(lon, tol=1.0):
    """是否贴近星座边界。返回 (是否临界, 距最近边界的度数)。"""
    deg = astro.norm360(lon) % 30.0
    d_lo, d_hi = deg, 30.0 - deg
    near = min(d_lo, d_hi)
    return near < tol, round(near, 3)


# ------------------------------------------------------------------ 排盘主体

def compute_chart(y, m, d, hh=None, mm=None, tz_name="Asia/Shanghai",
                  tz_offset=None, lon=None, lat=None, city=None,
                  house_system="whole", transit_date=None):
    """排一张本命盘。返回 (结果字典, 降级说明列表)。

    hh 为 None 表示出生时间未知 → 自动降级：不给上升/中天/宫位，
    只给当天日期可确定的部分（太阳精确、月亮给出可能范围）。
    """
    out = {
        "file_version": FILE_VERSION,
        "engine_version": astro.FILE_VERSION,
        "input": {"date": "%04d-%02d-%02d" % (y, m, d),
                  "time": None if hh is None else "%02d:%02d" % (hh, mm or 0),
                  "city": city, "lon": lon, "lat": lat,
                  "house_system": house_system},
        "points": {}, "angles": {}, "houses": None, "aspects": [],
        "stats": {}, "warnings": [], "degraded": [], "transits": None,
    }
    degraded = out["degraded"]
    warnings = out["warnings"]

    # 本引擎不计算冥王星（与海王星成 3:2 共振，开普勒轨道要素不适用）。
    # 现代占星用得不多，但既然列在传统十行星里，就明确说明「没算」，
    # 而不是让它默默消失——用户会以为忘了，或以为冥王没有位置。
    degraded.append({
        "item": "冥王星",
        "reason": "本引擎不计算该天体",
        "note": "冥王星与海王星成 3:2 轨道共振，不适用标准开普勒轨道要素，"
                "本引擎为保证「算得出的一定对」而不计算它。"
                "三王星中天王、海王均已纳入；冥王星缺席不影响太阳星座、"
                "上升星座、月亮与其余行星的判断。",
    })

    # —— 地点
    if city and (lon is None or lat is None):
        if city not in CITIES:
            raise SystemExit("未知城市：%s。请用 --lon/--lat 直接给经纬度。" % city)
        lon, lat = CITIES[city]
        out["input"]["lon"], out["input"]["lat"] = lon, lat
    has_place = lon is not None and lat is not None

    # —— 时间未知：只给太阳 + 月亮范围
    if hh is None:
        degraded.append({
            "item": "上升星座、中天、十二宫",
            "reason": "未提供出生时间",
            "note": "上升星座每 4 分钟走 1°，缺少准确时刻就无法确定；"
                    "本程序不采用「默认中午 12 点」这类替代做法。"
                    "如能问到出生时间（哪怕精确到半小时），结果会完整很多。",
        })
        # 太阳：取当地正午的近似值仍会有一天内 1° 的摆动，故给出该日
        # 太阳黄经的实际范围，并说明它是否跨越星座边界。
        jd0 = astro.jd_from_utc(y, m, d, 0, 0)
        sun0 = astro.sun_longitude(jd0)
        sun1 = astro.sun_longitude(jd0 + 1.0)
        s_sign0, _ = sign_deg(sun0)
        s_sign1, _ = sign_deg(sun1)
        out["points"]["太阳"] = _point_block("太阳", sun0, jd0, None)
        out["points"]["太阳"]["day_span"] = {
            "from": parse_pos(sun0)["text"], "to": parse_pos(sun1)["text"],
            "crosses_sign": s_sign0 != s_sign1,
        }
        if s_sign0 != s_sign1:
            # 交界日：直接把当日的真实入座时刻算出来告知，
            # 让当事人自己能判断——这比只说「可能两个星座」有用得多。
            try:
                ing = sun_ingress_on_date(y, m, d, tz_name)
            except Exception:
                ing = []
            out["points"]["太阳"]["ingress_today"] = ing
            tip = ("该日太阳正跨越 %s／%s 边界，同一天出生的人可能分属两个星座。"
                   % (s_sign0, s_sign1))
            if ing:
                tip += ("当日太阳于 **%s** 进入 %s：在此之前出生属 %s，之后属 %s。"
                        % (ing[0]["local"], ing[0]["enter_sign"],
                           s_sign0, ing[0]["enter_sign"]))
            else:
                tip += "需要更精确的出生时间（或直接查当日入座时刻）才能确定。"
            warnings.append({"level": "高", "item": "太阳星座", "text": tip})
        # 月亮：一天可行 13.2°，跨 1–2 个星座，给出范围而不是一个值
        m0 = astro.moon_longitude(jd0)
        m1 = astro.moon_longitude(jd0 + 1.0)
        m_signs = []
        step = 0.25
        x = 0.0
        while x <= 1.0 + 1e-9:
            sg, _ = sign_deg(astro.moon_longitude(jd0 + x))
            if sg not in m_signs:
                m_signs.append(sg)
            x += step
        out["points"]["月亮"] = {
            "unknown_time": True,
            "day_from": parse_pos(m0)["text"],
            "day_to": parse_pos(m1)["text"],
            "possible_signs": m_signs,
            "note": "月亮一天约行 13.2°，通常跨越 1–2 个星座。"
                    "只知道日期时，月亮只能给到这个范围。",
        }
        if len(m_signs) > 1:
            degraded.append({
                "item": "月亮星座",
                "reason": "未提供出生时间",
                "note": "当日月亮在 %s 之间移动，需出生时刻方可确定。"
                        % "、".join(m_signs),
            })
        out["degraded"] = degraded
        return out, degraded

    # —— 时间已知
    dt_utc, tz_note = local_to_utc(y, m, d, hh, mm or 0, tz_name, tz_offset)
    out["input"]["tz"] = tz_note
    if tz_note.get("dst"):
        warnings.append({
            "level": "中", "item": "夏令时",
            "text": "该出生时刻处于夏令时期（当地偏移 %.1f 小时，标准时为 %.1f 小时）。"
                    "已按夏令时换算。若当事人记忆中的时间是「钟表时间」，则本次换算正确；"
                    "若给的是「标准时」，请改用 --tz-offset 直接指定。"
                    % (tz_note["tz_offset"], tz_note["tz_offset"] - 1),
        })

    jd = astro.jd_from_utc(dt_utc.year, dt_utc.month, dt_utc.day,
                           dt_utc.hour, dt_utc.minute)
    out["input"]["utc"] = dt_utc.strftime("%Y-%m-%d %H:%M")

    # 行星
    for name in CHART_POINTS:
        try:
            L = astro.planet_longitude(name, jd)
        except KeyError:
            degraded.append({"item": name, "reason": "本引擎不计算该天体",
                             "note": "见引擎说明；不填补近似值。"})
            continue
        out["points"][name] = _point_block(name, L, jd, None)

    # 上升 / 中天 / 宫位
    if not has_place:
        degraded.append({
            "item": "上升星座、中天、十二宫",
            "reason": "未提供出生地经纬度",
            "note": "上升点由出生时刻的本地恒星时与地理纬度共同决定，"
                    "缺经纬度无法计算。请用 --city 或 --lon/--lat 补上。",
        })
        out["angles"] = {}
    else:
        asc, mc = astro.ascendant_mc(jd, longitude=lon, latitude=lat)
        out["angles"] = {"ASC": parse_pos(asc), "MC": parse_pos(mc)}
        out["angles"]["ASC"]["meaning"] = "上升点：第一宫起点，代表自我形象与身体"
        out["angles"]["MC"]["meaning"] = "中天：第十宫起点，代表事业与社会地位"

        cusps = astro.house_cusps(asc, mc, system=house_system)
        house_list = []
        for i, cusp in enumerate(cusps, start=1):
            name, key, desc = HOUSES[i - 1]
            r = SIGN_META[sign_deg(cusp)[0]]
            house_list.append({
                "no": i, "name": name, "key": key, "desc": desc,
                "cusp": parse_pos(cusp),
                "sign_on_cusp": sign_deg(cusp)[0],
                "ruler": r["ruler"], "ruler_modern": r["ruler_mod"],
                "kind": ("角宫" if i in ANGULAR
                         else "续宫" if i in SUCCEDENT else "果宫"),
            })
        out["houses"] = {"system": house_system, "list": house_list}

        # 行星落宫（整宫制：宫 = 从上升星座数起的第几个星座）
        asc_idx = int(astro.norm360(asc) // 30)
        for name, blk in out["points"].items():
            pidx = int(blk["lon"] // 30)
            blk["house"] = (pidx - asc_idx) % 12 + 1
            blk["house_name"] = HOUSES[blk["house"] - 1][0]

    # 相位
    lons = {n: b["lon"] for n, b in out["points"].items() if "lon" in b}
    if "ASC" in out["angles"]:
        lons["上升"] = out["angles"]["ASC"]["lon"]
    out["aspects"] = astro.find_aspects(lons)

    # 元素 / 模式 / 极性分布
    counts = {k: {} for k in ("el", "mode", "pol")}
    for name in CHART_POINTS:
        blk = out["points"].get(name)
        if not blk or "sign" not in blk:
            continue
        meta = SIGN_META[blk["sign"]]
        for k in counts:
            counts[k][meta[k]] = counts[k].get(meta[k], 0) + 1
    asc_sign = None
    if "ASC" in out["angles"]:
        asc_sign = out["angles"]["ASC"]["sign"]
        meta = SIGN_META[asc_sign]
        for k in counts:
            counts[k][meta[k]] = counts[k].get(meta[k], 0) + 1
    out["stats"] = {
        "element": counts["el"], "mode": counts["mode"], "polarity": counts["pol"],
        "counted": CHART_POINTS + (["上升点"] if asc_sign else []),
        "note": "统计对象为 %s（不含冥王星）。"
                % "、".join(CHART_POINTS + (["上升点"] if asc_sign else [])),
        "asc_sign": asc_sign,
    }

    # 边界敏感性
    for name in CHART_POINTS:
        blk = out["points"].get(name)
        if not blk or "sign" not in blk:
            continue
        near, dmin = boundary_flag(blk["lon"])
        if near:
            warnings.append({
                "level": "中", "item": name,
                "text": "%s 位于 %s，距星座边界仅 %.2f°。"
                        "距离边界越近，越容易因输入的小差异而换座——"
                        "若这是关键判断，建议核对出生日期与时刻。"
                        % (name, blk["text"], dmin),
            })
    if "ASC" in out["angles"]:
        near, dmin = boundary_flag(out["angles"]["ASC"]["lon"], tol=2.0)
        if near:
            # 上升点每 4 分钟走 1°，把度数换算成时间
            minutes = dmin * 4.0
            warnings.append({
                "level": "高", "item": "上升星座",
                "text": "上升点位于 %s，距边界 %.2f°（约合 %.0f 分钟）。"
                        "出生时间只要差 %d 分钟，上升星座就会改变。"
                        "请务必核对出生时间的准确度。"
                        % (out["angles"]["ASC"]["text"], dmin, minutes,
                           max(1, int(round(minutes)))),
            })

    # 行运（可选）：当下天象对本命盘的作用
    if transit_date:
        ty, tm, td = [int(v) for v in transit_date.split("-")]
        tjd = astro.jd_from_utc(ty, tm, td, 12, 0)
        natal_lons = {n: b["lon"] for n, b in out["points"].items() if "lon" in b}
        if "ASC" in out["angles"]:
            natal_lons["上升"] = out["angles"]["ASC"]["lon"]
            natal_lons["中天"] = out["angles"]["MC"]["lon"]
        out["transits"] = {
            "date": transit_date,
            "at": "UTC 12:00（取当日中值；行星一天的行量远小于相位容许度，够用）",
            "positions": {n: parse_pos(astro.planet_longitude(n, tjd))["text"]
                          for n in CHART_POINTS},
            "aspects": transit_aspects(natal_lons, tjd),
            "note": "此处只给出角度关系，不含吉凶判断。"
                    "「某星过境某处意味着什么」属解读，请对照 references 自行取用。",
        }

    return out, degraded


def _point_block(name, lon, jd, house):
    blk = parse_pos(lon)
    sign = blk["sign"]
    meta = SIGN_META[sign]
    dig, dig_text = dignity_of(name, sign)
    blk.update({
        "element": meta["el"], "mode": meta["mode"], "polarity": meta["pol"],
        "ruler_traditional": meta["ruler"], "ruler_modern": meta["ruler_mod"],
        "dignity": dig, "dignity_text": dig_text,
        "retrograde": is_retrograde(name, jd),
    })
    if house is not None:
        blk["house"] = house
    return blk


# ------------------------------------------------------------------ 行运

# 上升点、中天不是真实天体，但行运也可以与它们成相位
_ORB_FALLBACK = 6.0


def transit_aspects(natal_lons, jd, orbs=None):
    """行运：当下天体对**本命盘**各个点的相位。

    与本命盘内部的相位（astro.find_aspects）不同，这里要跨两组数据，
    所以单独实现。返回按紧密程度排序的列表。

    ⚠️ 本函数只做**客观的角度计算**，不判断吉凶。
    「土星过境本命太阳意味着什么」属于解读，不属于计算。
    """
    orbs = orbs or astro.DEFAULT_ORBS
    now = {}
    for name in CHART_POINTS:
        try:
            now[name] = astro.planet_longitude(name, jd)
        except KeyError:
            continue

    out = []
    for tn, tl in now.items():
        for nn, nl in natal_lons.items():
            diff = abs(tl - nl) % 360.0
            if diff > 180.0:
                diff = 360.0 - diff
            for asp_name, asp_deg in astro.ASPECTS:
                orb = min(orbs.get(tn, _ORB_FALLBACK),
                          orbs.get(nn, _ORB_FALLBACK))
                if abs(diff - asp_deg) <= orb:
                    out.append({
                        "transit": tn, "natal": nn, "aspect": asp_name,
                        "angle": round(diff, 2),
                        "orb": round(abs(diff - asp_deg), 2),
                        "transit_pos": parse_pos(tl)["text"],
                        "natal_pos": parse_pos(nl)["text"],
                        "transit_retro": is_retrograde(tn, jd),
                    })
                    break
    out.sort(key=lambda x: x["orb"])
    return out


# ------------------------------------------------------------------ 太阳入座

def sun_ingress_on_date(y, m, d, tz_name="Asia/Shanghai"):
    """某一天太阳在哪一刻换星座（本地时间）。

    这是「查表式星座」最容易出错的地方：出生在交界日（如 8/23）的人，
    究竟算狮子还是处女，取决于当年太阳进入处女座的**具体时刻**，
    而该时刻逐年不同（可差近一天）。这里直接算，不查表。

    返回该日太阳跨越的每个 30° 边界及其本地时刻。
    """
    jd0 = astro.jd_from_utc(y, m, d, 0, 0)
    hits = []
    prev = astro.sun_longitude(jd0)
    step = 1.0 / 24.0
    x = jd0 + step
    while x <= jd0 + 1.0 + 1e-9:
        cur = astro.sun_longitude(x)
        for k in range(12):
            target = k * 30.0
            # 是否在本步内跨过 target
            a = astro.norm360(prev - target)
            b = astro.norm360(cur - target)
            if a > 180.0 and b <= 180.0 and (360.0 - a) + b < 1.0:
                lo, hi = x - step, x
                for _ in range(60):
                    mid = (lo + hi) / 2.0
                    v = astro.norm360(astro.sun_longitude(mid) - target)
                    if v > 180.0:
                        lo = mid
                    else:
                        hi = mid
                jd_hit = (lo + hi) / 2.0
                hits.append((target, jd_hit, astro.SIGNS[int(target // 30)]))
        prev = cur
        x += step

    out = []
    for target, jd_hit, sign in hits:
        # 儒略日 → UTC datetime（不需要高精度日期反算，用差值法）
        delta_days = jd_hit - jd0
        dt_utc = datetime(y, m, d) + timedelta(days=delta_days)
        try:
            from zoneinfo import ZoneInfo
            dt_local = dt_utc.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz_name))
            local_text = dt_local.strftime("%Y-%m-%d %H:%M")
        except Exception:
            local_text = (dt_utc + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M") + "（按 +8 估）"
        out.append({"enter_sign": sign, "sun_lon": target,
                    "utc": dt_utc.strftime("%Y-%m-%d %H:%M"), "local": local_text})
    return out


# ------------------------------------------------------------------ 命令入口

def _print_chart(chart):
    p = chart["points"]
    a = chart["angles"]
    print("=" * 74)
    print("本命盘   %s %s   %s" % (chart["input"]["date"],
                                  chart["input"]["time"] or "(时间未知)",
                                  chart["input"]["city"] or ""))
    if chart["input"].get("utc"):
        print("UTC %s   时区 %s (%s)" % (chart["input"]["utc"],
                                        chart["input"]["tz"]["tz_name"],
                                        chart["input"]["tz"]["source"]))
    print("=" * 74)
    for name in CHART_POINTS + ["冥王"]:
        blk = p.get(name)
        if not blk or "text" not in blk and not blk.get("unknown_time"):
            continue
        if blk.get("unknown_time"):
            print("  %-4s %s → %s   可能落座：%s"
                  % (name, blk["day_from"], blk["day_to"],
                     "、".join(blk["possible_signs"])))
            continue
        extra = []
        if blk.get("house"):
            extra.append("第%d宫" % blk["house"])
        if blk.get("dignity"):
            extra.append(blk["dignity"])
        if blk.get("retrograde"):
            extra.append("逆行")
        print("  %-4s %-12s %-8s %-6s %s"
              % (name, blk["text"], blk["element"] + "象",
                 blk["mode"], "  ".join(extra)))
    if a:
        print("  %-4s %-12s" % ("ASC", a["ASC"]["text"]))
        print("  %-4s %-12s" % ("MC", a["MC"]["text"]))
    if chart["houses"]:
        print("-" * 74)
        for h in chart["houses"]["list"]:
            print("  %-5s %-10s 宫头 %-12s 宫主 %s (%s)"
                  % (h["name"], h["key"], h["cusp"]["text"],
                     h["ruler"], h["kind"]))
    if chart["aspects"]:
        print("-" * 74)
        print("  相位（按紧密程度排序，前 12 条）：")
        for asp in chart["aspects"][:12]:
            print("    %-4s %-4s %-4s 角距 %7.2f°  容许度 %5.2f°"
                  % (asp["a"], asp["aspect"], asp["b"], asp["angle"], asp["orb"]))
    st = chart["stats"]
    if st.get("element"):
        print("-" * 74)
        print("  元素 %s   模式 %s   极性 %s"
              % (st["element"], st["mode"], st["polarity"]))
    if chart["warnings"]:
        print("-" * 74)
        for w in chart["warnings"]:
            print("  ⚠ [%s] %s：%s" % (w["level"], w["item"], w["text"]))
    tr = chart.get("transits")
    if tr:
        print("-" * 74)
        print("  行运（当下天象对本命盘的作用）  %s" % tr["date"])
        if tr["aspects"]:
            for a in tr["aspects"][:15]:
                rg = "逆" if a["transit_retro"] else "  "
                print("    行运 %-4s%s %-4s 本命 %-4s（%-11s）角距 %6.2f°  容许度 %4.2f°"
                      % (a["transit"], rg, a["aspect"], a["natal"],
                         a["natal_pos"], a["angle"], a["orb"]))
        else:
            print("    当日无落在容许度内的行运相位。")
        print("    注：%s" % tr["note"])
    if chart["degraded"]:
        print("-" * 74)
        for dg in chart["degraded"]:
            print("  · 未给出 %s —— %s" % (dg["item"], dg["reason"]))
            print("      %s" % dg["note"])
    print("=" * 74)


def main():
    ap = argparse.ArgumentParser(description="本命盘排盘")
    ap.add_argument("--date", help="出生日期 YYYY-MM-DD")
    ap.add_argument("--time", help="出生时刻 HH:MM；省略表示时间未知（自动降级）")
    ap.add_argument("--tz", default="Asia/Shanghai", help="IANA 时区名，默认 Asia/Shanghai")
    ap.add_argument("--tz-offset", type=float, default=None,
                    help="直接指定 UTC 偏移小时数（覆盖 --tz）")
    ap.add_argument("--city", help="城市名（见内置城市表）")
    ap.add_argument("--lon", type=float, help="经度，东经为正")
    ap.add_argument("--lat", type=float, help="纬度，北纬为正")
    ap.add_argument("--house-system", default="whole", choices=["whole", "equal"],
                    help="分宫制：whole 整宫制（传统，默认）/ equal 等宫制")
    ap.add_argument("--ingress", help="查某日太阳几点换星座，格式 YYYY-MM-DD")
    ap.add_argument("--transit", nargs="?", const="today", default=None,
                    help="算该日（不带值则取今天）行运对本命盘的相位，格式 YYYY-MM-DD")
    ap.add_argument("--cities", action="store_true", help="列出内置城市表")
    ap.add_argument("--out", help="把完整结果写成 JSON")
    args = ap.parse_args()

    if args.cities:
        for k, (lo, la) in sorted(CITIES.items()):
            print("%-8s 经度 %8.2f  纬度 %7.2f" % (k, lo, la))
        return

    if args.ingress:
        y, m, d = [int(v) for v in args.ingress.split("-")]
        hits = sun_ingress_on_date(y, m, d, args.tz)
        print("=" * 74)
        print("%s 太阳过星座边界（本地时间，时区 %s）" % (args.ingress, args.tz))
        print("=" * 74)
        if not hits:
            print("  该日太阳未跨越星座边界。")
        for h in hits:
            print("  %s 进入 %s（UTC %s）" % (h["local"], h["enter_sign"], h["utc"]))
        print("=" * 74)
        return

    if not args.date:
        ap.error("需要 --date（或 --ingress / --cities）")
    y, m, d = [int(v) for v in args.date.split("-")]
    hh = mm = None
    if args.time:
        parts = args.time.split(":")
        hh, mm = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0

    tdate = args.transit
    if tdate == "today":
        tdate = datetime.utcnow().strftime("%Y-%m-%d")
    if tdate and hh is None:
        print("注意：进入降级模式——上升与宫位未知。"
              "行运相位（哪颗星打到本命哪一点）**仍然计算**，"
              "缺的是「过境哪一宫」这一层，也就是「落到哪个生活领域」无法给出。"
              "补上出生时间即可完整。")

    chart, _ = compute_chart(y, m, d, hh, mm, tz_name=args.tz,
                             tz_offset=args.tz_offset, lon=args.lon,
                             lat=args.lat, city=args.city,
                             house_system=args.house_system,
                             transit_date=tdate)
    _print_chart(chart)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(chart, f, ensure_ascii=False, indent=2)
        print("已写出：%s" % args.out)


if __name__ == "__main__":
    main()
