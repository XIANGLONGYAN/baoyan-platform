"""Public article titles must survive failed reads without becoming evidence."""
import json

import httpx
import pytest

from baoyan.modules.information_search import wechat_leads as leads
from baoyan.modules.information_search.api import SearchBlock, SearchResponse, Source
from baoyan.modules.information_search.topic import identity
from test_search_workflow import Fixture, body, setup


ARTICLE = 'https://mp.weixin.qq.com/s?__biz=example01&mid=7&idx=1'
OTHER = 'https://mp.weixin.qq.com/s/other'
TITLE = '合肥工业大学计算机学院接收推荐免试研究生预报名通知'
QUESTION = '合肥工业大学计算机学院预推免通知'


def goal(name='合肥工业大学', **fields):
    return dict(goal_id='g1', **{k: dict(value=v, status='explicit') for k,v in {'school':name, **fields}.items()})


@pytest.mark.parametrize('topic,title', [
    ('推免', '合工大推荐免试研究生录取办法'),
    ('预推免', TITLE),
    ('预推免', '合肥工业大学推免生预选拔通知'),
    ('夏令营', '合肥工业大学优秀大学生暑期研学营活动通知'),
    ('夏令营', '报名 合肥工业大学优秀大学生夏令营'),
    ('保研经验', '推免经验分享｜合工大录取经历'),
    ('保研面试经验', '合工大推免复试经验'),
])
def test_title_uses_public_topic_variants(topic,title):
    assert leads.related(title,'合肥工业大学'+topic,goal())


def test_dual_interview_request_can_link_to_a_scoped_exam_notice_but_not_claim_its_contents():
    question = '合肥工业大学保研面试经验和考核方式'
    title = '合肥工业大学计算机学院接收2027年推荐免试研究生复试录取工作实施细则'
    data = {}
    leads.remember(data, candidate(ARTICLE, title), question, goal(), set())
    assert data['wechat_candidates'] == [dict(title=title, url=ARTICLE, read_status='excerpt_only')]
    assert 'cards' not in data and 'answer_blocks' not in data
    assert leads.related('合工大推免生综合考核安排', question, goal())
    assert not leads.related(title, '合工大保研面试经验', goal())
    assert not leads.related(title, '合工大只看面试经验，不看考核方式', goal())
    assert not leads.related(title, question, goal(department='数学学院'))
    assert not leads.related(title, question, goal(time_range='2026年'))
    for unrelated in ('复试拟录取名单公示通知', '考核结果公告及安排', '学籍管理通知', '报名通知'):
        assert not leads.related('合工大接收推免生' + unrelated, question, goal())


def test_open_scope_labels_never_become_required_article_words():
    from baoyan.modules.information_search.workflow_models import Value
    from baoyan.modules.information_search.workflow_runtime import apply_patch

    fields = {'school': '合肥工业大学', 'department': '不限学院', 'time_range': '年份不限',
              'direction': '研究方向不限', 'content': '预推免报名'}
    patch = {f'goals.g1.{k}': Value(status='explicit', value=v, source='turn:t') for k, v in fields.items()}
    scope = apply_patch({}, patch, 't', [], {})
    selected = scope['goals'][0]
    for key in ('department', 'time_range', 'direction'):
        assert selected[key] == dict(status='unrestricted', value=None, source='turn:t')
    assert leads.related(TITLE, '合工大预推免报名，不限学院，不限年份', selected)
    new = {'goals.g1.department': Value(status='explicit', value='数学学院', source='turn:t2')}
    specific = apply_patch(scope, new, 't2', [], {})['goals'][0]
    assert not leads.related(TITLE, '限数学学院', specific)
    assert not leads.related('吉林大学计算机学院预推免报名', '合工大预推免', selected)


def test_school_fallback_does_not_hide_public_links_or_report_them_as_full_reads(tmp_path, monkeypatch):
    _, _, runtime = setup(tmp_path, Fixture())
    monkeypatch.setattr(runtime.store, 'initial_question', lambda *_: QUESTION)
    data = dict(
        platform_status={'wechat': 'unavailable', 'zhihu': 'completed', 'official': 'completed'},
        platform_reasons={'wechat': 'verification_required'},
        wechat_candidates=[dict(title=TITLE, url=ARTICLE, read_status='excerpt_only')],
        zhihu_candidates=[dict(title='面经', url='https://zhuanlan.zhihu.com/p/123', read_status='excerpt_only')])
    row = dict(owner='alice', task='test', id='t1', state='completed',
               request=json.dumps({'expected_scope_version': 0}), data=json.dumps(data))
    view = runtime.view(row)
    assert view.platform_status == {'wechat': 'partial', 'zhihu': 'partial', 'official': 'completed'}
    assert view.platform_reasons['wechat'] == 'verification_required'
    assert not view.answer_blocks and view.wechat_candidates[0].url == ARTICLE
    assert json.loads(row['data']) == data
    row['state'] = 'failed'
    assert runtime.view(row).platform_status == data['platform_status']
    assert not runtime.view(row).wechat_candidates


