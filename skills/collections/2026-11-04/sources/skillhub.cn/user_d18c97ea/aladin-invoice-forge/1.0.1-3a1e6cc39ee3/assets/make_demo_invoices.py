# -*- coding: utf-8 -*-
"""make_demo_invoices.py — 生成演示用电子发票样例（OFD×2 + XML×1 + CSV台账×1）
其中故意埋入：1 张重复报销、1 张金额勾稽错误、1 组同额同日疑似拆票，用于演示审计能力。
用法：python make_demo_invoices.py [输出目录，默认 ./demo_invoices]
"""
import csv
import os
import sys
import zipfile

OUT = sys.argv[1] if len(sys.argv) > 1 else "demo_invoices"
os.makedirs(OUT, exist_ok=True)

EINV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<EInvoice>
  <Header><InvoiceType>电子发票（普通发票）</InvoiceType></Header>
  <InvoiceNumber>{no}</InvoiceNumber>
  <IssueDate>{date}</IssueDate>
  <BuyerInformation>
    <BuyerName>{buyer}</BuyerName>
    <BuyerTaxID>{buyer_id}</BuyerTaxID>
  </BuyerInformation>
  <SellerInformation>
    <SellerName>{seller}</SellerName>
    <SellerTaxID>{seller_id}</SellerTaxID>
  </SellerInformation>
  <GoodsInfos>
    <GoodsInfo><GoodsName>{item}</GoodsName><Amount>{amount}</Amount><TaxRate>{rate}</TaxRate></GoodsInfo>
  </GoodsInfos>
  <TaxExclusiveAmount>{amount}</TaxExclusiveAmount>
  <TaxTotal>{tax}</TaxTotal>
  <TaxInclusiveAmount>{total}</TaxInclusiveAmount>
</EInvoice>"""

OFD_XML = """<?xml version="1.0" encoding="UTF-8"?>
<ofd:OFD xmlns:ofd="http://www.ofdspec.org/2016" Version="1.0">
 <ofd:DocBody><ofd:DocRoot>Doc_0/Document.xml</ofd:DocRoot></ofd:DocBody>
</ofd:OFD>"""

DOC_XML = """<?xml version="1.0" encoding="UTF-8"?>
<ofd:Document xmlns:ofd="http://www.ofdspec.org/2016">
 <ofd:Pages><ofd:Page ID="1" BaseLoc="Pages/Page_0/Content.xml"/></ofd:Pages>
</ofd:Document>"""


def make_ofd(path, **kw):
    attach = EINV_XML.format(**kw)
    content = """<?xml version="1.0" encoding="UTF-8"?>
<ofd:Page xmlns:ofd="http://www.ofdspec.org/2016">
 <ofd:Content><ofd:Layer>
  <ofd:TextObject ID="10"><ofd:TextCode>电子发票（普通发票）</ofd:TextCode></ofd:TextObject>
  <ofd:TextObject ID="11"><ofd:TextCode>发票号码：{no}</ofd:TextCode></ofd:TextObject>
  <ofd:TextObject ID="12"><ofd:TextCode>开票日期：{date}</ofd:TextCode></ofd:TextObject>
  <ofd:TextObject ID="13"><ofd:TextCode>价税合计（小写）¥{total}</ofd:TextCode></ofd:TextObject>
 </ofd:Layer></ofd:Content>
</ofd:Page>""".format(**kw)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("OFD.xml", OFD_XML)
        z.writestr("Doc_0/Document.xml", DOC_XML)
        z.writestr("Doc_0/Pages/Page_0/Content.xml", content)
        z.writestr("Doc_0/Attachs/original_invoice.xml", attach)


BUYER = "阿拉丁科技有限公司"
BUYER_ID = "91110108MA01ABCD2X"

# OFD 1：正常
make_ofd(os.path.join(OUT, "inv_24312000000101.ofd"),
         no="24312000000101", date="2026-07-03", buyer=BUYER, buyer_id=BUYER_ID,
         seller="北京云途酒店管理有限公司", seller_id="91110105MA00EFGH5Y",
         item="住宿服务", amount="566.04", rate="6%", tax="33.96", total="600.00")

# OFD 2：金额勾稽错误（566.04+33.96≠650）
make_ofd(os.path.join(OUT, "inv_24312000000188.ofd"),
         no="24312000000188", date="2026-07-10", buyer=BUYER, buyer_id=BUYER_ID,
         seller="北京云途酒店管理有限公司", seller_id="91110105MA00EFGH5Y",
         item="会议服务", amount="566.04", rate="6%", tax="33.96", total="650.00")

# XML：正常（但与 CSV 中一张同销售方/同金额/同日 → 疑似拆票）
with open(os.path.join(OUT, "inv_24312000000205.xml"), "w", encoding="utf-8") as f:
    f.write(EINV_XML.format(
        no="24312000000205", date="2026-07-15", buyer=BUYER, buyer_id=BUYER_ID,
        seller="滴滴出行科技有限公司", seller_id="91120116MA05KLMN8Z",
        item="客运服务费", amount="97.09", rate="3%", tax="2.91", total="100.00"))

# CSV 台账：含 1 张与 OFD1 完全重号（重复报销） + 1 张与 XML 同额同日（拆票疑似）
rows = [
    ["发票号码", "开票日期", "销售方", "购买方", "金额", "税额", "价税合计", "报销人", "费用类别"],
    ["24312000000101", "2026-07-03", "北京云途酒店管理有限公司", BUYER,
     "566.04", "33.96", "600.00", "李四", "差旅住宿"],  # 与 OFD1 重号！
    ["24312000000206", "2026-07-15", "滴滴出行科技有限公司", BUYER,
     "97.09", "2.91", "100.00", "王五", "市内交通"],     # 与 XML 同额同日
    ["24312000000300", "2026-07-18", "京东商城电子商务有限公司", BUYER,
     "5309.73", "690.27", "6000.00", "赵六", "办公设备"],  # 大额
]
with open(os.path.join(OUT, "manual_ledger.csv"), "w", encoding="utf-8-sig", newline="") as f:
    csv.writer(f).writerows(rows)

print("演示发票已生成到 %s/（OFD×2、XML×1、CSV×1，共 6 张，内含重复/勾稽/拆票/大额四类问题）" % OUT)
