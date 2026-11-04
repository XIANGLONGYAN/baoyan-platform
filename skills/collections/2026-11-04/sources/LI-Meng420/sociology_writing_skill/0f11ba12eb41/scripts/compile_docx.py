"""
compile_docx.py — 将 Markdown 文稿编译为符合期刊体例的 Word 文档。

支持体例：
  - shxyj（默认）：《社会学研究》— 括注式引文，页下注脚注
"""
import sys
import os
import re
import json
import copy
import argparse
from docx import Document
from docx.shared import Pt, Cm
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.part import Part
from docx.opc.packuri import PackURI
from docx.shared import Inches, Emu

# 表格边框需要额外导入
try:
    from docx.enum.table import WD_TABLE_ALIGNMENT
except ImportError:
    WD_TABLE_ALIGNMENT = None

try:
    from pypinyin import lazy_pinyin
    HAS_PYPINYIN = True
except ImportError:
    HAS_PYPINYIN = False

try:
    import latex2mathml.converter
    HAS_LATEX2MATHML = True
except ImportError:
    HAS_LATEX2MATHML = False


# ──────────────────────────────────────────────
# 默认作者信息（Markdown 中未指定时使用）
# ──────────────────────────────────────────────

DEFAULT_AUTHOR = '李檬'
DEFAULT_AUTHOR_UNIT = '作者单位：中国社会科学院大学社会与民族学院'

# ──────────────────────────────────────────────
# 期刊样式配置
# ──────────────────────────────────────────────

JOURNAL_STYLES = {
    'shxyj': {  # 《社会学研究》
        'name': '社会学研究',
        'title_cn_font': '宋体', 'title_size': 22, 'title_bold': False,
        'author_cn_font': '楷体', 'author_size': 12,
        'abstract_label': '提要：', 'abstract_label_cn_font': '黑体', 'abstract_label_size': 9,
        'abstract_content_cn_font': '仿宋', 'abstract_content_size': 9,
        'keyword_label': '关键词：', 'keyword_separator': '　',  # 全角空格
        'abstract_re': r'^提要[：:](.*)',
        'keyword_re': r'^关键词[：:](.*)',
        'h1_cn_font': '宋体', 'h1_size': 12, 'h1_bold': False,
        'h2_cn_font': '宋体', 'h2_size': 10.5, 'h2_bold': True,
        'h3_cn_font': '楷体', 'h3_size': 10.5,
        'body_cn_font': '宋体', 'body_size': 10.5,
        'ref_title_text': '参考文献：', 'ref_title_cn_font': '宋体',
        'ref_title_size': 9, 'ref_title_bold': True,
        'ref_entry_cn_font': '宋体', 'ref_entry_size': 7.5,
        'footnote_mode': 'native',  # 原生 Word 页下注 ①②③
        'citation_style': 'parenthetical',  # 括注式 （作者,年份）
    },
}

# 全局体例模式（固定为《社会学研究》）
JOURNAL = 'shxyj'


# ──────────────────────────────────────────────
# 字体/段落工具函数
# ──────────────────────────────────────────────

def set_run_font(run, cn_font='宋体', en_font='Times New Roman',
                 size=Pt(10.5), bold=False, italic=False):
    """设置 run 的中英对照字体、字号、加粗/斜体。"""
    run.font.name = en_font
    run.font.size = size
    run.bold = bold
    run.italic = italic
    r = run._element
    rPr = r.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    rFonts.set(qn('w:eastAsia'), cn_font)
    rFonts.set(qn('w:ascii'), en_font)
    rFonts.set(qn('w:hAnsi'), en_font)
    rFonts.set(qn('w:hint'), 'eastAsia')


def set_paragraph_spacing(p, before_lines=0, after_lines=0,
                          line_spacing=1.5, first_indent=None,
                          left_indent=None, hanging=None,
                          alignment=None):
    """统一设置段落间距。"""
    fmt = p.paragraph_format
    # 段前/段后按"行"近似换算（1行≈12pt for 五号字）
    fmt.space_before = Pt(before_lines * 12) if before_lines else Pt(0)
    fmt.space_after = Pt(after_lines * 12) if after_lines else Pt(0)
    fmt.line_spacing = line_spacing
    if first_indent is not None:
        fmt.first_line_indent = first_indent
    if left_indent is not None:
        fmt.left_indent = left_indent
    if hanging is not None:
        # 悬挂缩进 = 负首行缩进 + 正左缩进
        fmt.first_line_indent = Pt(-hanging)
        if left_indent is None:
            fmt.left_indent = Pt(hanging)
    if alignment is not None:
        fmt.alignment = alignment


def setup_document_styles(doc):
    """设置文档默认样式。"""
    style = doc.styles['Normal']
    style.paragraph_format.space_before = Pt(0)
    style.paragraph_format.space_after = Pt(0)
    style.paragraph_format.line_spacing = 1.5
    # 默认字体
    font = style.font
    font.name = 'Times New Roman'
    font.size = Pt(10.5)
    r = style.element
    rPr = r.find(qn('w:rPr'))
    if rPr is None:
        rPr = OxmlElement('w:rPr')
        r.append(rPr)
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    rFonts.set(qn('w:eastAsia'), '宋体')
    rFonts.set(qn('w:hint'), 'eastAsia')


# ──────────────────────────────────────────────
# 段落写入函数（按元素类型）
# ──────────────────────────────────────────────

def write_title(doc, text):
    """论文题目：按期刊配置设置字体和字号。"""
    s = JOURNAL_STYLES[JOURNAL]
    p = doc.add_paragraph()
    set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.CENTER)
    run = p.add_run(text)
    set_run_font(run, cn_font=s['title_cn_font'], bold=s['title_bold'], size=Pt(s['title_size']))


def write_author(doc, text):
    """作者姓名：按期刊配置设置字体和字号。"""
    s = JOURNAL_STYLES[JOURNAL]
    p = doc.add_paragraph()
    set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.CENTER)
    run = p.add_run(text)
    set_run_font(run, cn_font=s['author_cn_font'], size=Pt(s['author_size']))


def write_abstract(doc, label, content):
    """提要/摘要/关键词：按期刊配置设置字体和字号。"""
    s = JOURNAL_STYLES[JOURNAL]
    p = doc.add_paragraph()
    set_paragraph_spacing(p, first_indent=Pt(21))
    run_label = p.add_run(label)
    set_run_font(run_label, cn_font=s['abstract_label_cn_font'], bold=True, size=Pt(s['abstract_label_size']))
    run_content = p.add_run(content)
    set_run_font(run_content, cn_font=s['abstract_content_cn_font'], size=Pt(s['abstract_content_size']))


