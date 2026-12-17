import pytest

from baoyan.modules.information_search.workflow_runtime import (
    _asks_for_official_evidence, _notice_question_excerpt, _other_intake_directory, paragraphs, restrict_to_displayed_people,
)


@pytest.mark.parametrize('question', ['请重新搜索，哪些有官网原文依据？', '哪些有官网原文依据？再找一些',
                                      '换成2027年，哪些有官网原文依据？', '浙江大学哪些有官网原文依据？'])
def test_new_search_cannot_reuse_a_single_notice(question):
    assert not _asks_for_official_evidence(question)


def test_notice_question_only_answers_about_the_complete_redirect_notice():
    quote = '具体安排见各接收院系2026年研究生招生预推免接收工作复试方案'
    doc = dict(platform='official', retrieval_method='browser', title='预推免复试通知',
               body='学校进行复试资格审核。' + quote + '。', text_truncated=False)
    question = '该通知正文有列出材料学院的具体面试题吗？'
    assert _notice_question_excerpt(doc, question) == quote
    assert not _notice_question_excerpt(doc, '该学院面试问什么？')
    for case in [dict(body=doc['body'] + '例如，请介绍项目。'), dict(text_truncated=True),
                 dict(platform='wechat'), dict(retrieval_method='official_index')]:
        assert not _notice_question_excerpt(dict(doc, **case), question)


@pytest.mark.parametrize('year, question, reject', [
    ('2026年', '该通知提到哪些面试题？', True),
    ('2027年', '该通知提到哪些面试题？', False),
    ('2026年到2027年', '两年的方案', False),
    ('', '学校2026年预推免复试方案', True),
    ('', '学校预推免复试方案', False),
])
def test_intake_index_uses_heading_not_year_dropdown(year, question, reject):
    doc = dict(platform='official', body='研招系统\n2027年推免硕士（直博生）学院复试方案\n年度：\n2027\n2026\n2025\n')
    goal = dict(time_range=dict(value=year, status='explicit'))
    assert _other_intake_directory(doc, goal, question) == reject
    assert not _other_intake_directory(dict(doc, platform='zhihu'), goal, question)
    assert not _other_intake_directory(dict(doc, body='2026年推免复试方案\n报名截止时间'), goal, question)


@pytest.mark.parametrize('question', ['其中哪些是官网明确要求的？', '其中哪些材料需要盖章？', '其中哪些条件不能放宽？'])
def test_policy_checks_do_not_lock_search_to_profiles(question):
    assert not restrict_to_displayed_people(question)


@pytest.mark.parametrize('question', ['其中哪些老师还做电化学催化？', '其中哪几位还招生？', '其中有哪些做机器学习？'])
def test_displayed_profiles_remain_scoped(question):
    assert restrict_to_displayed_people(question)


def test_materials_section_keeps_original_scope_and_full_list():
    section = '四、申请材料\n\n请准备以下纸质版材料。\n\n1、申请表；\n\n2、成绩单；\n\n3、排名证明。'
    text = '招生办法\n\n' + section + '\n\n五、下一步\n另行通知。'
    parts = paragraphs(text)
    assert [part['text'] for part in parts] == ['招生办法', section, '五、下一步', '另行通知。']
    assert parts[2]['paragraph_id'] == 'p7'
    assert paragraphs('目录\n四、申请材料\n' + text)[1]['text'] == '四、申请材料'
    for altered in [text.replace('2、', '4、'), text.split('五、')[0],
                    text.replace('排名证明', '证明' * 400), text.replace('2、', '仅直博生：\n2、')]:
        assert all('成绩单' not in p['text'] or '申请表' not in p['text'] for p in paragraphs(altered))


@pytest.mark.parametrize('intro', ['以下材料按1-3项顺序整理成一个PDF。', '共3项材料，上传报名系统。', '合并为一个文件。'])
def test_upload_rule_and_list_share_one_citable_passage(intro):
    section = f'二、申请材料\n\n{intro}\n\n1.申请表；\n2.成绩单；\n3.英语证明。'
    text = section + '\n三、其他要求\n复试另行通知。'
    assert [p['text'] for p in paragraphs(text)] == [section, '三、其他要求', '复试另行通知。']
    if '3项' in intro:
        assert paragraphs(text.replace('3项', '6项'))[0]['text'] == '二、申请材料'


@pytest.mark.parametrize('line', ['学生提交的材料包含但不限于：本科成绩单、外语水平证明。',
                                  '考生须按招生院系要求提交申请材料。'])
def test_material_followup_only_quotes_same_cited_revision(line):
    from types import SimpleNamespace
    from baoyan.modules.information_search.workflow_runtime import _recover_material_question
    goal = dict(goal_id='g1', school=dict(value='合成大学'), time_range=dict(value='2026年'))
    doc = dict(doc_id='d1', goal_id='g1', platform='official', url='https://yz.example.edu.cn/a.htm',
               title='2026年推免办法', body=line, retrieval_method='browser')
    prior = dict(cards=[doc], documents=[doc], scope=dict(goals=[goal]), answer_blocks=[dict(citations=[doc])])
    request = SimpleNamespace(question='只看官网，报名要交哪些材料？直接搜索。', displayed_doc_ids=['d1'])
    data = dict(documents=[doc])
    assert _recover_material_question(prior, goal, request, data)
    assert data['answer_blocks'][0]['text'] == line
    for change in [dict(body='修订' + line), dict(url='https://example.edu.cn/'), dict(text_truncated=True)]:
        assert not _recover_material_question(prior, goal, request, dict(documents=[dict(doc, **change)]))
    for change in [dict(time_range=dict(value='2027')), dict(school=dict(value='另一大学'))]:
        assert not _recover_material_question(prior, dict(goal, **change), request, data)
    assert not _recover_material_question(dict(prior, answer_blocks=[]), goal, request, data)
    request.question = '换一个学校，要交哪些材料？'
    assert not _recover_material_question(prior, goal, request, data)


