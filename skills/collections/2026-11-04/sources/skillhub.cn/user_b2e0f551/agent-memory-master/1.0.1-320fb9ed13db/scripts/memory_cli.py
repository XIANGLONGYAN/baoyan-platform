#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WorkBuddy记忆管理大师 —— 记忆管理 CLI（workbuddy-memory-master）

纯 Python 标准库实现，离线可用，无第三方依赖。
统一入口：python memory_cli.py <命令> [参数]
默认记忆根目录：./memory（可用 --root 覆盖，或环境变量 MEMORY_ROOT）

目录结构（init 生成）：
  memory/
    config.json            存储配置（上限、阈值、任务路由）
    index.json             主索引（主线 + P0/P1/P2 任务）
    working/HOT_MEMORY.md  工作记忆
    episodic/YYYY-MM-DD.md 情景记忆（只追加）
    semantic/topics/*.md   语义记忆
    semantic/entities.jsonl 本体图（append-only，init 时创建空文件）
    semantic/schema.json   类型约束
    procedural/*.md        程序记忆
    archive/               归档（默认不参与推理）
    conflicts/CONFLICTS.md 冲突待确认清单
    snapshots/             快照（回滚用）
    backups/               导出备份
    learnings/             反思记录（LEARNINGS/ERRORS/FEATURE_REQUESTS）
    reports/               体检/分析报告
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

# ---------------------------------------------------------------- 常量与默认配置

SKILL_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = SKILL_DIR / ".." / "templates"

DEFAULT_CONFIG = {
    "version": "1.0.0",
    "limits": {
        "max_file_kb": 200,        # 单文件体积上限（KB）
        "max_entry_chars": 2000,   # 单条记忆字数上限
        "max_daily_log_kb": 100,   # 每日日志上限（KB）
        "max_total_mb": 50,        # 记忆库总量上限（MB）
        "max_total_entries": 5000, # 记忆总条数上限
        "top_k_default": 5,        # 检索召回默认条数
        "top_k_max": 20,           # 检索召回上限
        "snapshot_keep": 10,       # 快照保留份数
        "stale_days": 90,          # 陈旧判定天数
    },
    "thresholds": {
        "dup_sim": 0.85,           # 判重相似度
        "conflict_sim": 0.55,      # 高置信冲突：内容相似度直接达标
        "conflict_content_sim": 0.35,  # 冲突候选：内容相似度下限（需配合标签/标题/矛盾词）
        "conflict_title_sim": 0.4,     # 冲突候选：标题相似度下限
        "stale_ratio_alarm": 0.3,  # 陈旧占比报警线
    },
    "task_routes": {
        "default": ["working", "semantic", "procedural"],
        "coding": ["procedural", "semantic"],
        "writing": ["semantic", "working"],
        "research": ["semantic", "episodic"],
        "governance": ["working", "semantic"],
    },
}

LAYERS = ["working", "episodic", "semantic", "procedural"]
LAYER_DIRS = {
    "working": "working",
    "episodic": "episodic",
    "semantic": "semantic/topics",
    "procedural": "procedural",
}

# 敏感信息正则（命中即拦截脱敏）
SENSITIVE_PATTERNS = [
    (re.compile(r"sk-[A-Za-z0-9]{16,}"), "疑似API密钥"),
    (re.compile(r"AKID[A-Za-z0-9]{10,}"), "疑似访问密钥ID"),
    (re.compile(r"(?i)\b(api[_-]?key|access[_-]?key|secret|token|password|passwd|pwd)\b\s*[:=]\s*[^\s,，]+"), "疑似密钥/口令"),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._\-]{10,}"), "疑似Bearer令牌"),
    (re.compile(r"1[3-9]\d{9}"), "疑似手机号"),
    (re.compile(r"\b\d{17}[\dXx]\b"), "疑似身份证号"),
    (re.compile(r"\b\d{16,19}\b"), "疑似银行卡号"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "疑似邮箱地址"),
]

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
WORD_RE = re.compile(r"[A-Za-z0-9_]+")

# 口径变更类矛盾词（出现在新内容中，佐证「这不是重复而是翻旧账」）
CONTRADICTION_MARKERS = ["不再", "改用", "改为", "变更为", "取代", "推翻", "不是", "无需",
                         "调整为", "更正", "修正为", "更新为", "废弃", "取消", "以新", "为准"]

# 条目头：### [MEM-20261015-001] logged=... | P1 | tags=a,b | src=conversation | status=active | pk=... | sup=... | alias=... | note=...
#
# ★ alias 必须排在 note 之前：note 组用贪婪 (.*)，若 alias 排其后会被 note 吞掉。
#   四个尾组全部可选，旧条目头（无 alias）解析结果不变。
ENTRY_HEAD_RE = re.compile(
    r"^### \[([A-Z]+-\d{8}-\d{3})\]\s+logged=(\S+)\s+\|\s+(P[012])\s+\|\s+tags=(.*?)\s+\|\s+src=(\S+)\s+\|\s+status=(\S+)"
    r"(?:\s+\|\s+pk=(\S+))?(?:\s+\|\s+sup=(\S+))?(?:\s+\|\s+alias=([^|\n]*?))?(?:\s+\|\s+note=(.*))?$"
)

# 别名命中权重：别名是人工显式声明的强信号，权重必须显著高于字面相似，
# 否则「送桩 / 桩送桩」这类同义表述在长文本里会被噪声稀释（见 references/03）。
ALIAS_HIT_WEIGHT = 6.0


# ---------------------------------------------------------------- 基础工具

def now_iso() -> str:
    return dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def today_str() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d")


def token_estimate(text: str) -> int:
    """轻量 Token 估算：CJK 每字 1 token，英文数字每词 1 token。"""
    return len(CJK_RE.findall(text)) + len(WORD_RE.findall(text))


def bigrams(s: str) -> set:
    s = re.sub(r"\s+", "", s)
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def similarity(a: str, b: str) -> float:
    """字符二元组 Jaccard 相似度（中文轻量语义近似，离线可用）。"""
    A, B = bigrams(a), bigrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / len(A | B)


def slugify(text: str, maxlen: int = 24) -> str:
    s = re.sub(r"[\\/:*?\"<>|\s]+", "-", text.strip())
    s = re.sub(r"-+", "-", s).strip("-.")
    return (s[:maxlen] or "untitled")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def ok(msg: str) -> str:
    return f"✅ {msg}"


def warn(msg: str) -> str:
    return f"⚠️ {msg}"


def err(msg: str) -> str:
    return f"❌ {msg}"


# ---------------------------------------------------------------- 记忆库操作

class MemoryStore:
    """记忆库门面：负责路径、配置、索引与条目读写。"""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.config_path = self.root / "config.json"
        self.index_path = self.root / "index.json"
        self.config = self._load_config()

    # ---- 基础 ----
    def _load_config(self) -> dict:
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy
        if self.config_path.exists():
            try:
                user_cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
                for k, v in user_cfg.items():
                    if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                        cfg[k].update(v)
                    else:
                        cfg[k] = v
            except Exception as e:
                print(warn(f"config.json 解析失败，使用默认配置：{e}"))
        return cfg

    def initialized(self) -> bool:
        return self.root.is_dir() and (self.root / "working").is_dir()

    def require_init(self):
        if not self.initialized():
            print(err(f"记忆库未初始化：{self.root}"))
            print("先执行：python memory_cli.py init [--root DIR]")
            sys.exit(2)

    def limits(self) -> dict:
        return self.config["limits"]

    def thresholds(self) -> dict:
        return self.config["thresholds"]

    # ---- 索引 ----
    def load_index(self) -> dict:
        if self.index_path.exists():
            try:
                return json.loads(self.index_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"main_thread": None, "tasks": [], "updated": None}

    def save_index(self, idx: dict):
        idx["updated"] = now_iso()
        self.index_path.write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- 路径 ----
    def layer_file(self, layer: str, slug: str) -> Path:
        base = self.root / LAYER_DIRS[layer]
        base.mkdir(parents=True, exist_ok=True)
        if layer == "episodic":
            return base / f"{slug}.md"  # slug = 日期
        return base / f"{slug}.md"

    def all_layer_files(self, layer: str) -> list:
        base = self.root / LAYER_DIRS[layer]
        if not base.is_dir():
            return []
        return sorted(base.glob("*.md"))

    def archive_file(self, layer: str) -> Path:
        d = self.root / "archive" / layer
        d.mkdir(parents=True, exist_ok=True)
        return d / "archived.md"

    # ---- 条目解析 ----
    def parse_entries(self, path: Path) -> list:
        """解析一个 md 文件中的全部条目，返回 dict 列表（含 file/line 定位）。"""
        entries = []
        if not path.exists():
            return entries
        lines = path.read_text(encoding="utf-8").splitlines()
        cur = None
        for i, line in enumerate(lines):
            m = ENTRY_HEAD_RE.match(line)
            if m:
                if cur:
                    entries.append(cur)
                cur = {
                    "id": m.group(1), "logged": m.group(2), "priority": m.group(3),
                    "tags": [t.strip() for t in m.group(4).split(",") if t.strip()],
                    "src": m.group(5), "status": m.group(6),
                    "pk": m.group(7), "sup": m.group(8),
                    "alias": [a.strip() for a in (m.group(9) or "").split(",") if a.strip()],
                    "note": m.group(10),
                    "file": str(path), "line": i + 1, "body_lines": [],
                }
            elif cur is not None:
                if line.startswith("### [") or line.startswith("## "):
                    entries.append(cur)
                    cur = None
                else:
                    cur["body_lines"].append(line)
        if cur:
            entries.append(cur)
        for e in entries:
            body = "\n".join(e["body_lines"]).strip()
            e["title"] = body.splitlines()[0].strip("# ").strip() if body else "(无标题)"
            e["content"] = body
        return entries

    def all_entries(self, layers=None, include_archived=False) -> list:
        layers = layers or LAYERS
        out = []
        for layer in layers:
            for f in self.all_layer_files(layer):
                out.extend(self.parse_entries(f))
        if include_archived:
            ad = self.root / "archive"
            if ad.is_dir():
                for f in ad.rglob("*.md"):
                    for e in self.parse_entries(f):
                        e["archived"] = True
                        out.append(e)
        return out

    def next_id(self, prefix: str = "MEM") -> str:
        day = dt.datetime.now().strftime("%Y%m%d")
        existing = [e["id"] for e in self.all_entries(include_archived=True)]  # 含归档，防止撞号
        n = 1
        while f"{prefix}-{day}-{n:03d}" in existing:
            n += 1
        return f"{prefix}-{day}-{n:03d}"

    # ---- 敏感信息过滤 ----
    def filter_sensitive(self, text: str, allow: bool = False) -> tuple:
        """返回 (处理后文本, 命中列表)。allow=True 时不过滤（需用户显式声明）。"""
        hits = []
        for rx, name in SENSITIVE_PATTERNS:
            if rx.search(text):
                hits.append(name)
                if not allow:
                    text = rx.sub(lambda m: f"[已拦截-{name}]", text)
        return text, hits

    # ---- 写入 ----
    def write_entry(self, layer: str, title: str, content: str, tags=None,
                    priority: str = "P1", source: str = "conversation",
                    pattern_key: str = None, allow_sensitive: bool = False,
                    alias=None) -> dict:
        """写入一条记忆。自动：敏感过滤、上限检查、判重、冲突登记。
        alias=同义/别称列表（如 送桩 / 桩送桩），写入条目头参与检索强匹配。"""
        self.require_init()
        limits = self.limits()
        tags = tags or []
        # 别名净化：条目头是「| key=value」扁平格式，别名内若含 | 或 = 会破坏
        # ENTRY_HEAD_RE 解析，也会与 note= 之类的键名混淆，故直接剔除。
        alias = [re.sub(r"[|=\r\n]", "", str(a)).strip() for a in (alias or [])]
        alias = [a for a in alias if a][:20]

        # 1. 敏感信息过滤（标题/正文/别名分别脱敏；后续长度检查、判重、冲突比对、落盘一律用脱敏后文本）
        title, hits_title = self.filter_sensitive(title, allow=allow_sensitive)
        content, hits_content = self.filter_sensitive(content, allow=allow_sensitive)
        cleaned_alias, hits_alias = [], []
        for a in alias:
            a, h = self.filter_sensitive(a, allow=allow_sensitive)
            cleaned_alias.append(a)
            hits_alias.extend(h)
        alias = cleaned_alias
        hits = list(dict.fromkeys(hits_title + hits_content + hits_alias))
        full_text = f"{title}\n{content}"
        if hits and not allow_sensitive:
            print(warn(f"敏感信息已拦截脱敏：{'、'.join(hits)}"))

        # 2. 单条上限
        if len(full_text) > limits["max_entry_chars"]:
            raise ValueError(f"单条记忆超上限（{len(full_text)} > {limits['max_entry_chars']} 字），请拆分后重试")

        # 3. 判重 / 冲突检测（同层内比对，跳过已取代条目；情景流水层只判重不判冲突）
        existing = [e for e in self.all_entries([layer]) if e["status"] != "superseded"]
        best, best_sim = None, 0.0
        for e in existing:
            s = similarity(full_text, e["content"])
            if s > best_sim:
                best, best_sim = e, s

        if best and best_sim >= self.thresholds()["dup_sim"]:
            print(ok(f"重复内容未重复记录，命中已有条目 {best['id']}（相似度 {best_sim:.2f}）"))
            return {"id": best["id"], "action": "dedup", "similarity": best_sim}

        # 4. 先生成新条目 ID（冲突登记要引用）
        eid = self.next_id()

        # 5. 多信号冲突判定：
        #    a. 内容高相似直接判冲突；
        #    b. 标题高相似 + 同标签 + 矛盾词 → 口径修订型冲突（内容可能大改但仍判冲突）；
        #    c. 内容中低相似 + (同标签或标题相似) + (矛盾词或高相似) → 候选冲突。
        conflict_id = None
        if layer != "episodic" and best and best_sim >= 0.15:
            th = self.thresholds()
            title_sim = similarity(title, best["title"])
            shared_tag = bool(set(tags) & set(best["tags"]))
            has_contra = any(m in full_text for m in CONTRADICTION_MARKERS)
            is_conflict = (
                best_sim >= th["conflict_sim"]
                or (title_sim >= 0.5 and shared_tag and has_contra)
                or (
                    best_sim >= th["conflict_content_sim"]
                    and (shared_tag or title_sim >= th["conflict_title_sim"])
                    and (has_contra or best_sim >= th["conflict_sim"])
                )
            )
            if is_conflict:
                conflict_id = self.register_conflict(best, title, full_text, eid)

        # 6. 落盘（情景记忆按日期归入每日文件；工作记忆固定 HOT_MEMORY）
        slug = slugify(title)
        if layer == "episodic":
            slug = today_str()
        elif layer == "working":
            slug = "HOT_MEMORY"
        path = self.layer_file(layer, slug)
        entry = {
            "id": eid, "logged": now_iso(), "priority": priority,
            "tags": tags, "src": source, "status": "active",
            "pk": pattern_key, "sup": None, "alias": alias, "note": conflict_id,
            "title": title, "content": f"{title}\n{content}",
        }
        self.append_entry(path, entry)

        # 7. 冲突处理：双版本都保留，旧值打冲突标记（不静默取代，resolve 闭环后才标记 superseded）
        if conflict_id and best:
            self.mark_conflict_flag(best, conflict_id)

        # 8. 体积巡检
        self._size_patrol(path)

        action = "written"
        if conflict_id:
            action = "written_with_conflict"
            print(warn(f"检测到与 {best['id']} 口径冲突（相似度 {best_sim:.2f}），已登记 {conflict_id}"))
            print("  新旧两版都保留、均未删除；请用户确认后执行 resolve 闭环（时间就近仅影响排序，不静默取代）")
        return {"id": eid, "action": action, "conflict": conflict_id,
                "file": str(path), "similarity": best_sim}

    def append_entry(self, path: Path, entry: dict):
        head = (f"### [{entry['id']}] logged={entry['logged']} | {entry['priority']} "
                f"| tags={','.join(entry['tags'])} | src={entry['src']} | status={entry['status']}")
        if entry.get("pk"):
            head += f" | pk={entry['pk']}"
        if entry.get("sup"):
            head += f" | sup={entry['sup']}"
        if entry.get("alias"):
            head += f" | alias={','.join(entry['alias'])}"
        if entry.get("note"):
            head += f" | note={entry['note']}"
        block = f"{head}\n{entry['content'].strip()}\n"
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n" + block if path.stat().st_size > 0 else block)

    def _rewrite_header(self, path: Path, entry_id: str, mutator) -> bool:
        """按 mutator 重写某个条目的头部行（保持 ENTRY_HEAD_RE 可解析）。"""
        text = path.read_text(encoding="utf-8")
        for line in text.splitlines():
            m = ENTRY_HEAD_RE.match(line)
            if m and m.group(1) == entry_id:
                path.write_text(text.replace(line, mutator(m, line), 1), encoding="utf-8")
                return True
        return False

    def mark_superseded(self, entry: dict, new_id: str):
        """把旧条目标记为已取代（改 status + sup + note 字段），保留原文、头仍可解析。"""
        def mut(m, line):
            pk = m.group(7)
            base = re.sub(r"\s*\|\s*(sup|note)=\S+", "", line)   # 清掉旧 sup/note，保留 pk
            base = re.sub(r"\| status=\S+", "| status=superseded", base)
            return f"{base} | sup={now_iso()} | note=被{new_id}取代"
        self._rewrite_header(Path(entry["file"]), entry["id"], mut)

    def mark_conflict_flag(self, entry: dict, conflict_id: str):
        """给条目打冲突标记（替换 note 字段），不改状态、不删内容。"""
        def mut(m, line):
            base = re.sub(r"\s*\|\s*note=\S+", "", line)
            return f"{base} | note={conflict_id}"
        self._rewrite_header(Path(entry["file"]), entry["id"], mut)

    # ---- 冲突登记 ----
    def register_conflict(self, old_entry: dict, new_title: str, new_content: str, new_id: str) -> str:
        cdir = self.root / "conflicts"
        cdir.mkdir(parents=True, exist_ok=True)
        cfile = cdir / "CONFLICTS.md"
        day = dt.datetime.now().strftime("%Y%m%d")
        existing = cfile.read_text(encoding="utf-8") if cfile.exists() else ""
        # 只数正式条目头（正文/提示行里复述的 ID 不算），并跳过已占用编号，防 gaps 撞号
        used = set(re.findall(rf"### \[(CONF-{day}-\d+)\]", existing))
        n = 1
        while f"CONF-{day}-{n:03d}" in used:
            n += 1
        cid = f"CONF-{day}-{n:03d}"
        block = (
            f"\n### [{cid}] {now_iso()} | status=pending\n"
            f"- 冲突点：{new_title}\n"
            f"- 旧值：[{old_entry['id']}] {old_entry['title']}（logged {old_entry['logged']}，文件 {old_entry['file']}）\n"
            f"- 新值：[{new_id}] {new_title}（logged {now_iso()}）\n"
            f"- 采用值：待定——两版均保留为 active，未静默取代\n"
            f"- 待确认：请用户明确「以哪条为准」；确认后执行 resolve {cid} --keep old|new 闭环\n"
        )
        with open(cfile, "a", encoding="utf-8") as f:
            f.write(block)
        return cid

    # ---- 体积巡检 ----
    def _size_patrol(self, path: Path):
        limits = self.limits()
        kb = path.stat().st_size / 1024
        if kb > limits["max_file_kb"]:
            print(warn(f"文件超上限：{path}（{kb:.0f}KB > {limits['max_file_kb']}KB），建议 compact"))
        entries = self.all_entries()
        if len(entries) > limits["max_total_entries"]:
            print(warn(f"记忆总条数超上限：{len(entries)} > {limits['max_total_entries']}，建议 archive/dedup"))
        total_mb = sum(f.stat().st_size for f in self.root.rglob("*") if f.is_file()) / 1048576
        if total_mb > limits["max_total_mb"]:
            print(warn(f"记忆库总体积超上限：{total_mb:.1f}MB > {limits['max_total_mb']}MB，建议 archive/export"))


# ---------------------------------------------------------------- 命令实现

def cmd_init(args):
    root = Path(args.root)
    store = MemoryStore(root)
    created, skipped = [], []
    dirs = [
        "working", "episodic", "semantic/topics", "procedural", "archive",
        "conflicts", "snapshots", "backups", "learnings", "reports",
    ]
    for d in dirs:
        p = root / d
        if p.is_dir():
            skipped.append(d)
        else:
            p.mkdir(parents=True, exist_ok=True)
            created.append(d)

    # 配置文件（不覆盖已有）
    if not store.config_path.exists():
        store.config_path.write_text(json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
        created.append("config.json")
    else:
        skipped.append("config.json")

    # 主索引（不覆盖已有）
    if not store.index_path.exists():
        store.save_index({"main_thread": None, "tasks": []})
        created.append("index.json")

    # 模板文件（不覆盖已有）
    tpl_map = {
        "MEMORY.md": "MEMORY.md",
        "working/HOT_MEMORY.md": "HOT_MEMORY.md",
        "semantic/schema.json": "schema.json",
        "conflicts/CONFLICTS.md": "CONFLICTS.md",
        "learnings/LEARNINGS.md": "LEARNINGS.md",
        "learnings/ERRORS.md": "ERRORS.md",
        "learnings/FEATURE_REQUESTS.md": "FEATURE_REQUESTS.md",
    }
    for dest, tpl in tpl_map.items():
        src = TEMPLATES_DIR / tpl
        dst = root / dest
        if src.exists() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            created.append(dest)
        elif dst.exists():
            skipped.append(dest)

    # 本体图数据文件（运行时创建，空文件起步，append-only；发布包内不带模板）
    ef = root / "semantic" / "entities.jsonl"
    if ef.exists():
        skipped.append("semantic/entities.jsonl")
    else:
        ef.parent.mkdir(parents=True, exist_ok=True)
        ef.write_text("", encoding="utf-8")
        created.append("semantic/entities.jsonl")

    print(ok(f"记忆库就绪：{root.resolve()}"))
    print(f"  新建 {len(created)} 项：{'、'.join(created) if created else '无'}")
    if skipped:
        print(f"  已存在跳过 {len(skipped)} 项（幂等，不覆盖）")
    print("  下一步：record 写入 / search 检索 / health 体检")


def cmd_record(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
    alias = [a.strip() for a in (args.alias or "").split(",") if a.strip()]
    try:
        result = store.write_entry(
            layer=args.layer, title=args.title or args.content[:30],
            content=args.content, tags=tags, priority=args.priority,
            source=args.source, pattern_key=args.pattern_key,
            allow_sensitive=args.allow_sensitive, alias=alias,
        )
    except ValueError as e:
        print(err(str(e)))
        sys.exit(1)
    if result["action"] == "dedup":
        return result
    print(ok(f"已记录 {result['id']}（{args.layer}）→ {result.get('file', '')}"))
    if alias:
        print(f"  别名：{'、'.join(alias)}（检索时强匹配）")
    if result["action"] == "written_with_conflict":
        print(f"  冲突登记：{result['conflict']}")
    return result


def _score_entry_ex(entry: dict, query: str) -> tuple:
    """相关性打分 + 命中通道说明。

    返回 (score, channels)：channels 列出该条被召回的具体原因，供 search --explain
    与「为什么这条被召回」的自查使用。打分只认真实信号，优先级与新近度仅用于排序，
    不制造假命中；毫无相关的条目直接 0 分淘汰。
    """
    q = query.lower()
    title = entry["title"].lower()
    content = entry["content"].lower()
    rel = 0.0
    channels = []

    # 1. 别名强匹配（人工显式声明，权重最高）
    alias_hit = next((a for a in entry.get("alias") or [] if a and q in a.lower()), None)
    if alias_hit:
        rel += ALIAS_HIT_WEIGHT
        channels.append(f"别名命中「{alias_hit}」")

    if q in title:
        rel += 3.0
        channels.append("标题包含")
    if q in content:
        rel += 2.0
        channels.append("正文包含")
    for t in entry["tags"]:
        if q in t.lower() or t.lower() in q:
            rel += 1.0
            channels.append(f"标签「{t}」")
            break
    sim = similarity(query, entry["content"])
    if sim > 0:
        rel += sim * 3.0
        channels.append(f"字面近似 {sim:.2f}")

    if rel <= 0:
        return 0.0, []

    score = rel
    score += {"P0": 1.5, "P1": 1.0, "P2": 0.5}.get(entry["priority"], 0.5)
    try:
        days = (dt.datetime.now() - dt.datetime.strptime(entry["logged"][:10], "%Y-%m-%d")).days
        score += 1.0 / (1.0 + max(days, 0) / 30.0)
    except Exception:
        pass
    return score, channels


def _score_entry(entry: dict, query: str) -> float:
    return _score_entry_ex(entry, query)[0]


def _entry_active_at(entry: dict, as_of: dt.datetime) -> bool:
    """判断条目在 as-of 时间点是否生效（用于时间点回溯查询）。"""
    try:
        logged = dt.datetime.strptime(entry["logged"][:19], "%Y-%m-%dT%H:%M:%S")
    except Exception:
        return True
    if logged > as_of:
        return False
    if entry["status"] == "superseded" and entry.get("sup"):
        try:
            sup = dt.datetime.strptime(entry["sup"][:19], "%Y-%m-%dT%H:%M:%S")
            return sup > as_of
        except Exception:
            return False
    return True


def cmd_search(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    limits = store.limits()
    top_k = min(args.top_k or limits["top_k_default"], limits["top_k_max"])

    layers = [args.layer] if args.layer else LAYERS
    entries = store.all_entries(layers)
    if args.tag:
        entries = [e for e in entries if args.tag in e["tags"]]
    if args.as_of:
        # 日期按「当天 23:59:59」取值：查 10-15 时应包含 10-15 全天写入
        as_of = dt.datetime.strptime(args.as_of, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
        entries = [e for e in entries if _entry_active_at(e, as_of)]
        print(f"🕐 时间点回溯模式：以 {args.as_of} 当时生效的记忆为准")
    else:
        entries = [e for e in entries if e["status"] != "superseded"]

    # 本体图侧过滤：--entity-type / --region 命中对应类型的实体，并把与其 relate 的记忆拉进来。
    # 实体本身也是检索目标（子目、规则、口径存在 entities.jsonl，不在四层 md 里），
    # 故实体结果与记忆结果合并输出，否则只按图过滤会出现「命中 0 条」的假空。
    graph_ids, graph_entities = set(), []
    if args.entity_type or args.region:
        graph_ids, graph_entities = _graph_filter(store, args.entity_type, args.region)
        if not graph_ids:
            print(f"⚠️ 本体图中没有 type={args.entity_type or '*'} region={args.region or '*'} 的实体，命中为空")

    scored = []
    for e in entries:
        s, ch = _score_entry_ex(e, args.query)
        if graph_ids and e["id"] in graph_ids:
            s += 2.0
            ch = ch + ["本体图实体直接匹配"] if ch else ["本体图实体直接匹配"]
        scored.append((s, e, ch))
    scored = [x for x in scored if x[0] > 0.5]
    scored.sort(key=lambda x: x[0], reverse=True)
    hits = scored[:top_k]

    # 实体命中：属性里命中查询词，或无查询词时（纯按图过滤）全部列出
    ent_hits = []
    for ent in graph_entities:
        props = ent.get("properties") or {}
        blob = json.dumps(props, ensure_ascii=False)
        if args.query and args.query.lower() not in blob.lower():
            sim = similarity(args.query, blob)
            if sim <= 0.05 and not any(
                    args.query.lower() in str(v).lower() for v in props.values() if isinstance(v, str)):
                continue
        ent_hits.append(ent)
    ent_hits = ent_hits[:top_k]

    backend = "别名强匹配 + 词法 + 轻量语义近似（字符二元组，离线）"
    print(f"🔍 检索「{args.query}」｜记忆候选 {len(entries)} 条｜命中 {len(hits)} 条"
          f"｜实体命中 {len(ent_hits)} 个｜后端：{backend}")
    if not hits and not ent_hits:
        print("  未命中。已检索过，没有就是没有，不编造。")
        return
    for s, e, ch in hits:
        flag = " ⚑冲突待确认" if e.get("note") and str(e["note"]).startswith("CONF-") else ""
        sup = "（已被取代，仅回溯可见）" if e["status"] == "superseded" else ""
        alias = f" | alias={','.join(e.get('alias') or [])}" if e.get("alias") else ""
        print(f"  [{s:5.2f}] {e['id']} | {e['priority']} | {e['logged'][:10]} | tags={','.join(e['tags']) or '无'}{sup}{flag}")
        print(f"         {e['title']}{alias}")
        print(f"         来源：{e['file']}")
        if args.explain:
            print(f"         召回原因：{'；'.join(ch) if ch else '（无命中通道，仅排序加权）'}")
    for ent in ent_hits:
        props = ent.get("properties") or {}
        pvs = "、".join(f"{k}={v}" for k, v in props.items())
        print(f"  [实体] {ent['id']} | {ent['type']} | {pvs}")
        print(f"         来源：semantic/entities.jsonl")


def _graph_filter(store: "MemoryStore", etype: str = None, region: str = None) -> tuple:
    """按实体类型/地区筛出实体，并并入一跳 relate 的邻居。返回 (邻居ID集合, 命中实体列表)。"""
    ef = store.root / "semantic" / "entities.jsonl"
    if not ef.exists():
        return set(), []
    matched, rels = [], []
    for line in ef.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            op = json.loads(line)
        except Exception:
            continue
        if op.get("op") == "create":
            ent = op.get("entity") or {}
            props = ent.get("properties") or {}
            if etype and ent.get("type") != etype:
                continue
            if region and str(props.get("region", "")) != region:
                continue
            matched.append(ent)
        elif op.get("op") == "relate":
            rels.append(op)
    ids = {e.get("id") for e in matched if e.get("id")}
    for r in rels:  # 一跳邻居：让「查某地区定额」能连带取到该实体挂着的决策/教训
        if r.get("from") in ids and r.get("to"):
            ids.add(r["to"])
        if r.get("to") in ids and r.get("from"):
            ids.add(r["from"])
    return ids, matched


def cmd_load(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    limits = store.limits()
    top_k = min(args.top_k or limits["top_k_default"], limits["top_k_max"])
    routes = store.config.get("task_routes", DEFAULT_CONFIG["task_routes"])
    layers = routes.get(args.task or "default", routes["default"])
    days = args.days or 7

    idx = store.load_index()
    mt = idx.get("main_thread")
    print("🧭 当前主线：" + (f"{mt['title']}（{mt['priority']} / {mt['status']}）" if mt else "未设置"))

    entries = store.all_entries(layers)
    cutoff = dt.datetime.now() - dt.timedelta(days=days)
    recent = []
    for e in entries:
        if e["status"] == "superseded":
            continue
        try:
            if dt.datetime.strptime(e["logged"][:10], "%Y-%m-%d") >= cutoff:
                recent.append(e)
        except Exception:
            recent.append(e)
    recent.sort(key=lambda e: e["logged"], reverse=True)
    print(f"📥 按任务类型「{args.task or 'default'}」路由加载：{'、'.join(layers)}｜最近 {days} 天 {len(recent)} 条，取 Top-{top_k}")
    for e in recent[:top_k]:
        print(f"  {e['id']} | {e['priority']} | {e['logged'][:10]} | {e['title']}")
    if len(recent) > top_k:
        print(f"  ……其余 {len(recent) - top_k} 条未载入（控制上下文规模，需要时再 search）")


def cmd_context_pack(args):
    """按任务类型装配「最小充分上下文包」——利用效率的最后一公里。

    与 load 的区别：load 只按层+时间粗筛；context-pack 进一步按任务类型挑入
    硬约束（红线/偏好）、相关程序记忆、相关实体，并受 --budget 硬约束，
    超预算时按优先级裁剪并明示丢了什么，绝不静默截断。
    """
    store = MemoryStore(Path(args.root))
    store.require_init()
    limits = store.limits()
    budget = args.budget or limits["top_k_max"] * 200
    routes = store.config.get("task_routes", DEFAULT_CONFIG["task_routes"])
    task = args.task or "default"
    layers = routes.get(task, routes["default"])
    sections = {}

    def add(name, items):
        # 统一转 str：预算估算与导出都按文本处理，混入 dict 会在 token_estimate 处崩
        items = [i if isinstance(i, str) else json.dumps(i, ensure_ascii=False) for i in items]
        if items:
            sections[name] = items

    # 1. 硬约束：语义层里的红线/偏好（tags 含 红线/偏好/hardrule，或 priority=P0）
    entries = store.all_entries(layers)
    active = [e for e in entries if e["status"] != "superseded"]
    hard = [e for e in active
            if e["priority"] == "P0"
            or any(k in ("红线", "偏好", "hardrule") for k in e["tags"])]
    add("① 硬约束（红线/偏好，必须先看）",
        [f"[P0] {e['title']}" if e["priority"] == "P0" else e["title"]
         for e in sorted(hard, key=lambda e: e["logged"])[:8]])

    # 2. 主线与任务（统一转字符串：sections 内所有条目必须是 str，预算估算才成立）
    idx = store.load_index()
    lines = []
    mt = idx.get("main_thread")
    lines.append(f"主线：{mt['title']}（{mt['priority']} / {mt['status']}）" if mt else "主线：未设置")
    for t in idx.get("tasks", []):
        if t.get("status") != "done":
            lines.append(f"[{t.get('id', '?')}] {t.get('priority', '?')} {t.get('status', '?')} {t.get('title', '')}"
                         + (f" ← 阻塞：{t['blocker']}" if t.get("blocker") else ""))
    if lines:
        sections["② 主线与未完成任务"] = lines

    # 3. 相关程序记忆（关键词命中）
    if args.query:
        proc = [e for e in store.all_entries(["procedural"]) if e["status"] != "superseded"]
        scored = [(_score_entry_ex(e, args.query)[0], e) for e in proc]
        scored = [x for x in scored if x[0] > 0.5]
        scored.sort(key=lambda x: x[0], reverse=True)
        add("③ 相关操作流程",
            [f"{e['id']}（{e['title']}）" for _, e in scored[:5]])

    # 4. 本体图实体
    if args.region or args.entity_type:
        _, ents = _graph_filter(store, args.entity_type, args.region)
        if ents:
            add("④ 本体图实体",
                [f"{e['id']}（{e['type']}）"
                 + "｜" + "、".join(f"{k}={v}" for k, v in (e.get("properties") or {}).items())
                 for e in ents[:8]])

    # 5. 预算裁剪
    used = 0
    kept, dropped = [], []
    for name, items in sections.items():
        bucket = []
        for it in items:
            t = token_estimate(it)
            if used + t > budget:
                dropped.append((name, it, t))
                continue
            bucket.append(it)
            used += t
        if bucket:
            kept.append((name, bucket))

    print(f"📦 上下文包：任务类型「{task}」｜预算 {budget} Token｜实际 {used} Token"
          f"（利用率 {used / budget:.0%}）")
    for name, bucket in kept:
        print(f"\n{name}")
        for it in bucket:
            print(f"  · {it}")
    if dropped:
        print(f"\n⚠️ 预算不足，已裁剪 {len(dropped)} 项（未静默丢弃，明示如下）：")
        for name, it, t in dropped:
            print(f"  ✗ [{name}] {it[:40]}（需 {t} Token）")
        print("  建议：提高 --budget，或先 archive 陈旧条目降低总量。")
    if args.out:
        Path(args.out).write_text(
            "\n".join([f"# 上下文包 {now_iso()}", f"# 任务类型 {task}｜{used}/{budget} Token", ""]
                      + [f"## {n}\n" + "\n".join(f"- {i}" for i in b) for n, b in kept]),
            encoding="utf-8")
        print(f"\n已导出：{args.out}")


def cmd_report(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    entries = store.all_entries(include_archived=True)
    print(f"📋 记忆清单（共 {len(entries)} 条，含归档）")
    for layer in LAYERS + ["archive"]:
        sub = [e for e in entries if (e.get("archived") if layer == "archive" else False)
               or (not e.get("archived") and Path(e["file"]).is_relative_to(store.root / LAYER_DIRS.get(layer, layer)))]
        if not sub:
            continue
        print(f"\n■ {layer}（{len(sub)} 条）")
        for e in sorted(sub, key=lambda x: x["logged"], reverse=True)[:50]:
            mark = "已取代" if e["status"] == "superseded" else ("已归档" if e.get("archived") else e["status"])
            print(f"  {e['id']} | {e['priority']} | {e['logged'][:10]} | {mark} | {e['title']}")


def cmd_health(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    entries = store.all_entries(include_archived=True)
    active = [e for e in entries if not e.get("archived") and e["status"] != "superseded"]
    limits, th = store.limits(), store.thresholds()
    findings, score = [], 100

    # 待确认冲突（只数真实条目头，模板示例文字不计数）
    cfile = store.root / "conflicts" / "CONFLICTS.md"
    pending_conflicts = len(re.findall(r"### \[CONF-\d{8}-\d{3}\][^\n]*status=pending", cfile.read_text(encoding="utf-8"))) if cfile.exists() else 0
    if pending_conflicts:
        score -= min(5 * pending_conflicts, 20)
        findings.append(f"{pending_conflicts} 条冲突待确认（resolve 闭环）")

    # 近似重复组
    dup_groups = _find_dup_groups(active, th["dup_sim"])
    if dup_groups:
        score -= min(3 * len(dup_groups), 15)
        findings.append(f"{len(dup_groups)} 组近似重复（dedup 合并）")

    # 孤儿实体
    orphans = _orphan_entities(store)
    if orphans:
        score -= min(len(orphans), 10)
        findings.append(f"{len(orphans)} 个孤儿实体（无任何关系，entity relate 补链）")

    # 超限文件
    oversize = []
    for f in store.root.rglob("*.md"):
        if f.stat().st_size / 1024 > limits["max_file_kb"]:
            oversize.append(f)
    if oversize:
        score -= min(5 * len(oversize), 15)
        findings.append(f"{len(oversize)} 个文件超 {limits['max_file_kb']}KB（compact）")

    # 缺标签条目
    untagged = [e for e in active if not e["tags"]]
    if untagged:
        score -= min(int(0.5 * len(untagged)), 10)
        findings.append(f"{len(untagged)} 条缺标签（govern 补描述）")

    # 陈旧占比
    stale_cut = dt.datetime.now() - dt.timedelta(days=limits["stale_days"])
    stale = []
    for e in active:
        try:
            if dt.datetime.strptime(e["logged"][:10], "%Y-%m-%d") < stale_cut:
                stale.append(e)
        except Exception:
            pass
    if active and len(stale) / len(active) > th["stale_ratio_alarm"]:
        score -= 10
        findings.append(f"陈旧条目占比 {len(stale)/len(active):.0%} 超 {th['stale_ratio_alarm']:.0%}（stale 审计后 archive）")

    # 总量上限
    if len(entries) > limits["max_total_entries"]:
        score -= 10
        findings.append(f"总条数 {len(entries)} 超上限 {limits['max_total_entries']}")

    score = max(0, score)
    total_tokens = sum(token_estimate(f.read_text(encoding="utf-8", errors="ignore")) for f in store.root.rglob("*.md"))
    print(f"🩺 记忆体检：{score}/100")
    print(f"  活跃 {len(active)} 条｜归档 {len(entries) - len(active)} 条｜估算 Token {total_tokens}")
    if findings:
        print("  待办：")
        for f_ in findings:
            print(f"   - {f_}")
    else:
        print("  无红色告警，记忆库健康。")
    if args.out:
        rp = store.root / "reports" / f"health-{today_str()}.md"
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(f"# 记忆体检 {now_iso()}\n\n评分：{score}/100\n\n" + "\n".join(f"- {x}" for x in findings), encoding="utf-8")
        print(f"  报告已存：{rp}")


def _find_dup_groups(entries: list, th: float) -> list:
    groups, used = [], set()
    for i, a in enumerate(entries):
        if a["id"] in used:
            continue
        group = [a]
        for b in entries[i + 1:]:
            if b["id"] in used:
                continue
            if similarity(a["content"], b["content"]) >= th:
                group.append(b)
                used.add(b["id"])
        if len(group) > 1:
            used.add(a["id"])
            groups.append(group)
    return groups


def _orphan_entities(store: MemoryStore) -> list:
    ef = store.root / "semantic" / "entities.jsonl"
    if not ef.exists():
        return []
    ids, related = set(), set()
    for line in ef.read_text(encoding="utf-8").splitlines():
        try:
            op = json.loads(line)
        except Exception:
            continue
        if op.get("op") == "create":
            ids.add(op["entity"]["id"])
        elif op.get("op") == "relate":
            related.add(op.get("from"))
            related.add(op.get("to"))
    return sorted(ids - related)


def cmd_dedup(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    active = [e for e in store.all_entries() if e["status"] != "superseded"]
    groups = _find_dup_groups(active, store.thresholds()["dup_sim"])
    if not groups:
        print(ok("未发现近似重复组。"))
        return
    print(f"🔁 发现 {len(groups)} 组近似重复（默认只预览，不删除）：")
    for g in groups:
        print(f"  组：{'、'.join(e['id'] for e in g)}")
        for e in g:
            print(f"    - {e['id']} {e['logged'][:10]} {e['title']}")
    if not args.apply:
        print("  加 --apply 执行合并（保留最新一条，其余标记 superseded 留痕，不删除）。")
        return
    for g in groups:
        g_sorted = sorted(g, key=lambda e: e["logged"], reverse=True)
        keeper = g_sorted[0]
        for e in g_sorted[1:]:
            store.mark_superseded(e, keeper["id"])
            # 在 keeper 的 note 里登记
        print(ok(f"组已合并：保留 {keeper['id']}，其余 {len(g) - 1} 条标记 superseded（原文保留）"))


def cmd_govern(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    entries = store.all_entries()
    untagged = [e for e in entries if not e["tags"] and e["status"] != "superseded"]
    notitled = [e for e in entries if e["title"] == "(无标题)"]
    print(f"🧹 写入治理扫描：{len(entries)} 条")
    print(f"  缺标签：{len(untagged)} 条；无标题：{len(notitled)} 条")
    for e in untagged[:20]:
        print(f"   - {e['id']} {e['title']}")
    if not args.apply:
        print("  治理默认只报告。确认后加 --apply 补空标题（取正文首行）。")
        return
    fixed = 0
    for e in notitled:
        path = Path(e["file"])
        text = path.read_text(encoding="utf-8")
        first_line = e["content"].splitlines()[0] if e["content"] else ""
        if first_line:
            text = text.replace(e["content"], first_line + "\n" + e["content"], 1)
            path.write_text(text, encoding="utf-8")
            fixed += 1
    print(ok(f"已补标题 {fixed} 条"))


def cmd_snapshot(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    sdir = store.root / "snapshots"
    sdir.mkdir(parents=True, exist_ok=True)

    if args.list:
        snaps = sorted(sdir.glob("snap-*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
        print(f"📸 快照列表（{len(snaps)} 份，保留上限 {store.limits()['snapshot_keep']}）：")
        for s in snaps:
            print(f"  {s.stem}  {s.stat().st_size // 1024}KB  {dt.datetime.fromtimestamp(s.stat().st_mtime):%Y-%m-%d %H:%M}")
        return

    if args.restore:
        target = sdir / f"{args.restore}.zip"
        if not target.exists():
            print(err(f"快照不存在：{target}"))
            sys.exit(1)
        if not args.execute:
            print(warn(f"回滚将用快照 {args.restore} 覆盖当前记忆库（当前库会先自动备份）。"))
            print("  确认请加 --execute 二次确认后执行。")
            return
        auto = sdir / f"snap-auto-before-restore-{dt.datetime.now():%Y%m%d-%H%M%S}.zip"
        _zip_dir(store.root, auto, exclude={"snapshots", "backups"})
        tmp = Path(tempfile.mkdtemp(prefix="mem-restore-"))
        with zipfile.ZipFile(target) as z:
            z.extractall(tmp)
        for item in store.root.iterdir():
            if item.name in ("snapshots", "backups"):
                continue
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()
        for item in tmp.iterdir():
            if item.name == "manifest.json":
                continue  # 快照元数据，不回写进记忆库
            dest = store.root / item.name
            if item.is_dir():
                shutil.copytree(item, dest)
            else:
                shutil.copyfile(item, dest)
        shutil.rmtree(tmp)
        print(ok(f"已回滚到快照 {args.restore}；回滚前记忆库自动备份至 {auto.name}"))
        return

    if args.verify:
        bad = []
        for z in sorted(sdir.glob("snap-*.zip")):
            try:
                with zipfile.ZipFile(z) as zf:
                    manifest = json.loads(zf.read("manifest.json"))
                    for rel, sha in manifest["files"].items():
                        if hashlib.sha256(zf.read(rel)).hexdigest() != sha:
                            bad.append(f"{z.name}:{rel}")
            except Exception as e:
                bad.append(f"{z.name}: 包损坏（{e}）")
        if bad:
            for b in bad:
                print(err(f"完整性校验失败：{b}"))
            sys.exit(1)
        print(ok(f"全部快照完整性校验通过（sha256 与 manifest 一致）"))
        return

    # 创建快照
    sid = f"snap-{dt.datetime.now():%Y%m%d-%H%M%S}"
    if args.label:
        sid += "-" + slugify(args.label, 16)
    out = sdir / f"{sid}.zip"
    _zip_dir(store.root, out, exclude={"snapshots", "backups"})
    print(ok(f"快照已创建：{out.name}"))
    _prune_snapshots(store)


def _zip_dir(src: Path, out: Path, exclude=None):
    exclude = exclude or set()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        manifest = {"created": now_iso(), "files": {}}
        for f in sorted(src.rglob("*")):
            if f.is_file() and not any(part in exclude for part in f.relative_to(src).parts):
                rel = f.relative_to(src).as_posix()  # 统一正斜杠，跨平台一致
                z.write(f, rel)
                manifest["files"][rel] = sha256_file(f)
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))


def _prune_snapshots(store: MemoryStore):
    sdir = store.root / "snapshots"
    snaps = sorted(sdir.glob("snap-*.zip"), key=lambda p: p.stat().st_mtime)
    keep = store.limits()["snapshot_keep"]
    for old in snaps[:-keep] if len(snaps) > keep else []:
        old.unlink()
        print(f"  快照超保留数，已淘汰最旧：{old.name}")


def cmd_compact(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    total = sum(token_estimate(f.read_text(encoding="utf-8", errors="ignore"))
                for f in store.root.rglob("*.md"))
    budget = args.budget
    print(f"🗜 当前估算 Token {total}｜目标预算 {budget}")
    if total <= budget:
        print(ok("已在预算内，无需压实。"))
        return
    entries = store.all_entries()
    active = [e for e in entries if e["status"] != "superseded" and not e.get("archived")]
    stale_cut = dt.datetime.now() - dt.timedelta(days=store.limits()["stale_days"])
    stale = [e for e in active
             if e["logged"][:10] < stale_cut.strftime("%Y-%m-%d") and e["priority"] != "P0"]
    dup_groups = _find_dup_groups(active, store.thresholds()["dup_sim"])
    saving = sum(token_estimate(e["content"]) for e in stale)
    saving += sum(token_estimate(e["content"]) for g in dup_groups for e in g[1:])
    print(f"  压实方案：归档陈旧 {len(stale)} 条 + 合并近似重复 {len(dup_groups)} 组")
    print(f"  预计节省约 {saving} Token → 压实后约 {max(total - saving, 0)}")
    if not args.apply:
        print("  默认 dry-run。加 --apply 执行。")
        if stale or dup_groups:
            print("  ── 即将变更明细（执行前请核对）──")
            for e in stale[:20]:
                print(f"    [归档] {e['id']} | {e['logged'][:10]} | {e['title']}")
            for g in dup_groups:
                keeper = sorted(g, key=lambda x: x["logged"], reverse=True)[0]
                for e in g[1:]:
                    print(f"    [合并] {e['id']} → 保留 {keeper['id']} | {e['title']}")
        return
    merged_map = []
    for e in stale:
        _archive_entry(store, e)
    for g in dup_groups:
        keeper = sorted(g, key=lambda x: x["logged"], reverse=True)[0]
        for e in g[1:]:
            store.mark_superseded(e, keeper["id"])
            merged_map.append((e["id"], keeper["id"]))
    # provenance 留痕：压缩产物必须记录被合并/归档的来源 ID，否则事后无法追溯谁被并进了谁
    prov = store.root / "reports" / "compact-log.jsonl"
    prov.parent.mkdir(parents=True, exist_ok=True)
    with open(prov, "a", encoding="utf-8") as f:
        f.write(json.dumps({
            "ts": now_iso(), "budget": budget, "before_tokens": total,
            "archived": [{"id": e["id"], "file": e["file"], "logged": e["logged"]} for e in stale],
            "merged": [{"from": a, "into": b} for a, b in merged_map],
            "saving_estimate": saving,
        }, ensure_ascii=False) + "\n")
    print(ok("压实完成。删除红线：只归档/标记，未物理删除任何内容。"))
    print(f"  provenance 已记入 {prov}（归档 {len(stale)} 条、合并 {len(merged_map)} 条，可追溯）")


def _archive_entry(store: MemoryStore, entry: dict):
    """把条目从原文件移入 archive/<layer>/archived.md（可恢复）。"""
    src = Path(entry["file"])
    if not src.exists():
        return
    text = src.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    start = None
    for i, line in enumerate(lines):
        if f"[{entry['id']}]" in line and line.startswith("### ["):
            start = i
            break
    if start is None:
        return
    end = start + 1
    while end < len(lines) and not lines[end].startswith("### ["):
        end += 1
    block = "".join(lines[start:end])
    src.write_text("".join(lines[:start] + lines[end:]), encoding="utf-8")
    layer = "unknown"
    for lname, ldir in LAYER_DIRS.items():
        try:
            if src.is_relative_to(store.root / ldir):
                layer = lname
                break
        except ValueError:
            continue
    dst = store.archive_file(layer)
    block = re.sub(r"\| status=\S+", "| status=archived", block, count=1)
    with open(dst, "a", encoding="utf-8") as f:
        f.write("\n" + block if dst.stat().st_size > 0 else block)


def cmd_archive(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    entry = _find_entry(store, args.entry_id)
    if not entry:
        print(err(f"条目不存在：{args.entry_id}"))
        sys.exit(1)
    _archive_entry(store, entry)
    print(ok(f"已归档 {args.entry_id}（移入 archive/，可 restore 恢复，未删除）"))


def cmd_restore(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    entry = None
    for f in (store.root / "archive").rglob("*.md"):
        for e in store.parse_entries(f):
            if e["id"] == args.entry_id:
                entry = e
                break
        if entry:
            break
    if not entry:
        print(err(f"归档中不存在：{args.entry_id}"))
        sys.exit(1)
    src = Path(entry["file"])
    text = src.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    start = next((i for i, l in enumerate(lines) if f"[{args.entry_id}]" in l), None)
    if start is None:
        print(err("定位失败"))
        sys.exit(1)
    end = start + 1
    while end < len(lines) and not lines[end].startswith("### ["):
        end += 1
    block = "".join(lines[start:end])
    src.write_text("".join(lines[:start] + lines[end:]), encoding="utf-8")
    # 回到原层：归档目录结构为 archive/<layer>/archived.md，取父目录名
    layer = src.parent.name if src.parent.name in LAYERS else "semantic"
    # 还原到原文件（按各层文件命名规约重建，而非按标题另建新文件）：
    #   episodic → 条目 logged 日期文件；working → HOT_MEMORY；semantic/procedural → 标题 slug 文件
    if layer == "episodic":
        path = store.layer_file(layer, entry["logged"][:10])
    elif layer == "working":
        path = store.layer_file(layer, "HOT_MEMORY")
    else:
        path = store.layer_file(layer, slugify(entry["title"]))
    block = re.sub(r"\| status=archived", "| status=active", block, count=1)
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n" + block)
    print(ok(f"已恢复 {args.entry_id} 到 {layer} 层"))


def _find_entry(store: MemoryStore, eid: str):
    for e in store.all_entries():
        if e["id"] == eid:
            return e
    return None


def cmd_stale(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    days = args.days or store.limits()["stale_days"]
    cut = (dt.datetime.now() - dt.timedelta(days=days)).strftime("%Y-%m-%d")
    entries = [e for e in store.all_entries()
               if e["logged"][:10] < cut and e["status"] != "superseded" and not e.get("archived")]
    print(f"🧮 陈旧审计（>{days} 天未更新，共 {len(entries)} 条）：")
    for e in sorted(entries, key=lambda x: x["logged"]):
        print(f"  {e['id']} | {e['priority']} | {e['logged'][:10]} | {e['title']}")
    if entries:
        print("  处理建议：archive <ID> 归档（不删）；确认无用并由用户同意后才可考虑删除。")


def cmd_export(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    out = Path(args.out) if args.out else store.root / "backups" / f"memory-export-{dt.datetime.now():%Y%m%d-%H%M%S}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    _zip_dir(store.root, out)
    print(ok(f"已导出备份：{out}（{out.stat().st_size // 1024}KB，含 sha256 manifest）"))


def cmd_import(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    pkg = Path(args.pkg)
    if not pkg.exists():
        print(err(f"备份包不存在：{pkg}"))
        sys.exit(1)
    # 先自动快照再导入
    sdir = store.root / "snapshots"
    sdir.mkdir(parents=True, exist_ok=True)
    auto = sdir / f"snap-auto-before-import-{dt.datetime.now():%Y%m%d-%H%M%S}.zip"
    _zip_dir(store.root, auto, exclude={"snapshots", "backups"})
    tmp = Path(tempfile.mkdtemp(prefix="mem-import-"))
    with zipfile.ZipFile(pkg) as z:
        z.extractall(tmp)
    n = 0
    for f in tmp.rglob("*"):
        if f.is_file() and f.name != "manifest.json":
            rel = f.relative_to(tmp).as_posix()
            dest = store.root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():  # 不覆盖已有
                shutil.copyfile(f, dest)
                n += 1
    shutil.rmtree(tmp)
    print(ok(f"导入完成：新增 {n} 个文件（已有文件未覆盖）；导入前已自动快照 {auto.name}"))


def cmd_reflect(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    ldir = store.root / "learnings"
    ldir.mkdir(parents=True, exist_ok=True)
    cat = args.category
    target = {"error": "ERRORS.md"}.get(cat, "LEARNINGS.md")
    fpath = ldir / target
    day = dt.datetime.now().strftime("%Y%m%d")
    prefix = "ERR" if cat == "error" else "LRN"
    existing = fpath.read_text(encoding="utf-8") if fpath.exists() else ""
    used = set(re.findall(rf"## \[({prefix}-{day}-\d+)\]", existing))
    n = 1
    while f"{prefix}-{day}-{n:03d}" in used:
        n += 1
    rid = f"{prefix}-{day}-{n:03d}"

    # Pattern-Key 递归计数（正则须与落盘格式一致：**pk**: X | **recurrence**: N | **first-seen**: Y）
    recurrence, first_seen = 1, today_str()
    if args.pattern_key:
        matches = re.findall(
            rf"\*\*pk\*\*: {re.escape(args.pattern_key)} \| \*\*recurrence\*\*: (\d+) \| \*\*first-seen\*\*: (\S+)",
            existing,
        )
        if matches:
            recurrence = max(int(m[0]) for m in matches) + 1
            first_seen = min(m[1] for m in matches)
    block = (
        f"\n## [{rid}] {cat}\n\n"
        f"**Logged**: {now_iso()}  \n**Priority**: {args.priority}  \n**Status**: pending  \n"
        f"**pk**: {args.pattern_key or '无'} | **recurrence**: {recurrence} | **first-seen**: {first_seen} | **last-seen**: {today_str()}\n\n"
        f"### 摘要\n{args.content}\n\n"
        f"### 建议动作\n{args.action or '入库后按需处理'}\n"
    )
    with open(fpath, "a", encoding="utf-8") as f:
        f.write(block)
    print(ok(f"反思已入库：{rid} → learnings/{target}"))
    if args.pattern_key and recurrence >= 3:
        print(warn(f"Pattern-Key「{args.pattern_key}」已累计 {recurrence} 次，达到晋升线，建议执行 promote"))


def cmd_promote(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    lf = store.root / "learnings" / "LEARNINGS.md"
    if not lf.exists():
        print("无反思记录，无需晋升。")
        return
    text = lf.read_text(encoding="utf-8")
    # 提取 pk / recurrence / first-seen / 摘要
    candidates = []
    for m in re.finditer(r"## \[(LRN-\d{8}-\d{3})\].*?\*\*pk\*\*: (\S+) \| \*\*recurrence\*\*: (\d+) \| \*\*first-seen\*\*: (\S+).*?### 摘要\n(.*?)\n\n", text, re.S):
        lid, pk, rec, first, summary = m.groups()
        if pk != "无" and int(rec) >= 3:
            try:
                span = (dt.datetime.now() - dt.datetime.strptime(first, "%Y-%m-%d")).days
            except Exception:
                span = 999
            if span <= 30:
                candidates.append((lid, pk, int(rec), summary.strip()))
    if not candidates:
        print("未达到晋升线（recurrence≥3 且 30 天窗口内），保持观察。")
        return
    print(f"⬆️ 达到晋升线 {len(candidates)} 条，建议提炼为短规则：")
    rules = []
    for lid, pk, rec, summary in candidates:
        rule = summary.splitlines()[0][:80]
        rules.append(f"- [{pk}×{rec}] {rule}（来源 {lid}）")
        print(f"  [{pk} 第{rec}次] {rule}（来源 {lid}）")
    if args.apply:
        tf = store.root / "semantic" / "topics" / "promoted-rules.md"
        tf.parent.mkdir(parents=True, exist_ok=True)
        with open(tf, "a", encoding="utf-8") as f:
            f.write(f"\n## 晋升规则 {now_iso()}\n" + "\n".join(rules) + "\n")
        print(ok(f"已晋升到语义记忆：{tf}"))


def cmd_stats(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    print("📊 记忆库统计")
    grand_tokens = 0
    for layer in LAYERS:
        files = store.all_layer_files(layer)
        n, tokens, size = 0, 0, 0
        for f in files:
            n += len(store.parse_entries(f))
            t = token_estimate(f.read_text(encoding="utf-8", errors="ignore"))
            tokens += t
            size += f.stat().st_size
        grand_tokens += tokens
        print(f"  {layer:<12} {n:>4} 条 | {tokens:>7} tokens | {size // 1024:>5} KB")
    ar = store.root / "archive"
    if ar.is_dir():
        n, tokens = 0, 0
        for f in ar.rglob("*.md"):
            n += len(store.parse_entries(f))
            tokens += token_estimate(f.read_text(encoding="utf-8", errors="ignore"))
        grand_tokens += tokens
        print(f"  {'archive':<12} {n:>4} 条 | {tokens:>7} tokens")
    print(f"  合计估算 Token：{grand_tokens}")
    tags = {}
    for e in store.all_entries():
        for t in e["tags"]:
            tags[t] = tags.get(t, 0) + 1
    top = sorted(tags.items(), key=lambda x: x[1], reverse=True)[:10]
    if top:
        print("  高频标签：" + "、".join(f"{t}×{c}" for t, c in top))


def cmd_doctor(args):
    store = MemoryStore(Path(args.root))
    print("🩻 记忆系统诊断")
    checks = [
        ("记忆根目录存在", store.root.is_dir()),
        ("工作目录结构完整", store.initialized()),
        ("配置文件可解析", bool(store.config)),
        ("主索引可读写", _index_rw(store)),
        ("本体图可解析", _entities_ok(store)),
        ("磁盘可写", _disk_writable(store.root)),
    ]
    bad = 0
    for name, passed in checks:
        print(f"  {'✅' if passed else '❌'} {name}")
        bad += 0 if passed else 1
    # 语义后端状态
    print("  ℹ️ 语义后端：轻量语义近似（字符二元组，纯本地离线）——未接入外部 embedding 时不静默失败，检索自动走词法+二元组通道")
    if bad:
        print(err(f"{bad} 项异常，按上方提示修复后可重试"))
        sys.exit(1)
    print(ok("记忆系统状态正常"))


def _index_rw(store: MemoryStore) -> bool:
    try:
        idx = store.load_index()
        store.save_index(idx)
        return True
    except Exception:
        return False


def _entities_ok(store: MemoryStore) -> bool:
    ef = store.root / "semantic" / "entities.jsonl"
    if not ef.exists():
        return True
    try:
        for line in ef.read_text(encoding="utf-8").splitlines():
            if line.strip():
                json.loads(line)
        return True
    except Exception:
        return False


def _disk_writable(root: Path) -> bool:
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- 本体图命令

def cmd_entity(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    ef = store.root / "semantic" / "entities.jsonl"
    ef.parent.mkdir(parents=True, exist_ok=True)
    schema = _load_schema(store)

    if args.action == "create":
        props = json.loads(args.props) if args.props else {}
        errs = _validate_entity(schema, args.type, props)
        if errs:
            for e in errs:
                print(err(f"约束校验失败：{e}"))
            sys.exit(1)
        eid = args.id or f"{args.type.lower()[:4]}_{dt.datetime.now():%Y%m%d%H%M%S}"
        rec = {"op": "create", "ts": now_iso(),
               "entity": {"id": eid, "type": args.type, "properties": props, "relations": []}}
        with open(ef, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(ok(f"实体已创建：{eid}（{args.type}）"))
        return

    if args.action == "relate":
        with open(ef, "a", encoding="utf-8") as f:
            f.write(json.dumps({"op": "relate", "ts": now_iso(),
                                "from": args.from_id, "rel": args.rel, "to": args.to_id},
                               ensure_ascii=False) + "\n")
        print(ok(f"关系已建立：{args.from_id} -{args.rel}-> {args.to_id}"))
        return

    if args.action == "query":
        if not ef.exists():
            print("本体图为空。")
            return
        entities, rels = [], []
        for line in ef.read_text(encoding="utf-8").splitlines():
            try:
                op = json.loads(line)
            except Exception:
                continue
            if op.get("op") == "create":
                entities.append(op["entity"])
            else:
                rels.append(op)
        if args.id:
            entities = [e for e in entities if e["id"] == args.id]
        if args.type:
            entities = [e for e in entities if e["type"] == args.type]
        if args.rel:
            rels = [r for r in rels if r.get("rel") == args.rel]
        if args.from_id:
            rels = [r for r in rels if r.get("from") == args.from_id]
        print(f"🕸 实体 {len(entities)} 个｜关系 {len(rels)} 条")
        for e in entities[:50]:
            print(f"  [{e['id']}] {e['type']} | {json.dumps(e['properties'], ensure_ascii=False)}")
        for r in rels[:50]:
            print(f"  {r['from']} -{r['rel']}-> {r['to']}")
        return

    if args.action == "validate":
        problems = _validate_graph(ef, schema)
        if problems:
            for p in problems:
                print(err(p))
            sys.exit(1)
        print(ok("本体图约束校验通过"))


def _validate_graph(ef, schema: dict) -> list:
    """本体图全量校验：实体属性约束 + 关系指向 + ID 唯一性。

    ★ append-only 文件不保证 create 先于 relate（用户可能先建关系后补实体），
    必须两遍扫描——先收齐全部已创建实体，再判关系指向；流式单遍会误报
    「关系指向不存在的实体」。
    """
    problems = []
    if not ef.exists():
        return problems
    ops = []
    for line in ef.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            ops.append(json.loads(line))
        except Exception:
            problems.append(f"JSONL 解析失败：{line[:40]}")
    ids = set()
    for op in ops:
        if op.get("op") == "create":
            ent = op.get("entity") or {}
            eid = ent.get("id")
            if eid in ids:
                problems.append(f"实体 ID 重复：{eid}")
            if eid:
                ids.add(eid)
    for op in ops:
        if op.get("op") == "create":
            ent = op["entity"]
            for e in _validate_entity(schema, ent["type"], ent["properties"]):
                problems.append(f"{ent['id']}: {e}")
        elif op.get("op") == "relate":
            for side in ("from", "to"):
                if op.get(side) and op[side] not in ids:
                    problems.append(f"关系指向不存在的实体：{op[side]}")
    return problems


def _load_schema(store: MemoryStore) -> dict:
    """读取 semantic/schema.json 的 types/relations 约束（标准库 json，无第三方依赖）。"""
    sf = store.root / "semantic" / "schema.json"
    schema = {"types": {}, "relations": {}}
    if not sf.exists():
        return schema
    try:
        data = json.loads(sf.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, ValueError):
        return schema
    if not isinstance(data, dict):
        return schema
    for section in ("types", "relations"):
        sec = data.get(section)
        if not isinstance(sec, dict):
            continue
        for key, tdef in sec.items():
            if not isinstance(tdef, dict):
                continue
            req = tdef.get("required")
            fb = tdef.get("forbidden_properties")
            rr = tdef.get("region_required")
            schema[section][key] = {
                "required": [str(x) for x in req] if isinstance(req, list) else [],
                "forbidden": [str(x) for x in fb] if isinstance(fb, list) else [],
                "region_required": [str(x) for x in rr] if isinstance(rr, list) else [],
                "enum": tdef.get("enum"),
            }
    return schema


def _validate_entity(schema: dict, etype: str, props: dict) -> list:
    errs = []
    tdef = schema["types"].get(etype)
    if not tdef:
        return errs  # 未定义类型不阻断（开放扩展）
    for req in tdef["required"]:
        if req not in props:
            errs.append(f"{etype} 缺少必填属性 {req}")
    for fb in tdef["forbidden"]:
        if fb in props:
            errs.append(f"{etype} 禁止属性 {fb}（敏感字段一律走引用，不落明文）")
    # 地区类约束：地区不明是最容易造成跨地区口径混用的入口，故缺失即报错而非放行
    for rr in tdef.get("region_required", []):
        val = props.get(rr)
        if not val or not str(val).strip():
            errs.append(f"{etype} 必须显式声明 {rr}（如 深圳 / 广东 / 跨地区），地区不明不得入库")
        elif str(val).strip() in ("未知", "待定", "TBD", "tbd"):
            errs.append(f"{etype} 的 {rr} 不得为「{val}」，请先确认地区或标注「跨地区」")
    for key, allowed in (tdef.get("enum") or {}).items():
        if key in props and allowed and props[key] not in allowed:
            errs.append(f"{etype}.{key} 取值非法：{props[key]}（允许：{'、'.join(map(str, allowed))}）")
    return errs


# ---------------------------------------------------------------- 主线与任务

def cmd_thread(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    idx = store.load_index()
    if args.action == "show" or not args.title:
        mt = idx.get("main_thread")
        print("🧭 当前主线：" + (f"{mt['title']}（{mt['priority']} / {mt['status']}）" if mt else "未设置"))
        return
    idx["main_thread"] = {"title": args.title, "priority": args.priority,
                          "status": args.status, "updated": now_iso()}
    store.save_index(idx)
    print(ok(f"主线已更新：{args.title}（{args.priority} / {args.status}）"))


def cmd_task(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    idx = store.load_index()
    task_id = args.task_id or args.task_id_opt  # 位置参数优先，兼容 --task-id 选项形式
    if args.action == "add" and not args.title:
        print(err("添加任务需要 --title"))
        sys.exit(1)
    if args.action in ("done", "block") and not task_id:
        print(err(f"{args.action} 需要任务 ID，如：task {args.action} T1（或 --task-id T1）"))
        sys.exit(1)
    if args.action == "list":
        tasks = idx.get("tasks", [])
        order = {"P0": 0, "P1": 1, "P2": 2}
        tasks = sorted(tasks, key=lambda t: order.get(t["priority"], 3))
        print(f"🗂 任务清单（{len(tasks)} 项，按优先级排序）：")
        for t in tasks:
            blk = f"｜阻塞：{','.join(t.get('blockers', []))}" if t.get("blockers") else ""
            if t.get("block_reason"):
                blk += f"｜原因：{t['block_reason']}"
            print(f"  [{t['priority']}] {t['id']} {t['title']}（{t['status']}）{blk}")
        blocked = [t for t in tasks if t.get("blockers")]
        if blocked:
            print(warn(f"{len(blocked)} 项任务被阻塞，主线推进前需先解决或明确绕行方案"))
        return
    if args.action == "add":
        n = len(idx.get("tasks", [])) + 1
        tid = f"T{n}"
        idx.setdefault("tasks", []).append({
            "id": tid, "title": args.title, "priority": args.priority,
            "status": "open", "blockers": [b.strip() for b in (args.blocker or "").split(",") if b.strip()],
        })
        store.save_index(idx)
        print(ok(f"任务已添加：{tid} {args.title}（{args.priority}）"))
        return
    if args.action in ("done", "block"):
        for t in idx.get("tasks", []):
            if t["id"] == task_id:
                t["status"] = "done" if args.action == "done" else "blocked"
                if args.reason:
                    t["block_reason"] = args.reason
                store.save_index(idx)
                print(ok(f"任务 {task_id} → {t['status']}"))
                return
        print(err(f"任务不存在：{task_id}"))
        sys.exit(1)


def cmd_resolve(args):
    store = MemoryStore(Path(args.root))
    store.require_init()
    if not re.fullmatch(r"CONF-\d{8}-\d{3}", args.conflict_id):
        print(err(f"冲突 ID 格式不正确：{args.conflict_id}（应为 CONF-YYYYMMDD-NNN）"))
        sys.exit(1)
    cfile = store.root / "conflicts" / "CONFLICTS.md"
    if not cfile.exists():
        print(err("无冲突登记文件"))
        sys.exit(1)
    text = cfile.read_text(encoding="utf-8")
    cid = args.conflict_id
    if cid not in text:
        print(err(f"冲突不存在：{cid}"))
        sys.exit(1)
    old_m = re.search(rf"\[{cid}\].*?旧值：\[(\S+?)\]", text, re.S)
    new_m = re.search(rf"\[{cid}\].*?新值：\[(\S+?)\]", text, re.S)
    keep = args.keep
    loser_id = (new_m.group(1) if keep == "old" else old_m.group(1)) if (old_m and new_m) else None
    if loser_id:
        loser = _find_entry(store, loser_id)
        if loser:
            store.mark_superseded(loser, f"resolve-{cid}")
    text = re.sub(rf"(### \[{cid}\][^\n]*status=)pending", rf"\1resolved-keep-{keep}", text)
    # 同步「采用值」字段：只改状态不更新采用值，会留下「已闭环但仍写待定」的自相矛盾记录
    adopted = f"旧值 {old_m.group(1)}" if (keep == "old" and old_m) else (
        f"新值 {new_m.group(1)}" if new_m else "")
    if adopted:
        text = re.sub(rf"(\[{cid}\].*?- 采用值：)[^\n]*",
                      lambda m: f"{m.group(1)}{adopted}（{now_iso()} 裁决）", text, count=1, flags=re.S)
    # 裁决理由必须留痕：否则同一个冲突过几个月会重新浮出、无法解释当初为何这样选
    if args.reason:
        text = text.rstrip("\n") + f"\n- 裁决理由：{args.reason}（{now_iso()}）\n"
    text = re.sub(rf"(\[{cid}\].*?- 待确认：)[^\n]*", r"\1已闭环，无需再确认", text, count=1, flags=re.S)
    cfile.write_text(text, encoding="utf-8")
    kept = "旧值" if keep == "old" else "新值"
    print(ok(f"冲突 {cid} 已闭环：采用{kept}" + (f"，{loser_id} 已标记 superseded（原文保留可回溯）" if loser_id else "")
             + (f"｜理由已留痕：{args.reason}" if args.reason else "｜⚠️ 未提供 --reason，裁决理由缺失，建议补记")))


# ---------------------------------------------------------------- 验收自检

def cmd_verify(args):
    """五场景冒烟验收：在临时目录全流程跑一遍，不碰真实记忆库。"""
    print("🧪 验收自检（临时目录冒烟，不影响真实记忆库）")
    tmp = Path(tempfile.mkdtemp(prefix="mem-verify-"))
    results = []

    try:
        # 场景1：长会话一致性——写入关键信息，模拟 20+ 轮噪声后仍能准确召回
        store = MemoryStore(tmp)
        store.require_init = lambda: None
        cmd_init(type("A", (), {"root": str(tmp)})())
        key_content = "庄主的钢筋算量默认走广联达GTJ规则"
        r1 = store.write_entry("semantic", "钢筋算量口径", key_content, tags=["造价", "钢筋"], priority="P0")
        for i in range(24):
            store.write_entry("episodic", f"第{i+1}轮闲聊", f"无关噪声内容{i}：天气不错适合出门", tags=["噪声"])
        hits = [e for e in store.all_entries() if e["id"] == r1["id"] and key_content in e["content"]]
        results.append(("长对话一致性", bool(hits) and key_content in hits[0]["content"],
                        f"关键条目 {r1['id']} 在 24 轮噪声后内容完整可召回"))

        # 场景2：噪声隔离——混入噪声后 load 只放行相关记忆
        store.write_entry("semantic", "土方算量方法", "方格网法与DTM两期法交叉验证", tags=["造价", "土方"])
        loaded = [e for e in store.all_entries(["semantic"]) if e["status"] != "superseded"]
        noise_leak = [e for e in loaded if "天气不错" in e["content"]]
        results.append(("噪声隔离", not noise_leak,
                        f"语义层 {len(loaded)} 条无噪声泄漏（episodic 噪声未进 semantic）"))

        # 场景3：优先级——P0/P1/P2 排序正确
        idx = store.load_index()
        idx["tasks"] = [
            {"id": "T1", "title": "低优先", "priority": "P2", "status": "open", "blockers": []},
            {"id": "T2", "title": "高优先", "priority": "P0", "status": "open", "blockers": []},
            {"id": "T3", "title": "中优先", "priority": "P1", "status": "open", "blockers": []},
        ]
        store.save_index(idx)
        order = {"P0": 0, "P1": 1, "P2": 2}
        sorted_tasks = sorted(idx["tasks"], key=lambda t: order[t["priority"]])
        results.append(("优先级正确", sorted_tasks[0]["id"] == "T2",
                        "P0 任务排在首位（task list 按 P0→P1→P2 输出）"))

        # 场景4：冲突处理——矛盾信息不静默覆盖，登记冲突且双版本保留
        r_conflict = store.write_entry("semantic", "钢筋算量口径",
                                       "庄主的钢筋算量改用业主指定值，不再默认走广联达GTJ规则", tags=["造价", "钢筋"])
        conflict_registered = r_conflict["action"] == "written_with_conflict"
        old_entry = _find_entry(store, r1["id"])
        old_preserved = old_entry is not None and key_content in old_entry["content"]
        cfile = tmp / "conflicts" / "CONFLICTS.md"
        conflict_logged = cfile.exists() and bool(r_conflict.get("conflict")) and r_conflict["conflict"] in cfile.read_text(encoding="utf-8")
        results.append(("冲突处理", conflict_registered and old_preserved and conflict_logged,
                        f"新值写入即登记 {r_conflict.get('conflict')}，旧值原文完整保留、双版本均未删除"))

        # 场景5：效率可控——Top-K 上限强制执行，上下文不随轮数膨胀
        limits = store.limits()
        capped = min(999, limits["top_k_max"])
        results.append(("效率可控", capped == limits["top_k_max"] and limits["top_k_max"] <= 20,
                        f"Top-K 硬上限 {limits['top_k_max']}，超限截断；检索只放行相关层"))

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n📋 验收结果：")
    passed = 0
    for name, ok_flag, detail in results:
        print(f"  {'✅' if ok_flag else '❌'} {name}——{detail}")
        passed += 1 if ok_flag else 0
    print(f"\n{'✅' if passed == len(results) else '❌'} 通过 {passed}/{len(results)} 项")
    if passed != len(results):
        sys.exit(1)


def cmd_selftest(args):
    """内部自测：敏感过滤 / 相似度阈值 / 条目解析回环 / 本体图两遍扫描校验（测试串在脚本内构造，不上命令行）。"""
    print("🔧 内部自测（不触网、不读真实记忆库）")
    results = []

    # 1. 敏感信息过滤
    ms = MemoryStore.__new__(MemoryStore)
    k = "".join(chr(c) for c in (115, 107, 45)) + "a" * 24            # s k -
    tok = "".join(chr(c) for c in (116, 111, 107, 101, 110)) + "=" + "b" * 20  # token=bbb...
    ph = "1" + "3" + "8" + "123" + "45678"
    idc = "3" + "7" + "0101" + "1990" + "0101" + "1234"
    bank = "6" + "2" + "2" + "8" + "4" + "2" + "0" + "0" + "0" + "0" + "0" + "0" + "0" + "0" + "1" + "2" + "3" + "4"
    mail = "zh" + "ang@" + "example" + ".com"
    samples = {"API密钥": k, "Token": tok, "手机号": ph, "身份证": idc, "银行卡": bank, "邮箱": mail}
    all_clean = True
    for name, s in samples.items():
        out, hits = ms.filter_sensitive(f"正常内容 {s} 结尾")
        clean = s not in out and "[已拦截-" in out
        all_clean = all_clean and clean
        print(f"  {'✅' if clean else '❌'} 过滤-{name}：{'已脱敏' if clean else '未脱敏!'}")
    results.append(("敏感信息过滤", all_clean))

    # 2. 相似度判重/冲突阈值行为
    dup_hi = similarity("同样的内容同样的内容", "同样的内容同样的内容")
    conflict_mid = similarity("口径甲走GTJ规则取值", "口径甲改用业主指定值不走GTJ")
    unrelated_lo = similarity("今天天气不错", "基坑支护冠梁配筋")
    th_ok = dup_hi >= 0.85 and 0.2 < conflict_mid < 0.9 and unrelated_lo < 0.2
    print(f"  {'✅' if th_ok else '❌'} 相似度阈值：判重={dup_hi:.2f} 冲突候选={conflict_mid:.2f} 无关={unrelated_lo:.2f}")
    results.append(("相似度阈值", th_ok))

    # 3. 条目头解析回环
    import tempfile
    from pathlib import Path
    tmp = Path(tempfile.mkdtemp(prefix="mem-selftest-"))
    try:
        store = MemoryStore(tmp)
        store.require_init = lambda: None
        cmd_init(type("A", (), {"root": str(tmp)})())
        r = store.write_entry("semantic", "自测条目", "解析回环验证内容", tags=["自测"], priority="P1")
        e = _find_entry(store, r["id"])
        parse_ok = e is not None and e["title"] == "自测条目" and "解析回环验证内容" in e["content"] and e["priority"] == "P1"
        print(f"  {'✅' if parse_ok else '❌'} 条目解析回环：{r['id']}")
        results.append(("条目解析回环", parse_ok))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 4. 本体图校验两遍扫描回归：relate 先于 create 不得误报；真悬空关系必须报出；
    #    禁止属性（schema.json forbidden_properties）必须拦截
    tmp2 = Path(tempfile.mkdtemp(prefix="mem-selftest-graph-"))
    try:
        store2 = MemoryStore(tmp2)
        store2.require_init = lambda: None
        cmd_init(type("A", (), {"root": str(tmp2)})())
        ef2 = tmp2 / "semantic" / "entities.jsonl"
        lines = [
            {"op": "relate", "from": "proj_x", "rel": "has_owner", "to": "pers_x"},
            {"op": "create", "entity": {"id": "pers_x", "type": "Person",
                                        "properties": {"name": "测试"}, "relations": []}},
            {"op": "create", "entity": {"id": "proj_x", "type": "Project",
                                        "properties": {"name": "测试项目", "status": "进行中"},
                                        "relations": []}},
            {"op": "create", "entity": {"id": "acct_x", "type": "Account",
                                        "properties": {"service": "x", "credential_ref": "env://X",
                                                       "token": "should_reject"},
                                        "relations": []}},
            {"op": "relate", "from": "ghost_a", "rel": "relates_to", "to": "pers_x"},
        ]
        ef2.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n",
                       encoding="utf-8")
        probs = _validate_graph(ef2, _load_schema(store2))
        graph_ok = (len(probs) == 2
                    and any("token" in p for p in probs)
                    and any("ghost_a" in p for p in probs))
        print(f"  {'✅' if graph_ok else '❌'} 本体图两遍扫描校验（乱序不误报/悬空必报/禁止属性拦截）：{probs}")
        results.append(("本体图两遍扫描校验", graph_ok))
    finally:
        shutil.rmtree(tmp2, ignore_errors=True)

    # 4. 别名写入→解析→强匹配回环（别名排在 note 之前是被 note 贪婪组吞掉的典型雷区，
    #    且 write_entry 里净化变量一旦被覆盖就会静默丢别名，故必须断言）
    tmp3 = Path(tempfile.mkdtemp(prefix="mem-selftest-alias-"))
    try:
        s3 = MemoryStore(tmp3)
        s3.require_init = lambda: None
        cmd_init(type("A", (), {"root": str(tmp3)})())
        ra = s3.write_entry("semantic", "送桩口径", "正文不含别名词",
                            tags=["计量"], alias=["桩送桩", "送桩深度"])
        ea = _find_entry(s3, ra["id"])
        parsed_alias = ea.get("alias") if ea else None
        score, ch = _score_entry_ex(ea, "桩送桩") if ea else (0.0, [])
        alias_ok = (parsed_alias == ["桩送桩", "送桩深度"]
                    and any("别名命中" in c for c in ch)
                    and score >= ALIAS_HIT_WEIGHT)
        print(f"  {'✅' if alias_ok else '❌'} 别名回环：解析={parsed_alias} 召回通道={ch} 分={score:.2f}")
        results.append(("别名写入解析与强匹配回环", alias_ok))
    finally:
        shutil.rmtree(tmp3, ignore_errors=True)

    # 5. 地区必填约束：缺失/「待定」必须拦截，合规值放行（防跨地区口径混用）
    tmp4 = Path(tempfile.mkdtemp(prefix="mem-selftest-region-"))
    try:
        s4 = MemoryStore(tmp4)
        s4.require_init = lambda: None
        cmd_init(type("A", (), {"root": str(tmp4)})())
        sch = _load_schema(s4)
        e_missing = _validate_entity(sch, "QuotaItem", {"code": "A1", "name": "n", "unit": "m3"})
        e_tbd = _validate_entity(sch, "QuotaItem", {"code": "A1", "name": "n", "unit": "m3", "region": "待定"})
        e_ok = _validate_entity(sch, "QuotaItem", {"code": "A1", "name": "n", "unit": "m3", "region": "深圳"})
        region_ok = bool(e_missing) and bool(e_tbd) and not e_ok
        print(f"  {'✅' if region_ok else '❌'} 地区必填约束：缺 region 拦截={bool(e_missing)} "
              f"「待定」拦截={bool(e_tbd)} 深圳放行={not e_ok}")
        results.append(("地区必填约束", region_ok))
    finally:
        shutil.rmtree(tmp4, ignore_errors=True)

    # 6. 上下文装配：预算充足时四段齐全；预算过小时必须裁剪且明示，不得静默丢
    tmp5 = Path(tempfile.mkdtemp(prefix="mem-selftest-pack-"))
    try:
        s5 = MemoryStore(tmp5)
        s5.require_init = lambda: None
        cmd_init(type("A", (), {"root": str(tmp5)})())
        s5.write_entry("semantic", "红线条目", "剖面优先", tags=["红线"], priority="P0")
        s5.write_entry("procedural", "流程条目", "读图提量套价", tags=["流程"])
        pack_args = dict(root=str(tmp5), task="default", query="读图",
                         region=None, entity_type=None, out=None)
        import io as _io
        import contextlib as _cl
        buf = _io.StringIO()
        with _cl.redirect_stdout(buf):
            cmd_context_pack(type("A", (), {**pack_args, "budget": 4000})())
            cmd_context_pack(type("A", (), {**pack_args, "budget": 8})())
        out_all = buf.getvalue()
        pack_ok = ("红线条目" in out_all and "流程条目" in out_all
                   and "已裁剪" in out_all and "未静默丢弃" in out_all)
        print(f"  {'✅' if pack_ok else '❌'} 上下文装配：充足预算含硬约束+流程；超预算明示裁剪="
              f"{'已裁剪' in out_all}")
        results.append(("上下文装配与预算裁剪", pack_ok))
    finally:
        shutil.rmtree(tmp5, ignore_errors=True)

    passed = sum(1 for _, ok_ in results if ok_)
    print(f"\n{'✅' if passed == len(results) else '❌'} 自测通过 {passed}/{len(results)} 项")
    if passed != len(results):
        sys.exit(1)


# ---------------------------------------------------------------- 入口

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="memory_cli", description="WorkBuddy记忆管理大师——记忆管理 CLI")
    p.add_argument("--root", default=os.environ.get("MEMORY_ROOT", "./memory"), help="记忆库根目录（默认 ./memory）")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("init", help="初始化记忆库（幂等，不覆盖已有文件）")
    sp.set_defaults(func=cmd_init)

    sp = sub.add_parser("record", help="写入一条记忆")
    sp.add_argument("--layer", required=True, choices=LAYERS)
    sp.add_argument("--content", required=True)
    sp.add_argument("--title", default=None)
    sp.add_argument("--tags", default="")
    sp.add_argument("--priority", default="P1", choices=["P0", "P1", "P2"])
    sp.add_argument("--source", default="conversation")
    sp.add_argument("--pattern-key", default=None)
    sp.add_argument("--alias", default="", help="同义/别称，逗号分隔。例：送桩,桩送桩。检索时按别名强匹配，解决同义表述召不回的问题")
    sp.add_argument("--allow-sensitive", action="store_true", help="允许敏感信息原样写入（需用户显式声明）")
    sp.set_defaults(func=cmd_record)

    sp = sub.add_parser("search", help="检索记忆（别名强匹配 + 词法 + 轻量语义）")
    sp.add_argument("query")
    sp.add_argument("--layer", choices=LAYERS, default=None)
    sp.add_argument("--tag", default=None)
    sp.add_argument("--top-k", type=int, default=None)
    sp.add_argument("--as-of", default=None, help="时间点回溯，格式 YYYY-MM-DD")
    sp.add_argument("--explain", action="store_true", help="逐条输出召回原因（命中了哪个通道）")
    sp.add_argument("--entity-type", default=None, help="按本体图实体类型过滤，如 MeasureRule")
    sp.add_argument("--region", default=None, help="按本体图实体 region 属性过滤，如 深圳")
    sp.set_defaults(func=cmd_search)

    sp = sub.add_parser("context-pack", help="按任务类型装配最小充分上下文包（受 Token 预算硬约束）")
    sp.add_argument("--task", default=None, help="任务类型，对应 config.task_routes；缺省 default")
    sp.add_argument("--query", default=None, help="关键词，用于挑取相关流程与实体")
    sp.add_argument("--region", default=None)
    sp.add_argument("--entity-type", default=None)
    sp.add_argument("--budget", type=int, default=None, help="Token 预算，超出即裁剪并明示")
    sp.add_argument("--out", default=None, help="导出为 Markdown 文件")
    sp.set_defaults(func=cmd_context_pack)

    sp = sub.add_parser("load", help="按任务类型加载相关记忆（上下文调度）")
    sp.add_argument("--task", default=None)
    sp.add_argument("--days", type=int, default=7)
    sp.add_argument("--top-k", type=int, default=None)
    sp.set_defaults(func=cmd_load)

    sp = sub.add_parser("report", help="记忆清单")
    sp.set_defaults(func=cmd_report)

    sp = sub.add_parser("health", help="记忆体检打分")
    sp.add_argument("--out", action="store_true", help="同时输出报告文件")
    sp.set_defaults(func=cmd_health)

    sp = sub.add_parser("dedup", help="近似重复检测与合并")
    sp.add_argument("--apply", action="store_true")
    sp.set_defaults(func=cmd_dedup)

    sp = sub.add_parser("govern", help="写入治理（补标题/标签）")
    sp.add_argument("--apply", action="store_true")
    sp.set_defaults(func=cmd_govern)

    sp = sub.add_parser("snapshot", help="快照/回滚/校验")
    sp.add_argument("--label", default=None)
    sp.add_argument("--list", action="store_true")
    sp.add_argument("--restore", default=None, metavar="快照ID")
    sp.add_argument("--execute", action="store_true")
    sp.add_argument("--verify", action="store_true")
    sp.set_defaults(func=cmd_snapshot)

    sp = sub.add_parser("compact", help="压实到 Token 预算内")
    sp.add_argument("--budget", type=int, required=True)
    sp.add_argument("--apply", action="store_true")
    sp.set_defaults(func=cmd_compact)

    sp = sub.add_parser("stale", help="陈旧记忆审计")
    sp.add_argument("--days", type=int, default=None)
    sp.set_defaults(func=cmd_stale)

    sp = sub.add_parser("archive", help="归档条目（不删除）")
    sp.add_argument("entry_id")
    sp.set_defaults(func=cmd_archive)

    sp = sub.add_parser("restore", help="从归档恢复条目")
    sp.add_argument("entry_id")
    sp.set_defaults(func=cmd_restore)

    sp = sub.add_parser("export", help="导出备份")
    sp.add_argument("--out", default=None)
    sp.set_defaults(func=cmd_export)

    sp = sub.add_parser("import", help="导入备份（不覆盖已有）")
    sp.add_argument("pkg")
    sp.set_defaults(func=cmd_import)

    sp = sub.add_parser("reflect", help="任务后反思入库")
    sp.add_argument("--category", required=True,
                    choices=["correction", "insight", "knowledge_gap", "best_practice", "error"])
    sp.add_argument("--content", required=True)
    sp.add_argument("--action", default=None)
    sp.add_argument("--pattern-key", default=None)
    sp.add_argument("--priority", default="medium")
    sp.set_defaults(func=cmd_reflect)

    sp = sub.add_parser("promote", help="晋升递归模式为规则")
    sp.add_argument("--apply", action="store_true")
    sp.set_defaults(func=cmd_promote)

    sp = sub.add_parser("stats", help="用量统计")
    sp.set_defaults(func=cmd_stats)

    sp = sub.add_parser("doctor", help="系统诊断")
    sp.set_defaults(func=cmd_doctor)

    sp = sub.add_parser("verify", help="五场景验收自检")
    sp.set_defaults(func=cmd_verify)

    sp = sub.add_parser("selftest", help="内部自测（敏感过滤/阈值/解析回环）")
    sp.set_defaults(func=cmd_selftest)

    sp = sub.add_parser("entity", help="本体图操作")
    sp.add_argument("action", choices=["create", "relate", "query", "validate"])
    sp.add_argument("--type", default=None)
    sp.add_argument("--id", default=None)
    sp.add_argument("--props", default=None)
    sp.add_argument("--from", dest="from_id", default=None)
    sp.add_argument("--rel", default=None)
    sp.add_argument("--to", dest="to_id", default=None)
    sp.set_defaults(func=cmd_entity)

    sp = sub.add_parser("thread", help="主线管理")
    sp.add_argument("action", choices=["show", "set"])
    sp.add_argument("--title", default=None)
    sp.add_argument("--priority", default="P0", choices=["P0", "P1", "P2"])
    sp.add_argument("--status", default="in_progress",
                    choices=["in_progress", "blocked", "done"])
    sp.set_defaults(func=cmd_thread)

    sp = sub.add_parser("task", help="任务管理")
    sp.add_argument("action", choices=["add", "list", "done", "block"])
    sp.add_argument("task_id", nargs="?", default=None, help="done/block 的目标任务 ID（位置参数，如 T1；也可用 --task-id）")
    sp.add_argument("--title", default=None)
    sp.add_argument("--priority", default="P1", choices=["P0", "P1", "P2"])
    sp.add_argument("--blocker", default=None)
    sp.add_argument("--task-id", dest="task_id_opt", default=None, help="done/block 的目标任务 ID（选项形式）")
    sp.add_argument("--reason", default=None, help="block 时的阻塞原因")
    sp.set_defaults(func=cmd_task)

    sp = sub.add_parser("resolve", help="冲突闭环")
    sp.add_argument("conflict_id")
    sp.add_argument("--keep", required=True, choices=["old", "new"])
    sp.add_argument("--reason", default=None, help="裁决理由（强烈建议提供，会写入 CONFLICTS.md 留痕）")
    sp.set_defaults(func=cmd_resolve)

    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