def write_heading_1(doc, text, is_page_top=False):
    """一级标题：按期刊配置设置字体和字号。"""
    s = JOURNAL_STYLES[JOURNAL]
    p = doc.add_paragraph()
    before = 1 if is_page_top else 2
    set_paragraph_spacing(p, before_lines=before, after_lines=2,
                          alignment=WD_ALIGN_PARAGRAPH.CENTER)
    run = p.add_run(text)
    set_run_font(run, cn_font=s['h1_cn_font'], bold=s['h1_bold'], size=Pt(s['h1_size']))


def write_heading_2(doc, text):
    """二级标题：按期刊配置设置字体和字号。段后不空行。"""
    s = JOURNAL_STYLES[JOURNAL]
    p = doc.add_paragraph()
    set_paragraph_spacing(p, before_lines=1, after_lines=0,
                          alignment=WD_ALIGN_PARAGRAPH.LEFT)
    run = p.add_run(text)
    set_run_font(run, cn_font=s['h2_cn_font'], bold=s['h2_bold'], size=Pt(s['h2_size']))


def write_heading_3(doc, text):
    """三级标题：楷体 五号(10.5pt)，前空两格，段后不空行。"""
    p = doc.add_paragraph()
    set_paragraph_spacing(p, before_lines=0.5, after_lines=0,
                          first_indent=Pt(21))
    run = p.add_run(text)
    set_run_font(run, cn_font='楷体', size=Pt(10.5))


def write_body_paragraph(doc, line):
    """正文段落：按期刊配置设置字体和字号。"""
    s = JOURNAL_STYLES[JOURNAL]
    p = doc.add_paragraph()
    set_paragraph_spacing(p, first_indent=Pt(21), alignment=WD_ALIGN_PARAGRAPH.JUSTIFY)
    _add_runs_with_italic(p, line, cn_font=s['body_cn_font'], size=Pt(s['body_size']))


def write_block_quote(doc, line):
    """大段引文：楷体 10.5pt，左缩进二格，前后各空一行，无引号。"""
    p = doc.add_paragraph()
    set_paragraph_spacing(p, before_lines=1, after_lines=1,
                          left_indent=Pt(42), first_indent=Pt(0))
    run = p.add_run(line)
    set_run_font(run, cn_font='楷体', size=Pt(10.5))


def write_reference_title(doc, text=None):
    """参考文献标题：按期刊配置设置字体和字号。"""
    s = JOURNAL_STYLES[JOURNAL]
    if text is None:
        text = s['ref_title_text']
    p = doc.add_paragraph()
    set_paragraph_spacing(p, before_lines=2,
                          alignment=WD_ALIGN_PARAGRAPH.LEFT)
    run = p.add_run(text)
    set_run_font(run, cn_font=s['ref_title_cn_font'], bold=s['ref_title_bold'], size=Pt(s['ref_title_size']))


def write_reference_entry(doc, line):
    """参考文献条目：按期刊配置设置字体和字号。"""
    s = JOURNAL_STYLES[JOURNAL]
    # 兜底：清除可能残留的 HTML 标签（<i>, <em> 等）
    line = re.sub(r'<[^>]+>', '', line)
    p = doc.add_paragraph()
    set_paragraph_spacing(p, hanging=18)  # 约2字符
    _add_runs_with_italic(p, line, cn_font=s['ref_entry_cn_font'], size=Pt(s['ref_entry_size']))


def write_footnote_paragraph(doc, line):
    """脚注段落：楷体 7.5pt（六号）。"""
    p = doc.add_paragraph()
    run = p.add_run(line)
    set_run_font(run, cn_font='楷体', size=Pt(7.5))


def write_author_unit(doc, text):
    """作者单位：宋体 10.5pt，右对齐。"""
    p = doc.add_paragraph()
    set_paragraph_spacing(p, before_lines=1,
                          alignment=WD_ALIGN_PARAGRAPH.RIGHT)
    run = p.add_run(text)
    set_run_font(run, cn_font='宋体', size=Pt(10.5))


def write_abstract_label(doc, text):
    """提要/关键词标签处理：防止因为黑体加粗丢失"""
    pass # Already covered in write_abstract


def write_figure_title(doc, text):
    """图题：黑体 9pt 加粗，居中，位于图下方。"""
    p = doc.add_paragraph()
    set_paragraph_spacing(p, before_lines=0.5,
                          alignment=WD_ALIGN_PARAGRAPH.CENTER)
    run = p.add_run(text)
    set_run_font(run, cn_font='黑体', bold=True, size=Pt(9))


def write_table_title(doc, text):
    """表题：宋体 9pt，居中，不加粗，位于表上方。"""
    p = doc.add_paragraph()
    set_paragraph_spacing(p, before_lines=0.5,
                          alignment=WD_ALIGN_PARAGRAPH.CENTER)
    run = p.add_run(text)
    set_run_font(run, cn_font='宋体', bold=False, size=Pt(9))


# LaTeX 希腊字母 → Unicode 映射
LATEX_GREEK_MAP = {
    r'\alpha': 'α', r'\beta': 'β', r'\gamma': 'γ', r'\delta': 'δ',
    r'\epsilon': 'ε', r'\zeta': 'ζ', r'\eta': 'η', r'\theta': 'θ',
    r'\iota': 'ι', r'\kappa': 'κ', r'\lambda': 'λ', r'\mu': 'μ',
    r'\nu': 'ν', r'\xi': 'ξ', r'\pi': 'π', r'\rho': 'ρ',
    r'\sigma': 'σ', r'\tau': 'τ', r'\upsilon': 'υ', r'\phi': 'φ',
    r'\chi': 'χ', r'\psi': 'ψ', r'\omega': 'ω',
    r'\Alpha': 'Α', r'\Beta': 'Β', r'\Gamma': 'Γ', r'\Delta': 'Δ',
    r'\Sigma': 'Σ', r'\Phi': 'Φ', r'\Psi': 'Ψ', r'\Omega': 'Ω',
    r'\times': '×', r'\pm': '±', r'\leq': '≤', r'\geq': '≥',
    r'\neq': '≠', r'\approx': '≈', r'\infty': '∞',
}


def latex_inline_to_unicode(text):
    """将行内 $...$ 中的 LaTeX 公式转为 Unicode 文本。"""
    def replace_formula(m):
        formula = m.group(1)
        # 替换希腊字母
        for latex_cmd, unicode_char in LATEX_GREEK_MAP.items():
            formula = formula.replace(latex_cmd, unicode_char)
        # 处理下标 _{...}
        formula = re.sub(r'_\{([^}]+)\}', lambda x: subscript_text(x.group(1)), formula)
        formula = re.sub(r'_([a-zA-Z0-9])', lambda x: subscript_text(x.group(1)), formula)
        # 处理上标 ^{...}
        formula = re.sub(r'\^\{([^}]+)\}', lambda x: superscript_text(x.group(1)), formula)
        formula = re.sub(r'\^([a-zA-Z0-9])', lambda x: superscript_text(x.group(1)), formula)
        # 清理剩余的 LaTeX 命令
        formula = re.sub(r'\\[a-zA-Z]+', '', formula)
        formula = formula.replace('{', '').replace('}', '')
        return formula.strip()
    return re.sub(r'\$([^$]+)\$', replace_formula, text)


