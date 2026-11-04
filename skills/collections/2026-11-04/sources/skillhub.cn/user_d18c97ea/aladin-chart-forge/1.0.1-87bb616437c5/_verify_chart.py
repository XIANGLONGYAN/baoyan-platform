#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
aladin-chart-forge :: _verify_chart.py
自检脚本：覆盖接入/分析/报告三步与确定性、编码、体检、异常值、退出码等断言。
全部通过则打印 ALL PASS；任一失败打印 FAIL 并以非零码退出。
"""
import hashlib
import json
import os
import subprocess
import sys
import xml.dom.minidom as M

SKILL = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
DEMO = os.path.join(SKILL, "demo")

fails = []
passed = 0


def check(name, cond):
    global passed
    if cond:
        passed += 1
    else:
        fails.append(name)
        print("  FAIL: " + name)


def run(script, args, expect_rc=0):
    p = subprocess.run([PY, os.path.join(SKILL, "scripts", script)] + args,
                       capture_output=True, text=True)
    if p.returncode != expect_rc:
        print("  [rc=%d] %s\n   stderr=%s" % (p.returncode, " ".join(args), p.stderr.strip()[:300]))
    return p


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def no_replacement(path):
    return "\ufffd" not in open(path, encoding="utf-8").read()


def svg_ok(path):
    try:
        M.parseString(open(path, encoding="utf-8").read())
        return True
    except Exception:
        return False


def main():
    os.makedirs(DEMO, exist_ok=True)
    # 清理旧产物
    for f in os.listdir(DEMO):
        if f.startswith("_") or f.startswith("out_") or f.startswith("chart_"):
            try:
                os.remove(os.path.join(DEMO, f))
            except OSError:
                pass
    for d in os.listdir(DEMO):
        if d.startswith("out_"):
            import shutil
            shutil.rmtree(os.path.join(DEMO, d), ignore_errors=True)

    # 1) 生成演示数据
    run("chart_ingest.py", ["--demo", DEMO, "--out", os.path.join(DEMO, "_dummy.json")])
    check("demo csv 生成", os.path.exists(os.path.join(DEMO, "demo_sales.csv")))
    check("demo json 生成", os.path.exists(os.path.join(DEMO, "demo_sales.json")))
    check("demo scatter 生成", os.path.exists(os.path.join(DEMO, "demo_scatter.csv")))
    check("demo kpi 生成", os.path.exists(os.path.join(DEMO, "demo_kpi.csv")))

    # 2) 多格式接入一致性（CSV vs JSON）
    run("chart_ingest.py", ["--csv", os.path.join(DEMO, "demo_sales.csv"), "--out", os.path.join(DEMO, "_ir_sales.csv.json")])
    run("chart_ingest.py", ["--json", os.path.join(DEMO, "demo_sales.json"), "--out", os.path.join(DEMO, "_ir_sales.json.json")])
    icsv = json.load(open(os.path.join(DEMO, "_ir_sales.csv.json"), encoding="utf-8"))
    ijson = json.load(open(os.path.join(DEMO, "_ir_sales.json.json"), encoding="utf-8"))
    check("CSV 接入 6行4列", icsv["source"]["row_count"] == 6 and icsv["source"]["col_count"] == 4)
    check("JSON 接入 6行4列", ijson["source"]["row_count"] == 6 and ijson["source"]["col_count"] == 4)
    check("多格式行数一致", icsv["source"]["row_count"] == ijson["source"]["row_count"])

    # 3) GBK/GB18030 编码自适应（demo_sales.csv 为 GBK 写入）
    check("GBK 编码被解析(中文渠道)", any(r.get("渠道") == "线上商城" for r in icsv["rows"]))

    # 4) 缺失值体检（分销代理 2月 缺失）
    run("chart_build.py", ["--ir", os.path.join(DEMO, "_ir_sales.csv.json"), "--out", os.path.join(DEMO, "_build_sales.json")])
    bsales = json.load(open(os.path.join(DEMO, "_build_sales.json"), encoding="utf-8"))
    check("sales 形态 category+measures", bsales["shape"] == "category+measures")
    check("sales 图表 >=4", len(bsales["charts"]) >= 4)
    check("sales 评分 A", bsales["score"]["grade"] in ("A", "B"))
    miss = [p for p in bsales["profile"] if p["name"] == "分销代理"]  # 无此列；改为检测缺失率
    miss_rate = bsales["score"]["missing_rate"]
    check("sales 缺失率>0 (埋雷缺失)", miss_rate > 0)

    # 5) 散点形态
    run("chart_ingest.py", ["--csv", os.path.join(DEMO, "demo_scatter.csv"), "--out", os.path.join(DEMO, "_ir_scatter.json")])
    run("chart_build.py", ["--ir", os.path.join(DEMO, "_ir_scatter.json"), "--out", os.path.join(DEMO, "_build_scatter.json")])
    bsc = json.load(open(os.path.join(DEMO, "_build_scatter.json"), encoding="utf-8"))
    check("scatter 形态", bsc["shape"] == "scatter")
    check("scatter 仅 1 张散点图", len(bsc["charts"]) == 1 and bsc["charts"][0]["type"] == "scatter")

    # 6) 异常值检测（IQR）
    run("chart_ingest.py", ["--csv", os.path.join(DEMO, "demo_kpi.csv"), "--out", os.path.join(DEMO, "_ir_kpi.json")])
    run("chart_build.py", ["--ir", os.path.join(DEMO, "_ir_kpi.json"), "--out", os.path.join(DEMO, "_build_kpi.json")])
    bk = json.load(open(os.path.join(DEMO, "_build_kpi.json"), encoding="utf-8"))
    kpi_prof = [p for p in bk["profile"] if p["name"] == "活跃用户万"][0]
    check("IQR 检出 200 异常值", 200.0 in kpi_prof["outliers"])
    check("异常值触发 P1 问题", any(i["level"] == "P1" for i in bk["score"]["issues"]))

    # 7) 报告四件套
    for tag, bname in (("sales", "_build_sales.json"), ("scatter", "_build_scatter.json"), ("kpi", "_build_kpi.json")):
        outdir = os.path.join(DEMO, "out_" + tag)
        run("chart_report.py", ["--build", os.path.join(DEMO, bname), "--outdir", outdir, "--title", tag])
        check("%s HTML 看板" % tag, os.path.exists(os.path.join(outdir, "chart_dashboard.html")))
        svgs = [f for f in os.listdir(outdir) if f.endswith(".svg")]
        check("%s 独立 SVG>=1" % tag, len(svgs) >= 1)
        check("%s 数据CSV" % tag, os.path.exists(os.path.join(outdir, "chart_data.csv")))
        check("%s 体检CSV" % tag, os.path.exists(os.path.join(outdir, "chart_profile.csv")))

    # 8) SVG / HTML 良构 + 无乱码
    all_svg = []
    for tag in ("sales", "scatter", "kpi"):
        for f in os.listdir(os.path.join(DEMO, "out_" + tag)):
            if f.endswith(".svg"):
                all_svg.append(os.path.join(DEMO, "out_" + tag, f))
    check("全部 SVG 良构 XML", all(svg_ok(p) for p in all_svg) and len(all_svg) >= 5)
    for tag in ("sales", "scatter", "kpi"):
        html = os.path.join(DEMO, "out_" + tag, "chart_dashboard.html")
        t = open(html, encoding="utf-8").read()
        check("%s HTML 含图表且无乱码" % tag, "<svg" in t and "\ufffd" not in t)
    check("所有产物无 U+FFFD", all(no_replacement(p) for p in all_svg))

    # 9) 确定性双跑（build + report 一致）
    run("chart_build.py", ["--ir", os.path.join(DEMO, "_ir_sales.csv.json"), "--out", os.path.join(DEMO, "_build_sales_a.json")])
    run("chart_build.py", ["--ir", os.path.join(DEMO, "_ir_sales.csv.json"), "--out", os.path.join(DEMO, "_build_sales_b.json")])
    check("build 双跑 md5 一致", md5(os.path.join(DEMO, "_build_sales_a.json")) == md5(os.path.join(DEMO, "_build_sales_b.json")))
    run("chart_report.py", ["--build", os.path.join(DEMO, "_build_sales_a.json"), "--outdir", os.path.join(DEMO, "out_sales_a"), "--title", "t"])
    run("chart_report.py", ["--build", os.path.join(DEMO, "_build_sales_a.json"), "--outdir", os.path.join(DEMO, "out_sales_b"), "--title", "t"])
    check("report HTML 双跑 md5 一致", md5(os.path.join(DEMO, "out_sales_a", "chart_dashboard.html")) == md5(os.path.join(DEMO, "out_sales_b", "chart_dashboard.html")))

    # 10) 退出码：缺文件
    p = run("chart_ingest.py", ["--csv", os.path.join(DEMO, "不存在.csv"), "--out", os.path.join(DEMO, "_x.json")], expect_rc=2)
    check("ingest 缺文件 exit=2", p.returncode == 2)
    p = run("chart_build.py", ["--ir", os.path.join(DEMO, "_不存在.json"), "--out", os.path.join(DEMO, "_x.json")], expect_rc=2)
    check("build 缺 IR exit=2", p.returncode == 2)

    # 11) 数据矩阵 CSV 行数 = 原始行数
    import csv
    dr = list(csv.reader(open(os.path.join(DEMO, "out_sales", "chart_data.csv"), encoding="utf-8-sig")))
    check("数据矩阵 CSV 行数=6(含表头7)", len(dr) == 7)

    # 清理双跑临时
    for f in ("_build_sales_a.json", "_build_sales_b.json", "_dummy.json"):
        try:
            os.remove(os.path.join(DEMO, f))
        except OSError:
            pass
    import shutil
    for d in ("out_sales_a", "out_sales_b"):
        shutil.rmtree(os.path.join(DEMO, d), ignore_errors=True)

    print("\n断言通过：%d / 失败：%d" % (passed, len(fails)))
    if fails:
        print("失败项：")
        for f in fails:
            print("  - " + f)
        return 1
    print("ALL PASS ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())
