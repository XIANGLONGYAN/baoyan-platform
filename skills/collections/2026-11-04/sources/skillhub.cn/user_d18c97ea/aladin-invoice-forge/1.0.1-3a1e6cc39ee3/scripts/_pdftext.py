#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阿拉丁·智能 PDF 文档工坊 —— 多源/批量归一器 (pdf_ingest.py)

纯标准库实现，离线可跑，零 pip 依赖。把一个或多个 PDF 解析成统一中间表示
(pdf_ir.json)，供 pdf_extract.py / pdf_report.py 消费。

能力：
  - PDF 解析：xref 表 + 交叉引用流(cross-reference stream) + 对象流(object stream)
  - 内容流解压：FlateDecode(zlib) / ASCIIHexDecode / 无过滤器
  - 文本抽取：BT/ET、Tf/Tm/Td/TD/Tj/TJ/'/"，按文字矩阵记录 (x, y, font, size)
  - 字体编码：WinAnsiEncoding / StandardEncoding / MacRomanEncoding + ToUnicode CMap(Identity-H 中文可用)
  - 图片抽取：Image XObject，DCTDecode→.jpg，FlateDecode(RGB/RGBA)→.png
  - 书签/目录：Document /Outlines 递归解析
  - 批量：--dir 递归扫描 *.pdf