def subscript_text(s):
    """将文本转为 Unicode 下标字符（支持数字和部分字母）。"""
    sub_map = str.maketrans('0123456789+-=()aeimnoprstuvxk', '₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑᵢₘₙₒₚᵣₛₜᵤᵥₓₖ')
    result = s.translate(sub_map)
    # 对无法映射的字母，保留原文
    return result


def superscript_text(s):
    """将文本转为 Unicode 上标字符（支持数字和部分字母）。"""
    sup_map = str.maketrans('0123456789+-=()ni', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ')
    return s.translate(sup_map)


def write_figure_note(doc, text):
    """图注：宋体 7.5pt（六号），居中或左对齐。"""
    p = doc.add_paragraph()
    set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.CENTER)
    run = p.add_run(text)
    set_run_font(run, cn_font='宋体', size=Pt(7.5))


def write_table_note(doc, text):
    """表注：宋体 7.5pt（六号），左对齐。"""
    p = doc.add_paragraph()
    set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.LEFT)
    run = p.add_run(text)
    set_run_font(run, cn_font='宋体', size=Pt(7.5))


def insert_image(doc, image_path, width_cm=14):
    """插入图片，居中显示，默认宽度14cm。"""
    if not os.path.exists(image_path):
        # 图片不存在时写占位文字
        p = doc.add_paragraph()
        set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.CENTER)
        run = p.add_run(f'[图片未找到: {image_path}]')
        set_run_font(run, cn_font='宋体', size=Pt(9), italic=True)
        return
    p = doc.add_paragraph()
    set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.CENTER)
    run = p.add_run()
    run.add_picture(image_path, width=Cm(width_cm))


def _set_cell_border(cell, top=None, bottom=None, start=None, end=None):
    """设置单元格边框。参数格式: {'sz': '12', 'val': 'single', 'color': '000000'}"""
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    tcBorders = OxmlElement('w:tcBorders')
    for edge, props in [('top', top), ('bottom', bottom),
                        ('start', start), ('end', end)]:
        if props:
            element = OxmlElement(f'w:{edge}')
            for key, val in props.items():
                element.set(qn(f'w:{key}'), val)
            tcBorders.append(element)
    tcPr.append(tcBorders)


def write_three_line_table(doc, header_row, data_rows):
    """
    写入符合《社会学研究》规范的三线表。
    - 粗顶线 + 粗底线 (1.5pt = sz 12)
    - 细表头分隔线 (0.5pt = sz 4)
    - 无竖线
    - 表头：宋体 六号(7.5pt) 加粗居中
    - 表身：宋体 六号(7.5pt) 居中
    """
    n_cols = len(header_row)
    n_rows = 1 + len(data_rows)
    table = doc.add_table(rows=n_rows, cols=n_cols)
    table.autofit = True
    if WD_TABLE_ALIGNMENT:
        table.alignment = WD_TABLE_ALIGNMENT.CENTER

    # 清除默认表格边框
    tbl = table._tbl
    tblPr = tbl.tblPr if tbl.tblPr is not None else OxmlElement('w:tblPr')
    borders = OxmlElement('w:tblBorders')
    for edge in ['top', 'left', 'bottom', 'right', 'insideH', 'insideV']:
        el = OxmlElement(f'w:{edge}')
        el.set(qn('w:val'), 'none')
        el.set(qn('w:sz'), '0')
        el.set(qn('w:space'), '0')
        el.set(qn('w:color'), '000000')
        borders.append(el)
    # 移除旧边框
    old_borders = tblPr.find(qn('w:tblBorders'))
    if old_borders is not None:
        tblPr.remove(old_borders)
    tblPr.append(borders)

    thick = {'sz': '12', 'val': 'single', 'color': '000000'}  # 1.5pt
    thin = {'sz': '4', 'val': 'single', 'color': '000000'}    # 0.5pt
    none_b = {'sz': '0', 'val': 'none', 'color': '000000'}

    # 填充表头
    for j, text in enumerate(header_row):
        cell = table.cell(0, j)
        cell.text = ''
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(text.strip())
        set_run_font(run, cn_font='宋体', size=Pt(7.5), bold=True)
        # 表头：顶部粗线，底部细线，无左右线
        _set_cell_border(cell, top=thick, bottom=thin, start=none_b, end=none_b)

    # 填充数据行
    for i, row_data in enumerate(data_rows):
        is_last = (i == len(data_rows) - 1)
        for j, text in enumerate(row_data):
            if j >= n_cols:
                break
            cell = table.cell(i + 1, j)
            cell.text = ''
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            # 处理加粗标记
            cell_text = text.strip()
            is_bold = cell_text.startswith('**') and cell_text.endswith('**')
            if is_bold:
                cell_text = cell_text[2:-2]
            run = p.add_run(cell_text)
            set_run_font(run, cn_font='宋体', size=Pt(7.5), bold=is_bold)
            # 底部边框：最后一行粗线，其余无线
            bottom_b = thick if is_last else none_b
            _set_cell_border(cell, top=none_b, bottom=bottom_b,
                             start=none_b, end=none_b)


# ──────────────────────────────────────────────
# 辅助函数
# ──────────────────────────────────────────────

def _add_runs_with_italic(p, text, cn_font='宋体', size=Pt(10.5)):
    """将文本中 **粗体**、*斜体* 和 $公式$ 标记拆分为对应格式的 run。"""
    # 先处理 **粗体**，再处理 *斜体*，最后处理 $公式$
    parts = re.split(r'(\*\*[^\*]+\*\*|\*[^\*]+\*|\$[^\$]+\$)', text)
    for part in parts:
        if not part:
            continue
        if part.startswith('**') and part.endswith('**'):
            run = p.add_run(part[2:-2])
            set_run_font(run, cn_font=cn_font, size=size, bold=True)
        elif part.startswith('*') and part.endswith('*'):
            run = p.add_run(part[1:-1])
            set_run_font(run, cn_font=cn_font, size=size, italic=True)
        elif part.startswith('$') and part.endswith('$'):
            # 行内 LaTeX 公式：以 Cambria Math 斜体显示
            formula = part[1:-1]
            run = p.add_run(formula)
            set_run_font(run, cn_font='宋体', en_font='Cambria Math', size=size, italic=True)
        else:
            run = p.add_run(part)
            set_run_font(run, cn_font=cn_font, size=size)


