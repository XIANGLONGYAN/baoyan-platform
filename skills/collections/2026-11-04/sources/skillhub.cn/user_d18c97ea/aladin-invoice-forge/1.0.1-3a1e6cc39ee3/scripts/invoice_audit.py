# -*- coding: utf-8 -*-
"""invoice_audit.py — 发票审计：重复报销 / 合规校验 / 异常预警 / 台账汇总
输入：invoice_ingest.py 产出的 invoices.json
输出：audit.json（问题清单 + 台账透视）+ ledger.csv（报销台账）

用法：python invoice_audit.py -i invoices.json -o audit.json [--require-buyer 某公司] [--big 5000] [--period 2026-07]
"""
import argparse
import csv
import json
import re
import sys

TAX_RATES = {"0%", "1%", "3%", "5%", "6%", "9%", "10%", "11%", "13%", "16%", "17%", "免税"}
DUP_FIELDS = ["invoice_no", "invoice_code", "date", "seller_name", "total"]


def is_unified(s):
    return bool(re.fullmatch(r"[0-9A-HJ-NPQRTUWXY]{2}\d{6}[0-9A-HJ-NPQRTUWXY]{10}", s or ""))


def parse_rate(s):
    if not s:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", str(s))
    return m.group(1) + "%" if m else None


