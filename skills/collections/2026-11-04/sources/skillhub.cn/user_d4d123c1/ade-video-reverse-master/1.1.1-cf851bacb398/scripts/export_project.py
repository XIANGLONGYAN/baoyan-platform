#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阿德视频反推大师 - 项目导出工具（格式对齐阿德影视制作大师 V1.0.4）
从 project.json 导出分镜脚本、提示词清单、资产文档与参考图包。
零额外 Python 依赖：Excel 需要 openpyxl（可选），未安装时自动降级为 CSV。

输出格式说明（与阿德影视制作大师 V1.0.4 完全同构）：
- 分镜脚本：字段含"台词"列，景别/运镜使用 V1.0.4 术语（大远景/远景/全景/中景/中近景/近景/特写/大特写；固定/推/拉/摇/移/跟/升/降/手持/斯坦尼康）
- 提示词清单：主文件按 V1.0.4 标准版批次格式组织（批次标题 + 本批次资产清单@引用 + 整体视觉基调 + 分镜X描述[时长] + 杜绝约束 + 台词对话列表）
- 资产文档：输出 V1.0.4 @ 资产引用清单与全身像/场景四视图提示词

用法示例：
  python export_project.py --project project.json --format md --out exports
  python export_project.py --project project.json --format csv --out exports
  python export_project.py --project project.json --format excel --out exports
  python export_project.py --project project.json --assets-doc --out exports
  python export_project.py --project project.json --reference-zip --out exports
