"""Read one user-supplied public WeChat article without a keyword or model call."""
from hashlib import sha256
import re

from .api import InformationQuery, direct_wechat_url, verification_article_url
from .official import URL_PATTERN, WORKFLOW_READ_ALL
from .topic import identity
from .workflow_models import Card, Goal, Query, Value

_READ = re.compile(
    r'(?:请)?(?:帮我|为我)?(?:直接|只|仅)?(?:阅读|读取|查看|打开|读|看)(?:一下|看)?'
    r'(?:这篇|这条|这个|该|以下|下面的)?(?:微信公众号|微信|公众号)?(?:的)?(?:原文|文章|推文|链接)?')


def requested(question):
    matches = URL_PATTERN.findall(question)
    if len(matches) != 1:
        return None
    raw, = matches
    if not raw.isascii() or '://' in raw[8:]:
        return None
    instruction = re.sub(r'\s+', '', question.replace(raw, ' ')).strip('，,:：。；;！!')
    if instruction and not _READ.fullmatch(instruction):
        return None
    # Match the public link accepted by the verification endpoint. In particular
    # do not let an invalid original ever turn into a paid keyword search.
    url = verification_article_url(raw)
    return url if url and direct_wechat_url(url) == url else None


def document(goal_id, url, source):
    from .workflow_runtime import paragraphs

    did = 'd' + sha256((goal_id + str(identity('wechat', url))).encode()).hexdigest()[:20]
    return dict(doc_id=did, goal_id=goal_id, title=source.title, url=url,
                platform='wechat', publisher=source.publisher, body=source.read_text,
                text_truncated=source.text_truncated, paragraphs=paragraphs(source.read_text),
                created_at=source.created_at, retrieval_method=source.retrieval_method,
                wechat_invitation=source.wechat_invitation.model_dump() if source.wechat_invitation else None)


def attach(data, doc):
    """Publish an original-only card, never an assessment or model answer."""
    data.update(cards=[Card(doc_id=doc['doc_id'], goal_id=doc['goal_id'], platform='wechat',
                            title=doc['title'], publisher=doc['publisher'], url=doc['url'],
                            read_text=doc['body'], text_truncated=doc['text_truncated'],
                            retrieval_method=doc['retrieval_method'],
                            wechat_invitation=doc['wechat_invitation']).model_dump()],
                documents=[doc], displayed_doc_ids=[doc['doc_id']], can_continue=True)


async def read(runtime, row, url, data, budget, save):
    from .workflow_runtime import remember_wechat_challenges

    owner, task, turn = row['owner'], row['task'], row['id']
    goal = Goal(goal_id='g1', platforms=Value(value=['wechat'], status='explicit', source='turn:' + turn))
    scope = dict(goals=[goal.model_dump()])
    data.update(platform_status={'wechat': 'searching'}, direct_wechat_url=url)
    save('searching')
    token = WORKFLOW_READ_ALL.set(True)
    try:
        result = await budget.wait(runtime._read_recovery(row, lambda: runtime.execute(
            InformationQuery(query=url, sources=['wechat']), owner, authoritative=True,
        )), timeout=15)
    finally:
        WORKFLOW_READ_ALL.reset(token)

    sources = [s for block in result.blocks for s in block.sources if s.platform == 'wechat']
    source = next((s for s in sources if verification_article_url(s.url) == url), None)
    if (source and source.read_status == 'readable' and source.read_text.strip()
            and source.read_text.strip() != source.title.strip()):
        attach(data, document(goal.goal_id, url, source))
        data['platform_status']['wechat'] = 'completed'
    else:
        reason = next((b.unavailable_reasons['wechat'] for b in result.blocks
                       if 'wechat' in b.unavailable_reasons), 'upstream_unavailable')
        if (not sources and reason == 'verification_required') or (
                len(sources) == 1 and source and source.read_status == 'verification_required'):
            query = Query(goal_id=goal.goal_id, platform='wechat', query='读取原文', source_url=url)
            remember_wechat_challenges(data, query, result)
            reason = 'verification_required'
        elif reason == 'verification_required':
            reason = 'upstream_unavailable'
        data.update(platform_status={'wechat': 'unavailable'}, platform_reasons={'wechat': reason})
    if data.get('wechat_challenges') or data.get('cards'):
        version = runtime.store.commit_confirmed_scope(owner, task, turn, row['claim'], 0, scope, [])
        data.update(scope=scope, scope_version=version, raw_question=url)
    save('completed')
