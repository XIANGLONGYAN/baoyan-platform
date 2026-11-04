#!/usr/bin/env python3
"""第二轮补充检索：补齐非计算机学科、K12 学段、按 topic 精准检索。"""
import json, os, subprocess, sys, time, urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
QUERIES = [
    # K12 学科（中文教材体系）
    '"语文" 课件', '"数学" 课件', '"英语" 课件', '"物理" 课件', '"化学" 课件',
    '"生物" 课件', '"历史" 课件', '"地理" 课件', '"音乐" 课件', '"美术" 课件',
    '"体育" 课件', '"道德与法治" 课件', '"科学" 课件', '"心理健康" 课件',
    '"安全教育" 课件', '"主题班会" 课件', '"家长会" 课件', '"学前教育" 课件',
    '"幼儿园" 课件', '"人教" 课件', '"部编" 课件', '"统编" 课件', '"苏教" 课件',
    '"北师大" 课件', '"沪教" 课件', '"七年级" 课件', '"八年级" 课件', '"九年级" 课件',
    '"高一" 课件', '"高二" 课件', '"高三" 课件', '"五年级" 课件', '"六年级" 课件',
    '"说课"', '"教学设计"', '"教案" in:name',
    # 工科
    '"机械设计" 课件', '"机械原理" 课件', '"土木工程" 课件', '"建筑施工" 课件',
    '"建筑" 课件', '"电路" 课件', '"模拟电子" 课件', '"数字电子" 课件',
    '"自动控制" 课件', '"通信原理" 课件', '"材料力学" 课件', '"理论力学" 课件',
    '"工程制图" 课件', '"单片机" 课件', '"传感器" 课件', '"电机" 课件',
    '"有机化学" 课件', '"无机化学" 课件', '"分析化学" 课件', '"物理化学" 课件',
    '"食品" 课件', '"环境" 课件', '"化工原理" 课件',
    # 医学
    '"药理学" 课件', '"解剖学" 课件', '"内科学" 课件', '"外科学" 课件',
    '"诊断学" 课件', '"护理学" 课件', '"中医" 课件', '"病理学" 课件',
    '"生理学" 课件', '"医学" ppt',
    # 经管法文
    '"会计学" 课件', '"财务管理" 课件', '"市场营销" 课件', '"管理学" 课件',
    '"微观经济学" 课件', '"宏观经济学" 课件', '"金融学" 课件', '"统计学" 课件',
    '"民法" 课件', '"刑法" 课件', '"法理学" 课件', '"宪法" 课件',
    '"心理学" 课件', '"教育学" 课件', '"社会学" 课件', '"文学" 课件',
    '"大学英语" 课件', '"翻译" 课件', '"新闻" 课件',
    # 高校通用
    '"精品课程" 课件', '"课程" "全套" ppt', '"教学" "ppt" in:name',
    '"lecture notes" pptx', '"seminar" slides', '"course material" ppt',
    '"training deck"', '"teaching material" ppt', '"workshop slides"',
    # topic 精准
    'topic:ppt', 'topic:pptx', 'topic:slides', 'topic:presentation',
    'topic:courseware', 'topic:lecture-notes', 'topic:teaching-materials',
    'topic:powerpoint', 'topic:education slides',
]


def gh(path):
    p = subprocess.run(["gh", "api", path], capture_output=True, text=True,
                       env={**os.environ, "HOME": "/home/user"})
    if p.returncode != 0:
        return None, p.stderr.strip()[:160]
    try:
        return json.loads(p.stdout), None
    except Exception as e:
        return None, str(e)


def main():
    store_path = os.path.join(BASE, "repos2.json")
    store = json.load(open(store_path)) if os.path.exists(store_path) else {}
    for i, q in enumerate(QUERIES):
        if q in store:
            continue
        got = 0
        for page in (1, 2):
            path = ("search/repositories?q=" + urllib.parse.quote(q)
                    + f"&sort=stars&order=desc&per_page=100&page={page}")
            data, err = gh(path)
            if err:
                print(f"[{i}] {q} ERR {err}", file=sys.stderr)
                time.sleep(10)
                continue
            items = data.get("items") or []
            store.setdefault(q, [])
            for r in items:
                store[q].append({
                    "full_name": r["full_name"], "stars": r["stargazers_count"],
                    "forks": r["forks_count"], "size": r["size"],
                    "lang": r.get("language"), "pushed": r.get("pushed_at"),
                    "archived": r.get("archived"), "fork": r.get("fork"),
                    "desc": (r.get("description") or "")[:300],
                    "topics": r.get("topics") or [], "branch": r.get("default_branch"),
                })
                got += 1
            if len(items) < 100:
                break
            time.sleep(1.2)
        print(f"[{i}/{len(QUERIES)}] {q} -> {got}", file=sys.stderr)
        json.dump(store, open(store_path, "w"), ensure_ascii=False)
        time.sleep(1.2)

    # 合并进 candidates.json
    cp = os.path.join(BASE, "candidates.json")
    cand = json.load(open(cp))
    agg = {r["full_name"]: r for r in cand}
    new = 0
    for q, items in store.items():
        for r in items:
            fn = r["full_name"]
            if fn in agg:
                if q not in agg[fn]["q"]:
                    agg[fn]["q"].append(q)
            else:
                d = dict(r); d["q"] = [q]; agg[fn] = d; new += 1
    json.dump(list(agg.values()), open(cp, "w"), ensure_ascii=False)
    print(f"新增候选 {new}，合计 {len(agg)}", file=sys.stderr)


if __name__ == "__main__":
    main()
