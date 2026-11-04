#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成演示 PDF（用于本地验证 pdf_ingest/pdf_extract/pdf_report）。
包含：拉丁文标题+段落、三列表格、中文(Type0/Identity-H+ToUnicode)、内嵌 RGB 图片。
输出：<out>/demo.pdf
"""
import sys
import os
import zlib


def flate(s):
    return zlib.compress(s.encode("latin1") if isinstance(s, str) else s, 9)


# 页面内容（FlateDecode 压缩）
PAGE1 = flate(
    "BT /F1 24 Tf 1 0 0 1 50 750 Tm (Aladin PDF Forge Demo) Tj ET\n"
    "BT /F1 12 Tf 1 0 0 1 50 710 Tm (This document is generated to verify text and table extraction.) Tj ET\n"
    # 三列表格：Name / Age / Role
    "BT /F1 12 Tf 1 0 0 1 50 600 Tm (Name) Tj ET\n"
    "BT /F1 12 Tf 1 0 0 1 250 600 Tm (Age) Tj ET\n"
    "BT /F1 12 Tf 1 0 0 1 400 600 Tm (Role) Tj ET\n"
    "BT /F1 12 Tf 1 0 0 1 50 580 Tm (Alice) Tj ET\n"
    "BT /F1 12 Tf 1 0 0 1 250 580 Tm (30) Tj ET\n"
    "BT /F1 12 Tf 1 0 0 1 400 580 Tm (Admin) Tj ET\n"
    "BT /F1 12 Tf 1 0 0 1 50 560 Tm (Bob) Tj ET\n"
    "BT /F1 12 Tf 1 0 0 1 250 560 Tm (25) Tj ET\n"
    "BT /F1 12 Tf 1 0 0 1 400 560 Tm (User) Tj ET\n"
)

PAGE2 = flate(
    "BT /F2 22 Tf 1 0 0 1 50 720 Tm <0001 0002> Tj ET\n"          # 你好
    "BT /F2 20 Tf 1 0 0 1 50 680 Tm <0003 0004 0005 0006> Tj ET\n"  # 世界欢迎
    "BT /F2 14 Tf 1 0 0 1 50 640 Tm <0007 0008 0009> Tj ET\n"     # 阿拉丁 (假 CID 映射)
)

PAGE3 = flate(
    "BT /F1 12 Tf 1 0 0 1 50 720 Tm (Embedded RGB image below) Tj ET\n"
    "q 120 0 0 120 50 560 cm /Img1 Do Q\n"
)

# 中文 CMap（Identity-H → Unicode）
CMAP = (
    "/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
    "/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> def\n"
    "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
    "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
    "9 beginbfchar\n"
    "<0001> <4F60>\n<0002> <597D>\n<0003> <4E16>\n<0004> <754C>\n"
    "<0005> <6B22>\n<0006> <8FCE>\n<0007> <963F>\n<0008> <62C9>\n<0009> <4E01>\n"
    "endbfchar\nendcmap\nCMapName currentdict /CMap defineresource pop\nend end\n"
)

# 32x32 RGB 渐变图
W = H = 32
raw = bytearray()
for y in range(H):
    for x in range(W):
        raw += bytes([(x * 8) & 0xFF, (y * 8) & 0xFF, ((x + y) * 4) & 0xFF])
IMG = zlib.compress(bytes(raw), 9)


def obj(num, body):
    # body 为 str（PDF 对象声明），整体按 latin1 写成字节
    return ("%d 0 obj\n%s\nendobj\n" % (num, body)).encode("latin1")


def stream_obj(num, body_bytes):
    header = ("%d 0 obj\n<< /Length %d >>\nstream\n" % (num, len(body_bytes))).encode("latin1")
    return header + body_bytes + b"\nendstream\nendobj\n"


def fstream_obj(num, body_bytes):
    """Flate 压缩的内容流对象——必须声明 /Filter /FlateDecode，否则解析器不会解压。

    注意：body_bytes 是已压缩的字节，必须用字节拼接，绝不能用 %s 格式化
    （%s 对 bytes 会输出 repr -> b'...'，导致写到 PDF 里的是字面文本而非原始压缩流）。
    """
    header = ("%d 0 obj\n<< /Length %d /Filter /FlateDecode >>\nstream\n"
              % (num, len(body_bytes))).encode("latin1")
    return header + body_bytes + b"\nendstream\nendobj\n"


def build():
    objects = {}
    objects[1] = obj(1, "<< /Type /Catalog /Pages 2 0 R >>")
    objects[2] = obj(2, "<< /Type /Pages /Kids [3 0 R 4 0 R 5 0 R] /Count 3 >>")
    objects[3] = obj(3, "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] "
                        "/Resources << /Font << /F1 6 0 R >> >> /Contents 7 0 R >>")
    objects[4] = obj(4, "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] "
                        "/Resources << /Font << /F2 9 0 R >> >> /Contents 8 0 R >>")
    objects[5] = obj(5, "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] "
                        "/Resources << /Font << /F1 6 0 R >> /XObject << /Img1 12 0 R >> >> "
                        "/Contents 10 0 R >>")
    objects[6] = obj(6, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    objects[7] = fstream_obj(7, PAGE1)
    objects[8] = fstream_obj(8, PAGE2)
    objects[9] = obj(9, "<< /Type /Font /Subtype /Type0 /BaseFont /Adobe-Identity "
                        "/Encoding /Identity-H /DescendantFonts [11 0 R] /ToUnicode 13 0 R >>")
    objects[10] = fstream_obj(10, PAGE3)
    objects[11] = obj(11, "<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Adobe-Identity "
                         "/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
                         "/FontDescriptor 14 0 R >>")
    objects[12] = (b"%d 0 obj\n<< /Type /XObject /Subtype /Image /Width %d /Height %d "
                   b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length %d /Filter /FlateDecode >>\n"
                   b"stream\n" % (12, W, H, len(IMG))) + IMG + b"\nendstream\nendobj\n"
    objects[13] = stream_obj(13, CMAP.encode("latin1"))
    objects[14] = obj(14, "<< /Type /FontDescriptor /FontName /Adobe-Identity /Flags 4 "
                         "/FontBBox [0 0 1000 1000] /ItalicAngle 0 /Ascent 1000 /Descent -200 "
                         "/CapHeight 1000 /StemV 80 >>")

    # 组装 + 记录偏移（objects 现已统一为 bytes）
    out = b"%PDF-1.7\n"
    offsets = {}
    for i in range(1, 15):
        offsets[i] = len(out)
        out += objects[i]
    xref_pos = len(out)
    n = 15
    xref = b"xref\n0 %d\n" % n
    xref += b"0000000000 65535 f \n"
    for i in range(1, n):
        xref += ("%010d 00000 n \n" % offsets[i]).encode("latin1")
    out += xref
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (n, xref_pos)).encode("latin1")
    return out


if __name__ == "__main__":
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out_dir, exist_ok=True)
    data = build()
    path = os.path.join(out_dir, "demo.pdf")
    with open(path, "wb") as f:
        f.write(data)
    print("✅ 已生成 %s (%d bytes)" % (path, len(data)))
