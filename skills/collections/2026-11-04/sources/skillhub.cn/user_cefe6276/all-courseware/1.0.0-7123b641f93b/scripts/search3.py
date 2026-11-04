#!/usr/bin/env python3
"""第三轮补充检索：补齐医学各科、农林、艺术、党建时政、学前教育、劳动教育等长尾方向。"""
import json, os, subprocess, sys, time, urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
QUERIES = [
    '"妇产科" 课件', '"儿科" 课件', '"外科" 课件', '"内科" 课件', '"急诊" 课件',
    '"影像学" 课件', '"口腔" 课件', '"眼科" 课件', '"皮肤" 课件', '"精神病" 课件',
    '"康复" 课件', '"预防医学" 课件', '"流行病学" 课件', '"卫生统计" 课件',
    '"农学" 课件', '"作物" 课件', '"园艺" 课件', '"畜牧" 课件', '"兽医" 课件',
    '"林学" 课件', '"植物保护" 课件', '"食品科学" 课件', '"营养" 课件',
    '"艺术设计" 课件', '"平面设计" 课件', '"工业设计" 课件', '"色彩构成" 课件',
    '"素描" 课件', '"书法" 课件', '"音乐欣赏" 课件', '"声乐" 课件', '"舞蹈" 课件',
    '"体育" ppt', '"运动生理" 课件', '"篮球" 教案',
    '"形势与政策" 课件', '"习近平新时代中国特色社会主义思想" 课件', '"二十大" 课件',
    '"四史" 课件', '"红色" 党课', '"共青团" 课件', '"少先队" 课件',
    '"幼儿园" 课件', '"学前" 课件', '"五大领域" 课件', '"绘本" 课件',
    '"劳动教育" 课件', '"研学" 课件', '"生涯规划" 课件',
    '"银行" 培训 课件', '"保险" 培训 课件', '"证券" 培训 ppt', '"安全生产" 培训 课件',
    '"消防" 培训 课件', '"急救" 培训 课件',
    '"班主任" 培训 课件', '"教师招聘" 课件', '"特岗" 课件', '"教师资格" 课件',
    '"MOOC" slides', '"open courseware" ppt', '"lecture" "pptx" in:name',
    '"slides" "week" pptx', '"教学课件" in:name', '"课件" in:path',
    '"高等职业教育" 课件', '"实训" 课件', '"说课稿"', '"试卷讲评" 课件',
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
    store_path = os.path.join(BASE, "repos3.json")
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
                time.sleep(8)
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
            time.sleep(1.1)
        print(f"[{i}/{len(QUERIES)}] {q} -> {got}", file=sys.stderr)
        json.dump(store, open(store_path, "w"), ensure_ascii=False)
        time.sleep(1.1)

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