"""

import argparse
import csv
import json
import os
import re
import sys
import zipfile

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# 分镜脚本字段（含 V1.0.4 对齐的"台词"列）
SHOT_FIELDS = [
    ("shot_id", "分镜编号"),
    ("timecode", "时间码"),
    ("duration", "时长"),
    ("shot_size", "景别"),
    ("camera_movement", "运镜"),
    ("camera_angle", "角度"),
    ("composition", "构图"),
    ("focal_length", "焦段"),
    ("speed_effect", "速度"),
    ("subject", "画面内容"),
    ("character_performance", "人物表现"),
    ("scene_description", "场景描述"),
    ("lighting", "光影"),
    ("style_tags", "风格"),
    ("dialogue", "台词"),
    ("prompt_zh", "中文提示词"),
    ("prompt_en", "英文提示词"),
    ("first_frame_prompt", "首帧提示词"),
    ("last_frame_prompt", "尾帧提示词"),
    ("negative_prompt", "负面提示词"),
    ("transition", "转场"),
    ("logic_relation", "逻辑关系"),
    ("assets_characters", "引用人物"),
    ("assets_scenes", "引用场景"),
    ("assets_audio", "引用声音"),
]

BATCH_MAX_SEC = 15.0  # V1.0.4 批次上限（秒）
FORBIDDEN_LINE = "杜绝出现背景音乐，杜绝出现字幕，只添加人声和音效、环境音。"


def load_project(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def fmt_list(v) -> str:
    if isinstance(v, list):
        return "、".join(str(x) for x in v)
    return str(v or "")


def short_name(nm: str) -> str:
    """把 '人物A – 红衣少女' 简化为 '红衣少女'；无分隔符则原样"""
    if not nm:
        return ""
    s = str(nm)
    for sep in [" – ", " - ", "—", "-"]:
        if sep in s:
            return s.split(sep)[-1].strip()
    return s.strip()


def resolve_at_ref(value, project: dict) -> str:
    """把镜头中的资产引用解析为 V1.0.4 @ 引用名。
    已含 @ 则原样返回；否则按资产档案 at_ref（优先）/name 短名匹配后规范化。
    例：'人物A' → '@是崔忻'；'场景1' → '@是唐代海边礁石岸四视图'"""
    v = str(value or "").strip()
    if not v:
        return ""
    if v.startswith("@是"):
        return v
    assets = project.get("assets", {})
    # 用正则精确匹配「前缀 + 分隔符或结尾」，避免 场景1 误匹配 场景10
    pat = re.compile(r"^" + re.escape(v) + r"(?:\s*[–—\-]\s*|$)")
    # 人物
    for c in assets.get("characters", []):
        nm = str(c.get("name", "") or "")
        if pat.match(nm):
            at = str(c.get("at_ref", "") or "").strip() or short_name(nm) or v
            return f"@是{at}"
    # 场景
    for sc in assets.get("scenes", []):
        nm = str(sc.get("name", "") or "")
        if pat.match(nm):
            at = str(sc.get("at_ref", "") or "").strip() or short_name(nm) or v
            return f"@是{at}四视图"
    return v


# ---------- 台词角色名规范化 ----------

REF_TOKEN_RE = re.compile(r"(人物[A-F]|群演[A-Z])")


def build_ref_map(project: dict) -> dict:
    """构建 资产引用名(人物A/群演A...) → @ 角色短名 的映射"""
    m = {}
    for c in project.get("assets", {}).get("characters", []):
        nm = str(c.get("name", "") or "")
        mm = re.match(r"^(人物[A-F]|群演[A-Z])", nm)
        if mm:
            m[mm.group(1)] = str(c.get("at_ref", "") or "").strip() or short_name(nm)
    return m


def normalize_dialogue_names(project: dict) -> dict:
    """把台词标注中的资产引用名替换为角色短名（内存副本，不落盘）。
    例：【对话】人物B：... → 【对话】佐藤大佐：..."""
    ref_map = build_ref_map(project)
    if not ref_map:
        return project
    for s in project.get("shots", []):
        d = s.get("dialogue")
        if d:
            s["dialogue"] = REF_TOKEN_RE.sub(lambda mo: ref_map.get(mo.group(0), mo.group(0)), str(d))
    return project


def fmt_sec(sec: float) -> str:
    return f"{sec:.1f}".rstrip('0').rstrip('.') if sec != int(sec) else f"{int(sec)}"

# ---------- V1.0.4 批次组织 ----------

def build_batches(shots: list, max_sec: float = BATCH_MAX_SEC) -> list:
    """按 V1.0.4 规则把镜头切成批次（每批 ≤15 秒；单镜超过 max_sec 时按 max_sec 拆成多个批次）。
    返回 [(起始秒, 本批秒数, [shots...]), ...]"""
    batches = []
    cur, cur_sec, start_sec = [], 0.0, 0.0
    for s in shots:
        try:
            d = float(s.get("duration", 0) or 0)
        except (TypeError, ValueError):
            d = 0.0
        if d > max_sec:
            # 先结束当前批次
            if cur:
                batches.append((start_sec, cur_sec, cur))
                start_sec += cur_sec
                cur, cur_sec = [], 0.0
            # 单镜拆成多个 max_sec 片段
            n = int(d // max_sec) + (1 if d % max_sec else 0)
            for i in range(n):
                slice_start = i * max_sec
                slice_end = min((i + 1) * max_sec, d)
                sub = dict(s)
                # 非首片段不重复输出台词，避免超长镜头切片后台词重复
                if i > 0:
                    sub.pop("dialogue", None)
                sub["_batch_slice_start"] = slice_start
                sub["_batch_slice_end"] = slice_end
                sub["_batch_slice_total"] = d
                sub["duration"] = slice_end - slice_start
                batches.append((start_sec, sub["duration"], [sub]))
                start_sec += sub["duration"]
            continue
        if cur and cur_sec + d > max_sec:
            batches.append((start_sec, cur_sec, cur))
            start_sec += cur_sec
            cur, cur_sec = [], 0.0
        cur.append(s)
        cur_sec += d
    if cur:
        batches.append((start_sec, cur_sec, cur))
    return batches


def batch_assets(shots_in_batch: list) -> tuple:
    chars, scenes, audio = set(), set(), set()
    for s in shots_in_batch:
        for v in s.get("assets_characters", []) or []:
            if str(v).strip():
                chars.add(str(v).strip())
        for v in s.get("assets_scenes", []) or []:
            if str(v).strip():
                scenes.add(str(v).strip())
        for v in s.get("assets_audio", []) or []:
            if str(v).strip():
                audio.add(str(v).strip())
    return chars, scenes, audio


def shot_prompt_v104(s: dict) -> str:
    """生成单个镜头的 V1.0.4 标准版分镜描述（优先用 prompt_zh，否则拼接字段），末尾补 [X秒]。
    若镜头被切片（超长拆分），在描述前标注原始镜头与本片段起止。"""
    p = str(s.get("prompt_zh", "") or "").strip()
    if not p or p == "无":
        parts = [s.get("shot_size", ""), s.get("camera_movement", ""),
                 s.get("subject", ""), s.get("lighting", ""), s.get("style_tags", "")]
        p = "，".join(str(x) for x in parts if str(x).strip())
    d = s.get("duration")
    slice_start = s.get("_batch_slice_start")
    slice_end = s.get("_batch_slice_end")
    if slice_start is not None and slice_end is not None:
        p = f"【{s.get('shot_id','?')} 片段 {fmt_sec(slice_start)}-{fmt_sec(slice_end)} 秒 / 原镜{s.get('_batch_slice_total','?')}秒】{p}"
    if d:
        try:
            p = p.rstrip() + f"[{float(d):.0f}秒]"
        except (TypeError, ValueError):
            p = p.rstrip() + f"[{d}秒]"
    return p


def render_batch_block(idx: int, start_sec: float, secs: float, shots_in_batch: list, project: dict = None) -> str:
    lines = [f"第{idx}批次（{fmt_sec(start_sec)}秒 - {fmt_sec(start_sec + secs)}秒，合计{fmt_sec(secs)}秒）", ""]
    lines.append("本批次资产清单：")
    chars, scenes, audio = batch_assets(shots_in_batch)
    for c in sorted(chars):
        lines.append(resolve_at_ref(c, project or {}))
    for sc in sorted(scenes):
        lines.append(resolve_at_ref(sc, project or {}))
    for a in sorted(audio):
        lines.append(a)
    if not (chars or scenes or audio):
        lines.append("（本批无资产引用）")
    lines.append("")
    lines.append("整体视觉基调、色调、布光和质感：")
    style_parts = []
    for s in shots_in_batch:
        st = s.get("style_tags")
        if st:
            for piece in re.split(r"[、，,]", str(st)):
                piece = piece.strip()
                if piece and piece not in style_parts:
                    style_parts.append(piece)
    lighting = shots_in_batch[0].get("lighting") if shots_in_batch else ""
    mood = f"，光影以「{lighting}」为主" if lighting else ""
    lines.append(f"{'、'.join(style_parts) if style_parts else '写实电影感'}{mood}，画面统一。")
    lines.append("")
    for i, s in enumerate(shots_in_batch, 1):
        lines.append(f"分镜{i}")
        lines.append(shot_prompt_v104(s))
        dia = s.get("dialogue")
        if dia and str(dia).strip() and str(dia) != "无":
            lines.append(str(dia).strip())
        lines.append("")
    lines.append(FORBIDDEN_LINE)
    return "\n".join(lines)


def render_prompt_list_v104(project: dict) -> str:
    """V1.0.4 标准版提示词清单（批次组织）+ 台词对话列表"""
    lines = [f"# 提示词清单（V1.0.4 标准版） - {project.get('project_name','project')}", ""]
    lines.append(f"> 格式与「阿德影视制作大师 V1.0.4」阶段三标准版分镜完全同构，可直接复制到 Seedance 2.0 / 可灵3.0 / MiniMax H3 / 即梦 / 海螺。")
    lines.append("")
    shots = project.get("shots", [])
    batches = build_batches(shots)
    for idx, (start_sec, secs, batch_shots) in enumerate(batches, 1):
        lines.append(f"## 第{idx}批次（{fmt_sec(start_sec)}秒 - {fmt_sec(start_sec + secs)}秒，合计{fmt_sec(secs)}秒）")
        lines.append("")
        lines.append("```")
        lines.append(render_batch_block(idx, start_sec, secs, batch_shots, project))
        lines.append("```")
        lines.append("")
    # 台词对话列表
    dialogue_lines = render_dialogue_list(project, batches)
    if dialogue_lines:
        lines.append("---")
        lines.append("")
        lines.extend(dialogue_lines)
    return "\n".join(lines)


def render_dialogue_list(project: dict, batches: list = None) -> list:
    """V1.0.4 台词对话列表（从各镜头 dialogue 字段提取）"""
    if batches is None:
        shots = project.get("shots", [])
        batches = build_batches(shots)
    entries = []
    for idx, (_, _, batch_shots) in enumerate(batches, 1):
        for i, s in enumerate(batch_shots, 1):
            dia = s.get("dialogue")
            if not dia or not str(dia).strip() or str(dia) == "无":
                continue
            text = str(dia).strip()
            # 支持一条 dialogue 内多个标注（按【对话】【内心独白】【旁白】拆分）
            segs = re.split(r"(?=【(?:对话|内心独白|旁白)】)", text)
            for seg in segs:
                seg = seg.strip()
                if not seg:
                    continue
                m = re.match(r"【(对话|内心独白|旁白)】(.*)", seg, re.S)
                if m:
                    kind, rest = m.group(1), m.group(2).strip()
                    name = ""
                    mm = re.match(r"([^：:]+)[：:](.*)", rest, re.S)
                    if mm:
                        name, content = mm.group(1).strip(), mm.group(2).strip()
                    else:
                        content = rest
                    label = f"第{idx}批次 | 分镜{i}"
                    if kind == "对话":
                        entries.append(f"【{label} | {name}】\n{content}\n")
                    elif kind == "内心独白":
                        entries.append(f"【{label} | {name}（内心独白）】\n{content}\n※ 内心独白：声音正常生成，人物不可张口说话\n")
                    else:
                        entries.append(f"【{label} | 旁白】\n{content}\n")
                else:
                    entries.append(f"【第{idx}批次 | 分镜{i}】\n{seg}\n")
    if not entries:
        return []
    lines = ["```", "========== 台词对话列表 ==========", ""]
    for e in entries:
        lines.append(e)
    lines.append(f"========== 共计 {len(entries)} 条对话/独白/旁白 ==========")
    lines.append("```")
    return lines


# ---------- Markdown ----------

def export_md(project: dict, out_dir: str) -> list:
    files = []
    name = project.get("project_name", "project")

    # 分镜脚本
    md_path = os.path.join(out_dir, f"{name}_分镜脚本.md")
    lines = [f"# 分镜脚本（V1.0.4 格式） - {name}", ""]
    lines.append("| " + " | ".join(label for _, label in SHOT_FIELDS) + " |")
    lines.append("|" + "---|" * len(SHOT_FIELDS))
    for s in project.get("shots", []):
        row = []
        for key, _ in SHOT_FIELDS:
            val = s.get(key, "")
            row.append(str(val).replace("|", "\\|").replace("\n", "<br>"))
        lines.append("| " + " | ".join(row) + " |")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    files.append(md_path)

    # 提示词清单（V1.0.4 标准版批次格式）
    prompt_path = os.path.join(out_dir, f"{name}_提示词清单.md")
    with open(prompt_path, "w", encoding="utf-8") as f:
        f.write(render_prompt_list_v104(project))
    files.append(prompt_path)

    # 资产文档
    assets_path = os.path.join(out_dir, f"{name}_资产文档.md")
    with open(assets_path, "w", encoding="utf-8") as f:
        f.write(render_assets_doc(project))
    files.append(assets_path)
    return files


def render_assets_doc(project: dict) -> str:
    lines = [f"# 资产文档（V1.0.4 格式） - {project.get('project_name','project')}", ""]
    assets = project.get("assets", {})

    # V1.0.4 @ 资产引用清单
    lines.append("## 资产清单（V1.0.4 @ 引用，一键复制）")
    lines.append("```")
    for sc in assets.get("scenes", []):
        at = str(sc.get("at_ref", "") or "").strip() or short_name(sc.get("name", ""))
        base = at[:-3] if at.endswith("四视图") else at  # 防止 at_ref 已含「四视图」
        lines.append(f"@是{base}四视图")
    for c in assets.get("characters", []):
        at = str(c.get("at_ref", "") or "").strip() or short_name(c.get("name", ""))
        lines.append(f"@是{at}")
        lines.append(f"@是{at}全身像")
        lines.append(f"@是{at}四视图（Character Sheet，含正面/侧面/背面三视图+面部特写）")
    for c in assets.get("characters", []):
        at = str(c.get("at_ref", "") or "").strip() or short_name(c.get("name", ""))
        lines.append(f"@是{at}的声音")
    lines.append("```")
    lines.append("")

    lines.append("## 人物设定集")
    chars = assets.get("characters", [])
    if not chars:
        lines.append("（无）")
    for c in chars:
        lines.append(f"### {c.get('name', c.get('asset_id','?'))}")
        lines.append(f"- asset_id: {c.get('asset_id','')}")
        at = c.get("at_ref")
        if at:
            lines.append(f"- @ 引用名: {at}")
        lines.append(f"- 出场镜头: {fmt_list(c.get('appearances', []))}")
        for k, label in [("appearance", "外貌描述"), ("costume", "服装记录"),
                         ("body", "体型体态"), ("character_sheet", "一致性提示词"),
                         ("fullbody_prompt", "全身像提示词"), ("charsheet_prompt", "四视图提示词"),
                         ("reference_frames", "参考帧")]:
            v = c.get(k)
            if v:
                lines.append(f"- {label}: {v}")
        lines.append("")
    lines.append("## 场景设定集")
    scenes = assets.get("scenes", [])
    if not scenes:
        lines.append("（无）")
    for sc in scenes:
        lines.append(f"### {sc.get('name', sc.get('asset_id','?'))}")
        lines.append(f"- asset_id: {sc.get('asset_id','')}")
        at = sc.get("at_ref")
        if at:
            lines.append(f"- @ 引用名: {at}")
        lines.append(f"- 出现镜头: {fmt_list(sc.get('appearances', []))}")
        for k, label in [("environment", "环境描述"), ("props", "陈设与道具"),
                         ("lighting", "光照与氛围"), ("consistency_prompt", "一致性提示词"),
                         ("fourview_prompt", "四视图提示词"), ("reference_frames", "参考帧")]:
            v = sc.get(k)
            if v:
                lines.append(f"- {label}: {v}")
        lines.append("")
    lines.append("## 声音清单")
    audio = assets.get("audio", [])
    if not audio:
        lines.append("（无）")
    for a in audio:
        lines.append(f"### {a.get('name', a.get('asset_id','?'))}")
        at = a.get("at_ref")
        if at:
            lines.append(f"- @ 引用名: {at}")
        for k, label in [("type", "类型"), ("analysis", "分析"), ("timeline", "时间点"),
                         ("prompt", "生成提示词")]:
            v = a.get(k)
            if v:
                lines.append(f"- {label}: {v}")
        lines.append("")
    return "\n".join(lines)


# ---------- CSV ----------

def export_csv(project: dict, out_dir: str) -> list:
    files = []
    name = project.get("project_name", "project")
    csv_path = os.path.join(out_dir, f"{name}_分镜脚本.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([label for _, label in SHOT_FIELDS])
        for s in project.get("shots", []):
            row = []
            for key, _ in SHOT_FIELDS:
                val = s.get(key, "")
                row.append(fmt_list(val) if isinstance(val, list) else str(val))
            writer.writerow(row)
    files.append(csv_path)

    prompt_path = os.path.join(out_dir, f"{name}_提示词清单.csv")
    with open(prompt_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["分镜编号", "批次", "类型", "提示词"])
        shots = project.get("shots", [])
        batches = build_batches(shots)
        bidx_map = {}
        for idx, (_, _, batch_shots) in enumerate(batches, 1):
            for s in batch_shots:
                bidx_map[s.get("shot_id", "")] = idx
        for s in shots:
            bidx = bidx_map.get(s.get("shot_id", ""), "")
            writer.writerow([s.get("shot_id", ""), bidx, "标准版(V1.0.4)", shot_prompt_v104(s)])
            dia = s.get("dialogue")
            if dia and str(dia).strip() and str(dia) != "无":
                writer.writerow([s.get("shot_id", ""), bidx, "台词", str(dia).strip()])
            for key, label in [("prompt_en", "英文"), ("first_frame_prompt", "首帧"),
                               ("last_frame_prompt", "尾帧"), ("negative_prompt", "负面")]:
                val = s.get(key)
                if val and str(val).strip() and str(val) != "无":
                    writer.writerow([s.get("shot_id", ""), bidx, label, str(val)])
    files.append(prompt_path)
    return files


# ---------- Excel（可选） ----------

def export_excel(project: dict, out_dir: str) -> list:
    try:
        import openpyxl  # type: ignore
        from openpyxl.styles import Font  # type: ignore
    except ImportError:
        print("⚠️ 未安装 openpyxl，降级输出 CSV。安装：pip install openpyxl")
        return export_csv(project, out_dir)

    files = []
    name = project.get("project_name", "project")
    xlsx_path = os.path.join(out_dir, f"{name}_分镜脚本.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "分镜脚本"
    header_font = Font(bold=True)
    ws.append([label for _, label in SHOT_FIELDS])
    for cell in ws[1]:
        cell.font = header_font
    for s in project.get("shots", []):
        row = []
        for key, _ in SHOT_FIELDS:
            val = s.get(key, "")
            row.append(fmt_list(val) if isinstance(val, list) else str(val))
        ws.append(row)

    ws2 = wb.create_sheet("提示词清单")
    ws2.append(["分镜编号", "批次", "类型", "提示词"])
    for cell in ws2[1]:
        cell.font = header_font
    shots = project.get("shots", [])
    batches = build_batches(shots)
    bidx_map = {}
    for idx, (_, _, batch_shots) in enumerate(batches, 1):
        for s in batch_shots:
            bidx_map[s.get("shot_id", "")] = idx
    for s in shots:
        bidx = bidx_map.get(s.get("shot_id", ""), "")
        ws2.append([s.get("shot_id", ""), bidx, "标准版(V1.0.4)", shot_prompt_v104(s)])
        dia = s.get("dialogue")
        if dia and str(dia).strip() and str(dia) != "无":
            ws2.append([s.get("shot_id", ""), bidx, "台词", str(dia).strip()])
        for key, label in [("prompt_en", "英文"), ("first_frame_prompt", "首帧"),
                           ("last_frame_prompt", "尾帧"), ("negative_prompt", "负面")]:
            val = s.get(key)
            if val and str(val).strip() and str(val) != "无":
                ws2.append([s.get("shot_id", ""), bidx, label, str(val)])

    ws3 = wb.create_sheet("资产文档")
    ws3.append(["类型", "字段", "内容"])
    for cell in ws3[1]:
        cell.font = header_font
    assets = project.get("assets", {})
    for c in assets.get("characters", []):
        ws3.append(["人物", "名称", c.get("name", c.get("asset_id", ""))])
        if c.get("at_ref"):
            ws3.append(["人物", "@ 引用名", c.get("at_ref")])
        for k, label in [("appearance", "外貌"), ("costume", "服装"), ("body", "体态"),
                         ("character_sheet", "一致性提示词"), ("fullbody_prompt", "全身像提示词")]:
            v = c.get(k)
            if v:
                ws3.append(["人物", label, str(v)])
    for sc in assets.get("scenes", []):
        ws3.append(["场景", "名称", sc.get("name", sc.get("asset_id", ""))])
        if sc.get("at_ref"):
            ws3.append(["场景", "@ 引用名", sc.get("at_ref")])
        for k, label in [("environment", "环境"), ("props", "道具"), ("lighting", "光照"),
                         ("consistency_prompt", "一致性提示词"), ("fourview_prompt", "四视图提示词")]:
            v = sc.get(k)
            if v:
                ws3.append(["场景", label, str(v)])
    for a in assets.get("audio", []):
        ws3.append(["声音", "名称", a.get("name", a.get("asset_id", ""))])
        if a.get("at_ref"):
            ws3.append(["声音", "@ 引用名", a.get("at_ref")])
        for k, label in [("analysis", "分析"), ("timeline", "时间点"), ("prompt", "生成提示词")]:
            v = a.get(k)
            if v:
                ws3.append(["声音", label, str(v)])

    wb.save(xlsx_path)
    files.append(xlsx_path)
    return files


# ---------- 参考图包 ----------

def export_reference_zip(project: dict, base_dir: str, out_dir: str) -> list:
    files = []
    name = project.get("project_name", "project")
    zip_path = os.path.join(out_dir, f"{name}_参考图包.zip")
    assets = project.get("assets", {})
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        added = 0
        for kind, folder in [("characters", "人物"), ("scenes", "场景")]:
            for item in assets.get(kind, []):
                for frame in item.get("reference_frames", []) or []:
                    src = os.path.join(base_dir, frame)
                    if os.path.isfile(src):
                        arc = f"{folder}/{item.get('name', item.get('asset_id','?'))}/{os.path.basename(frame)}"
                        zf.write(src, arc)
                        added += 1
        for s in project.get("shots", []):
            frame = s.get("represent_frame")
            if frame:
                src = os.path.join(base_dir, frame)
                if os.path.isfile(src):
                    zf.write(src, f"关键帧/{os.path.basename(frame)}")
                    added += 1
        if added == 0:
            print("⚠️ 未找到任何参考帧文件（项目路径可能不在当前目录），仅生成空包。")
    files.append(zip_path)
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="阿德视频反推大师 - 项目导出工具（V1.0.4 格式对齐）")
    parser.add_argument("--project", required=True, help="project.json 路径")
    parser.add_argument("--format", choices=["md", "csv", "excel"], default="md",
                        help="导出格式（分镜脚本+提示词清单），默认 md")
    parser.add_argument("--assets-doc", action="store_true", help="额外导出资产文档（md）")
    parser.add_argument("--reference-zip", action="store_true", help="额外打包参考图 zip")
    parser.add_argument("--out", default="exports", help="输出目录，默认 exports")
    args = parser.parse_args()

    if not os.path.isfile(args.project):
        print(f"❌ project.json 不存在：{args.project}")
        return 1
    project = normalize_dialogue_names(load_project(args.project))
    os.makedirs(args.out, exist_ok=True)

    produced = []
    if args.format == "md":
        produced += export_md(project, args.out)
    elif args.format == "csv":
        produced += export_csv(project, args.out)
    else:
        produced += export_excel(project, args.out)
    if args.assets_doc and args.format != "md":
        md_path = os.path.join(args.out, f"{project.get('project_name','project')}_资产文档.md")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(render_assets_doc(project))
        produced.append(md_path)
    if args.reference_zip:
        base_dir = os.path.dirname(os.path.abspath(args.project))
        produced += export_reference_zip(project, base_dir, args.out)

    print("✅ 导出完成（V1.0.4 格式）：")
    for p in produced:
        print(f"  • {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