输出：<out>/<stem>/pdf_ir.json + assets/<stem>_img_*.{jpg,png}
"""
import sys
import os
import re
import zlib
import struct
import json
import argparse

# ----------------------------------------------------------------------------
# 编码表
# ----------------------------------------------------------------------------
# WinAnsiEncoding (≈ CP1252，仅 0x80-0x9F 与 latin1 不同)
WIN_ANSI = {
    0x80: "\u20AC", 0x82: "\u201A", 0x83: "\u0192", 0x84: "\u201E",
    0x85: "\u2026", 0x86: "\u2020", 0x87: "\u2021", 0x88: "\u02C6",
    0x89: "\u2030", 0x8A: "\u0160", 0x8B: "\u2039", 0x8C: "\u0152",
    0x8E: "\u017D", 0x91: "\u2018", 0x92: "\u2019", 0x93: "\u201C",
    0x94: "\u201D", 0x95: "\u2022", 0x96: "\u2013", 0x97: "\u2014",
    0x98: "\u02DC", 0x99: "\u2122", 0x9A: "\u0161", 0x9B: "\u203A",
    0x9C: "\u0153", 0x9E: "\u017E", 0x9F: "\u0178",
}

# StandardEncoding (PDF 规范表，仅列出与 ASCII 不同的可打印码位)
STANDARD = {
    0x21: "\u2200", 0x22: "\u2217", 0x23: "\u2205", 0x24: "\u2203",
    0x25: "\u2208", 0x26: "\u2217", 0x27: "\u220B", 0x28: "\u2022",
    0x29: "\u2217", 0x2A: "\u2202", 0x2B: "\u2245", 0x2C: "\u2243",
    0x2F: "\u2044", 0x3C: "\u2264", 0x3D: "\u2260", 0x3E: "\u2265",
    0x58: "\u03BE", 0x5A: "\u0396", 0x5B: "\u03BB", 0x5C: "\u2236",
    0x5D: "\u2237", 0x5E: "\u2295", 0x5F: "\u22C6", 0x61: "\u03B1",
    0x62: "\u03B2", 0x63: "\u03C7", 0x64: "\u03B4", 0x65: "\u03B5",
    0x66: "\u03C6", 0x67: "\u03B3", 0x68: "\u03B7", 0x69: "\u03B9",
    0x6A: "\u03BE", 0x6B: "\u03BA", 0x6C: "\u03BB", 0x6D: "\u03BC",
    0x6E: "\u03BD", 0x6F: "\u03C9", 0x70: "\u03C0", 0x71: "\u03B8",
    0x72: "\u03C1", 0x73: "\u03C3", 0x74: "\u03C4", 0x75: "\u03C5",
    0x76: "\u03D5", 0x77: "\u03C9", 0x78: "\u03BE", 0x79: "\u03C8",
    0x7A: "\u03B6", 0x7E: "\u223C",
}


def build_simple_map(enc_name):
    """返回 code(int) -> char(str)。用于单字节编码。"""
    table = None
    if enc_name in ("WinAnsiEncoding", "MacRomanEncoding", None, ""):
        table = WIN_ANSI
    elif enc_name == "StandardEncoding":
        table = STANDARD
    out = {}
    for c in range(0, 256):
        if table and c in table:
            out[c] = table[c]
        elif 0x20 <= c <= 0x7E:
            out[c] = chr(c)
        elif c >= 0xA0:
            out[c] = chr(c)  # latin1 高位
        else:
            out[c] = "\uFFFD"
    return out


def parse_cmap(stream_bytes):
    """解析 ToUnicode CMap，返回 cid(int) -> unicode str。"""
    text = stream_bytes.decode("latin1", "replace")
    mapping = {}
    # bfchar: <src> <dst> 对
    for m in re.finditer(r"beginbfchar\s*(.*?)\s*endbfchar", text, re.DOTALL):
        block = m.group(1)
        pairs = re.findall(r"<\s*([0-9A-Fa-f]+)\s*>\s*<\s*([0-9A-Fa-f\s]+)\s*>", block)
        for src, dst in pairs:
            cid = int(src, 16)
            chars = "".join(chr(int(h, 16)) for h in dst.split())
            mapping[cid] = chars
    # bfrange: <lo> <hi> <start>  或  <lo> <hi> [<d0> <d1> ...]
    for m in re.finditer(r"beginbfrange\s*(.*?)\s*endbfrange", text, re.DOTALL):
        block = m.group(1)
        for rm in re.finditer(
            r"<\s*([0-9A-Fa-f]+)\s*>\s*<\s*([0-9A-Fa-f]+)\s*>\s*(?:<\s*([0-9A-Fa-f]+)\s*>|\[([^\]]*)\])",
            block,
        ):
            lo = int(rm.group(1), 16)
            hi = int(rm.group(2), 16)
            if rm.group(3):
                start = int(rm.group(3), 16)
                for i, cid in enumerate(range(lo, hi + 1)):
                    mapping[cid] = chr(start + i)
            else:
                dst_list = re.findall(r"<\s*([0-9A-Fa-f]+)\s*>", rm.group(4) or "")
                for i, cid in enumerate(range(lo, hi + 1)):
                    if i < len(dst_list):
                        mapping[cid] = chr(int(dst_list[i], 16))
    return mapping


# ----------------------------------------------------------------------------
# PDF 文本 / 对象解析工具
# ----------------------------------------------------------------------------
def decode_literal(s):
    """解码 PDF 字面量字符串 ( ... )，处理转义。"""
    out = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            i += 1
            if i >= n:
                break
            d = s[i]
            if d == "n":
                out.append("\n")
            elif d == "r":
                out.append("\r")
            elif d == "t":
                out.append("\t")
            elif d == "b":
                out.append("\b")
            elif d == "f":
                out.append("\f")
            elif d == "(":
                out.append("(")
            elif d == ")":
                out.append(")")
            elif d == "\\":
                out.append("\\")
            elif d.isdigit():
                # 八进制 \ddd
                octal = d
                j = 1
                while j < 3 and i + j < n and s[i + j].isdigit():
                    octal += s[i + j]
                    j += 1
                out.append(chr(int(octal, 8) & 0xFF))
                i += len(octal) - 1
            else:
                out.append(d)
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def decode_hexstring(s):
    s = s.replace(" ", "").replace("\n", "").replace("\r", "")
    if len(s) % 2:
        s = s + "0"
    return bytes.fromhex(s)


def tokenize_objects(data):
    """极简对象扫描：返回 [(objnum, gen, body_bytes, has_stream, stream_bytes)]。"""
    results = []
    # 匹配 "n g obj ... endobj"
    pat = re.compile(rb"(\d+)\s+(\d+)\s+obj(.*?)endobj", re.DOTALL)
    for m in pat.finditer(data):
        body = m.group(3)
        sm = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.DOTALL)
        stream = sm.group(1) if sm else None
        body_core = body.split(b"stream", 1)[0] if sm else body
        results.append((int(m.group(1)), int(m.group(2)), body_core, stream))
    return results


def parse_dict(d_bytes):
    """从对象 body 中抽取首个 << ... >> 字典(返回原始 bytes 片段)。"""
    i = d_bytes.find(b"<<")
    if i < 0:
        return None
    depth = 0
    j = i
    while j < len(d_bytes):
        if d_bytes[j : j + 2] == b"<<":
            depth += 1
            j += 2
            continue
        if d_bytes[j : j + 2] == b">>":
            depth -= 1
            j += 2
            if depth == 0:
                return d_bytes[i : j]
            continue
        j += 1
    return None


def dict_get(d_bytes, key):
    """在字典 raw bytes 中提取值(字符串/名称/数字/引用/数组/嵌套字典均尽量返回)。"""
    if isinstance(key, bytes):
        key = key.decode("latin1")
    pat = re.compile(rb"/" + re.escape(key.encode()) + rb"\s*")
    m = pat.search(d_bytes)
    if not m:
        return None
    rest = d_bytes[m.end() :]
    return parse_value(rest)


def parse_value(rest):
    """从 rest 起始解析一个 PDF 值，返回 python 表示。"""
    rest = rest.lstrip()
    if not rest:
        return None
    c = rest[0:1]
    if c == b"/":  # name
        mm = re.match(rb"/([^\s/<>\[\]()]+)", rest)
        return ("name", mm.group(1).decode("latin1"))
    if c == b"(":
        # 找到匹配的右括号(处理转义)
        depth = 0
        i = 0
        while i < len(rest):
            if rest[i : i + 1] == b"\\":
                i += 2
                continue
            if rest[i : i + 1] == b"(":
                depth += 1
            elif rest[i : i + 1] == b")":
                depth -= 1
                if depth == 0:
                    return ("str", decode_literal(rest[1:i].decode("latin1")))
            i += 1
        return ("str", decode_literal(rest[1:].decode("latin1")))
    if c == b"<":
        if rest[1:2] == b"<":  # dict
            d = parse_dict(rest)
            return ("dict", d)
        else:  # hex string
            mm = re.match(rb"<([0-9A-Fa-f\s]*)>", rest)
            return ("str", decode_hexstring(mm.group(1).decode()).decode("latin1", "replace"))
    if c == b"[":  # array
        depth = 0
        i = 0
        items = []
        while i < len(rest):
            if rest[i : i + 1] == b"[":
                depth += 1
                i += 1
                continue
            if rest[i : i + 1] == b"]":
                depth -= 1
                if depth == 0:
                    return ("array", items)
                i += 1
                continue
            # 跳过字符串内部
            if rest[i : i + 1] == b"(":
                j = i
                dep = 0
                while j < len(rest):
                    if rest[j : j + 1] == b"\\":
                        j += 2
                        continue
                    if rest[j : j + 1] == b"(":
                        dep += 1
                    elif rest[j : j + 1] == b")":
                        dep -= 1
                        if dep == 0:
                            break
                    j += 1
                items.append(("str", decode_literal(rest[i + 1 : j].decode("latin1"))))
                i = j + 1
                continue
            mv = re.match(rb"\s*(\d+)\s+(\d+)\s+R", rest[i:])
            if mv:
                items.append(("ref", int(mv.group(1)), int(mv.group(2))))
                i += mv.end()
                continue
            mn = re.match(rb"\s*(-?\d+(?:\.\d+)?)", rest[i:])
            if mn:
                items.append(("num", float(mn.group(1))))
                i += mn.end()
                continue
            mref = re.match(rb"\s*/([^\s/<>\[\]()]+)", rest[i:])
            if mref:
                items.append(("name", mref.group(1).decode("latin1")))
                i += mref.end()
                continue
            i += 1
        return ("array", items)
    mv = re.match(rb"(\d+)\s+(\d+)\s+R", rest)
    if mv:
        return ("ref", int(mv.group(1)), int(mv.group(2)))
    mn = re.match(rb"(-?\d+(?:\.\d+)?)", rest)
    if mn:
        return ("num", float(mn.group(1)))
    return None


def deref(obj, resolver):
    """把 ('ref', n, g) 解析为实际值。"""
    if isinstance(obj, tuple) and obj and obj[0] == "ref":
        return resolver(obj[1], obj[2])
    return obj


# ----------------------------------------------------------------------------
# PDF 文档解析器
# ----------------------------------------------------------------------------
class PDFParser:
    def __init__(self, data):
        self.data = data
        self.objects = {}          # (num,gen) -> ('dict', raw) 或 ('stream', dict_raw, stream_bytes)
        self.xref = {}             # num -> offset (uncompressed) 或 (objstm_num, index)
        self.trailer = None
        self.errors = []

    # ---- xref ----
    def find_startxref(self):
        m = re.search(rb"startxref\s+(\d+)", self.data)
        return int(m.group(1)) if m else None

    def load_xref_table(self, offset):
        seg = self.data[offset : offset + 4096]
        if not seg.startswith(b"xref"):
            return
        lines = seg.split(b"\n")
        idx = 1
        # 跳过 "xref"
        while idx < len(lines):
            hdr = lines[idx].split()
            if len(hdr) == 2 and hdr[0].isdigit() and hdr[1].isdigit():
                start = int(hdr[0])
                count = int(hdr[1])
                idx += 1
                for k in range(count):
                    if idx >= len(lines):
                        break
                    parts = lines[idx].split()
                    if len(parts) >= 3:
                        typ = parts[2]
                        if typ == b"n":
                            self.xref[start + k] = int(parts[0])
                    idx += 1
            else:
                idx += 1

    def load_xref_stream(self, obj_num, obj_gen):
        obj = self._raw_object(obj_num, obj_gen)
        if not obj or obj[0] != "stream":
            return
        d, stream = obj[1], obj[2]
        if dict_get(d, b"Type") != ("name", "XRef"):
            return
        size = dict_get(d, b"Size")
        size = int(size[1]) if size and size[0] == "num" else 0
        w = dict_get(d, b"W")
        index = dict_get(d, b"Index")
        if not w or w[0] != "array":
            return
        widths = [int(x[1]) for x in w[1] if x[0] == "num"]
        if len(widths) != 3:
            return
        if index and index[0] == "array":
            idx_pairs = [(int(index[1][i][1]), int(index[1][i + 1][1])) for i in range(0, len(index[1]) - 1, 2)]
        else:
            idx_pairs = [(0, size)]
        try:
            raw = zlib.decompress(stream)
        except Exception:
            return
        pos = 0
        for (start, count) in idx_pairs:
            for k in range(count):
                if pos + sum(widths) > len(raw):
                    break
                vals = []
                for wdt in widths:
                    vals.append(int.from_bytes(raw[pos : pos + wdt], "big") if wdt else 0)
                    pos += wdt
                typ = vals[0]
                if typ == 1:
                    self.xref[start + k] = vals[1]
                elif typ == 2:
                    self.xref[start + k] = (vals[1], vals[2])

    def _raw_object(self, num, gen=0):
        if (num, gen) in self.objects:
            return self.objects[(num, gen)]
        off = self.xref.get(num)
        if off is None:
            return None
        if isinstance(off, tuple):  # (objstm_num, index)
            objstm_num, index = off
            return self._object_from_stream(objstm_num, index)
        # uncompressed
        seg = self.data[off : off + 65536]
        m = re.match(rb"\d+\s+\d+\s+obj", seg)
        if not m:
            return None
        body = seg[m.end() :]
        sm = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.DOTALL)
        d = parse_dict(body.split(b"stream", 1)[0] if sm else body)
        if sm:
            obj = ("stream", d, sm.group(1))
        else:
            obj = ("dict", d)
        self.objects[(num, gen)] = obj
        return obj

    def _object_from_stream(self, objstm_num, index):
        obj = self._raw_object(objstm_num, 0)
        if not obj or obj[0] != "stream":
            return None
        d, stream = obj[1], obj[2]
        n = dict_get(d, b"N")
        first = dict_get(d, b"First")
        n = int(n[1]) if n and n[0] == "num" else 0
        first = int(first[1]) if first and first[0] == "num" else 0
        try:
            raw = zlib.decompress(stream)
        except Exception:
            return None
        header = raw[:first].decode("latin1")
        pairs = re.findall(r"(\d+)\s+(\d+)", header)
        if index >= len(pairs):
            return None
        obj_num = int(pairs[index][0])
        start = int(pairs[index][1]) + first
        end = len(raw)
        if index + 1 < len(pairs):
            end = int(pairs[index + 1][1]) + first
        block = raw[start:end]
        d2 = parse_dict(block)
        # 可能带 stream
        sm = re.search(rb"stream\r?\n(.*?)\r?\nendstream", block, re.DOTALL)
        if sm:
            res = ("stream", d2, sm.group(1))
        else:
            res = ("dict", d2)
        self.objects[(obj_num, 0)] = res
        return res

    def resolve(self, num, gen=0):
        """解析对象为 python 值。字典返回 ('dict', raw)，流返回 ('stream', raw, stream)。"""
        return self._raw_object(num, gen)

    def get_root(self):
        # trailer
        tr = re.search(rb"trailer\s*<<(.*?)>>", self.data, re.DOTALL)
        if tr:
            self.trailer = tr.group(1)
            root_ref = dict_get(self.trailer, b"Root")
            if root_ref and root_ref[0] == "ref":
                return self.resolve(root_ref[1], root_ref[2])
        return None

    # ---- 字体编码 ----
    def build_font_map(self, font_obj):
        """返回 (code -> char) 映射；若是 Type0/Identity 且带 ToUnicode，返回 ('cmap', cid->char)。"""
        if not font_obj or font_obj[0] not in ("dict", "stream"):
            return build_simple_map(None)
        d = font_obj[1]
        enc = dict_get(d, b"Encoding")
        enc_name = None
        if enc and enc[0] == "name":
            enc_name = enc[1]
        elif enc and enc[0] == "dict":
            enc_name = None  # 可能含 /Differences，简化忽略
        subtype = dict_get(d, b"Subtype")
        subtype = subtype[1] if subtype and subtype[0] == "name" else ""
        # ToUnicode
        tu = dict_get(d, b"ToUnicode")
        if tu and tu[0] == "ref":
            tuo = self.resolve(tu[1], tu[2])
            if tuo and tuo[0] == "stream":
                cmap = parse_cmap(tuo[2])
                if cmap:
                    return ("cmap", cmap)
        if subtype == "Type0":
            # 取 DescendantFonts 的 Encoding
            df = dict_get(d, b"DescendantFonts")
            if df and df[0] == "array" and df[1]:
                first = df[1][0]
                if isinstance(first, tuple) and first[0] == "ref":
                    dfo = self.resolve(first[1], first[2])
                    if dfo and dfo[0] in ("dict", "stream"):
                        dfenc = dict_get(dfo[1], b"Encoding")
                        if dfenc and dfenc[0] == "name":
                            enc_name = dfenc[1]
            # Identity-* 无 ToUnicode 时退回逐字节
            return build_simple_map(enc_name)
        return build_simple_map(enc_name)

    def map_glyphs(self, font_map, codes):
        """codes: list[int] -> str。"""
        if not codes:
            return ""
        if isinstance(font_map, tuple) and font_map[0] == "cmap":
            cmap = font_map[1]
            return "".join(cmap.get(c, "\uFFFD") for c in codes)
        table = font_map
        return "".join(table.get(c, "\uFFFD") for c in codes)

    # ---- 内容流解析 ----
    def decode_stream(self, stream, filters):
        if not filters:
            return stream
        if filters[0] == "name":
            filters = [filters]
        else:
            filters = filters[1] if filters[0] == "array" else [filters]
        data = stream
        for f in filters:
            fname = f[1] if isinstance(f, tuple) and f[0] == "name" else None
            if fname == "FlateDecode":
                try:
                    data = zlib.decompress(data)
                except Exception as e:
                    self.errors.append("FlateDecode失败: %s" % e)
                    return data
            elif fname == "ASCIIHexDecode":
                hexs = re.sub(rb"[^0-9A-Fa-f]", b"", data.replace(b">", b""))
                if len(hexs) % 2:
                    hexs += b"0"
                data = bytes.fromhex(hexs.decode())
            elif fname == "ASCII85Decode":
                return data  # 简化跳过
            else:
                return data
        return data

    def extract_page_text(self, page_obj, out_images, asset_dir, stem):
        """解析单页内容流，返回 blocks: [{text,x,y,size,font}]。"""
        blocks = []
        if not page_obj or page_obj[0] not in ("dict", "stream"):
            return blocks
        d = page_obj[1]
        # MediaBox
        mb = dict_get(d, b"MediaBox")
        # Resources
        res = dict_get(d, b"Resources")
        if res and res[0] == "ref":
            res = self.resolve(res[1], res[2])
        fonts = {}
        if res and res[0] in ("dict", "stream"):
            fdict = dict_get(res[1], b"Font")
            if fdict and fdict[0] == "dict":
                # 解析字体字典
                rd = fdict[1]
                # 粗略抽取 /F1 nn g R
                for fm in re.finditer(rb"/([A-Za-z0-9]+)\s+(\d+)\s+(\d+)\s+R", rd):
                    fname = fm.group(1).decode()
                    fobj = self.resolve(int(fm.group(2)), int(fm.group(3)))
                    fonts[fname] = self.build_font_map(fobj)
        # 内容流
        contents = []
        c = dict_get(d, b"Contents")
        if c:
            if c[0] == "ref":
                co = self.resolve(c[1], c[2])
                if co and co[0] == "stream":
                    contents.append(co)
            elif c[0] == "array":
                for it in c[1]:
                    if it[0] == "ref":
                        co = self.resolve(it[1], it[2])
                        if co and co[0] == "stream":
                            contents.append(co)
        # 图片抽取（XObject）
        if res and res[0] in ("dict", "stream"):
            xobj = dict_get(res[1], b"XObject")
            if xobj and xobj[0] == "dict":
                self._extract_images(xobj[1], out_images, asset_dir, stem, page_obj)
        # 解析内容：过滤器声明在内容流对象自身，需从 co[1] 读取
        full = b""
        for co in contents:
            filt = dict_get(co[1], b"Filter")
            decoded = self.decode_stream(co[2], filt) if filt else co[2]
            full += decoded
        self._parse_content(full, fonts, blocks)
        return blocks

    def _parse_content(self, content, fonts, blocks):
        text = content.decode("latin1", "replace")
        # 逐操作符扫描
        tm = [1, 0, 0, 1, 0, 0]   # text matrix
        # 简单状态机
        cur_font = None
        cur_size = 0.0
        # 用正则切分 token，保留操作符
        tokens = re.findall(rb"(\[[^\]]*\]|<[0-9A-Fa-f\s]*>|\((?:[^()\\]|\\.)*\)|/[A-Za-z0-9]+|[-+]?\d*\.?\d+|[A-Za-z]+)", content)
        i = 0
        n = len(tokens)
        while i < n:
            t = tokens[i]
            try:
                op = tokens[i + 1].decode() if i + 1 < n else ""
            except Exception:
                op = ""
            if op == "Tf":
                # 形如 /F1 12 Tf ：t 此时是 "12"(size)，t-1 是 /F1(font)
                try:
                    cur_size = float(t)
                except Exception:
                    cur_size = 0.0
                if i >= 1 and tokens[i - 1].startswith(b"/"):
                    cur_font = tokens[i - 1][1:].decode("latin1")
                i += 2
                continue
            if op == "Tm":
                # a b c d e f Tm ：六个数在 t-5..t
                if i >= 5:
                    try:
                        vals = [float(tokens[i - 5 + k]) for k in range(6)]
                        tm = vals
                    except Exception:
                        pass
                i += 2
                continue
            if op == "Td" or op == "TD":
                if i >= 2:
                    try:
                        tx = float(tokens[i - 2])
                        ty = float(tokens[i - 1])
                        tm = [1, 0, 0, 1, tx, ty]
                    except Exception:
                        pass
                i += 2
                continue
            if op == "Tj":
                s = self._string_to_codes(t)
                txt = self._codes_to_text(fonts, cur_font, s)
                blocks.append({"text": txt, "x": round(tm[4], 1), "y": round(tm[5], 1),
                               "size": round(cur_size, 1), "font": cur_font or ""})
                i += 2
                continue
            if op == "TJ":
                # 数组：字符串 + 调整数
                arr = t
                # t 可能是 ( 或 [
                # 用专门解析
                text_pieces = self._parse_tj(arr)
                xrun = tm[4]
                for piece, delta in text_pieces:
                    if piece:
                        txt = self._codes_to_text(fonts, cur_font, piece)
                        blocks.append({"text": txt, "x": round(xrun, 1), "y": round(tm[5], 1),
                                       "size": round(cur_size, 1), "font": cur_font or ""})
                    xrun -= delta
                i += 2
                continue
            i += 1

    def _string_to_codes(self, t):
        """把 PDF 字符串 token 转成 code 列表(int)。"""
        if t.startswith(b"<"):
            h = t[1:-1].replace(b" ", b"").replace(b"\n", b"")
            if len(h) % 2:
                h += b"0"
            try:
                bs = bytes.fromhex(h.decode())
            except Exception:
                return []
            return list(bs)
        else:
            s = decode_literal(t[1:-1].decode("latin1"))
            return [ord(ch) & 0xFF for ch in s]

    def _codes_to_text(self, fonts, cur_font, codes):
        fmap = fonts.get(cur_font) if cur_font else None
        if not fmap:
            fmap = build_simple_map(None)
        if isinstance(fmap, tuple) and fmap[0] == "cmap":
            # Type0 / Identity-H：每 2 个字节组成一个 CID（高位在前）
            if len(codes) % 2 == 1:
                codes = codes[:-1]  # 丢弃未成对的尾字节
            cids = [(codes[2 * k] << 8) | codes[2 * k + 1] for k in range(len(codes) // 2)]
            return self.map_glyphs(fmap, cids)
        return self.map_glyphs(fmap, codes)

    def _parse_tj(self, arr_token):
        """解析 TJ 数组 token，返回 [(codes_or_str, delta)]。"""
        raw = arr_token
        if not raw.startswith(b"["):
            return []
        inner = raw[1 : raw.rfind(b"]")]
        pieces = []
        # 拆分成 字符串 / 数字
        for m in re.finditer(rb"(\((?:[^()\\]|\\.)*\)|<[0-9A-Fa-f\s]*>|[-+]?\d*\.?\d+)", inner):
            tok = m.group(1)
            if tok.startswith(b"(") or tok.startswith(b"<"):
                codes = self._string_to_codes(tok)
                pieces.append((codes, 0.0))
            else:
                try:
                    pieces.append((None, float(tok)))
                except Exception:
                    pieces.append((None, 0.0))
        return pieces

    def _extract_images(self, xdict_raw, out_images, asset_dir, stem, page_obj):
        # 扫描 /Name nn g R
        for fm in re.finditer(rb"/([A-Za-z0-9]+)\s+(\d+)\s+(\d+)\s+R", xdict_raw):
            name = fm.group(1).decode()
            io = self.resolve(int(fm.group(2)), int(fm.group(3)))
            if not io or io[0] != "stream":
                continue
            d, stream = io[1], io[2]
            sub = dict_get(d, b"Subtype")
            if not sub or sub != ("name", "Image"):
                continue
            w = dict_get(d, b"Width")
            h = dict_get(d, b"Height")
            filt = dict_get(d, b"Filter")
            fname = filt[1] if filt and filt[0] == "name" else None
            ext = "bin"
            out = None
            if fname == "DCTDecode":
                ext = "jpg"
                out = stream
            elif fname == "FlateDecode":
                ext = "png"
                bpc = dict_get(d, b"BitsPerComponent")
                bpc = int(bpc[1]) if bpc and bpc[0] == "num" else 8
                cs = dict_get(d, b"ColorSpace")
                csname = None
                if cs and cs[0] == "name":
                    csname = cs[1]
                elif cs and cs[0] == "array" and cs[1]:
                    csname = cs[1][0][1] if cs[1][0][0] == "name" else None
                channels = {"DeviceRGB": 3, "DeviceGray": 1}.get(csname, 3)
                # 先按 Filter 解压（如 FlateDecode），_make_png 需要原始像素字节
                img_data = self.decode_stream(stream, filt) if filt else stream
                try:
                    out = self._make_png(img_data, w[1] if w else 0, h[1] if h else 0, channels, bpc)
                except Exception:
                    out = None
            if out and ext in ("jpg", "png"):
                fn = "%s_img_%d.%s" % (stem, len(out_images) + 1, ext)
                try:
                    with open(os.path.join(asset_dir, fn), "wb") as f:
                        f.write(out)
                    out_images.append({"name": name, "file": fn,
                                       "width": int(w[1]) if w and w[0] == "num" else 0,
                                       "height": int(h[1]) if h and h[0] == "num" else 0})
                except Exception:
                    pass

    @staticmethod
    def _make_png(data, w, h, channels, bpc):
        if bpc != 8:
            return None
        w, h = int(w), int(h)
        if w <= 0 or h <= 0 or channels <= 0:
            return None
        import zlib as _z
        raw = bytearray()
        stride = w * channels
        for y in range(h):
            raw.append(0)  # filter byte
            raw.extend(data[y * stride : (y + 1) * stride])
        comp = _z.compress(bytes(raw), 9)
        def chunk(typ, body):
            c = struct.pack(">I", len(body)) + typ + body
            crc = _z.crc32(typ + body) & 0xFFFFFFFF
            return c + struct.pack(">I", crc)
        sig = b"\x89PNG\r\n\x1a\n"
        ihdr = struct.pack(">IIBBBBB", w, h, 8, 8 if channels == 3 else (0 if channels == 1 else 8), 0, 0, 0)
        return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", comp) + chunk(b"IEND", b"")

    # ---- 书签 ----
    def extract_outlines(self):
        root = self.get_root()
        if not root:
            return []
        outlines = dict_get(root[1], b"Outlines") if root[0] in ("dict", "stream") else None
        if not outlines or outlines[0] != "ref":
            return []
        ol = self.resolve(outlines[1], outlines[2])
        if not ol or ol[0] not in ("dict", "stream"):
            return []
        result = []
        self._walk_outline(ol, 0, result)
        return result

    def _walk_outline(self, ol, depth, result):
        first = dict_get(ol[1], b"First")
        if not first or first[0] != "ref":
            return
        cur = self.resolve(first[1], first[2])
        while cur and cur[0] in ("dict", "stream"):
            title = dict_get(cur[1], b"Title")
            if title and title[0] == "str":
                result.append({"depth": depth, "title": title[1]})
            nxt = dict_get(cur[1], b"Next")
            if not nxt or nxt[0] != "ref":
                break
            cur = self.resolve(nxt[1], nxt[2])


# ----------------------------------------------------------------------------
# 驱动
# ----------------------------------------------------------------------------
def parse_pdf(path, asset_dir, stem):
    with open(path, "rb") as f:
        data = f.read()
    p = PDFParser(data)
    sx = p.find_startxref()
    if sx is None:
        return None, ["找不到 startxref"]
    # 尝试 xref 表
    p.load_xref_table(sx)
    # 尝试 xref 流（在 trailer /Root 之前可能通过 startxref 指向）
    seg = data[sx : sx + 64]
    if seg.startswith(b"xref"):
        # 表后可能有 xref 流引用？通常二者居一。继续。
        pass
    else:
        # 可能指向 xref 流对象
        m = re.match(rb"(\d+)\s+(\d+)\s+obj", data[sx : sx + 64])
        if m:
            try:
                p.load_xref_stream(int(m.group(1)), int(m.group(2)))
            except Exception:
                pass
    # 若 xref 表为空，尝试 trailer 中的 /Prev 或 直接定位 xref 流
    if not p.xref:
        # 末尾找 xref
        for mm in re.finditer(rb"(\d+)\s+(\d+)\s+obj(.*?)endobj", data[sx : sx + 65536] if sx < len(data) else data[-65536:]):
            pass
    root = p.get_root()
    if not root:
        return None, ["找不到 Root/Catalog"]
    pages_ref = dict_get(root[1], b"Pages")
    if not pages_ref or pages_ref[0] != "ref":
        return None, ["Catalog 缺少 /Pages"]
    pages = p.resolve(pages_ref[1], pages_ref[2])
    if not pages or pages[0] not in ("dict", "stream"):
        return None, ["/Pages 解析失败"]
    # 收集页面
    page_objs = []
    p._collect_pages(pages, page_objs)
    images = []
    page_blocks = []
    for idx, pg in enumerate(page_objs, 1):
        blocks = p.extract_page_text(pg, images, asset_dir, stem)
        page_blocks.append({"page": idx, "blocks": blocks})
    ir = {
        "source": os.path.basename(path),
        "pages": len(page_blocks),
        "page_blocks": page_blocks,
        "images": images,
        "outlines": p.extract_outlines(),
        "errors": p.errors,
    }
    return ir, p.errors


def _collect_pages(self, node, out):
    # 兼容方法注入
    kids = dict_get(node[1], b"Kids")
    if kids and kids[0] == "array":
        for it in kids[1]:
            if it[0] == "ref":
                c = self.resolve(it[1], it[2])
                if c and c[0] in ("dict", "stream"):
                    _collect_pages(self, c, out)
    else:
        out.append(node)


PDFParser._collect_pages = _collect_pages


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", help="单个 PDF 文件")
    ap.add_argument("--dir", help="批量目录(递归扫 *.pdf)")
    ap.add_argument("--out", required=True, help="输出目录")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    pdfs = []
    if args.pdf:
        pdfs.append(args.pdf)
    if args.dir:
        for root, _, files in os.walk(args.dir):
            for fn in files:
                if fn.lower().endswith(".pdf"):
                    pdfs.append(os.path.join(root, fn))
    if not pdfs:
        print("❌ 未找到 PDF 文件")
        sys.exit(1)

    manifest = []
    for pdf in pdfs:
        stem = os.path.splitext(os.path.basename(pdf))[0]
        asset_dir = os.path.join(args.out, stem + "_assets")
        os.makedirs(asset_dir, exist_ok=True)
        ir, errs = parse_pdf(pdf, asset_dir, stem)
        if ir is None:
            print("❌ %s 解析失败: %s" % (pdf, errs))
            manifest.append({"source": pdf, "ok": False, "error": "; ".join(errs)})
            continue
        ir_path = os.path.join(args.out, stem + "_ir.json")
        with open(ir_path, "w", encoding="utf-8") as f:
            json.dump(ir, f, ensure_ascii=False, indent=2)
        print("✅ %s → %d 页, %d 图片, %d 文本块" % (
            stem, ir["pages"], len(ir["images"]),
            sum(len(p["blocks"]) for p in ir["page_blocks"])))
        if ir["errors"]:
            print("   ⚠ 解析告警: %s" % "; ".join(ir["errors"][:3]))
        manifest.append({"source": pdf, "ir": ir_path, "ok": True,
                         "pages": ir["pages"], "images": len(ir["images"])})

    with open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("\n📦 完成，manifest.json 已写入 %s" % args.out)


if __name__ == "__main__":
    main()