@pytest.mark.parametrize('channel', ['wechat', 'official', 'zhihu', 'xiaohongshu'])
def test_clean_planned_terms_without_changing_concrete_constraints(channel):
    from baoyan.modules.information_search.workflow_models import Query
    from baoyan.modules.information_search.workflow_runtime import combine_keyword_queries

    def cleaned(text):
        q = Query(goal_id='g1', platform=channel, query=text)
        return combine_keyword_queries([q], set(), True)[0].query

    assert cleaned('合工大 不限学院 2027年 推免') == '合工大 2027年 推免'
    assert cleaned('合工大 数学学院 不限年份 保研') == '合工大 数学学院 保研'
    for query in ('学院不限于计算机学院', '不限年份', 'https://test.edu.cn/不限学院', '合工大 不限专业的推免政策'):
        assert cleaned(query) == query


@pytest.mark.parametrize('topic,title,scope', [
    ('预推免', '合肥工业大学接收推荐免试研究生通知', goal()),
    ('夏令营', '合肥工业大学国际生夏令营', goal()),
    ('夏令营', '合肥工业大学国际夏令营', goal()),
    ('夏令营', '合肥工业大学医院专科培训夏令营', goal()),
    ('推免', '杭州电子科技大学推免生招生简章', goal('电子科技大学')),
    ('推免', '2027年西安电子科技大学推免生招生简章', goal('电子科技大学')),
    ('保研经验', '合肥工业大学推免工作通知', goal()),
    ('保研面试', '合肥工业大学统考面试经验', goal()),
    ('保研经验', '西北大学保研经验', goal('北京大学')),
    ('推免', TITLE, goal('北京大学')),
    ('推免', TITLE, goal(department='数学学院')),
    ('推免', TITLE, goal(direction='人工智能')),
    ('推免', TITLE, goal(exclusions=['计算机学院'])),
    ('推免', TITLE, goal(time_range='2027年')),
    ('推免', '2025年'+TITLE, goal(time_range='2027年')),
    ('保研导师', TITLE, goal()),
    ('经验', '合肥工业大学毕业经验', goal()),
])
def test_title_cannot_claim_a_missing_requirement(topic,title,scope):
    assert not leads.related(title,topic,scope)


def candidate(url,title=TITLE):
    return Source(platform='wechat',url=url,title=title,read_status='verification_required',
                  excerpt='索引摘要不能参与回答',publisher='索引信息')


def test_lead_keeps_only_stable_public_parameters_and_same_scope():
    data = {}
    for url in ('https://mp.weixin.qq.com/mp/wappoc_appmsgcaptcha?a=private', 'https://example.org/s/foo',
                ARTICLE+'&pass_ticket=private',ARTICLE+'&sn=abc'):
        leads.remember(data,candidate(url),QUESTION,goal(),set())
    assert data['wechat_candidates']==[dict(title=TITLE,url=ARTICLE,read_status='excerpt_only')]
    assert 'private' not in json.dumps(data)
    second = {}
    leads.remember(second,candidate(ARTICLE+'&sn=def'),QUESTION,goal(),{('g1',identity('wechat',ARTICLE))})
    assert not second


class WechatFixture(Fixture):
    ready = False

    async def model(self, stage, data, choice, schema):
        result=await super().model(stage,data,choice,schema)
        if stage=='interpret':
            result['scope_patch']={f'goals.g1.{k}':dict(status='explicit',source='turn:'+data['turn_id'], value=v)
                for k,v in dict(school='合肥工业大学',department='计算机学院',content='预推免通知',platforms=['wechat']).items()}
        if stage=='queries':
            result={'queries':[dict(goal_id='g1',platform='wechat',query=QUESTION)]}
        return result

    async def execute(self, payload, owner, **kwargs):
        assert payload.sources==['wechat']
        if self.ready:
            assert payload.query==ARTICLE
            source=Source(platform='wechat',url=ARTICLE,title=TITLE,read_status='readable',
                          read_text=TITLE+'。申请时间为2026年11月20日。')
            return SearchResponse(blocks=[SearchBlock(status='evidence',sources=[source],blocked_sources=[],points=[])])
        hits=[candidate(OTHER,'合肥工业大学数学学院预推免通知'),candidate(ARTICLE+'&pass_ticket=private')]
        return SearchResponse(blocks=[SearchBlock(status='source_blocked',sources=hits,points=[],
                              blocked_sources=['wechat'],unavailable_reasons={'wechat':'verification_required'})])