def _is_chinese_ref(line):
    """判断参考文献条目是否为中文（含CJK字符即为中文）。"""
    return bool(re.search(r'[\u4e00-\u9fff]', line))


def _extract_author_and_year(line):
    """从参考文献条目中提取作者姓（用于排序）和年份。"""
    stripped = line.lstrip('——').lstrip('— ').strip()
    is_continuation = line.strip().startswith('——')
    year_match = re.search(r'(\d{4})', stripped)
    year = int(year_match.group(1)) if year_match else 9999
    author = stripped.split(',')[0].split('、')[0].strip() if not is_continuation else ''
    return author, year, is_continuation


def _extract_full_author(line):
    """提取完整的 '姓,名' 或 '中文作者、作者' 串，用于破折号替换判断。
    只有当完整作者串完全一致时才用 '——' 替换。
    中文：取年份前的所有作者（如 '李骏' / '吴愈晓、葛霆、贺光烨'）
    英文：取年份前的所有作者（如 'Brown,Phillip,Sahara Sadik & Jing Xu'）"""
    stripped = line.lstrip('——').lstrip('— ').strip()
    if line.strip().startswith('——'):
        return ''
    year_match = re.search(r'\d{4}', stripped)
    if year_match:
        return stripped[:year_match.start()].rstrip(',').rstrip().rstrip(',')
    return stripped.split(',')[0].strip()


def _ref_sort_key(line):
    """为参考文献条目生成排序键：(作者拼音/字母, 年份)。
    同一作者的文献按年份升序排列。"""
    author, year, _ = _extract_author_and_year(line)
    if HAS_PYPINYIN:
        author_key = ''.join(lazy_pinyin(author)).lower()
    else:
        author_key = author.lower()
    return (author_key, year)


# ──────────────────────────────────────────────
# Markdown → docx 主转换逻辑
# ──────────────────────────────────────────────

# 中文标题编号正则
RE_LEVEL1 = re.compile(r'^[一二三四五六七八九十]+、(.*)')
RE_LEVEL2 = re.compile(r'^（[一二三四五六七八九十]+）(.*)')
RE_LEVEL3 = re.compile(r'^(\d+)\.\s+(.*)')
RE_MD_HEADER = re.compile(r'^(#{1,6})\s+(.*)')
RE_BOLD_LINE = re.compile(r'^\*\*(.*)\*\*$')
RE_BLOCKQUOTE = re.compile(r'^>\s+(.*)')
RE_LIST_ITEM = re.compile(r'^[\*\-\+]\s+(.*)')

# 图题/表题/附表题识别正则
RE_FIGURE_TITLE = re.compile(r'^(附?表|图)\s*\d*[\s　（（续）].*')
RE_TABLE_NOTE = re.compile(r'^注[：:](.+)')
RE_FIGURE_NOTE = re.compile(r'^(资料来源[：:]|数据来源[：:])(.+)')

# 图表占位符正则：[图1 ...] 或 [表1 ...]
RE_FIGURE_PLACEHOLDER = re.compile(r'^\[(图|表)\s*\d+[　\s]+[^\]]+\]$')

# LaTeX 公式块标记
RE_LATEX_BLOCK = re.compile(r'^\$\$$')

# Markdown 图片语法
RE_MD_IMAGE = re.compile(r'^!\[([^\]]*)\]\(([^)]+)\)\s*$')

# Markdown 表格行
RE_MD_TABLE_ROW = re.compile(r'^\|(.+)\|\s*$')
RE_MD_TABLE_SEP = re.compile(r'^\|[\s\-:|]+\|\s*$')


# 脚注标记占位符（使用罕见 unicode 字符，避免被 XML 拆分）
_FN_MARKER_START = '\uFFF9'
_FN_MARKER_END = '\uFFFB'
_FN_MARKER_RE = re.compile(f'{_FN_MARKER_START}FN(\\d+){_FN_MARKER_END}')


def inject_native_footnotes(doc, footnotes_list):
    """
    在 doc.save() 前调用。通过 OxmlElement + Part API 在内存中注入原生 Word 脚注。
    使用 customMarkFollows + ①②③ 带圈数字编号。
    footnotes_list: [{'id': 1, 'mark': '①', 'text': '...'}]
    """
    if not footnotes_list:
        return

    # ── 1. 构建 footnotes.xml ──────────────────
    fn_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<w:footnote w:type="separator" w:id="-1">'
        '<w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
        '<w:r><w:separator/></w:r></w:p></w:footnote>'
        '<w:footnote w:type="continuationSeparator" w:id="0">'
        '<w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
        '<w:r><w:continuationSeparator/></w:r></w:p></w:footnote>'
    )
    for fn in footnotes_list:
        fn_text = fn['text'].replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        mark = fn['mark']
        fn_xml += (
            f'<w:footnote w:id="{fn["id"]}">'
            f'<w:p><w:pPr><w:pStyle w:val="FootnoteText"/>'
            f'<w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
            f'<w:r><w:rPr>'
            f'<w:rFonts w:eastAsia="\u6977\u4f53" w:ascii="Times New Roman" w:hAnsi="Times New Roman"/>'
            f'<w:sz w:val="15"/><w:szCs w:val="15"/>'
            f'</w:rPr><w:t>{mark} </w:t></w:r>'
            f'<w:r><w:rPr>'
            f'<w:rFonts w:eastAsia="\u6977\u4f53" w:ascii="Times New Roman" w:hAnsi="Times New Roman"/>'
            f'<w:sz w:val="15"/><w:szCs w:val="15"/>'
            f'</w:rPr><w:t xml:space="preserve">{fn_text}</w:t></w:r>'
            f'</w:p></w:footnote>'
        )
    fn_xml += '</w:footnotes>'

    # ── 2. 注册 footnotes Part ──────────────────
    fn_part = Part(
        PackURI('/word/footnotes.xml'),
        'application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml',
        fn_xml.encode('utf-8'),
        doc.part.package
    )
    doc.part.relate_to(
        fn_part,
        'http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes'
    )

    # ── 3. 将 unicode marker 替换为 <w:footnoteReference> ──
    for para in doc.paragraphs:
        for run in list(para.runs):
            if _FN_MARKER_START not in run.text:
                continue
            text = run.text
            parts = _FN_MARKER_RE.split(text)
            if len(parts) <= 1:
                continue
            # parts = [text_before, fn_id_str, text_after, ...]
            run.text = parts[0]
            current_elem = run._element
            i = 1
            while i < len(parts):
                fn_id = int(parts[i])
                mark = chr(0x245f + fn_id) if fn_id <= 20 else f'({fn_id})'
                # 创建上角标脚注引用 run
                fn_run = OxmlElement('w:r')
                fn_rPr = OxmlElement('w:rPr')
                fn_style = OxmlElement('w:rStyle')
                fn_style.set(qn('w:val'), 'FootnoteReference')
                fn_rPr.append(fn_style)
                vert = OxmlElement('w:vertAlign')
                vert.set(qn('w:val'), 'superscript')
                fn_rPr.append(vert)
                sz = OxmlElement('w:sz')
                sz.set(qn('w:val'), '15')
                fn_rPr.append(sz)
                szCs = OxmlElement('w:szCs')
                szCs.set(qn('w:val'), '15')
                fn_rPr.append(szCs)
                fn_run.append(fn_rPr)
                fn_ref = OxmlElement('w:footnoteReference')
                fn_ref.set(qn('w:id'), str(fn_id))
                fn_ref.set(qn('w:customMarkFollows'), '1')
                fn_run.append(fn_ref)
                t_mark = OxmlElement('w:t')
                t_mark.text = mark
                fn_run.append(t_mark)
                current_elem.addnext(fn_run)
                current_elem = fn_run
                # 后续文本 run
                if i + 1 < len(parts) and parts[i + 1]:
                    text_run = OxmlElement('w:r')
                    orig_rPr = run._element.find(qn('w:rPr'))
                    if orig_rPr is not None:
                        text_run.append(copy.deepcopy(orig_rPr))
                    t_elem = OxmlElement('w:t')
                    t_elem.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
                    t_elem.text = parts[i + 1]
                    text_run.append(t_elem)
                    current_elem.addnext(text_run)
                    current_elem = text_run
                i += 2

    # ── 4. 设置脚注每页重编号 ──────────────────
    settings = doc.settings.element
    fn_pr = OxmlElement('w:footnotePr')
    num_restart = OxmlElement('w:numRestart')
    num_restart.set(qn('w:val'), 'eachPage')
    fn_pr.append(num_restart)
    settings.append(fn_pr)


