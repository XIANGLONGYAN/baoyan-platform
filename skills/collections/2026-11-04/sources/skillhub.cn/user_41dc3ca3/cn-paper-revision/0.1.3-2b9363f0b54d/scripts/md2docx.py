"""把本技能写好的 Markdown 正文转成 Word（.docx）。

只用 Python 标准库：WorkBuddy 自带的 Python 没有 python-docx，用户电脑也未必能装包。
支持：# 标题、段落、**加粗**、无序/有序列表、- [ ] 勾选项、> 引用、表格。
【待补充文献】【待确认…】等方括号标记会标黄，方便一眼找到要补的地方。

用法：python md2docx.py 输入.md 输出.docx [--title 文档标题] [--landscape]
--landscape：整份文档改横向 A4，列多的表格（如教学进程安排表）用它
"""
import re
import sys
import zipfile
from datetime import datetime, timezone
from xml.sax.saxutils import escape

# 字号用半磅：小四 12pt=24，五号 10.5pt=21，四号 14pt=28，三号 16pt=32，小二 18pt=36
BODY_SZ, TABLE_SZ = 24, 21
HEADING_SZ = {1: 32, 2: 28, 3: 24, 4: 24, 5: 24, 6: 24}
TODO_RE = re.compile(r'(【[^】]*(?:待|确认|补充|填写|插图|为准)[^】]*】)')
# A4 版心宽（twips）：竖向 11906-3600，横向 16838-3600；--landscape 时改成后者
TEXT_WIDTH = 8306
LANDSCAPE = False


def run(text, bold=False, size=None, highlight=False, font_east='宋体'):
    if not text:
        return ''
    props = [f'<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="{font_east}"/>']
    if bold:
        props.append('<w:b/><w:bCs/>')
    if highlight:
        props.append('<w:highlight w:val="yellow"/>')
    if size:
        props.append(f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')
    return f'<w:r><w:rPr>{"".join(props)}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def inline(text, size=None, bold=False, font_east='宋体'):
    """处理 **加粗**、`代码`，并把待确认标记标黄。"""
    text = re.sub(r'`([^`]*)`', r'\1', text)
    text = re.sub(r'\[([^\]]+)\]\((https?://[^)]+)\)', r'\1（\2）', text)
    out = []
    for i, part in enumerate(re.split(r'\*\*(.+?)\*\*', text)):
        is_bold = bold or i % 2 == 1
        for seg in TODO_RE.split(part):
            out.append(run(seg, bold=is_bold, size=size, highlight=bool(TODO_RE.fullmatch(seg)), font_east=font_east))
    return ''.join(out)


def para(content, style=None, indent_left=0, first_line=0, align=None, keep_next=False, spacing_after=None):
    props = []
    if style:
        props.append(f'<w:pStyle w:val="{style}"/>')
    if keep_next:
        props.append('<w:keepNext/>')
    if spacing_after is not None:
        props.append(f'<w:spacing w:after="{spacing_after}"/>')
    if indent_left or first_line:
        props.append(f'<w:ind w:left="{indent_left}" w:firstLine="{first_line}"/>')
    if align:
        props.append(f'<w:jc w:val="{align}"/>')
    return f'<w:p><w:pPr>{"".join(props)}</w:pPr>{content}</w:p>'


def split_row(line):
    cells = line.strip().strip('|').split('|')
    return [c.strip() for c in cells]


def table(rows):
    header, body = rows[0], rows[1:]
    ncol = max(len(r) for r in rows)
    # 列宽按内容长度分配：均分时窄列会把"【待补充】"挤成竖排
    total = TEXT_WIDTH  # A4 宽减左右页边距各 1800 twips
    weights = []
    for c in range(ncol):
        lens = [len(r[c]) if c < len(r) else 0 for r in rows]
        # 下限低一些让序号、学时这类数字列让出宽度；上限放到 60，字多的描述列才能比别的列宽
        weights.append(min(max(max(lens), 2), 60))
    # 教学进程表这类 7 列以上的宽表改用小五号，保证每列至少放得下"【待补充】"5 个字
    size = 18 if ncol >= 7 else TABLE_SZ
    # 每列保底放得下自己最长内容的前 5 个字（"【待补充】"正好 5 个字），纯数字列就不会白占宽度。
    # 一个汉字宽 = 字号(半磅)×10 twips，加左右边距各 60 + 余量
    mins = [size * 10 * min(w, 5) + 140 for w in weights]
    if sum(mins) > total:
        # 保底加起来都超页宽时按比例缩，否则下面压缩宽列会压成负宽，整列消失（9 列表实测）
        mins = [int(m * total / sum(mins)) for m in mins]
    widths = [max(int(total * w / sum(weights)), m) for w, m in zip(weights, mins)]
    if sum(widths) > total:
        # 超宽时只压缩宽列，窄列保底
        extra = sum(widths) - total
        room = sum(w - m for w, m in zip(widths, mins)) or 1
        widths = [w - int(extra * (w - m) / room) for w, m in zip(widths, mins)]
    grid = ''.join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    border = ''.join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
                     for s in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'))

    def cell(text, head, width):
        shade = '<w:shd w:val="clear" w:color="auto" w:fill="E7EEF9"/>' if head else ''
        # 默认两端对齐会把短文字拉散：表头和序号、学时这类短值居中，其余左对齐
        jc = '<w:jc w:val="center"/>' if head or len(text) <= 4 else '<w:jc w:val="left"/>'
        # 表头与下一行同页，避免页底只剩一行孤零零的表头
        keep = '<w:keepNext/>' if head else ''
        paras = ''.join(
            f'<w:p><w:pPr>{keep}<w:spacing w:before="0" w:after="0" w:line="300" w:lineRule="auto"/>'
            f'{jc}</w:pPr>{inline(t, size=size, bold=head)}</w:p>'
            for t in (text.split('<br>') if text else ['']))
        return f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shade}<w:vAlign w:val="center"/></w:tcPr>{paras}</w:tc>'

    def row(cells, head=False):
        cells = cells + [''] * (ncol - len(cells))
        # 学生要手写的空白行（半数以上单元格为空的窄表）留出书写高度，否则打印出来只有一行字高
        blank = sum(1 for c in cells if not c.strip())
        tall = '<w:trHeight w:val="640" w:hRule="atLeast"/>' if (not head and ncol <= 7 and blank * 2 >= ncol) else ''
        trpr = '<w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>' if head else f'<w:trPr><w:cantSplit/>{tall}</w:trPr>'
        return f'<w:tr>{trpr}{"".join(cell(c, head, widths[k]) for k, c in enumerate(cells))}</w:tr>'

    return (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/><w:tblBorders>{border}</w:tblBorders>'
            f'<w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="60" w:type="dxa"/><w:right w:w="60" w:type="dxa"/></w:tblCellMar>'
            f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid>{row(header, True)}{"".join(row(r) for r in body)}</w:tbl>'
            + para('', spacing_after=0))


