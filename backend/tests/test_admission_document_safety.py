"""Offline regression of safe admission document fallbacks."""
from threading import Event

import pytest

from baoyan.modules.information_search import admission_documents as docs
from test_admission_documents import DETAIL, FORM, LABEL, LIST, RULES, SCHOOL, TITLE, UNIT, bulletin, word_file


def load(**options):
    return docs.read_publication(LIST, SCHOOL, UNIT, '2030', **options)


def pdf_with_text(monkeypatch, content):
    original = docs.direct_read

    def read(url, domains, **kwargs):
        if url == RULES:
            return dict(title='1/4', text=content, text_truncated=False)
        return original(url, domains, **kwargs)

    monkeypatch.setattr(docs, 'direct_read', read)


@pytest.mark.parametrize('text', [
    '依据《' + TITLE + '》的规定，现公布考核结果。',
    '参考文献\n' + TITLE + '\n一、其他说明',
    TITLE + '（附件：复试名单）\n李小甲',
    TITLE + '\n复试名单\n李小甲',
    TITLE + '\n报名号\n姓 名\n123456 李小甲',
    TITLE + '\n考生编号 姓名 报考专业\n123456 李小甲',
    TITLE + '\n考生编号：\n100230\n李小甲',
    TITLE + '\n姓名：李小甲\n学号：202601',
    TITLE + '\n联系方式：１３８－００００－００００',
])
def test_never_ingest_adjacent_roster_or_cited_heading(monkeypatch, bulletin, text):
    pdf_with_text(monkeypatch, text)
    assert load() is None and FORM not in bulletin[1]


def test_actual_page_counter_layout_and_general_requirements_are_valid(monkeypatch, bulletin):
    text = ('1/4\n1/4\n' + TITLE.replace('实施细则', '\n实施细则') +
            '\n根据《学校工作办法》现通知如下：\n一、申请条件\n进入复试名单的考生须寄送身份证复印件。')
    pdf_with_text(monkeypatch, text)
    assert load()['text'].startswith(text)


@pytest.mark.parametrize('fields', [
    ['1.姓名：李小甲', '2.考生编号：202601'],
    ['1.成绩单', '2.证明', '序号', '姓名', '1 李小甲'],
    ['1.申请表', '2.证明', '电话：138 0000 0000'],
])
def test_invalid_personal_checklist_does_not_replace_rules(bulletin, fields):
    files, _ = bulletin
    files[FORM] = ('application/octet-stream', word_file([LABEL, *fields]))
    assert '材料清单' not in load()['text']


@pytest.mark.parametrize('label', [TITLE+'更正通知', '关于《'+TITLE+'》的补充说明', TITLE+'（修订版）'])
def test_unresolved_amendment_does_not_fall_back_to_old_rules(bulletin, label):
    files, calls = bulletin
    mime, body = files[LIST]
    files[LIST] = mime, body.replace(b'<main>', ('<main><a href="/new.htm">' + label + '</a>').encode())
    with pytest.raises(docs.WebError) as error:
        load()
    assert error.value.code == 'OFFICIAL_PUBLICATION_AMENDED' and calls == [LIST]
    hits = [{'url': DETAIL, 'title': TITLE}, {'url': DETAIL + '?new', 'title': label}]
    assert docs.safe_publication_hits(hits, SCHOOL, UNIT, '2030') == []


@pytest.mark.parametrize('target,after', [
    (DETAIL, b'https://[invalid.example.edu.cn/file.pdf'),
    (LIST, b'/web/viewer.html?file=/files/roster.pdf'),
])
def test_invalid_link_never_reopens_another_document(bulletin, target, after):
    files, calls = bulletin
    before = b'/public/rules.pdf' if target == DETAIL else b'/year/page.htm'
    mime, body = files[target]
    files[target] = mime, body.replace(before, after)
    assert load() is None
    assert calls == ([LIST] if target == LIST else [LIST, DETAIL])


def test_filter_only_independent_scoped_html_hits():
    good = {'url': DETAIL, 'title': TITLE}
    others = [dict(good, url=link) for link in (
        RULES, RULES.upper(), FORM, RULES+'.old.pdf', DETAIL+'?file=stale%2epdf',
        'https://cs.example.edu.cn/web/viewer.html', 'https://cs.example.edu.cn/download.jsp?id=1',
    )]
    others += [dict(good, title=label) for label in (
        TITLE + '复试名单', TITLE.replace('2030', '2028'), TITLE.replace(UNIT, '其他学院'), TITLE+'公示',
    )]
    assert docs.safe_publication_hits([*others, good], SCHOOL, UNIT, '2030') == [good]


def test_slow_optional_checklist_does_not_displace_current_rules(monkeypatch, bulletin):
    started, released, finished = Event(), Event(), Event()

    def blocked(*args):
        started.set()
        try:
            released.wait(2)
            return 'late'
        finally:
            finished.set()

    monkeypatch.setattr(docs, '_checklist', blocked)
    try:
        page = load(timeout=0.35)
        assert '两小时' in page['text'] and 'late' not in page['text']
        assert started.is_set() and not finished.is_set()
    finally:
        released.set()
        finished.wait(1)


def test_no_new_requests_after_budget_expiry(monkeypatch, bulletin):
    stamps = iter([0, 1])
    monkeypatch.setattr(docs, 'monotonic', lambda: next(stamps))
    assert load(timeout=0.5) is None
    assert bulletin[1] == [LIST]


@pytest.mark.parametrize('label', [
    TITLE.replace('实施细则', '报名补充通知'),
    TITLE.replace('实施细则', '复试安排更正通知'),
    TITLE.replace('实施细则', '专项计划补充通知'),
    TITLE.replace('实施细则', '材料提交补充说明'),
    TITLE.replace(UNIT, '其他学院') + '更正通知',
    TITLE.replace('2030', '2029') + '更正通知',
])
def test_another_stage_or_programme_does_not_supersede_the_rule(bulletin, label):
    files, _ = bulletin
    mime, body = files[LIST]
    files[LIST] = mime, body.replace(b'<main>', ('<main><a href="/new.htm">' + label + '</a>').encode())
    assert '两小时' in load()['text']
    rule = {'url': DETAIL, 'title': TITLE}
    assert docs.safe_publication_hits([rule, {'url': DETAIL + '?new', 'title': label}],
                                      SCHOOL, UNIT, '2030') == [rule]


def test_old_index_must_not_return_when_only_amendment_is_listed(bulletin):
    files, calls = bulletin
    mime, body = files[LIST]
    files[LIST] = mime, body.replace(TITLE.encode(), (TITLE + '更正通知').encode())
    with pytest.raises(docs.WebError) as error:
        load()
    assert error.value.code == 'OFFICIAL_PUBLICATION_AMENDED' and calls == [LIST]


def test_ambiguous_duplicate_checklists_leave_primary_rules_intact(bulletin):
    files, calls = bulletin
    mime, body = files[DETAIL]
    second = '<a href="/public/new.docx">' + LABEL + '</a>'
    files[DETAIL] = mime, body.replace(b'</main>', second.encode() + b'</main>')
    assert '两小时' in load()['text']
    assert calls == [LIST, DETAIL, RULES]
