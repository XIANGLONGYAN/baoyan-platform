#!/usr/bin/env python3
"""核验候选仓库：trees API 统计 PPT/PDF 文件数、体积、目录结构，剔除空壳。"""
import json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.dirname(os.path.abspath(__file__))
PPT_EXT = (".ppt", ".pptx", ".pps", ".ppsx", ".pot", ".potx", ".odp", ".key")
DOC_EXT = (".pdf",)
OTHER_EXT = (".doc", ".docx", ".xls", ".xlsx", ".mp4", ".zip", ".rar", ".7z")


def gh_json(path, tries=3):
    for i in range(tries):
        p = subprocess.run(["gh", "api", path], capture_output=True, text=True,
                           env={**os.environ, "HOME": "/home/user"})
        if p.returncode == 0:
            try:
                return json.loads(p.stdout)
            except Exception:
                return None
        err = p.stderr
        if "rate limit" in err.lower() or "403" in err:
            time.sleep(30 * (i + 1))
            continue
        if "404" in err or "empty" in err.lower():
            return None
        time.sleep(3)
    return None


def probe(r):
    fn, br = r["full_name"], r.get("branch") or "main"
    d = gh_json(f"repos/{fn}/git/trees/{br}?recursive=1")
    if d is None:
        d = gh_json(f"repos/{fn}")  # 拿默认分支再试
        if not d:
            return None
        br2 = d.get("default_branch")
        if br2 and br2 != br:
            d = gh_json(f"repos/{fn}/git/trees/{br2}?recursive=1")
        if not d or "tree" not in d:
            return None
    tree = d.get("tree") or []
    if not tree:
        return None
    ppt, pdf, oth, dirs = [], [], [], {}
    total_bytes = 0
    for t in tree:
        if t.get("type") != "blob":
            continue
        p = t["path"]
        low = p.lower()
        sz = t.get("size") or 0
        total_bytes += sz
        if low.endswith(PPT_EXT):
            ppt.append([p, sz])
        elif low.endswith(DOC_EXT):
            pdf.append([p, sz])
        elif low.endswith(OTHER_EXT):
            oth.append([p, sz])
        top = p.split("/")[0] if "/" in p else "."
        dirs[top] = dirs.get(top, 0) + 1
    rec = dict(r)
    rec.update({
        "branch": br,
        "truncated": bool(d.get("truncated")),
        "n_files": sum(1 for t in tree if t.get("type") == "blob"),
        "n_ppt": len(ppt), "n_pdf": len(pdf), "n_other": len(oth),
        "ppt_bytes": sum(x[1] for x in ppt),
        "total_bytes": total_bytes,
        "ppt_paths": ppt[:4000],
        "pdf_paths": pdf[:1500],
        "top_dirs": dict(sorted(dirs.items(), key=lambda kv: -kv[1])[:15]),
    })
    return rec


def main():
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument('--limit', type=int, default=0)
    lim = ap.parse_args().limit
    cand = json.load(open(os.path.join(BASE, "candidates.json")))
    out_path = os.path.join(BASE, "verified.json")
    done = {}
    if os.path.exists(out_path):
        for r in json.load(open(out_path)):
            done[r["full_name"]] = r
    todo = [r for r in cand if r["full_name"] not in done and not r.get("fork")]
    # 体积过小（<200KB 压缩）基本没料；过大的先留
    todo = [r for r in todo if r.get("size", 0) >= 100]
    todo.sort(key=lambda r: -(r.get("stars", 0)))
    if lim:
        todo = todo[:lim]
    print(f"待核验 {len(todo)}（已完成 {len(done)}）", file=sys.stderr)

    results = list(done.values())
    step = 180
    for i in range(0, len(todo), step):
        batch = todo[i:i + step]
        with ThreadPoolExecutor(max_workers=18) as ex:
            for rec in ex.map(probe, batch):
                if rec:
                    results.append(rec)
        json.dump(results, open(out_path, "w"), ensure_ascii=False)
        n_ppt = sum(1 for r in results if r.get("n_ppt", 0) > 0)
        print(f"[{i+len(batch)}/{len(todo)}] 累计 {len(results)}，含PPT仓库 {n_ppt}", file=sys.stderr)

    n_ppt = sum(1 for r in results if r.get("n_ppt", 0) > 0)
    total_ppt = sum(r.get("n_ppt", 0) for r in results)
    print(f"核验完成：{len(results)} 个仓库，其中 {n_ppt} 个含 PPT，PPT 文件共 {total_ppt} 个",
          file=sys.stderr)


if __name__ == "__main__":
    main()