def convert(md, title=None):
    lines = md.replace('\r\n', '\n').split('\n')
    # 去掉 YAML 头
    if lines and lines[0].strip() == '---':
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---'), 0)
        lines = lines[end + 1:]
    body, i = [], 0
    if title:
        body.append(para(inline(title, size=36, bold=True, font_east='黑体'), align='center', spacing_after=240))
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if not s or re.fullmatch(r'-{3,}|\*{3,}|_{3,}', s):
            i += 1
            continue
        if s.startswith('```'):
            i += 1
            while i < len(lines) and not lines[i].strip().startswith('```'):
                body.append(para(run(lines[i], size=TABLE_SZ, font_east='宋体'), indent_left=420))
                i += 1
            i += 1
            continue
        m = re.match(r'^(#{1,6})\s+(.*)$', s)
        if m:
            level = len(m.group(1))
            body.append(para(inline(m.group(2), size=HEADING_SZ[level], bold=True, font_east='黑体'),
                             style=f'Heading{min(level, 3)}', keep_next=True))
            i += 1
            continue
        if s.startswith('|') and i + 1 < len(lines) and re.fullmatch(r'\|?\s*:?-{2,}.*', lines[i + 1].strip()):
            rows = [split_row(s)]
            i += 2
            while i < len(lines) and lines[i].strip().startswith('|'):
                rows.append(split_row(lines[i]))
                i += 1
            body.append(table(rows))
            continue
        m = re.match(r'^(\s*)([-*+]|\d+[.、)])\s+(.*)$', line)
        if m:
            depth = len(m.group(1).replace('\t', '  ')) // 2
            marker, text = m.group(2), m.group(3)
            box = re.match(r'^\[([ xX])\]\s*(.*)$', text)
            if box:
                prefix, text = ('☑ ' if box.group(1).strip() else '☐ '), box.group(2)
            elif marker[0].isdigit():
                prefix = marker.rstrip('.、)') + '. '
            else:
                prefix = '• '
            left = 420 + depth * 420
            body.append(para(run(prefix, size=BODY_SZ) + inline(text, size=BODY_SZ), indent_left=left, first_line=0))
            i += 1
            continue
        if s.startswith('>'):
            body.append(para(inline(s.lstrip('> ').strip(), size=BODY_SZ, font_east='楷体'), indent_left=420))
            i += 1
            continue
        # 普通段落：一行一段。AI 写的中文稿极少手动折行，而"（一）…（二）…"这类相邻短行
        # 若被合并，会在 Word 里糊成一段且不报错
        body.append(para(inline(s, size=BODY_SZ), first_line=480))
        i += 1
    return ''.join(body)