def test_restore_one_matching_department_application_section():
    from baoyan.modules.information_search.workflow_runtime import _restore_application_section, _reuse_application_section
    section = '四、申请材料\n请提交电子版材料。\n1、申请表\n2、成绩单'
    question = '上海交通大学机械与动力工程学院2026年推免面试需要准备哪些材料？'
    goal = dict(goal_id='g1', school=dict(value='上海交通大学'), department=dict(value='机械与动力工程学院'))
    doc = dict(doc_id='d1', goal_id='g1', title='【推免招生】机械与动力工程学院2026年接收推荐免试研究生预推免办法',
               url='https://me.sjtu.edu.cn/YanJS/mainnotice/7569.html', platform='official',
               retrieval_method='browser', body=section + '\n五、选拔结果', text_truncated=False)
    for docs in [[doc, doc], [dict(doc, title=doc['title'].replace('2026', '2027'))],
                 [dict(doc, url='https://other.edu.cn/form')], [dict(doc, body=section)],
                 [dict(doc, text_truncated=True)], [dict(doc, platform='wechat')]]:
        assert not _restore_application_section(dict(documents=docs), goal, question)
    data = dict(scope=dict(goals=[goal]), raw_question=question, documents=[doc])
    assert _restore_application_section(data, goal, question)
    assert data['synthesis_materials']['d1']['evidence'][0]['quote'] == section
    result = {}
    assert _reuse_application_section(data, goal, 'd1', result)
    assert result['answer_blocks'][0]['text'] == section


def test_application_section_reused_only_with_complete_cited_original_and_same_scope():
    from baoyan.modules.information_search.workflow_runtime import _reuse_application_section
    section = '四、申请材料\n请准备电子版材料。\n1、申请表\n2、成绩单\n3、排名证明'
    url = 'https://example.edu.cn/form'
    goal = dict(goal_id='g1', department=dict(value='管理学院'), time_range=dict(value='2026年'))
    doc = dict(doc_id='d1', goal_id='g1', title='管理学院2026年预推免办法', url=url, platform='official',
               retrieval_method='browser', body=section + '\n五、选拔结果', text_truncated=False)
    card = dict(doc, read_text=doc['body'])
    block = dict(goal_id='g1', citations=[dict(doc_id='d1', url=url)])
    prior = dict(scope=dict(goals=[goal]), raw_question='管理学院2026年推免面试需要准备哪些材料？',
                 cards=[card], documents=[doc], answer_blocks=[block])
    result = {}
    assert _reuse_application_section(prior, goal, 'd1', result)
    assert result['answer_blocks'][0]['text'] == section
    assert result['platform_status'] == {'official': 'reused'}
    assert not _reuse_application_section(prior, dict(goal, department=dict(value='化学学院')), 'd1', {})
    for change in [dict(cards=[card, card]), dict(cards=[dict(card, read_text='原文已变更')]),
                   dict(answer_blocks=[]), dict(documents=[dict(doc, text_truncated=True)]),
                   dict(answer_blocks=[dict(block, citations=[dict(doc_id='d1', url='https://example.edu.cn/other')])])]:
        assert not _reuse_application_section(dict(prior, **change), goal, 'd1', {})


def test_checklist_followup_requires_same_official_source_and_cited_section():
    from types import SimpleNamespace
    from baoyan.modules.information_search.workflow_runtime import _preserve_application_followup
    section = '四、申请材料\n1、申请表\n2、成绩单\n3、排名证明'
    doc = dict(doc_id='d1', platform='official', url='https://example.edu.cn/form', body=section + '\n五、学费')
    assessment = SimpleNamespace(evidence=[SimpleNamespace(evidence_id='e1', quote=section)])
    previous = dict(raw_question='申请材料有什么？', cards=[doc])
    question = '其中哪些是官网明确要求的？'
    def text(q=question, prior=previous, evidence='e1', source=doc):
        blocks = [dict(goal_id='g1', text='申请表', citations=[dict(doc_id='d1', evidence_id=evidence)])]
        _preserve_application_followup(q, prior, [(source, assessment)], blocks)
        return blocks[0]['text']
    assert text() == section
    eligibility = dict(previous, raw_question='接收推免的申请条件是什么？')
    follow = '只看官网，报名要交哪些材料？直接搜索。'
    assert text(q=follow, prior=eligibility) == section
    assert text(q=follow, prior=eligibility, evidence='e2') == '申请表'
    copy = dict(doc, doc_id='d2', body=doc['body'].replace('\n', '\r\n'))
    for duplicate, expected in [(copy, section), (dict(copy, url='https://other.edu.cn'), '申请表'),
                                (dict(copy, body=copy['body'].replace('排名证明', '外语证明')), '申请表')]:
        blocks = [dict(goal_id='g1', text='申请表', citations=[dict(doc_id=k, evidence_id='e1') for k in ('d1', 'd2')])]
        _preserve_application_followup(follow, eligibility, [(doc, assessment), (duplicate, assessment)], blocks)
        assert blocks[0]['text'] == expected
    assert text(q='报名要交哪些材料？只列出需要盖章的。', prior=eligibility) == '申请表'
    assert text(q='其中哪些材料要盖章？') == '申请表'
    assert text(prior=dict(previous, cards=[])) == '申请表'
    assert text(evidence='e2') == '申请表'
    assert text(source=dict(doc, text_truncated=True)) == '申请表'
