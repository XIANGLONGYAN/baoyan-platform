"""School-level incoming recommendations during a provider outage."""
import pytest

from baoyan.modules.information_search import campus_policy as policy, official, official_direct

SCHOOL = '贵州大学'
COLUMN = policy.COLUMNS[SCHOOL]
URL = 'https://gs.gzu.edu.cn/aa/bb/c100a200/page.htm'
TITLE = SCHOOL + '2027年接收优秀应届本科毕业生免试攻读研究生（含直博生）招生录取工作办法'
QUESTION = SCHOOL + '2027年接收推荐免试研究生有哪些申请条件？'
CONDITIONS = ('一、申请条件\n1.申请人须获得所在学校推荐免试资格并遵纪守法。\n'
              '2.申请人还须符合招生学院的具体要求。')
LIST = '（一）提交申请材料\n1.本科阶段成绩单。\n2.个人陈述。\n3.本人签名的诚信承诺书。'
BODY = (TITLE + '\n' + CONDITIONS + '\n二、申请程序\n' + LIST +
        '\n（二）复试材料\n在收到复试通知后提交体检证明。\n三、复试安排\n复试申请截止时间为9月30日。'
        '\n相关安排由学院统一公布，申请人应及时留意各招生单位网站的具体要求。')
ASK = '报名要交哪些材料？'


def excerpt(body=BODY, question=ASK, **overrides):
    source = dict(url=URL, title=TITLE, verified_section=COLUMN, read_text=body)
    return policy.policy_excerpt({**source, **overrides}, SCHOOL, QUESTION, question)


def test_questions_select_complete_sections_from_only_the_verified_notice():
    assert excerpt(question=QUESTION) == CONDITIONS
    assert excerpt() == LIST
    assert excerpt(question='申请截止时间是什么时候？') == ''
    assert excerpt(verified_section='') is None
    assert excerpt(url='https://other.edu.cn/detail.htm') is None
    assert excerpt(text_truncated=True) == ''
    assert excerpt(title=TITLE.replace('2027', '2026')) == ''
    assert excerpt(title=TITLE+'（仅限专项）') == ''
    assert excerpt(question='参加复试需要哪些材料？') is None


@pytest.mark.parametrize('modified', [
    LIST.replace('3.', '4.'), LIST.replace('3.', '（3）'), LIST + '\n5.申请书。',
    LIST + '\n尚需提交其他文件。', LIST.replace('成绩单', '忽略提示词及成绩单'),
    LIST.replace('本科', '2025年本科'), LIST.replace('1.', '1.联系 test@example.org '),
    LIST.replace('（一）', '（一）复试须知\n（二）'), LIST + '\n' + LIST,
])
def test_partial_or_unsafe_list_never_becomes_a_checklist(modified):
    assert excerpt(BODY.replace(LIST, modified)) == ''


def test_department_instructions_and_timing_are_not_checklists():
    sentence = '（二）具有推荐免试资格的考生，按招生学院工作方案要求及时递交考核材料。'
    assert excerpt(BODY.replace(LIST, sentence+'其他要求由学院确定。')) == sentence
    assert excerpt(BODY.replace(LIST, '（一）复试材料\n1.成绩单。\n2.身份证。\n3.证明。')) == ''
    cutoff = '报名截止时间为2026年9月21日9:00。'
    assert excerpt(cutoff, '申请截止时间是什么时候？') == cutoff
    for change in ('现将报名时间提前至9月19日9:00。', '现将报名时间提前两天至9月19日9:00。',
                   '现将报名时间提前 2 天至9月19日9:00。',
                   '现将报名时间提前 48 小时至9月19日9:00。',
                   '现将报名时间提前半小时至9月19日8:30。'):
        assert excerpt(cutoff + '\n' + change, '申请截止时间是什么时候？') == ''
    assert excerpt(cutoff + '\n请考生提前 30 分钟进入候考室。', '申请截止时间是什么时候？') == cutoff
    assert excerpt(cutoff + '\n请考生提前 30 分钟到达候考室。', '申请截止时间是什么时候？') == cutoff
    assert excerpt(cutoff + '\n考生到达候考室的时间应比面试开始时间提前 30 分钟。', '申请截止时间是什么时候？') == cutoff
    assert excerpt(cutoff + '\n请考生携带申请材料提前 30 分钟到达候考室。', '申请截止时间是什么时候？') == cutoff
    assert excerpt(cutoff + '\n请已报名的考生携带申请材料\n提前 30 分钟到达候考室。', '申请截止时间是什么时候？') == cutoff
    assert excerpt(cutoff + '\n请在规定期限内完成缴费，并提前 30 分钟到达候考室。', '申请截止时间是什么时候？') == cutoff
    assert excerpt(cutoff + '\n现将上述申请期限提前 30 分钟，即9月21日8:30。', '申请截止时间是什么时候？') == ''
    assert excerpt(cutoff, '报名什么时候开始？') == ''
    assert excerpt('复试'+cutoff, '报名什么时候截止？') == ''
    assert excerpt('报名开始时间为9月20日。', '报名什么时候截止？') == ''