DOC_TMPL = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<w:body>{body}<w:sectPr><w:footerReference w:type="default" r:id="rIdFooter"/>{pgsz}<w:pgMar w:top="1440" w:right="1800" w:bottom="1440" w:left="1800" w:header="851" w:footer="992" w:gutter="0"/></w:sectPr></w:body></w:document>'''

STYLES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体" w:cs="Times New Roman"/><w:sz w:val="24"/><w:szCs w:val="24"/><w:lang w:val="en-US" w:eastAsia="zh-CN"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr><w:spacing w:before="0" w:after="60" w:line="360" w:lineRule="auto"/><w:jc w:val="both"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="120"/><w:jc w:val="left"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:rFonts w:eastAsia="黑体"/><w:b/><w:sz w:val="32"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="200" w:after="100"/><w:jc w:val="left"/><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:rFonts w:eastAsia="黑体"/><w:b/><w:sz w:val="28"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="120" w:after="60"/><w:jc w:val="left"/><w:outlineLvl w:val="2"/></w:pPr><w:rPr><w:rFonts w:eastAsia="黑体"/><w:b/><w:sz w:val="24"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Footer"><w:name w:val="footer"/><w:basedOn w:val="Normal"/><w:pPr><w:jc w:val="center"/></w:pPr><w:rPr><w:sz w:val="18"/></w:rPr></w:style>
</w:styles>'''

FOOTER = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:pPr><w:pStyle w:val="Footer"/></w:pPr><w:r><w:t xml:space="preserve">第 </w:t></w:r><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r><w:r><w:t xml:space="preserve"> 页</w:t></w:r></w:p></w:ftr>'''

CONTENT_TYPES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>'''

ROOT_RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>'''

DOC_RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/><Relationship Id="rIdFooter" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/></Relationships>'''


def core(title):
    now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{escape(title or "")}</dc:title><dc:creator>路路有为</dc:creator>'
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created></cp:coreProperties>')


def main(argv):
    # Windows 中文系统默认按 GBK 输出，智能体按 UTF-8 读会乱码
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    args = [a for a in argv if not a.startswith('--')]
    title = argv[argv.index('--title') + 1] if '--title' in argv else None
    if title in args:
        args.remove(title)
    if len(args) != 2:
        sys.exit('用法: python md2docx.py 输入.md 输出.docx [--title 文档标题]')
    src, dst = args
    with open(src, encoding='utf-8-sig') as f:
        md = f.read()
    global TEXT_WIDTH
    pgsz = '<w:pgSz w:w="11906" w:h="16838"/>'
    if '--landscape' in argv:
        TEXT_WIDTH = 13238
        pgsz = '<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'
    xml = DOC_TMPL.format(body=convert(md, title), pgsz=pgsz)
    with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', CONTENT_TYPES)
        z.writestr('_rels/.rels', ROOT_RELS)
        z.writestr('word/_rels/document.xml.rels', DOC_RELS)
        z.writestr('word/document.xml', xml)
        z.writestr('word/styles.xml', STYLES)
        z.writestr('word/footer1.xml', FOOTER)
        z.writestr('docProps/core.xml', core(title))
    todos = len(TODO_RE.findall(md))
    print(f'已生成 {dst}' + (f'，其中 {todos} 处待确认已标黄' if todos else ''))


if __name__ == '__main__':
    main(sys.argv[1:])
