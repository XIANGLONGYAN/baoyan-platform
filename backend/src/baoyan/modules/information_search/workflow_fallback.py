"""Two bounded official-web attempts after a confirmed search has no deliverable material."""
import hashlib
import re

from fastapi import HTTPException
from httpx import HTTPError
from ..xiaohongshu.connector.model import ModelProtocolError
from baoyan.web_sources import WebError, official_url

from . import workflow_model as model
from .workflow_models import Card, Composition


def term(goal, key):
    field = goal.get(key, {})
    if field.get('status') in ('missing', 'unrestricted', 'skipped'):
        return ''
    value = field.get('value') or ''
    return ' '.join(value) if isinstance(value, list) else value


def refined(goal):
    direction = re.split(r'[，。；;、]|海外经历|就业去向|留学经历|毕业去向', term(goal, 'direction'))[0].strip()
    content = term(goal, 'content')
    topic = '导师' if re.search(r'导师|教师|教授|研究方向|师资', content) else ''
    return ' '.join(filter(None, (term(goal, 'school'), term(goal, 'department'), direction[:36], topic)))


def eligible(scope, platforms):
    return [g for g in scope['goals'] if 'official' in (term(g, 'platforms').split() or platforms)
            and (term(g, 'school') or term(g, 'department'))]


def quoted_passages(parts, goal):
    """Use independently addressable passages for the facts users compare."""
    direction = term(goal,'direction')
    patterns = [pattern for pattern in [re.escape(direction) if direction else '',
        r'研究方向|研究领域|主要研究|主要从事|研究兴趣|研究内容',
        r'海外|访学|留学|访问学者|博士后', r'博士学位|教育(?:经历|背景)|工作经历|任职',
        r'毕业去向|就业|毕业生|校友去向',r'教授|讲师|研究员|博士生导师|硕士生导师'] if pattern]
    selected = {}
    # A labelled "research interests" heading can omit the more precise financed project
    # or publication which demonstrates a cross-disciplinary claim.
    subject = ' '.join(term(goal,key) for key in ('direction','content','focus'))
    words = set(re.findall(r'[a-zA-Z]{2,}',subject.casefold()))
    for run in re.findall(r'[㐀-鿿]{2,}',subject):
        words.update(run[i:i+size] for size in (2,3,4) for i in range(len(run)-size+1))
    words -= {'研究','方向','导师','教师','大学','学院','推荐','项目','领域','课题','教授','官网','原文','问题'}
    ranked = []
    for part in parts:
        text = part['text']
        if len(text)<12 or not re.search(r'基金|主持|课题编号|项目编号|论文题目|doi\b|发[表布]于',text,re.I):
            continue
        matches = [w for w in words if w in text.casefold()]
        if matches:
            ranked.append((sum(len(w) for w in matches),part,matches))
    for _,part,matches in sorted(ranked,key=lambda item:-item[0])[:2]:
        loc=part['text'].casefold().find(max(matches,key=len))
        start=max(0,loc-100)
        selected[part['paragraph_id']]=part['text'][start:start+330]
    for pattern in patterns:
        for index, part in enumerate(parts):
            if re.search(r'\]\([^)]*/list/[^)]*\)',part['text']):
                continue
            match = re.search(pattern,part['text'],re.I)
            if not match:
                continue
            # A heading alone is insufficient. Include the following substantive passage.
            chosen = part
            heading = re.sub(r'[A-Za-z\s：:]', '',part['text'])
            if len(heading) < 12 and index+1<len(parts):
                chosen = next((p for p in parts[index+1:index+4] if len(p['text'])>=12),part)
            start = max(0,match.start()-35) if chosen is part else 0
            excerpt = chosen['text'][start:start+330]
            if '](' in excerpt:
                excerpt = excerpt.split('](',1)[0].lstrip('[').strip()
            if len(excerpt)>=8:
                selected.setdefault(chosen['paragraph_id'],excerpt)
                break
    if not selected:
        chosen = next((p for p in parts if len(p['text'])>=16),parts[0])
        selected[chosen['paragraph_id']]=chosen['text'][:330]
    return selected