def convert_markdown_to_docx(md_path, docx_path, metadata_path=None):
    doc = Document()
    setup_document_styles(doc)

    with open(md_path, 'r', encoding='utf-8') as f:
        content = f.read()

    lines = content.split('\n')
    
    # ── 解析并提取脚注 ──────────────────
    footnote_defs = {}
    cleaned_lines = []
    for line in lines:
        stripped = line.strip()
        m = re.match(r'^\[\^([^\]]+)\]:\s*(.*)', stripped)
        if m:
            footnote_defs[m.group(1)] = m.group(2).strip()
        else:
            cleaned_lines.append(line)

    # ── 预处理：自动归集脚注后散落的英文文献到参考文献区域 ──
    # 检测脚注定义之后、作者单位之前散落的英文文献条目，自动移到参考文献区域
    _RE_ENG_REF = re.compile(
        r'^[A-Z][a-zA-Z\u2010\u2011\u2012\u2013\u2014\u2015\-,.\s&]+\d{4}'
    )
    _RE_ENG_CONT = re.compile(r'^——')  # 英文续行
    _RE_AUTHOR_UNIT = re.compile(r'^作者单位[：:]')
    _RE_APPENDIX = re.compile(r'^附表')
    _RE_REF_HEADER = re.compile(r'^(?:##?\s*)?参考文献')

    stray_eng_refs = []
    final_cleaned = []
    ref_header_idx = -1  # 参考文献标题在 final_cleaned 中的位置
    author_unit_idx = -1  # 作者单位在 final_cleaned 中的位置

    for line in cleaned_lines:
        stripped = line.strip()
        # 记录参考文献标题位置
        if _RE_REF_HEADER.match(stripped):
            ref_header_idx = len(final_cleaned)
        # 记录作者单位位置
        if _RE_AUTHOR_UNIT.match(stripped):
            author_unit_idx = len(final_cleaned)
        # 检测散落的英文文献（在参考文献标题之后、排在作者单位或附表附近的英文条目）
        if (_RE_ENG_REF.match(stripped) or _RE_ENG_CONT.match(stripped)):
            # 判断是否在参考文献区域之外（出现在作者单位/附表之后）
            if ref_header_idx >= 0 and author_unit_idx >= 0:
                # 已经过了作者单位，说明是散落的英文文献
                stray_eng_refs.append(stripped)
                continue
        final_cleaned.append(line)

    # 如果发现散落的英文文献，插入到作者单位行之前
    if stray_eng_refs and author_unit_idx >= 0:
        # 重新定位 author_unit_idx（因为 final_cleaned 已经去掉了散落条目）
        new_author_idx = -1
        for idx, line in enumerate(final_cleaned):
            if _RE_AUTHOR_UNIT.match(line.strip()):
                new_author_idx = idx
                break
        if new_author_idx >= 0:
            insert_lines = []
            for ref in stray_eng_refs:
                insert_lines.append(ref)
            final_cleaned = (
                final_cleaned[:new_author_idx]
                + [r + '\n' if not r.endswith('\n') else r for r in insert_lines]
                + ['\n']
                + final_cleaned[new_author_idx:]
            )
            print(f"  ℹ 自动归集 {len(stray_eng_refs)} 条散落英文文献到参考文献区域")

    cleaned_lines = final_cleaned
            
    footnotes_list = []
    referenced_keys = []
    
    def ref_replacer(match):
        key = match.group(1)
        punct = match.group(2) or ''
        if key not in footnote_defs:
            return match.group(0)
            
        if key not in referenced_keys:
            referenced_keys.append(key)
            fn_id = len(referenced_keys)
            mark = chr(0x245f + fn_id) if fn_id <= 20 else f'({fn_id})'
            footnotes_list.append({'id': fn_id, 'mark': mark, 'text': footnote_defs[key]})
        else:
            fn_id = referenced_keys.index(key) + 1
        return f'{punct}{_FN_MARKER_START}FN{fn_id}{_FN_MARKER_END}'

    preprocessed_lines = []
    for line in cleaned_lines:
        line_replaced = re.sub(r'\[\^([^\]]+)\]([，。！？”’：；、]+)?', ref_replacer, line)
        preprocessed_lines.append(line_replaced)
        
    lines = preprocessed_lines

    # ── 回退：如果正文中直接写了 ①②③ 带圈数字，也尝试关联脚注定义 ──
    if not footnotes_list and footnote_defs:
        circled_map = {chr(0x2460 + i): str(i + 1) for i in range(20)}

        def circled_replacer(match):
            char = match.group(0)
            key = circled_map.get(char)
            if key and key in footnote_defs:
                if key not in referenced_keys:
                    referenced_keys.append(key)
                    fn_id = len(referenced_keys)
                    mark = chr(0x245f + fn_id) if fn_id <= 20 else f'({fn_id})'
                    footnotes_list.append({
                        'id': fn_id, 'mark': mark,
                        'text': footnote_defs[key]
                    })
                else:
                    fn_id = referenced_keys.index(key) + 1
                return f'{_FN_MARKER_START}FN{fn_id}{_FN_MARKER_END}'
            return match.group(0)

        circled_pattern = '[' + ''.join(chr(0x2460 + i) for i in range(20)) + ']'
        fallback_lines = []
        for line in lines:
            fallback_lines.append(re.sub(circled_pattern, circled_replacer, line))
        lines = fallback_lines

    in_references = False
    is_first_header = True
    expecting_author = False
    heading_1_count = 0
    ref_entries = []  # 收集参考文献条目，最后统一排序输出
    author_unit_text = DEFAULT_AUTHOR_UNIT  # 预填充默认值，Markdown 中指定则覆盖
    author_written = False  # 跟踪作者是否已写入

    input_dir = os.path.dirname(os.path.abspath(md_path))

    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        # ── LaTeX 公式块 $$ ... $$ ──────────────────
        if RE_LATEX_BLOCK.match(stripped):
            # 收集公式内容直到下一个 $$
            latex_lines = []
            i += 1
            while i < len(lines):
                lline = lines[i].rstrip()
                if lline.strip() == '$$':
                    i += 1
                    break
                latex_lines.append(lline)
                i += 1
            latex_src = '\n'.join(latex_lines).strip()
            if HAS_LATEX2MATHML and latex_src:
                try:
                    mathml_str = latex2mathml.converter.convert(latex_src)
                    from lxml import etree
                    # 查找 XSLT 文件：脚本目录 → Office 安装目录
                    xslt_path = os.path.join(os.path.dirname(__file__), 'MML2OMML.XSL')
                    if not os.path.exists(xslt_path):
                        office_xslt = r'C:\Program Files\Microsoft Office\root\Office16\MML2OMML.XSL'
                        if os.path.exists(office_xslt):
                            xslt_path = office_xslt
                    if os.path.exists(xslt_path):
                        mathml_tree = etree.fromstring(mathml_str.encode('utf-8'))
                        xslt_tree = etree.parse(xslt_path)
                        transform = etree.XSLT(xslt_tree)
                        omml_result = transform(mathml_tree)
                        # XSLT 结果可能是 getroot() 或元素迭代
                        omml_root = omml_result.getroot()
                        p = doc.add_paragraph()
                        set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.CENTER)
                        if omml_root is not None:
                            p._element.append(omml_root)
                        else:
                            # 输出为元素列表时逐个追加
                            for el in omml_result:
                                p._element.append(el)
                    else:
                        p = doc.add_paragraph()
                        set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.CENTER)
                        run = p.add_run(latex_src)
                        set_run_font(run, cn_font='宋体', en_font='Cambria Math', size=Pt(10.5))
                except Exception as e:
                    p = doc.add_paragraph()
                    set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.CENTER)
                    run = p.add_run(latex_src)
                    set_run_font(run, cn_font='宋体', en_font='Cambria Math', size=Pt(10.5))
            else:
                p = doc.add_paragraph()
                set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.CENTER)
                run = p.add_run(latex_src if latex_src else '(empty formula)')
                set_run_font(run, cn_font='宋体', en_font='Cambria Math', size=Pt(10.5))
            continue

        # ── 图表占位符 [图X ...] / [表X ...] ──────────
        if RE_FIGURE_PLACEHOLDER.match(stripped):
            p = doc.add_paragraph()
            set_paragraph_spacing(p, before_lines=1, after_lines=1,
                                  alignment=WD_ALIGN_PARAGRAPH.CENTER)
            run = p.add_run(stripped)
            set_run_font(run, cn_font='黑体', size=Pt(10.5), italic=True)
            # 红色高亮
            from docx.shared import RGBColor
            run.font.color.rgb = RGBColor(0xCC, 0x00, 0x00)
            i += 1
            continue

        # ── 强制正文全角引号替换 ──
        if not in_references:
            # 替换双引号为全角双引号
            stripped = re.sub(r'"([^"]*)"', '\u201c\\1\u201d', stripped)
            # 替换单引号为全角单引号
            stripped = re.sub(r"'([^']*)'", '\u2018\\1\u2019', stripped)


        # ── 参考文献检测（兼顾无 Markdown # 的情况） ──
        if stripped in ['参考文献', '参考文献：', '参考文献:', '## 参考文献', '# 参考文献']:
            in_references = True
            # 不立即写标题，等收集完所有条目后统一输出
            i += 1
            continue

        # ── 提要/关键词识别（《社会学研究》体例） ────────────────
        # 去掉 markdown 粗体标记后再匹配
        stripped_no_bold = re.sub(r'\*\*', '', stripped)
        s = JOURNAL_STYLES[JOURNAL]
        abstract_match = re.match(s['abstract_re'], stripped_no_bold)
        if abstract_match:
            expecting_author = False
            write_abstract(doc, s['abstract_label'], abstract_match.group(1).strip())
            i += 1
            continue
        keyword_match = re.match(s['keyword_re'], stripped_no_bold)
        if keyword_match:
            expecting_author = False
            write_abstract(doc, s['keyword_label'], keyword_match.group(1).strip())
            i += 1
            continue

        # ── 作者单位识别（延迟输出，放在参考文献之后） ────
        unit_match = re.match(r'^作者单位[：:](.*)', stripped)
        if unit_match:
            expecting_author = False
            author_unit_text = stripped  # 不立即输出，等参考文献后
            i += 1
            continue

        # ── Markdown 标题（# ~ ######） ─────────────
        header_match = RE_MD_HEADER.match(stripped)
        if header_match:
            level = len(header_match.group(1))
            text = header_match.group(2).strip()

            # 论文大标题
            if is_first_header and level == 1:
                write_title(doc, text)
                is_first_header = False
                expecting_author = True
            else:
                # 各级标题映射 —— 优先按中文编号判断真实层级，
                # 兼容 agent 生成不同 # 级别的情况
                expecting_author = False
                if RE_LEVEL1.match(text):
                    heading_1_count += 1
                    write_heading_1(doc, text, is_page_top=(heading_1_count == 1))
                elif RE_LEVEL2.match(text):
                    write_heading_2(doc, text)
                elif RE_LEVEL3.match(text) and len(text) < 60:
                    write_heading_3(doc, text)
                else:
                    if level <= 2:
                        heading_1_count += 1
                        write_heading_1(doc, text, is_page_top=(heading_1_count == 1))
                    elif level == 3:
                        write_heading_2(doc, text)
                    else:
                        write_heading_3(doc, text)
            i += 1
            continue

        # ── 中文编号标题（不以 # 开头） ──────────
        if not in_references:
            m1 = RE_LEVEL1.match(stripped)
            if m1:
                expecting_author = False
                heading_1_count += 1
                write_heading_1(doc, stripped, is_page_top=(heading_1_count == 1))
                i += 1
                continue
            m2 = RE_LEVEL2.match(stripped)
            if m2:
                expecting_author = False
                write_heading_2(doc, stripped)
                i += 1
                continue
            m3 = RE_LEVEL3.match(stripped)
            if m3 and len(stripped) < 60:  # 短行更可能是标题
                expecting_author = False
                write_heading_3(doc, stripped)
                i += 1
                continue

        # ── 块引用（大段引文） ──────────────────
        bq = RE_BLOCKQUOTE.match(stripped)
        if bq and not in_references:
            write_block_quote(doc, bq.group(1))
            i += 1
            continue

        # ── 粗体独立行（如"中文文献""英文文献"标签，跳过不输出） ────
        bold_match = RE_BOLD_LINE.match(stripped)
        if bold_match and in_references:
            # 中文/英文文献分类标签由排序逻辑自动处理，跳过
            i += 1
            continue

        # ── 无序列表 ─────────────────────────
        list_match = RE_LIST_ITEM.match(stripped)
        if list_match:
            expecting_author = False
            p = doc.add_paragraph(style='List Bullet')
            run = p.add_run(list_match.group(1))
            set_run_font(run)
            i += 1
            continue

        # ── 作者姓名（紧接标题后） ─────────
        if expecting_author:
            write_author(doc, stripped)
            expecting_author = False
            author_written = True
            i += 1
            continue

        # ── 参考文献条目（收集，不立即写入） ─────
        if in_references:
            # 检测是否已离开参考文献区域（遇到附表、表注、Markdown 表格等）
            is_appendix_title = re.match(r'^附表', stripped)
            is_table_row = RE_MD_TABLE_ROW.match(stripped)
            is_table_note = RE_TABLE_NOTE.match(stripped)
            if is_appendix_title or is_table_row or is_table_note:
                # 退出参考文献模式，输出已收集的参考文献
                in_references = False
                if ref_entries:
                    write_reference_title(doc)
                    for ref in ref_entries:
                        write_reference_entry(doc, ref)
                    ref_entries = []  # 防止末尾重复输出
                # 输出作者单位
                if author_unit_text:
                    write_author_unit(doc, author_unit_text)
                    author_unit_text = None  # 防止末尾重复输出
                # 不 continue，让当前行继续走后续逻辑（图表题/表格/表注等）
            else:
                expecting_author = False
                ref_entries.append(stripped)
                i += 1
                continue

        # ── Markdown 图片 ![caption](path) ──────────
        img_match = re.match(r'^!\[([^\]]*)\]\(([^)]+)\)', stripped)
        if img_match:
            caption = img_match.group(1)
            img_path = img_match.group(2).strip()
            # 统一图片宽度为14cm
            if os.path.exists(img_path):
                p = doc.add_paragraph()
                set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.CENTER)
                run = p.add_run()
                run.add_picture(img_path, width=Cm(14))
            else:
                p = doc.add_paragraph()
                set_paragraph_spacing(p, alignment=WD_ALIGN_PARAGRAPH.CENTER)
                run = p.add_run(f'[图片未找到: {img_path}]')
                set_run_font(run, cn_font='宋体', size=Pt(9), italic=True)
            i += 1
            continue

        # ── 图/表题识别（图X　/表X　/附表X　标题内容） ─────
        if RE_FIGURE_TITLE.match(stripped):
            # 区分图题和表题
            if re.match(r'^(附?表)', stripped):
                write_table_title(doc, stripped)
            else:
                write_figure_title(doc, stripped)
            i += 1
            continue

        # ── 表注/图注识别（注：...） ─────────────
        note_match = RE_TABLE_NOTE.match(stripped)
        if note_match:
            write_table_note(doc, stripped)
            i += 1
            continue

        # ── 数据来源识别 ─────────────
        source_match = RE_FIGURE_NOTE.match(stripped)
        if source_match:
            write_figure_note(doc, stripped)
            i += 1
            continue

        # ── Markdown 图片 ![alt](path) ──────────
        img_match = RE_MD_IMAGE.match(stripped)
        if img_match:
            img_path = img_match.group(2)
            # 支持相对路径（相对于输入文件目录）
            if not os.path.isabs(img_path):
                img_path = os.path.join(input_dir, img_path)
            insert_image(doc, img_path)
            i += 1
            continue

        # ── Markdown 表格 ──────────────────────
        if RE_MD_TABLE_ROW.match(stripped) and not in_references:
            # 收集整个表格
            table_lines = [stripped]
            while i + 1 < len(lines):
                next_line = lines[i + 1].strip()
                if RE_MD_TABLE_ROW.match(next_line) or RE_MD_TABLE_SEP.match(next_line):
                    table_lines.append(next_line)
                    i += 1
                else:
                    break
            # 解析表格
            header_cells = None
            data_rows_cells = []
            for tl in table_lines:
                if RE_MD_TABLE_SEP.match(tl):
                    continue  # 跳过分隔行
                cells = [c.strip() for c in tl.strip('|').split('|')]
                if header_cells is None:
                    header_cells = cells
                else:
                    # 补齐列数
                    while len(cells) < len(header_cells):
                        cells.append('')
                    data_rows_cells.append(cells)
            if header_cells and data_rows_cells:
                write_three_line_table(doc, header_cells, data_rows_cells)
            i += 1
            continue

        # ── 普通正文段落 ─────────────────────
        # 行内 LaTeX 公式 $...$ 转为 Unicode
        body_text = latex_inline_to_unicode(stripped)
        write_body_paragraph(doc, body_text)
        i += 1

    # ── 参考文献输出（保持源文件顺序） ────────────────
    # normalize_draft.py 已完成排序和破折号标记，
    # 此处直接按收集顺序输出，不再重新排序和替换。
    if ref_entries:
        write_reference_title(doc)  # 使用期刊配置的默认标题
        for ref in ref_entries:
            write_reference_entry(doc, ref)

    # ── 作者单位放在参考文献之后 ────────────────
    if author_unit_text:
        write_author_unit(doc, author_unit_text)
    # ── 注入原生脚注并保存 ────────────────
    s = JOURNAL_STYLES[JOURNAL]
    inject_native_footnotes(doc, footnotes_list)
    doc.save(docx_path)
    print(f"Successfully generated {docx_path}（《{s['name']}》体例）")


