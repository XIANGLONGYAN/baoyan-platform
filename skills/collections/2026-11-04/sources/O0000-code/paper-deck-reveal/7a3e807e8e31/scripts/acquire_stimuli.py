# -*- coding: utf-8 -*-
"""
acquire_stimuli.py — 当论文/OSF 没有公开实验材料、或刺激受版权限制（如 IAPS）时，
按刺激的**语义类别**取「代表性真实照片」给交互组件用（绝不伪造成原始刺激）。

WHY 这一步存在：
  实验流程交互（faithful 被试程序）的体验核心是"看到刺激"。只放一段文字描述，体验感很差。
  但很多标准化图库（IAPS / NAPS / GAPED…）受版权与使用限制、不可公开重分发，论文也常只放原始数据。
  → 折中：用**免费许可（CC/公共领域）的同类别代表性照片**，honest 标注"代表性图片·非原刺激"。

默认源 = **Openverse**（聚合 Flickr/Wikimedia 等的 CC/PD 真实照片，免 key，实测可用、质量够）。
  其它源见 references/interactive_components.md 的「刺激材料获取」决策树：
    ① 用户提供 → 用之  ② OSF/补充材料/预注册 有完整刺激 → 用之（最忠实）
    ③ 无 / 受版权 → 本脚本取代表性免费图（默认）  ④ 特定器材/装置图 → FireCrawl 爬
    ⑤ 需抽象/绝对安全/无许可顾虑的示意 → 图像生成（nanobanana / Codex image）

★ 纪律（务必）：
  - 内容安全：负性/厌恶类别用**温和**代表（蛇/蜘蛛/风暴，非血腥暴力），尤其发展样本的负性本就是温和版。
  - **不是取第一个结果就用**——下载候选池，人工看 contact sheet 挑**清晰/平实/无水印/非艺术化**的；
    第一个命中常是艺术化/模糊/带水印的（实测教训）。
  - CC 需**署名**：本脚本输出 _manifest.json（license + 作者 + 来源 URL），落进 deck 旁的署名文件。
  - HTML 里一律 honest 标注「代表性图片 · 非原刺激（受版权限制）」，绝不冒充原始材料。

用法：
  python3 acquire_stimuli.py --out ./stim_candidates \\
      --cat "negative:snake,spider" --cat "positive:puppy,fresh fruit" --cat "neutral:coffee mug,wooden chair" \\
      --n 4
  → 下到 ./stim_candidates/<cat>_NN.jpg + _manifest.json + _contact.png
  然后：Read 看 _contact.png → 挑每类最干净的一张 → 复制进 deck 的 interactive/stim/ →
       在 _stimuli 配置里给每个 arm 加 src 指向它 → 模板的 imgCard 自动 honest 标注。

输入 / 输出 / 退出码：见 --help。无网络/被挡时优雅报错（不静默假装成功）。
"""
import argparse, json, os, ssl, sys, urllib.request, urllib.parse

UA = "Mozilla/5.0 (academic-presentation representative-image acquisition)"
# TLS 校验保持开启（默认上下文）：本脚本按搜索结果去**任意第三方图床**取图，
# 关掉校验等于让任何中间人替换刺激图片——对"刺激材料真实性"是致命的。
# macOS 上若报 CERTIFICATE_VERIFY_FAILED，是 Python 没装根证书，跑一次
# `/Applications/Python 3.x/Install Certificates.command`（或 `pip install certifi`）即可，
# 不要靠关校验绕过。
_CTX = ssl.create_default_context()


def _get(url, timeout=25):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout, context=_CTX)


def openverse(query, n):
    """Return up to n result dicts (url/license/creator/source) from Openverse."""
    api = ("https://api.openverse.org/v1/images/?q=%s&page_size=%d&license_type=all&extension=jpg&mature=false"
           % (urllib.parse.quote(query), max(n, 4)))
    data = json.load(_get(api))
    return [r for r in data.get("results", []) if r.get("url")][:n]


def main():
    ap = argparse.ArgumentParser(description="Acquire representative free-licensed stimulus photos (Openverse).")
    ap.add_argument("--out", required=True, help="output dir for candidates + manifest + contact sheet")
    ap.add_argument("--cat", action="append", required=True,
                    help='category spec "name:query1,query2" (repeatable). e.g. --cat "negative:snake,spider"')
    ap.add_argument("--n", type=int, default=4, help="candidates per query (default 4)")
    ap.add_argument("--no-contact", action="store_true", help="skip building the PIL contact sheet")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    manifest, got = [], 0
    for spec in args.cat:
        if ":" not in spec:
            print("skip bad --cat (need name:query):", spec); continue
        cat, qs = spec.split(":", 1)
        cat = cat.strip(); idx = 0
        for q in [x.strip() for x in qs.split(",") if x.strip()]:
            try:
                results = openverse(q, args.n)
            except Exception as e:
                print("  [%s/%s] API ERR: %s" % (cat, q, e)); continue
            for r in results:
                try:
                    raw = _get(r["url"]).read()
                    if len(raw) < 8000:   # skip thumbnails/broken
                        continue
                    fn = "%s_%02d.jpg" % (cat, idx)
                    with open(os.path.join(args.out, fn), "wb") as f:
                        f.write(raw)
                    manifest.append({"file": fn, "category": cat, "query": q,
                                     "license": r.get("license"), "license_version": r.get("license_version"),
                                     "creator": r.get("creator"), "source": r.get("source"), "url": r.get("url")})
                    idx += 1; got += 1
                    print("  OK %-14s %-12s %s-%s by=%s" % (fn, q, r.get("license"), r.get("license_version", ""), r.get("creator")))
                except Exception:
                    pass
    if not got:
        print("\nNo images acquired (network blocked / API down?). "
              "Fall back to FireCrawl scrape or image generation — see references/interactive_components.md.",
              file=sys.stderr)
        sys.exit(2)

    with open(os.path.join(args.out, "_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    if not args.no_contact:
        try:
            import glob
            from PIL import Image, ImageDraw
            fs = sorted(glob.glob(os.path.join(args.out, "*_*.jpg")))
            cols, tw, gap, lbl = 4, 300, 8, 16
            ims = []
            for fp in fs:
                im = Image.open(fp).convert("RGB"); im = im.resize((tw, int(im.height * tw / im.width)))
                ims.append((os.path.basename(fp)[:-4], im))
            if ims:
                th = max(i.height for _, i in ims); rows = (len(ims) + cols - 1) // cols
                W = cols * tw + (cols + 1) * gap; H = rows * (th + lbl + gap) + gap
                sh = Image.new("RGB", (W, H), "#dddddd"); d = ImageDraw.Draw(sh)
                for i, (nm, im) in enumerate(ims):
                    r, c = divmod(i, cols); x = gap + c * (tw + gap); y = gap + r * (th + lbl + gap)
                    d.rectangle([x, y, x + tw, y + lbl - 2], fill="#222222"); d.text((x + 3, y + 2), nm, fill="#ffffff")
                    sh.paste(im, (x, y + lbl))
                sh.save(os.path.join(args.out, "_contact.png"))
        except Exception as e:
            print("(contact sheet skipped: %s)" % e)

    print("\n%d candidates → %s" % (got, args.out))
    print("NEXT: Read _contact.png → 挑每类最清晰/平实/无水印的一张（别取第一个就用）→ "
          "copy 进 deck 的 interactive/stim/ → 给 _stimuli 各 arm 加 src → 把 _manifest.json 的 license/作者落进署名文件。")


if __name__ == "__main__":
    main()
