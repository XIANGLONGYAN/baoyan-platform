#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把文章类 Excel（公众号导出 / 笔记 / 文档）转换成 MLX-LM 微调用的训练数据（chat 格式 jsonl）。

核心思路：Excel -> 清洗 -> 切块 -> 调用大模型生成问答对 -> 导出 train.jsonl / valid.jsonl
这是"训练数据形式决定模型能力形式"这一方法论的落地工具：本脚本产出的是
{"messages":[system, user, assistant]} 问答对，因此训出来的模型会"按这个口吻回答问题"。

默认示例是期货领域（你见过的最稳的验证案例）。套用到别的领域：
  1) 改 --system 与下面的 QA_PROMPT 里的领域词、口吻要求
  2) 如需按领域过滤，扩展 FILTER_WORDS 或新增 --filter 取值

先小样本试跑（强烈推荐）：
    python3 excel_to_finetune.py --excel 文章.xlsx --out ./data --limit 5

本地 Ollama 生成（Mac 上已装 Ollama 时）：
    python3 excel_to_finetune.py --excel 文章.xlsx --out ./data \
        --backend ollama --model qwen2.5:7b

云端生成（质量更好，素材是公开文章所以出网无风险）：
    python3 excel_to_finetune.py --excel 文章.xlsx --out ./data \
        --backend openai --base-url https://api.deepseek.com \
        --api-key sk-xxx --model deepseek-chat

依赖：
    pip install pandas openpyxl requests
"""

import argparse
import json
import os
import re
import sys
import time
import random
from concurrent.futures import ThreadPoolExecutor

try:
    import pandas as pd
except ImportError:
    sys.exit("缺少 pandas，请先执行：pip install pandas openpyxl requests")

import requests


# ---------------------------------------------------------------- 清洗

# 公众号 / 文档常见噪音，命中即整段丢弃
NOISE_PATTERNS = [
    r"点击上方.*?关注",
    r"点击蓝字.*?关注",
    r"长按识别.*?二维码",
    r"扫码.*?添加",
    r"扫描.*?二维码",
    r"关注我们",
    r"星标.*?公众号",
    r"设为置顶",
    r"点赞.*?在看",
    r"点个.*?在看",
    r"转发.*?朋友圈",
    r"免责声明",
    r"风险提示[:：]",
    r"本文不构成.*?投资建议",
    r"投资有风险",
    r"入市需谨慎",
    r"版权归.*?所有",
    r"未经授权.*?转载",
    r"商务合作",
    r"投稿邮箱",
    r"作者[:：].*?来源[:：]",
]

TAG_RE = re.compile(r"<[^>]+>")
URL_RE = re.compile(r"https?://\S+")
WS_RE = re.compile(r"[ \t\u3000]+")
NL_RE = re.compile(r"\n{3,}")


def clean_html_noise(text: str) -> str:
    """去掉 HTML 标签、链接和噪音段落"""
    if not isinstance(text, str):
        return ""
    t = TAG_RE.sub("\n", text)
    t = URL_RE.sub("", t)
    lines = []
    for line in t.split("\n"):
        line = WS_RE.sub(" ", line).strip()
        if not line:
            continue
        if any(re.search(p, line) for p in NOISE_PATTERNS):
            continue
        # 太短且不像正文的行（目录、分隔、日期等）
        if len(line) < 8 and not re.search(r"[\u4e00-\u9fff]{4,}", line):
            continue
        lines.append(line)
    return NL_RE.sub("\n\n", "\n".join(lines)).strip()


# ---------------------------------------------------------------- 切块

SENT_RE = re.compile(r"(?<=[。！？；])")

# 用于 --filter 判断一条问答是否属于某领域（示例：期货）。
# 套用其他领域时，把下面的词换成你的领域关键词，或新增一个取值分支。
FILTER_WORDS = [
    "期货", "合约", "主力", "基差", "升水", "贴水", "库存", "仓单", "套保",
    "交割", "多空", "盘面", "螺纹", "铁矿", "豆粕", "原油", "沪铜", "持仓",
    "现货", "期限结构", "供给", "产能", "商品", "品种", "保证金", "开仓", "平仓",
]


def split_long(text: str, size: int):
    """正文常一整段没有换行，需按句子再切一次"""
    parts, cur = [], ""
    for s in SENT_RE.split(text):
        if len(cur) + len(s) <= size:
            cur += s
        else:
            if cur:
                parts.append(cur)
            cur = s
    if cur:
        parts.append(cur)
    return parts


def chunk_text(text: str, size: int = 900, overlap: int = 150):
    """按自然段落切块，超长段落先按句子切开，保持语义完整"""
    units = []
    for p in [x.strip() for x in text.split("\n") if x.strip()]:
        units.extend(split_long(p, size)) if len(p) > size else units.append(p)

    chunks, cur = [], ""
    for u in units:
        if len(cur) + len(u) <= size:
            cur = (cur + "\n" + u).strip()
        else:
            if len(cur) >= 300:
                chunks.append(cur)
            cur = (cur[-overlap:] + "\n" + u).strip() if overlap else u
    if len(cur) >= 300:
        chunks.append(cur)
    return chunks


# ---------------------------------------------------------------- 调模型

QA_PROMPT = """你是{domain}领域的资深专家。下面是一段{domain}文章的正文。