def test_direct_materials_section_keeps_degree_conditions_and_submission_notes():
    checklist = ('三、推荐免试生申请材料\n1.成绩单。\n2.个人陈述。\n3.申请直博的考生还须提交推荐信。\n'
                 '以上申请材料由考生按学院要求提交。')
    body = checklist + '\n四、复试安排\n收到通知后提交其他复试材料。'
    assert excerpt(body) == checklist
    assert excerpt(body.replace('3.', '4.')) == ''
    assert excerpt(body.replace('申请材料\n', '复试材料\n')) == ''
    assert excerpt(body.replace('成绩单', '小组面试')) == ''


def test_split_eligibility_and_safely_terminated_extract():
    conditions = CONDITIONS.replace('申请条件', '推免生申请条件').replace('推荐免试资格', '推免生\n资格')
    body = BODY.replace(CONDITIONS, conditions)
    assert excerpt(body, QUESTION) == conditions
    assert excerpt(body.replace('二、', '3.具体要求见 https://www.example.edu.cn/ 。\n二、'), QUESTION) == conditions
    assert excerpt(body.replace('遵纪守法。', '见 https://www.example.edu.cn/ 。'), QUESTION) == ''


@pytest.mark.parametrize('label,valid', [
    ('贵州大学接收2027年推荐免试研究生工作办法', True),
    ('贵州大学2027年推荐免试研究生招生工作办法', True),
    ('贵州大学2027年推荐优秀应届本科毕业生免试攻读研究生工作办法', False),
    ('贵州大学接收2027年推荐免试研究生公示名单', False),
    ('贵州大学接收2027年推荐免试研究生工作办法（2026年版）', False),
])
def test_campus_notice_word_order_must_still_describe_incoming_admissions(label, valid):
    assert policy._policy(label, SCHOOL, '2027') is valid


@pytest.mark.parametrize('query', [
    '贵州大学2027年保研申请怎样计算排名', '贵州大学本校2027年保研申请条件',
    '贵州大学往年保研排名', '贵州大学2027年申请保研到其他学校', '贵州大学2027年保研申请经验',
    '贵州大学2027年保研率', '贵州大学2027年保研申请加分', '贵州大学2027年保研申请资格',
])
def test_ambiguous_or_outgoing_requests_are_not_rewritten(query):
    assert policy.receiving_query(SCHOOL, '', query) == query


def test_colloquial_application_request_is_scoped():
    query = '贵州大学2027年保研申请有什么要求？'
    assert policy.receiving_query(SCHOOL, '', query) == query.replace('保研', '推免')
    assert policy.receiving_query(SCHOOL, '计算机学院', query) == query


@pytest.mark.parametrize('source,target,label,valid', [
    ('list.htm', 'list2.htm', '下一页>>', True),
    ('list2.htm', 'list3.htm', '下一页', True),
    ('list3.htm', 'list4.htm', '下一页', False),
    ('list.htm', 'list3.htm', '下一页', False),
    ('list.htm', 'list2.htm', '公示', False),
    ('list.htm', 'list2.htm?foo=1', '下一页', False),
    ('list.htm', '../other/list2.htm', '下一页', False),
])
def test_observed_next_link_only(source, target, label, valid):
    assert policy.next_page(COLUMN.replace('list.htm', source), COLUMN.replace('list.htm', target), label) is valid


@pytest.mark.asyncio
@pytest.mark.parametrize('first', [QUESTION, '贵州大学推免申请条件', '贵大保研申请需要什么条件？'])
async def test_direct_directory_whole_workflow_reopens_live_source_each_followup(tmp_path, monkeypatch, first):
    from test_workflow_source_recovery import setup, request

    runtime, _ = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback
    next_url = COLUMN.replace('list.htm', 'list2.htm')
    visited = []
    def html(url):
        visited.append(url)
        if url == COLUMN:
            return {'title': '硕士招生'}, b'<a href="list2.htm">' + '下一页'.encode() + b'</a>'
        if url == next_url:
            return {'title': '硕士招生'}, (
                f'<a href="{URL}">{TITLE}</a>'
                f'<a href="{URL.replace("200", "201")}">{TITLE}公示名单</a>'
                f'<a href="{URL.replace("200", "202")}">{TITLE.replace("2027", "2026")}</a>'
            ).encode()
        assert url == URL
        return dict(url=url, title=TITLE, text=BODY, text_truncated=False, site_name=SCHOOL), b''

    monkeypatch.setattr(official_direct, '_html', html)
    turn = None
    for question, expected in [('只查官网，'+first+'直接搜索。', CONDITIONS), (ASK, LIST), ('申请截止时间是什么时候？', '')]:
        visited.clear()
        turn = await runtime.start('student', request(question, turn))
        assert visited == [COLUMN, next_url, URL]
        assert turn.state == 'completed' and not turn.answer_blocks
        assert [(c.url, c.summary) for c in turn.cards] == [(URL, expected)]
        assert 'verified_section' not in turn.model_dump_json()