@pytest.mark.asyncio
async def test_only_matched_public_original_survives_until_same_user_retry(tmp_path):
    fixture=WechatFixture()
    owner,app,runtime=setup(tmp_path,fixture)
    request=body(question='只看微信公众号的'+QUESTION)
    path=f"/w/workflow/tasks/{request['task_id']}/turns/{request['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        initial=(await client.post('/w/workflow/turns',json=request)).raise_for_status().json()
        assert initial['state']=='completed' and not initial['cards'] and not initial['answer_blocks']
        assert initial['wechat_candidates']==[dict(url=ARTICLE,title=TITLE,read_status='excerpt_only')]
        assert initial['wechat_verification']['url']==ARTICLE and initial['platform_status']['wechat']=='partial'
        assert 'private' not in json.dumps(initial)
        assert '索引摘要' not in json.dumps(initial,ensure_ascii=False)
        assert all(stage not in ('assess','compose') for stage,_ in fixture.calls)
        assert (await client.get(path)).json()==initial
        owner[0]='other'
        assert (await client.get(path)).status_code==404
        owner[0]='alice'
        fixture.ready=True
        final=(await client.post(path+'/wechat/retry',json={'token':initial['wechat_verification']['token']})).raise_for_status().json()
        assert not final['wechat_candidates']
        assert not final['wechat_verification']
        assert [c['url'] for c in final['cards']]==[ARTICLE]
        assert (await client.get(path)).json()==final


def test_no_prompt_for_unrelated_exchange_programs_and_wrong_universities():
    articles = [candidate(OTHER, '关于新加坡暑期交流的报名通知'),
                candidate(ARTICLE, '合肥工业大学国际夏令营活动'),
                candidate('https://mp.weixin.qq.com/s/wrong', '其他大学优秀大学生夏令营通知')]
    assert not leads.verification_sources(articles, '合工大夏令营', goal())
    assert leads.verification_sources(articles, '导师研究方向', goal()) == articles


def test_broader_verification_only_for_a_scoped_admissions_original():
    valid = candidate(ARTICLE, '合肥工业大学2027年接收推荐免试研究生办法')
    other = candidate(OTHER, '合肥工业大学2026年接收推荐免试研究生办法')
    assert leads.verification_sources(
        [other, valid], '合工大2027年预推免', goal(time_range='2027年')) == [valid]
    assert not leads.related(valid.title, '合工大2027年预推免', goal(time_range='2027年'))


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['VERIFICATION_REQUIRED', 'OFFICIAL_ACCESS_RESTRICTED'])
async def test_workflow_checks_best_school_link_once_and_keeps_unread_titles(monkeypatch, failure):
    from baoyan.modules.information_search import api
    from baoyan.modules.message_sources import wechat_search as ws
    from baoyan.web_sources import WebError

    second = ARTICLE.replace('mid=7', 'mid=8')
    rows = [dict(title='其他大学国际生夏令营报名', url=OTHER),
            dict(title=TITLE, url=ARTICLE), dict(title=TITLE + '补充通知', url=second)]
    seen = []
    async def index(self, query):
        return rows

    def read(url, **_):
        seen.append(url)
        raise WebError(failure)

    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    monkeypatch.setattr(ws.NativeWeb, 'search', index)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    token = api.WORKFLOW_READ_ALL.set(True)
    try:
        block = await api.build_block('student', None, '合肥工业大学 预推免 报名', None,
                                      platforms=['wechat'])
    finally:
        api.WORKFLOW_READ_ALL.reset(token)
    assert seen == [ARTICLE]
    assert [row.url for row in block.sources] == [OTHER, ARTICLE, second]
    assert all(not row.read_text and not row.wechat_invitation for row in block.sources)
    challenges = [row.url for row in block.sources if row.read_status == 'verification_required']
    assert challenges == ([ARTICLE] if failure == 'VERIFICATION_REQUIRED' else [])
    data = {}
    for row in block.sources:
        leads.remember(data, row, QUESTION, goal(), set())
    assert [item['url'] for item in data['wechat_candidates']] == [ARTICLE, second]


@pytest.mark.asyncio
async def test_no_unrelated_verification_popup_or_repeated_search_when_index_misses(tmp_path):
    class Unrelated(WechatFixture):
        async def execute(self, payload, owner, **kwargs):
            self.searches.append(payload)
            return SearchResponse(blocks=[SearchBlock(status='source_blocked',
                sources=[candidate(OTHER,'其他大学国际暑期交流团')],points=[],blocked_sources=['wechat'],
                unavailable_reasons={'wechat':'verification_required'})])

    fixture=Unrelated()
    _,app,_=setup(tmp_path,fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        result=(await client.post('/w/workflow/turns',json=body(question='只看微信公众号的'+QUESTION))).raise_for_status().json()
        assert result['state']=='completed' and result['platform_reasons']['wechat']=='verification_required'
        assert not result['wechat_verification'] and not result['wechat_candidates']
        assert len(fixture.searches)==1