请基于这段文字，生成 {n} 组问答对，要求：

1. 问题是真实读者会问的，不要写成"请总结这段文字"这种机械提问
2. 答案必须严格基于原文内容，不能编造原文没有的信息
3. 答案要模仿原文的表达方式：用它的术语、它的分析框架、它的语气和句式
4. 答案要有信息量，200-400 字，不要写成一句话的敷衍回复
5. 如果文章出现具体的人名、价位、数据、时间，答案里要保留
6. 【重要】直接以作者本人的口吻陈述，绝对禁止出现"原文""文章中""这篇文章""该文"
   这类旁观者视角的字样，不要写"原文提到"，要像自己在讲话
7. 只输出 JSON 数组，不要任何解释文字、不要 markdown 代码块

输出格式（严格遵守）：
[{{"question": "...", "answer": "..."}}, {{"question": "...", "answer": "..."}}]

文章正文：
---
{chunk}
---"""


def call_ollama(prompt, model, host="http://localhost:11434", timeout=300):
    try:
        r = requests.post(
            f"{host}/api/generate",
            json={"model": model, "prompt": prompt, "stream": False,
                  "options": {"temperature": 0.7, "num_ctx": 8192}},
            timeout=timeout,
        )
    except requests.exceptions.ConnectionError:
        raise RuntimeError(
            "连不上 Ollama（本机没运行）。先执行 ollama serve，"
            "或加 --backend openai 改用云端接口")
    if r.status_code == 404:
        raise RuntimeError(
            f"{host} 返回的不是 Ollama API（404）。确认 Ollama 已安装并运行；"
            "若想用云端，请加 --backend openai --base-url ... --api-key ...")
    r.raise_for_status()
    return r.json().get("response", "")


def call_openai(prompt, model, base_url, api_key, timeout=300):
    r = requests.post(
        base_url.rstrip("/") + "/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}",
                 "Content-Type": "application/json"},
        json={"model": model,
              "messages": [{"role": "user", "content": prompt}],
              "temperature": 0.7},
        timeout=timeout,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


# 生成模型常带出旁观者视角的措辞，训练后会变成模型的口头禅。
# 注意：替换成"我"而不是直接删除——删掉会让句子缺主语（"从的分析框架看"）。
VIEWPOINT_RE = [
    (r"这篇文章(?:当中|中)?", "我"),
    (r"本篇(?:文章)?(?:当中|中)?", "我"),
    (r"文章(?:当中|中)", "我"),
    (r"该文(?:当中|中)?", "我"),
    (r"原文(?:当中|中)?", "我"),
    (r"作者", "我"),
]
VIEWPOINT_COMPILED = [(re.compile(p), r) for p, r in VIEWPOINT_RE]


def fix_viewpoint(text: str) -> str:
    """旁观者视角 -> 第一人称：原文/作者/文章中 -> 我。"""
    for pat, rep in VIEWPOINT_COMPILED:
        text = pat.sub(rep, text)
    text = re.sub(r"我我+", "我", text)
    text = re.sub(r"^我(?:提到|说|指出|认为|表示)", "", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def parse_json_loose(raw):
    """模型常把 JSON 包在 ```json 里，或前后带废话，这里做兜底解析"""
    s = raw.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    m = re.search(r"\[.*\]", s, re.S)
    if m:
        s = m.group(0)
    try:
        data = json.loads(s)
    except Exception:
        return []
    out = []
    for item in data:
        if isinstance(item, dict) and item.get("question") and item.get("answer"):
            out.append({"question": str(item["question"]).strip(),
                        "answer": str(item["answer"]).strip()})
    return out


# ---------------------------------------------------------------- 主流程

def pick_text_column(df):
    """自动挑出正文列：优先列名含关键词，否则取平均长度最长的 object 列"""
    keywords = ["文章内容", "正文", "内容", "content", "text", "body", "详情", "全文"]
    for col in df.columns:
        if any(k in str(col).lower() for k in keywords):
            return col
    best, best_len = None, 0
    for col in df.columns:
        if df[col].dtype == object:
            avg = df[col].dropna().astype(str).str.len().mean()
            if avg > best_len:
                best, best_len = col, avg
    return best


def group_by_article(df, text_col, title_col=None):
    """
    一篇文章常被拆成多行存储（ID 形如 10000009_1 / 10000009_2）。
    按 ID 下划线前缀聚合成完整文章，否则会把一篇切成几段破坏语义。
    返回 [(标题, 正文), ...]，标题用于给每个文本块补充主题上下文。
    """
    if "ID" in df.columns:
        prefix = df["ID"].astype(str).str.split("_").str[0]
        n_articles = prefix.nunique()
        if n_articles < len(df):
            print(f"[..] 一篇文章存了多行：{len(df)} 行 -> {n_articles} 篇，正在合并")
            tmp = df.dropna(subset=[text_col]).copy()
            tmp["_pid"] = prefix[tmp.index]
            grouped = tmp.groupby("_pid").agg(
                body=(text_col, lambda s: "\n".join(s.astype(str))),
            )
            if title_col and title_col in df.columns:
                titles = tmp.groupby("_pid").first()[title_col]
                return list(zip(titles.astype(str), grouped["body"]))
            return [("", b) for b in grouped["body"]]

    sub = df.dropna(subset=[text_col])
    if title_col and title_col in df.columns:
        return list(zip(sub[title_col].astype(str), sub[text_col].astype(str)))
    return [("", t) for t in sub[text_col].astype(str)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--excel", required=True, help="文章 Excel 路径")
    ap.add_argument("--out", default="./data", help="输出目录")
    ap.add_argument("--sheet", default=0, help="工作表名或序号，默认第一个")
    ap.add_argument("--column", default=None, help="正文列名，不填则自动探测")
    ap.add_argument("--limit", type=int, default=None, help="只处理前 N 篇文章（强烈建议先跑 5 篇）")
    ap.add_argument("--per-chunk", type=int, default=3, help="每个文本块生成几组问答")
    ap.add_argument("--chunk-size", type=int, default=900)
    ap.add_argument("--domain", default="某",
                    help="领域名，用于填充生成提示词（默认“某”，即通用）")
    ap.add_argument("--system", default="你是一位资深的领域专家，善于用专业、接地气的方式分析解答问题。",
                    help="写入训练数据的 system 提示词（请改成你的领域口吻）")
    ap.add_argument("--backend", choices=["ollama", "openai"], default="ollama")
    ap.add_argument("--model", default="qwen2.5:7b")
    ap.add_argument("--host", default="http://localhost:11434", help="Ollama 地址")
    ap.add_argument("--base-url", default="https://api.deepseek.com", help="OpenAI 兼容接口地址")
    ap.add_argument("--api-key", default=os.environ.get("LLM_API_KEY", ""))
    ap.add_argument("--valid-ratio", type=float, default=0.1, help="验证集比例")
    ap.add_argument("--dry-run", action="store_true",
                    help="只清洗切块、不调用大模型，用来先验数据质量")
    ap.add_argument("--workers", type=int, default=4, help="并发数，默认 4")
    ap.add_argument("--filter", choices=["none", "futures"], default="none",
                    help="futures=只保留期货相关的问答；套用其他领域请改源码 FILTER_WORDS")
    args = ap.parse_args()

    df = pd.read_excel(args.excel, sheet_name=args.sheet)
    col = args.column or pick_text_column(df)
    if col is None:
        sys.exit("找不到正文列，请用 --column 指定")

    filled = int(df[col].notna().sum())
    print(f"[..] 正文列：{col}｜总行数：{len(df)}｜有正文的行：{filled}")
    if filled == 0:
        sys.exit(f"「{col}」列全是空的，这个文件抓不到正文，换一个文件或用 --column 指定别的列")

    df = df[df[col].notna()].reset_index(drop=True)

    if args.limit:
        df = df.head(args.limit)
        print(f"[..] 试跑模式：只处理前 {len(df)} 篇")

    # 1. 清洗 + 切块（每个块带上文章标题，模型才知道这段在讲什么主题）
    title_col = "标题" if "标题" in df.columns else None
    chunks = []
    for title, raw in group_by_article(df, col, title_col):
        cleaned = clean_html_noise(raw)
        if len(cleaned) < 300:
            continue
        for ch in chunk_text(cleaned, args.chunk_size):
            chunks.append(f"【{title}】\n{ch}" if title else ch)
    print(f"[..] 清洗后得到 {len(chunks)} 个文本块（每块已带文章标题）")

    if not chunks:
        sys.exit("没有可用的文本，检查 Excel 内容或 --column 是否正确")

    if args.dry_run:
        print(f"\n[OK] 试运行：共 {len(chunks)} 个文本块，预计可生成约 {len(chunks) * args.per_chunk} 组问答")
        picks = [("开头", chunks[0]),
                 ("中间", chunks[len(chunks) // 2]),
                 ("末尾", chunks[-1])]
        for tag, c in picks:
            print(f"\n----- {tag}块（{len(c)} 字）-----")
            print(c[:500])
            if len(c) > 500:
                print("......")
        print("\n" + "=" * 60)
        print("[!!] 确认三块都干净后，去掉 --dry-run 正式生成")
        return

    # 2. 生成问答对（并发；串行的话近千块要跑好几个小时）
    prompt_for = lambda ch: QA_PROMPT.format(domain=args.domain, n=args.per_chunk, chunk=ch[:3000])

    def work(item):
        idx, ch = item
        prompt = prompt_for(ch)
        for attempt in range(3):
            try:
                if args.backend == "ollama":
                    raw = call_ollama(prompt, args.model, args.host)
                else:
                    raw = call_openai(prompt, args.model, args.base_url, args.api_key)
                return idx, parse_json_loose(raw)
            except Exception as e:
                if attempt == 2:
                    print(f"[!!] 第 {idx} 块失败：{e}")
                    return idx, []
                time.sleep(2 * (attempt + 1))
        return idx, []

    samples, done = [], 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for idx, pairs in ex.map(work, list(enumerate(chunks, 1))):
            done += 1
            for p in pairs:
                ans = fix_viewpoint(p["answer"])
                if len(ans) < 80:
                    continue
                samples.append({
                    "messages": [
                        {"role": "system", "content": args.system},
                        {"role": "user", "content": p["question"]},
                        {"role": "assistant", "content": ans},
                    ]
                })
            if done % 25 == 0 or done == len(chunks):
                print(f"[..] {done}/{len(chunks)} 块，累计 {len(samples)} 组")

    if not samples:
        sys.exit("没生成任何问答对，检查模型返回或后端配置")

    # 3. 过滤 + 去重 + 切分 + 导出
    if args.filter == "futures":
        before = len(samples)

        def is_futures(s):
            t = s["messages"][1]["content"] + s["messages"][2]["content"]
            return any(w in t for w in FILTER_WORDS)

        samples = [s for s in samples if is_futures(s)]
        print(f"[..] 只保留期货内容：{before} -> {len(samples)} 条")

    seen, uniq = set(), []
    for s in samples:
        key = s["messages"][1]["content"]
        if key in seen:
            continue
        seen.add(key)
        uniq.append(s)

    random.shuffle(uniq)
    n_valid = max(1, int(len(uniq) * args.valid_ratio))
    valid, train = uniq[:n_valid], uniq[n_valid:]

    os.makedirs(args.out, exist_ok=True)
    for name, rows in (("train", train), ("valid", valid)):
        path = os.path.join(args.out, f"{name}.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"[OK] {path}  {len(rows)} 条")

    print(f"\n[OK] 完成。训练集 {len(train)} 条，验证集 {len(valid)} 条")
    print("[!!] 下一步：人工抽查 20 条，确认答案没有编造、口吻对味，再开始训练")
    print("[!!] 建议：低于 200 条先别训练，回去调大 --limit 或 --per-chunk")


if __name__ == "__main__":
    main()