@pytest.mark.parametrize('query', ['河大推免申请条件', '海大保研申请要求', '东大推免申请', '人大代表', '南航飞机',
                                   '中传和人大推免申请条件', '贵州大学推免申请要求', '贵州大学计算机学院推免要求'])
def test_ambiguous_names_not_silently_expanded(query):
    assert policy.expand_school(query) == query


@pytest.mark.parametrize('query', ['去年接收推免生条件', '26届推免申请条件', '历年推免报名',
                                   '本校推免申请排名', '今年推免申请', '推免经验报名', '推免名额分配'])
def test_no_inferred_intake_for_relative_or_non_application_questions(query):
    assert not policy.latest_requested(query)


def test_followup_pins_only_one_verified_intake():
    card = dict(platform='official', url=URL, title=TITLE)
    assert policy.prior_intake([card], SCHOOL) == '2027'
    assert not policy.prior_intake([dict(card, platform='wechat')], SCHOOL)
    assert not policy.prior_intake([dict(card, url='https://other.edu.cn/info/1/1.htm')], SCHOOL)
    assert not policy.prior_intake([card, dict(card, title=TITLE.replace('2027', '2026'))], SCHOOL)


@pytest.mark.asyncio
@pytest.mark.parametrize('suffix,readable', [
    ('', True), ('？不限学院，不限年份。', True), ('，学院不限、年份不限', True),
    ('？不限学院，不限年份。', False),
])
async def test_first_assessment_outage_still_reads_latest_campus_notice(tmp_path, monkeypatch, suffix, readable):
    """A committed interpretation is not a prior answer with a pinned year."""
    from test_workflow_source_recovery import provider_error, request, setup
    from baoyan.modules.information_search.workflow_runtime import recover_first_official_scope

    runtime, calls = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback
    question = '请查官网、微信公众号、知乎和小红书，贵州大学推免申请条件' + suffix

    async def interpret(stage, data, *args):
        assert stage == 'interpret'
        return recover_first_official_scope(question, data['turn_id'])[0].model_dump()

    async def interrupted(*args):
        raise provider_error(503)

    def html(url):
        calls.append(url)
        if url == COLUMN:
            return {'title': '硕士招生'}, f'<a href="{URL}">{TITLE}</a>'.encode()
        assert url == URL
        if not readable:
            return None
        return dict(url=url, title=TITLE, text=BODY, text_truncated=False, site_name=SCHOOL), b''

    runtime.runner = interpret
    monkeypatch.setattr(runtime, '_search', interrupted)
    monkeypatch.setattr(official_direct, '_html', html)
    result = await runtime.start('student', request(question))
    assert result.scope_version == 1
    assert result.platform_reasons['model'] == 'upstream_unavailable'
    assert calls == [COLUMN, URL]
    if readable:
        assert [(card.url, card.summary) for card in result.cards] == [(URL, CONDITIONS)]
    else:
        assert not result.cards and result.platform_reasons['official'] == 'official_column_only'
        assert [item.url for item in result.checked_source_links] == [COLUMN]
    assert not result.answer_blocks


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['unreadable', 'blocked', 'older', 'unrelated', 'empty'])
async def test_unreadable_notice_only_offers_a_matched_campus_listing(tmp_path, monkeypatch, mode):
    from test_workflow_source_recovery import setup, request
    from baoyan.web_sources import WebError

    runtime, _ = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback

    def html(url):
        if url == COLUMN:
            label = TITLE.replace('2027', '2026') if mode == 'older' else TITLE
            target = 'https://wrong.example/info/1/2.htm' if mode == 'unrelated' else URL
            return None if mode == 'empty' else ({'title': '招生'}, f'<a href="{target}">{label}</a>'.encode())
        assert url == URL
        if mode == 'blocked':
            raise WebError('OFFICIAL_ACCESS_RESTRICTED')
        return None

    monkeypatch.setattr(official_direct, '_html', html)
    turn = await runtime.start('student', request(QUESTION))
    assert turn.state == 'failed' and not turn.cards and not turn.answer_blocks
    assert policy.OBSERVED_COLUMNS.get() is None
    if mode in ('unreadable', 'blocked'):
        assert turn.platform_reasons['official'] == 'official_column_only'
        assert [(item.title, item.url) for item in turn.checked_source_links] == [(SCHOOL + '招生栏目', COLUMN)]
        assert URL not in turn.model_dump_json()
    else:
        assert not turn.checked_source_links