def main():
    ap = argparse.ArgumentParser(description="发票审计")
    ap.add_argument("-i", "--in", dest="inp", required=True)
    ap.add_argument("-o", "--out", default="audit.json")
    ap.add_argument("--ledger", default="ledger.csv")
    ap.add_argument("--require-buyer", default=None, help="要求抬头（购方名称）包含的关键字，用于合规校验")
    ap.add_argument("--big", type=float, default=5000.0, help="大额预警阈值（元）")
    ap.add_argument("--period", default=None, help="报销所属期间（YYYY-MM），仅作台账分组标记")
    args = ap.parse_args()

    with open(args.inp, "r", encoding="utf-8") as f:
        ir = json.load(f)
    invs = ir.get("invoices", [])

    issues = []  # {invoice_no,file,level,rule,detail}

    def add(rec, level, rule, detail):
        issues.append({
            "invoice_no": rec.get("invoice_no") or "(无号码)",
            "file": rec.get("file"), "level": level,
            "rule": rule, "detail": detail,
        })

    # 1) 重复报销（发票号码唯一键）
    seen = {}
    for rec in invs:
        no = rec.get("invoice_no")
        if not no:
            continue
        if no in seen:
            add(rec, "high", "DUP_EXACT", "与 %s 发票号码完全相同，疑似重复报销" % seen[no])
        else:
            seen[no] = rec.get("file")

    # 2) 同销售方+同金额+同日（且号码不同）疑似拆票重复；同号已由 DUP_EXACT 覆盖，不重复计
    sig = {}
    for rec in invs:
        key = (rec.get("seller_name"), rec.get("total"), rec.get("date"))
        if not key[0] or rec.get("total") is None:
            continue
        if key in sig:
            prev_file, prev_no = sig[key]
            if rec.get("invoice_no") and rec.get("invoice_no") == prev_no:
                continue  # 完全同号 → 已按 DUP_EXACT 处理
            add(rec, "medium", "DUP_SUSPECT",
                "与 %s 同销售方/同金额/同开票日但号码不同，疑似拆票重复" % prev_file)
        else:
            sig[key] = (rec.get("file"), rec.get("invoice_no"))

    def rate_of(rec):
        for it in rec.get("items", []) or []:
            r = parse_rate(it.get("tax_rate"))
            if r:
                return r
        return None

    for rec in invs:
        # 3) 必填字段缺失
        for fld in ("invoice_no", "date", "seller_name", "total"):
            if not rec.get(fld):
                add(rec, "high", "MISSING", "缺少关键字段：%s" % fld)
        # 4) 税号合规
        for fld in ("buyer_tax_id", "seller_tax_id"):
            v = rec.get(fld)
            if v and not is_unified(v) and not re.fullmatch(r"\d{15}", v or ""):
                add(rec, "medium", "TAXID_FMT", "%s=%s 不是合法统一社会信用代码/旧税号" % (fld, v))
        # 5) 抬头要求
        if args.require_buyer and rec.get("buyer_name") and args.require_buyer not in rec["buyer_name"]:
            add(rec, "medium", "BUYER_MISMATCH", "购方抬头(%s)不含要求关键字(%s)"
                % (rec["buyer_name"], args.require_buyer))
        # 6) 金额勾稽（价税合计≈不含税+税额）
        a, t, s = rec.get("amount"), rec.get("tax"), rec.get("total")
        if None not in (a, t, s):
            if abs(round(a + t, 2) - s) > 0.05:
                add(rec, "high", "AMOUNT_BALANCE", "金额勾稽不符：不含税%s+税额%s≠价税合计%s"
                    % (a, t, s))
        # 7) 税率合法
        r = rate_of(rec)
        if r and r not in TAX_RATES:
            add(rec, "low", "TAXRATE_INVALID", "税率 %s 不在常见档位(0/1/3/5/6/9/13...)" % r)
        # 8) 未来日期
        d = rec.get("date") or ""
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) and d > "2099-12-31":
            add(rec, "medium", "DATE_FUTURE", "开票日期异常：%s" % d)
        # 9) 大额预警
        if rec.get("total") is not None and rec["total"] >= args.big:
            add(rec, "low", "BIG_AMOUNT", "金额 %s 元≥大额阈值 %s 元，请重点复核"
                % (rec["total"], args.big))

    # 连号预警（同销售方、号码连续）
    by_seller = {}
    for rec in invs:
        if rec.get("seller_name") and rec.get("invoice_no"):
            by_seller.setdefault(rec["seller_name"], []).append(rec)
    for seller, recs in by_seller.items():
        nums = sorted([r for r in recs if r["invoice_no"].isdigit()], key=lambda x: int(x["invoice_no"]))
        for i in range(1, len(nums)):
            if int(nums[i]["invoice_no"]) - int(nums[i - 1]["invoice_no"]) == 1:
                add(nums[i], "low", "CONSECUTIVE", "与同销售方 %s 发票号码连续，留意连号开票"
                    % nums[i - 1]["invoice_no"])

    # 台账透视
    def ym(d):
        return (d or "")[:7]
    by_month, by_seller_sum, by_cat = {}, {}, {}
    for rec in invs:
        s = rec.get("total") or 0
        by_month[ym(rec.get("date"))] = round(by_month.get(ym(rec.get("date")), 0) + s, 2)
        by_seller_sum[rec.get("seller_name") or "(未知)"] = round(
            by_seller_sum.get(rec.get("seller_name") or "(未知)", 0) + s, 2)
        cat = rec.get("category") or "未分类"
        by_cat[cat] = round(by_cat.get(cat, 0) + s, 2)

    audit = {
        "invoice_count": len(invs),
        "issue_count": len(issues),
        "issues_by_level": {
            "high": sum(1 for x in issues if x["level"] == "high"),
            "medium": sum(1 for x in issues if x["level"] == "medium"),
            "low": sum(1 for x in issues if x["level"] == "low"),
        },
        "issues": issues,
        "ledger_summary": {
            "by_month": by_month, "by_seller": by_seller_sum, "by_category": by_cat,
        },
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)

    # 台账 CSV
    cols = ["file", "format", "invoice_type", "invoice_no", "date", "buyer_name",
            "seller_name", "amount", "tax", "total", "reimburser", "category"]
    with open(args.ledger, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols + ["period"])
        for rec in invs:
            w.writerow([(rec.get(c) or "") for c in cols] + [args.period or ym(rec.get("date"))])

    print("[audit] 审计完成：%d 张发票，发现问题 %d（高%d/中%d/低%d）→ %s"
          % (len(invs), len(issues), audit["issues_by_level"]["high"],
             audit["issues_by_level"]["medium"], audit["issues_by_level"]["low"], args.out))


if __name__ == "__main__":
    main()