# ──────────────────────────────────────────────
# --auto-refs: 从正文引注自动生成参考文献
# ──────────────────────────────────────────────

def _build_auto_refs(md_path, whitelist_path):
    """从正文括注中提取所有引文，与 citation_whitelist.json 交叉匹配，
    自动生成排序后的参考文献列表并追加到 md 文件末尾。"""
    with open(md_path, 'r', encoding='utf-8') as f:
        content = f.read()
    with open(whitelist_path, 'r', encoding='utf-8') as f:
        whitelist = json.load(f)

    # 构建查找表：(规范化作者, 年份) → 格式化引用
    wl_lookup = {}
    for item in whitelist:
        key = item.get('cite_key', '').strip()
        formatted = item.get('formatted', '').strip()
        if key and formatted:
            wl_lookup[key] = formatted

    # 从正文提取所有括注中的引文
    # 匹配模式：（作者,年份） 或 (Author,Year)
    cited_keys = set()
    # 中文括注：（...）
    cn_brackets = re.findall(r'（([^）]+)）', content)
    en_brackets = re.findall(r'\(([^)]+)\)', content)
    for bracket in cn_brackets + en_brackets:
        # 分号分隔多条引文
        parts = re.split(r'[;；]', bracket)
        for part in parts:
            part = part.strip()
            # 匹配 作者,年份 或 作者,年份:页码
            if re.search(r'\d{4}', part):
                cited_keys.add(part.split(':')[0].strip())

    # 匹配并收集
    matched = []
    unmatched = []
    for key in sorted(cited_keys):
        if key in wl_lookup:
            matched.append(wl_lookup[key])
        else:
            unmatched.append(key)

    if unmatched:
        print(f"⚠️ {len(unmatched)} 条引文未在白名单中找到匹配：")
        for u in unmatched[:10]:
            print(f"   {u}")
        if len(unmatched) > 10:
            print(f"   ... 还有 {len(unmatched)-10} 条")

    print(f"✅ 自动生成参考文献：{len(matched)} 条")
    return matched


