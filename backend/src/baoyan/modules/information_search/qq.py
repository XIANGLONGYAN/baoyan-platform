"""Search QQ notices already delivered to a workbench account."""
import re

from baoyan.modules.message_sources.inbox import allowed, database

TOPICS = (
    ('夏令营',),
    ('预推免', '预报名', '预推免报名'),
    ('招生', '招收', '接收', '名额'),
    ('评价', '口碑', '亲历', '风格', '组里怎么样'),
    ('面经', '面试经历', '面试经验'),
    ('背景', 'bg'),
    ('报名', '截止'),
)
YEAR = re.compile(r'(?<![0-9])20[0-9]{2}(?![0-9])')
TOPIC_PATTERN = re.compile('|'.join(
    sorted({term for terms in TOPICS for term in terms}, key=len, reverse=True)
))
FILLER = re.compile(
    r'帮我(?:查找|查一下|看看)?|请(?:查找|查一下|搜索|看看)?|我想(?:知道|了解|看)?|'
    r'今年|去年|明年|当年|近期|最近|最新|有哪些|有没有|有什么|是否|什么时候|'
    r'帮忙|查找|查一下|看看|搜索|相关|老师|导师|通知|信息|线索|安排|以及|和|与|的|年'
)


def search_terms(query, identity):
    query = query.lower()
    topics = {term for match in TOPIC_PATTERN.findall(query) for terms in TOPICS if match in terms for term in terms}
    years = list(dict.fromkeys(YEAR.findall(query)))
    if identity is None:
        names = FILLER.sub(' ', TOPIC_PATTERN.sub(' ', YEAR.sub(' ', query)))
        required = list(dict.fromkeys(re.findall(r'[^\W_]+', names)))
    else:
        required = [fact.strip().lower() for fact in identity if fact.strip()]
    return required, sorted(topics), years


def search_qq(message_path, owner: str, query: str, *, identity=None):
    required, topics, years = search_terms(query, identity)
    if not owner or not (required or topics or years):
        return []
    conditions = ['instr(lower(content), ?) > 0' for _ in required]
    for alternatives in (topics, years):
        if alternatives:
            conditions.append('(' + ' OR '.join('instr(lower(content), ?) > 0' for _ in alternatives) + ')')
    with database(message_path) as db:
        db.execute('BEGIN')
        groups = sorted(source for source in allowed(owner, db=db) if source.startswith('qq:'))
        if not groups:
            return []
        placeholders = ','.join('?' for _ in groups)
        rows = db.execute(
            f'SELECT id, content, created FROM alerts WHERE owner=? AND source IN ({placeholders}) '
            f'AND {" AND ".join(conditions)} ORDER BY id DESC LIMIT 8',
            (owner, *groups, *required, *topics, *years),
        ).fetchall()
    evidence = []
    for row in rows:
        content = row['content']
        lowered = content.lower()
        first_match = min((offset for term in [*required, *topics, *years] if (offset := lowered.find(term)) >= 0), default=0)
        start = max(0, first_match - 60)
        evidence.append({
            'platform': 'qq',
            'title': 'QQ 群通知',
            'url': f"/research/messages?alert={row['id']}#source-message",
            'excerpt': content[start:start + 500].strip(),
            'read_status': 'readable',
            'match_text': content[:12_000],
            'received_at': row['created'],
        })
    return evidence
