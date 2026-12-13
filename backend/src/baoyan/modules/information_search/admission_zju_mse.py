"""External recommendation applications listed by Zhejiang's materials college."""
import asyncio
import re

from .admission_documents import safe_publication_text
from .admission_segments import _valid_days, checklist_only

UNIT = ('浙江大学', '材料科学与工程学院')
SECTION = 'https://mse.zju.edu.cn/mstjyjs/listm.htm'
_TITLE = re.compile(r'材料学院关于(20\d\d)年外校免试研究生招生(?:的第\d+号)?通知')
_DETAIL = re.compile(r'https://mse\.zju\.edu\.cn/20\d\d/\d{4}/c\d+a\d+/pagem?\.htm')


def requested(question):
    from .official import query_scope

    school, unit, _, topic = query_scope(question)
    if (school != UNIT[0] or unit not in (UNIT[1], '材料学院')
            or len(set(re.findall(r'20\d\d', question))) > 1):
        return False
    # A general or on-campus question does not establish eligibility for the
    # external track. Read this column for its dated call only when requested.
    checklist = checklist_only(topic)
    if not checklist:
        if not ('外校' in topic and re.search(r'推荐免试|免试|推免', topic)):
            return False
        topic = re.sub('报名时间|什么时候|何时|日期|时间|截止|截至', '', topic)
    # Do not interpret a negation, a named programme, other cohort, applicant
    # population or degree-specific requirement as a general external call.
    rest = re.sub(r'20\d\d[年级届]?|外校|接收|推荐免试|推免|免试|研究生|招生|通知|公告|申请|报名|'
                  r'需要|哪些|什么|材料|清单|提交|准备|请问|请|有|的|是|要|[？?，。、\s]', '', topic)
    return not rest and bool(re.search(r'外校|推免|免试|研究生招生', topic))


def _checklist(text):
    if not text or not safe_publication_text(text) or re.search(r'作废|延期|更正|撤销|变更|取消报名', text):
        return ''
    rows = text.splitlines()
    headers = [i for i, row in enumerate(rows) if re.fullmatch(r'[一二三四五六七八九十]+、上传材料', row)]
    if len(headers) != 1:
        return ''
    start, = headers
    entries = rows[start + 1:]
    if not entries or not re.fullmatch(r'请按顺序将以下材料合成一个PDF文档[^。]{0,56}上传报名系统[：:]', entries[0]):
        return ''
    for idx, line in enumerate(entries[1:], 1):
        if not line.startswith(f'（{idx}）') or not line.endswith(('；', '。')):
            return ''
        if line.endswith('。'):
            if idx < 2 or idx == len(entries) - 1 or not re.match(r'如因报名系统|[一二三四五六七八九十]+、', entries[idx + 1]):
                return ''
            part = '\n'.join(entries[:idx+1])
            if len(part) > 560 or re.search(r'博士|直博|本校|本院|统考|@|电话|姓名[：:]|证件号|身份证号|排名[：:]?\d|学号|名单|邮箱|地址|编号|\d{6}', part):
                return ''
            return part
    return ''


def owns(page, department, school):
    title, url = page.get('title', ''), page.get('url', '')
    match = _TITLE.fullmatch(title)
    return ((school, department) == UNIT and page.get('_verified_external_intake') == (title, url)
            and page.get('verified_section') == SECTION and _DETAIL.fullmatch(url)
            and page.get('site_name') == ''.join(UNIT) and not page.get('text_truncated')
            and bool(match and page['text'].removeprefix(title + '\n').startswith(
                f'材料学院{match[1]}年接收外校免试研究生') and _checklist(page['text'])))


async def discover(load, links, html, imprint, directory, years, skip):
    if len(years) > 1:
        return []
    if years:
        year, = years
        listing = await load(links, SECTION)
    else:
        # Pin an undated follow-up to the intake currently listed by the
        # master's office. Never fall back to a previous annual call.
        primary, listing = await asyncio.gather(load(links, directory), load(links, SECTION))
        year = max((year for _, title, _ in primary or []
                    for year in re.findall(r'(20\d\d)年硕士研究生招生', title)), default=None)
    if not year or any(year in t and re.search(r'更正|作废|变更|延期|撤销', t) for _, t, _ in listing or []):
        return []
    choices = [(url, title) for url, title, anchor in listing or []
               if (m := _TITLE.fullmatch(title)) and m[1] == year and _DETAIL.fullmatch(url)
               and title == anchor.text().strip() and anchor.parent and 'news_title' in anchor.parent.attrs.get('class', '').split()]
    if len(choices) != 1:
        return []
    url, title = choices[0]
    if url in skip or not (item := await load(html, url)):
        return []
    page, raw = item
    if (page['title'] != title or page['url'] != url or not imprint(raw, ''.join(UNIT))
            or page.get('site_name') not in (None, '', ''.join(UNIT))
            or not re.search(r'\[浙江大学关于' + year + r'年接收外校推荐免试研究生工作安排的通知\]'
                             r'\(https?://www\.grs\.zju\.edu\.cn/yjszs/[\w./-]+\.htm\)', page['text'])):
        return []
    page = dict(page, site_name=''.join(UNIT), verified_section=SECTION, _verified_external_intake=(title, url))
    return [page] if owns(page, UNIT[1], UNIT[0]) else []


def summary(source, query, displayable):
    if (not _TITLE.fullmatch(source['title']) or source.get('text_truncated')
            or not _DETAIL.fullmatch(source.get('url', '')) or not requested(query)
            or (source.get('invitation') or {}).get('source_url') != SECTION):
        return ''
    from .official import query_scope
    part = _checklist(source['read_text'])
    # Keep the application population and intake explicit in the excerpt, too.
    lead = re.match(r'材料学院20\d\d年接收外校免试研究生[^，,\n。]{0,76}', source['read_text'])
    if not part or not lead or not displayable(lead[0]) or not _valid_days(lead[0]):
        return ''
    if not checklist_only(query_scope(query)[-1]):
        return lead[0] if '报名时间' in lead[0] else ''
    return lead[0] + '\n…\n' + part if displayable(part) else ''