# ──────────────────────────────────────────────
# 编译前飞行检查（硬阻断）
# ──────────────────────────────────────────────

def preflight_check(input_path):
    """
    编译前强制检查：
    1. normalize_draft.py 是否已运行（.normalized 标记文件）
    2. citation_verifier.py 是否已运行并通过（reports/citation_report.txt）
    3. references_formatted.md 是否存在（警告，不阻断）

    返回 (passed: bool, messages: list[str])
    """
    workspace = os.path.dirname(os.path.abspath(input_path))
    errors = []
    warnings_list = []

    # ── 检查1: normalize_draft.py 已运行 ──
    marker_path = os.path.join(workspace, '.normalized')
    if not os.path.exists(marker_path):
        errors.append(
            '❌ 归一化未执行：未找到 .normalized 标记文件。\n'
            '   请先运行: python "...\\normalize_draft.py" final_draft.md'
        )
    else:
        # 检查标记时间是否 ≥ draft 修改时间
        marker_mtime = os.path.getmtime(marker_path)
        draft_mtime = os.path.getmtime(input_path)
        if marker_mtime < draft_mtime:
            errors.append(
                '❌ 归一化已过期：final_draft.md 在归一化后被修改过。\n'
                '   请重新运行: python "...\\normalize_draft.py" final_draft.md'
            )

    # ── 检查2: citation_verifier.py 已运行 ──
    report_path = os.path.join(workspace, 'reports', 'citation_report.txt')
    if not os.path.exists(report_path):
        errors.append(
            '❌ 引文核验未执行：未找到 reports/citation_report.txt。\n'
            '   请先运行: python "...\\citation_verifier.py" --draft final_draft.md --metadata metadata.json --output reports/citation_report.txt'
        )
    else:
        with open(report_path, 'r', encoding='utf-8') as f:
            report_content = f.read()
        if '核验通过' not in report_content and '0 个问题' not in report_content:
            errors.append(
                '❌ 引文核验未通过：reports/citation_report.txt 中存在未解决的问题。\n'
                '   请修正引文问题后重跑 citation_verifier.py 直到 0 个问题。'
            )

    # ── 检查3: references_formatted.md 存在（仅警告） ──
    ref_fmt_path = os.path.join(workspace, 'references_formatted.md')
    if not os.path.exists(ref_fmt_path):
        warnings_list.append(
            '⚠️ 未找到 references_formatted.md（由 zotero_extractor.py 生成）。\n'
            '   建议：参考文献应从此文件复制，而非由 AI 自行格式化，以防止幻觉。'
        )

    # 输出结果
    passed = len(errors) == 0
    messages = errors + warnings_list
    return passed, messages