async def supplement(runtime, owner, row, request, scope, data, save, failure=None, *, budget=None):
    from .official import WORKFLOW_READ_ALL, DOMAINS
    from .workflow_runtime import paragraphs
    goals = eligible(scope, data.get('selected_platforms', []))
    if not runtime.fallback_search or not goals or re.search(r'第(?:[一二三四五六七八九十]|\d+)篇', request.question):
        return False
    original = runtime.store.initial_question(owner, row['task'])
    excluded = set()
    if request.question.strip() == '再找一些':
        excluded.update(c['url'] for history in runtime.store.completed(owner,row['task']) for c in history.get('cards', []))
    cards, docs, materials = [], [], []
    seen = set()
    snapshots = set()
    attempts = data['web_fallback_attempts'] = []
    if failure:
        data['primary_error_code'] = failure
    budget = budget or model.Budget()
    complete_goals = set()
    for original_mode in (False, True):
        before = len(docs)
        stage = 'web_fallback_original' if original_mode else 'web_fallback_refined'
        save('searching')
        by_query = {}
        for goal in goals:
            if goal['goal_id'] in complete_goals:
                continue
            query = original if original_mode else refined(goal)
            if not query or budget.remaining() <= 0:
                continue
            if query not in by_query:
                token = WORKFLOW_READ_ALL.set(True)
                receipt = dict(stage=stage, query=query, readable=0)
                attempts.append(receipt)
                try:
                    rows = await budget.wait(runtime.fallback_search(owner, query, original_query=original_mode), timeout=32)
                except (WebError, TimeoutError, OSError) as error:
                    rows = []
                    receipt['error'] = getattr(error, 'code', type(error).__name__)
                finally:
                    WORKFLOW_READ_ALL.reset(token)
                by_query[query] = rows
                receipt['readable'] = sum(bool(r.get('read_text')) for r in rows if r.get('read_status') == 'readable')
            for source in by_query[query]:
                url = official_url(source.get('url', ''), DOMAINS)
                body = source.get('read_text', '').strip()
                title = source.get('title', '')
                if not url or source.get('platform') != 'official' or source.get('read_status') != 'readable' or not body or url in excluded or (goal['goal_id'],url) in seen:
                    continue
                if re.search(r'导师|师资|教授|教师', term(goal,'content')):
                    name = re.split(r'[-–—|｜]', title, maxsplit=1)[0].strip()
                    name = name.removeprefix(term(goal,'school')).strip()
                    profile = (name not in ('教授','副教授','讲师','研究员','教师','博士生导师','硕士生导师') and re.fullmatch(r'[\u3400-\u9fff·]{2,6}',name)
                               and re.search(r'教授|讲师|导师|研究员|教师',title+body))
                    directory = re.search(r'教师主页|个人主页|师资(?:介绍|队伍)|导师(?:名单|简介|介绍|名录)|导师$',title)
                    if not (profile or directory):
                        continue
                # Raw question may describe an earlier school or omit the current department.
                # Do not attach earlier material to a changed goal on the strength of query text alone.
                if original_mode and any(value and value not in original and value not in title + body
                                         for value in (term(goal, 'school'), term(goal, 'department'))):
                    continue
                snapshot = (goal['goal_id'],title,re.sub(r'\s+', '', body))
                if snapshot in snapshots:
                    continue
                snapshots.add(snapshot)
                seen.add((goal['goal_id'],url))
                gid = goal['goal_id']
                doc_id = 'd' + hashlib.sha256((gid + url).encode()).hexdigest()[:20]
                parts = paragraphs(body)
                quotations = quoted_passages(parts,goal)
                evidence = [dict(evidence_id=f'{doc_id}-e{i}',paragraph_id=pid,quote=text)
                            for i,(pid,text) in enumerate(quotations.items(),1)]
                text = next(iter(quotations.values()))
                card = Card(doc_id=doc_id,goal_id=gid,title=title or '院校官网原文',url=url,platform='official',
                            summary=text,read_text=body,text_truncated=bool(source.get('text_truncated')))
                cards.append(card.model_dump())
                docs.append(dict(doc_id=doc_id,goal_id=gid,title=card.title,url=url,platform='official',publisher='',
                                 body=body,paragraphs=parts,text_truncated=card.text_truncated,created_at=''))
                materials.append(dict(doc_id=doc_id,goal_id=gid,title=card.title,platform='official',evidence=evidence,
                                      contributions=[dict(text=e['quote'],evidence_ids=[e['evidence_id']]) for e in evidence]))
        if not original_mode and docs[before:]:
            for goal in goals:
                batch = [d for d in docs[before:] if d['goal_id']==goal['goal_id']]
                try:
                    assessed = await runtime._assess_documents(request, goal, batch, budget)
                except (HTTPException, HTTPError, ModelProtocolError, ValueError, TimeoutError, OSError):
                    continue
                for doc, assessment in assessed:
                    if not assessment.satisfies_goal:
                        continue
                    index = next(i for i,c in enumerate(cards) if c['doc_id']==doc['doc_id'])
                    cards[index]['summary'] = ' '.join(c.text for c in assessment.contributions)[:800]
                    materials[index].update(evidence=[e.model_dump() for e in assessment.evidence],
                                            contributions=[c.model_dump() for c in assessment.contributions])
                    complete_goals.add(goal['goal_id'])
            if len(complete_goals)==len(goals):
                break
    data.pop('owner_for_links',None)
    data.pop('read_documents_for_links',None)
    if not cards:
        # Preserve the underlying model failure for diagnostics when both searches are empty.
        return not failure
    citations = {m['doc_id']:(m['goal_id'],{e['evidence_id'] for e in m['evidence']},c) for m,c in zip(materials,cards)}
    blocks = []
    try:
        composed = await model.call('compose',dict(goals=goals,approved_materials=materials[:10],
            coverage_summary={'limitations':'仅据引文汇总已知信息，未核实的推荐条件须标明。'},platform_status={},budget_status={}),
            'deepseek-flash',Composition,budget,runtime.runner)
        for block in composed.answer_blocks:
            valid = all(c.doc_id in citations and citations[c.doc_id][0]==block.goal_id and c.evidence_id in citations[c.doc_id][1] for c in block.citations)
            if valid:
                value=block.model_dump()
                for cite in value['citations']:
                    card=citations[cite['doc_id']][2]
                    cite.update(url=card['url'],label=card['title'])
                blocks.append(value)
    except (HTTPException, HTTPError, ModelProtocolError, ValueError, TimeoutError, OSError):
        pass
    for material, card in zip(materials, cards):
        material = {**material, 'url':card['url']}
        data.setdefault('synthesis_materials',{}).setdefault(material['doc_id'],material)
    prior_cards=data.get('cards',[])
    prior_docs=data.get('documents',[])
    cards=list({c['doc_id']:c for c in [*cards,*prior_cards]}.values())
    docs=list({d['doc_id']:d for d in [*docs,*prior_docs]}.values())
    blocks=[*data.get('answer_blocks',[]), *blocks]
    data.update(cards=cards, documents=docs, answer_blocks=blocks, can_continue=True,
                displayed_doc_ids=[c['doc_id'] for c in cards[:10]],exposed_doc_ids=[c['doc_id'] for c in cards[:10]])
    data.setdefault('platform_status',{})['official']='completed' if len(complete_goals)==len(goals) else 'partial'
    return True
