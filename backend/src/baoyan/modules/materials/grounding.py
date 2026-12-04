"""Presentation-only normalization; never turn writing instructions into student facts."""
import re

FORMAL_CONTENT = ('正文只写正式材料内容，不插入解释性括注、写作规则或“讲述提示”。'
                  '例如“不代表学历或学位情况”“自述为有大致兴趣，非已掌握领域”等解释只放待核对信息区。'
                  '保留正式内容中的尚未确认、拟、计划、兴趣等真实状态，不将意向改为能力或将计划改为完成。')


def separate_writing_notes(text):
    """Move a narrow set of editorial annotations, never strip factual qualifiers."""
    notes = []
    def remove(match):
        notes.append(match[0].strip('（）() \t\n-*'))
        return ''
    text = re.sub(r'[（(](?:不代表学历或学位情况|(?:自述为[^（）()\n]{0,100})?非已掌握领域)[）)]', remove, text)
    text = re.sub(r'(?m)(?:^[ \t]*(?:[-*+>]\s*)?)?(?:\*\*)?讲述提示(?:\*\*)?[：:](?:\*\*)?[^\n]*(?:\n|$)', remove, text)
    return text, notes


def clean_material(result, evidence):
    notes = []
    result.title = clean_generated_text(result.title, evidence, notes=notes).strip()
    result.body = clean_generated_text(result.body, evidence, notes=notes).strip()
    result.missing_information = list(dict.fromkeys([*notes, *result.missing_information]))[:25]
    return result


def strip_evidence_ids(text, evidence):
    ids = {item.id for item in evidence}
    if not ids:
        return text
    token = r'(?<![A-Za-z0-9_])(?:' + '|'.join(re.escape(i) for i in sorted(ids, key=len, reverse=True)) + r')(?![A-Za-z0-9_])'
    # Remove a whole citation only if every endpoint belongs to this request's evidence.
    group = rf'{token}(?:\s*[,，、;；–—~～-]\s*{token})*'
    text = re.sub(rf'[（(\[]\s*{group}\s*[）)\]]', '', text)
    text = re.sub(rf'{group}', '', text)
    return text


def clean_generated_text(text, evidence, *, notes=None):
    text, removed = separate_writing_notes(text)
    if notes is not None:
        notes.extend(removed)
    text = strip_evidence_ids(text, evidence)
    # Internal semantic field names (target_time, accepted_methods...) never belong in a material.
    field = r'[a-z]+(?:_[a-z]+)+'
    def placeholder(m):
        inner = re.sub(r'[（(]\s*' + field + r'\s*[）)]', '', m[0])
        return re.sub(r'(?<![A-Za-z0-9_])' + field + r'(?![A-Za-z0-9_])\s*[，,：:]?', '', inner)
    text = re.sub(r'【待补充[^】]*】', placeholder, text)
    return re.sub(r'[（(]\s*' + field + r'\s*[）)]', '', text)


def without_structure(text):
    # Require punctuation or whitespace after a number; 2024年 and 89.6分 remain facts.
    prefix = (r'(?m)^(?P<head>[ \t]*(?:>[ \t]*)?(?:#{1,6}[ \t]+)?(?:[-*+][ \t]+)?)'
              r'(?:[（(][0-9一二三四五六七八九十百]+[）)]\s*'
              r'|[一二三四五六七八九十百]+[、．.]\s*'
              r'|\d+(?:\.\d+)+(?:[.、．](?!\d)|(?=\s))\s*'
              r'|\d+[.、．](?!\d)\s*)')
    return re.sub(prefix, r'\g<head>', text)


def expand_month_ranges(text):
    # An omitted year is inherited only inside a syntactically complete month interval.
    def expand(m):
        # YYYY-MM-DD is an ISO date, not a month range with an omitted year.
        if m['sep'] == '-' and m['range'] == '-' and not m['month'] and not m['last']:
            return m[0]
        return f'{m["year"]}年{m["start"]}月 至 {m["year"]}年{m["end"]}月'
    return re.sub(
        r'(?<!\d)(?P<year>(?:19|20)\d{2})\s*(?P<sep>年|[./-])\s*(?P<start>0?[1-9]|1[0-2])'
        r'\s*(?P<month>月?)\s*(?P<range>至|到|[–—~～-])\s*(?P<end>0?[1-9]|1[0-2])(?!\d)\s*(?P<last>月?)',
        expand, text)


QUANTITY = re.compile(r'(?<![\d.])\d+(?:\s*(?:至|到|[–—~～-])\s*\d+)?\s*(?:分钟|字|词|段|项|页|秒)(?![A-Za-z0-9_])')


def without_requested_quantities(text, requirements):
    # Keep the unit and the whole range attached. "800字" cannot authorize "均分800".
    def key(value):
        return re.sub(r'至|到|[–—~～-]', '-', re.sub(r'\s+', '', value))
    allowed = {key(m[0]) for m in QUANTITY.finditer(requirements)}
    def replace(match):
        if key(match[0]) not in allowed:
            return match[0]
        start = max(text.rfind(mark, 0, match.start()) for mark in '。！？；\n') + 1
        end = re.search(r'[。！？；\n]', text[match.end():])
        clause = text[start:match.end() + end.start() if end else len(text)]
        # Counts in a writing instruction cannot authorize a completed student achievement.
        if re.search(r'已完成|完成了|已开展|已发表|获得|获奖|发表|承担|主持', clause):
            return match[0]
        if match[0].rstrip().endswith('项') and not re.search(r'选择|选取|选出|列出|列举|挑选|展开|举例|撰写|提纲|建议', clause):
            return match[0]
        return ''
    return QUANTITY.sub(replace, text)


def merge_usage(first, second):
    return {key: first.get(key, 0) + second.get(key, 0) for key in first.keys() | second.keys()}


REWRITE = ('上一稿未通过事实检查。根据rejected中的reason和sentence重写完整稿件；'
           '只使用原始证据，保留否定、未知、意向和计划时态，删除无据事实和联系方式。'
           '不要在正文中写检查过程、内部字段名或证据编号；保持指定的输出结构。')