# ──────────────────────────────────────────────
# CLI 入口
# ──────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='编译 Markdown 为《社会学研究》体例 Word 文档')
    parser.add_argument('input', help='输入 Markdown 文件路径')
    parser.add_argument('output', help='输出 .docx 文件路径')
    parser.add_argument('--metadata', help='元数据 JSON 文件路径', default=None)
    parser.add_argument('--auto-refs', dest='auto_refs', help='citation_whitelist.json 路径，启用自动参考文献生成', default=None)
    parser.add_argument('--skip-preflight', action='store_true',
                        help='跳过编译前飞行检查（仅在用户明确知晓风险时使用）')
    args = parser.parse_args()

    # 固定《社会学研究》体例
    JOURNAL = 'shxyj'
    journal_name = JOURNAL_STYLES[JOURNAL]['name']
    print(f'\n📚 目标期刊：《{journal_name}》 ({JOURNAL})')
    print(f'   引注系统：{JOURNAL_STYLES[JOURNAL]["citation_style"]}')
    print(f'   脚注模式：{JOURNAL_STYLES[JOURNAL]["footnote_mode"]}\n')

    if not os.path.exists(args.input):
        print(f"Error: Input file {args.input} not found.")
        sys.exit(1)

    # ── 编译前飞行检查（硬阻断）──
    if not args.skip_preflight:
        passed, messages = preflight_check(args.input)
        if messages:
            print('=' * 60)
            print('🛭 编译前飞行检查')
            print('=' * 60)
            for msg in messages:
                print(f'\n{msg}')
            print()
        if not passed:
            print('❌ 飞行检查未通过，编译已中止。')
            print('   如需强制编译，请添加 --skip-preflight 参数。')
            sys.exit(1)
        else:
            print('✅ 飞行检查通过\n')

    if not HAS_PYPINYIN:
        print("⚠️ 警告：未安装 pypinyin，中文参考文献排序可能不正确。")
        print("   请运行: pip install pypinyin")

    convert_markdown_to_docx(args.input, args.output, args.metadata)
