# -*- coding: utf-8 -*-
"""invoice_ingest.py — 发票多源导入归一（OFD / 电子发票XML / PDF文本层 / CSV / JSON → invoices.json IR）
零第三方依赖，纯 Python 标准库。全程本地处理，发票数据不外传。

用法：
  python invoice_ingest.py <文件或目录>... -o invoices.json [--reimburser 张三] [--category 差旅]
"""
import argparse
import csv
import io
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

FIELDS = [
    "file", "format", "invoice_type", "invoice_no", "invoice_code", "date",
    "buyer_name", "buyer_tax_id", "seller_name", "seller_tax_id",
    "amount", "tax", "total", "total_cn", "items", "reimburser", "category",
]

# ---------------- 通用工具 ----------------

def _num(s):
    if s is None:
        return None
    s = str(s).replace(",", "").replace("￥", "").replace("¥", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    return round(float(m.group(0)), 2) if m else None


def _norm_date(s):
    if not s:
        return ""
    s = str(s).strip()
    m = re.search(r"(\d{4})[年\-/.](\d{1,2})[月\-/.](\d{1,2})", s)
    if m:
        return "%04d-%02d-%02d" % (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"(\d{4})(\d{2})(\d{2})", s)
    if m:
        return "%s-%s-%s" % (m.group(1), m.group(2), m.group(3))
    return s


def _blank():
    r = {k: None for k in FIELDS}
    r["items"] = []
    return r


def _localname(tag):
    return tag.rsplit("}", 1)[-1].lower()


# ---------------- OFD 解析 ----------------
# OFD = zip 容器。税务电子发票 OFD 通常带 Doc_0/Attachs/original_invoice.xml（结构化字段），
# 否则从页面 Content.xml 的 TextCode 提取全文再走正则。

OFD_TAGMAP = {
    "invoiceno": "invoice_no", "invoicenumber": "invoice_no", "fphm": "invoice_no",
    "invoicecode": "invoice_code", "fpdm": "invoice_code",
    "issuedate": "date", "issuetime": "date", "kprq": "date",
    "buyername": "buyer_name", "gmfmc": "buyer_name",
    "buyertaxid": "buyer_tax_id", "buyertaxno": "buyer_tax_id", "gmfsbh": "buyer_tax_id",
    "sellername": "seller_name", "xsfmc": "seller_name",
    "sellertaxid": "seller_tax_id", "sellertaxno": "seller_tax_id", "xsfsbh": "seller_tax_id",
    "taxexclusiveamount": "amount", "hjje": "amount",
    "taxtotal": "tax", "taxamount": "tax", "hjse": "tax",
    "taxinclusiveamount": "total", "jshj": "total",
    "invoicetype": "invoice_type", "fplx": "invoice_type",
    "taxinclusiveamountcn": "total_cn", "jshjdx": "total_cn",
}


def parse_structured_xml(data, rec):
    """解析税务电子发票结构化 XML（OFD 附件或独立 .xml），按本地名匹配字段。"""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return False
    hit = 0
    for el in root.iter():
        ln = _localname(el.tag)
        key = OFD_TAGMAP.get(ln)
        txt = (el.text or "").strip()
        if key and txt:
            if key in ("amount", "tax", "total"):
                rec[key] = _num(txt)
            elif key == "date":
                rec[key] = _norm_date(txt)
            else:
                rec[key] = txt
            hit += 1
        if ln in ("goodsinfo", "item", "invoicegoodsinfo") and len(el):
            item = {}
            for c in el.iter():
                cl = _localname(c.tag)
                ct = (c.text or "").strip()
                if not ct:
                    continue
                if cl in ("item", "goodsname", "name", "xmmc"):
                    item["name"] = ct
                elif cl in ("amount", "je"):
                    item["amount"] = _num(ct)
                elif cl in ("taxrate", "slv", "sl"):
                    item["tax_rate"] = ct
            if item.get("name"):
                rec["items"].append(item)
    return hit >= 3


def ofd_all_text(zf):
    texts = []
    for name in zf.namelist():
        if name.lower().endswith(".xml") and "/pages/" in name.lower().replace("\\", "/"):
            try:
                root = ET.fromstring(zf.read(name))
            except ET.ParseError:
                continue
            for el in root.iter():
                if _localname(el.tag) == "textcode" and el.text:
                    texts.append(el.text.strip())
    return "\n".join(texts)


def parse_ofd(path):
    rec = _blank()
    rec["file"] = os.path.basename(path)
    rec["format"] = "ofd"
    with zipfile.ZipFile(path) as zf:
        # 1) 结构化附件优先
        for name in zf.namelist():
            low = name.lower()
            if low.endswith(".xml") and ("attach" in low or "original_invoice" in low):
                if parse_structured_xml(zf.read(name), rec):
                    return rec
        # 2) 版面文字回退
        text = ofd_all_text(zf)
        extract_from_text(text, rec)
    return rec


# ---------------- PDF 解析（复用 _pdftext 底座） ----------------

def parse_pdf_invoice(path):
    rec = _blank()
    rec["file"] = os.path.basename(path)
    rec["format"] = "pdf"
    try:
        import tempfile
        import _pdftext
        with tempfile.TemporaryDirectory() as td:
            ir, _errs = _pdftext.parse_pdf(path, td, "inv")
        if not ir:
            rec["error"] = "PDF 解析失败"
            return rec
        lines = []
        for pb in ir.get("page_blocks", []):
            for b in pb.get("blocks", []):
                t = b.get("text") if isinstance(b, dict) else str(b)
                if t:
                    lines.append(t)
        extract_from_text("\n".join(lines), rec)
    except Exception as e:  # noqa: BLE001
        rec["error"] = "PDF 解析异常: %s" % e
    return rec


# ---------------- 文本正则抽取（OFD版面/PDF共用） ----------------

def extract_from_text(text, rec):
    text = re.sub(r"[ \t]+", "", text or "")

    def grab(pat, flags=0):
        m = re.search(pat, text, flags)
        return m.group(1).strip() if m else None

    rec["invoice_no"] = rec["invoice_no"] or grab(r"发票号码[:：]?(\d{8,20})")
    rec["invoice_code"] = rec["invoice_code"] or grab(r"发票代码[:：]?(\d{10,12})")
    rec["date"] = rec["date"] or _norm_date(grab(r"开票日期[:：]?(\d{4}[年\-/.]\d{1,2}[月\-/.]\d{1,2}日?)"))
    rec["total"] = rec["total"] if rec["total"] is not None else _num(grab(r"[（(]小写[)）][:：]?[¥￥]?([\d,]+\.?\d*)"))
    rec["total_cn"] = rec["total_cn"] or grab(r"[（(]大写[)）][:：]?([零壹贰叁肆伍陆柒捌玖拾佰仟万亿元角分整圆]+)")
    if rec["amount"] is None:
        m = re.search(r"合计[¥￥]?([\d,]+\.?\d*)[¥￥]?([\d,]+\.?\d*)", text)
        if m:
            rec["amount"], rec["tax"] = _num(m.group(1)), _num(m.group(2))
    # 名称/税号：购买方在前、销售方在后
    names = re.findall(r"名称[:：]([^\n税统]{2,40})", text)
    ids = re.findall(r"(?:纳税人识别号|统一社会信用代码/纳税人识别号|统一社会信用代码)[:：]?([0-9A-Z]{15,20})", text)
    if names:
        rec["buyer_name"] = rec["buyer_name"] or names[0]
        if len(names) > 1:
            rec["seller_name"] = rec["seller_name"] or names[-1]
    if ids:
        rec["buyer_tax_id"] = rec["buyer_tax_id"] or ids[0]
        if len(ids) > 1:
            rec["seller_tax_id"] = rec["seller_tax_id"] or ids[-1]
    if not rec["invoice_type"]:
        for t in ("增值税专用发票", "增值税普通发票", "电子发票（增值税专用发票）", "电子发票（普通发票）", "全电发票"):
            if t.replace("（", "").replace("）", "") in text.replace("（", "").replace("）", ""):
                rec["invoice_type"] = t
                break
    return rec


# ---------------- CSV / JSON ----------------

CSV_ALIAS = {
    "发票号码": "invoice_no", "号码": "invoice_no", "invoice_no": "invoice_no",
    "发票代码": "invoice_code", "invoice_code": "invoice_code",
    "开票日期": "date", "日期": "date", "date": "date",
    "购买方": "buyer_name", "购方名称": "buyer_name", "buyer": "buyer_name", "buyer_name": "buyer_name",
    "购方税号": "buyer_tax_id", "buyer_tax_id": "buyer_tax_id",
    "销售方": "seller_name", "销方名称": "seller_name", "seller": "seller_name", "seller_name": "seller_name",
    "销方税号": "seller_tax_id", "seller_tax_id": "seller_tax_id",
    "金额": "amount", "不含税金额": "amount", "amount": "amount",
    "税额": "tax", "tax": "tax",
    "价税合计": "total", "合计": "total", "total": "total",
    "发票类型": "invoice_type", "类型": "invoice_type", "invoice_type": "invoice_type",
    "报销人": "reimburser", "reimburser": "reimburser",
    "费用类别": "category", "类别": "category", "category": "category",
}


def parse_csv(path):
    out = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            rec = _blank()
            rec["file"] = os.path.basename(path)
            rec["format"] = "csv"
            for k, v in row.items():
                key = CSV_ALIAS.get((k or "").strip())
                if not key or v in (None, ""):
                    continue
                if key in ("amount", "tax", "total"):
                    rec[key] = _num(v)
                elif key == "date":
                    rec[key] = _norm_date(v)
                else:
                    rec[key] = str(v).strip()
            out.append(rec)
    return out


def parse_json_file(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    arr = data.get("invoices") if isinstance(data, dict) else data
    if not isinstance(arr, list):
        arr = [data]
    out = []
    for it in arr:
        rec = _blank()
        rec["file"] = os.path.basename(path)
        rec["format"] = "json"
        for k, v in (it or {}).items():
            key = CSV_ALIAS.get(str(k).strip(), k if k in FIELDS else None)
            if key in FIELDS and v not in (None, ""):
                if key in ("amount", "tax", "total"):
                    rec[key] = _num(v)
                elif key == "date":
                    rec[key] = _norm_date(v)
                elif key == "items" and isinstance(v, list):
                    rec["items"] = v
                else:
                    rec[key] = v
        out.append(rec)
    return out


# ---------------- 主流程 ----------------

def collect_files(paths):
    exts = (".ofd", ".xml", ".pdf", ".csv", ".json")
    files = []
    for p in paths:
        if os.path.isdir(p):
            for base, _dirs, names in os.walk(p):
                for n in sorted(names):
                    if n.lower().endswith(exts) and not n.startswith("_"):
                        files.append(os.path.join(base, n))
        elif os.path.isfile(p):
            files.append(p)
    return files


def main():
    ap = argparse.ArgumentParser(description="发票多源导入归一")
    ap.add_argument("inputs", nargs="+", help="发票文件或目录（.ofd/.xml/.pdf/.csv/.json）")
    ap.add_argument("-o", "--out", default="invoices.json")
    ap.add_argument("--reimburser", default=None, help="统一填充报销人")
    ap.add_argument("--category", default=None, help="统一填充费用类别")
    args = ap.parse_args()

    invoices, errors = [], []
    for fp in collect_files(args.inputs):
        low = fp.lower()
        try:
            if low.endswith(".ofd"):
                invoices.append(parse_ofd(fp))
            elif low.endswith(".xml"):
                rec = _blank()
                rec["file"] = os.path.basename(fp)
                rec["format"] = "xml"
                with open(fp, "rb") as f:
                    ok = parse_structured_xml(f.read(), rec)
                if not ok:
                    rec["error"] = "XML 非电子发票数据文件或字段不足"
                invoices.append(rec)
            elif low.endswith(".pdf"):
                invoices.append(parse_pdf_invoice(fp))
            elif low.endswith(".csv"):
                invoices.extend(parse_csv(fp))
            elif low.endswith(".json"):
                invoices.extend(parse_json_file(fp))
        except Exception as e:  # noqa: BLE001
            errors.append("%s: %s" % (os.path.basename(fp), e))

    for rec in invoices:
        if args.reimburser and not rec.get("reimburser"):
            rec["reimburser"] = args.reimburser
        if args.category and not rec.get("category"):
            rec["category"] = args.category
        # 勾稽补全：两者已知推第三者
        a, t, s = rec.get("amount"), rec.get("tax"), rec.get("total")
        if s is None and a is not None and t is not None:
            rec["total"] = round(a + t, 2)
        elif a is None and s is not None and t is not None:
            rec["amount"] = round(s - t, 2)

    ir = {"count": len(invoices), "invoices": invoices, "errors": errors}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(ir, f, ensure_ascii=False, indent=2)
    ok = sum(1 for r in invoices if r.get("invoice_no"))
    print("[ingest] 文件解析完成：共 %d 张（含发票号码 %d 张），错误 %d 条 → %s"
          % (len(invoices), ok, len(errors), args.out))
    for e in errors:
        print("  [warn]", e)


if __name__ == "__main__":
    main()
