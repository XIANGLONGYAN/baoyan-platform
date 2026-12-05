"""Turn-local integration of Diandian answers and their displayed references."""
import asyncio
from copy import deepcopy
from hashlib import sha256
import os
import time
from urllib.parse import urlsplit

from fastapi import HTTPException

from . import mentor_answer, workflow_model as model
from .workflow_models import Composition


def configured_mode():
    return 'diandian' if os.getenv('EXPERIENCE_XHS_SEARCH_MODE', 'notes') == 'diandian' else 'notes'


def question_for(request, goal, planned, data):
    steering = data.get('steering_context', {})
    original = steering.get('original_question') or request.question
    lines = ['用户原问题：' + original]
    if original != request.question:
        lines += ['用户补充：' + text for text in [*steering.get('recent_supplements', []), request.question]]
    labels = dict(school='学校', department='学院', content='所需内容', direction='方向', stage='阶段',
                  time_range='时间', focus='侧重', exclusions='排除')
    conditions = []
    for key, label in labels.items():
        field = goal.get(key, {})
        value = field.get('value')
        if value and field.get('status') not in ('missing','skipped','unrestricted'):
            conditions.append(label + '：' + ('、'.join(map(str,value)) if isinstance(value,list) else str(value)))
    return '\n'.join([*lines, *conditions, '本轮检索问题：' + planned,
                      '请回答上述问题，并列出实际使用的小红书来源链接。'])


async def collect(runtime, row, owner, goal_id, question, data, *, retry=False):
    from .diandian_turn import query_for_workflow
    try:
        pending = asyncio.create_task(query_for_workflow(owner, row['task'], row['id'], question,
                                                         store=runtime.store, retry=retry))
        try:
            touched = time.monotonic()
            while not pending.done():
                await asyncio.wait({pending}, timeout=1)
                if time.monotonic() - touched >= 30:
                    with runtime.store.db() as db:
                        db.execute('UPDATE search_turns SET started=? WHERE owner=? AND task=? AND id=? AND claim=?',
                                   (time.time(), owner, row['task'], row['id'], row['claim']))
                    touched=time.monotonic()
                current = runtime.store.turn(owner, row['task'], row['id'])
                if current['claim'] != row['claim']:
                    raise HTTPException(409, detail={'code':'SEARCH_TURN_REPLACED'})
            receipt = pending.result()
        finally:
            if not pending.done():
                pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
    except HTTPException:
        raise
    except Exception:
        receipt = {'status':'unavailable', 'reason':'DIANDIAN_BROWSER_UNAVAILABLE'}
    references = []
    for ref in receipt.get('references', []):
        if hasattr(ref, 'model_dump'):
            ref = ref.model_dump()
        url = ref.get('url', '')
        parsed = urlsplit(url)
        if parsed.scheme in ('https', 'http') and parsed.hostname and not parsed.username and not parsed.password:
            references.append({'url':url,'title':ref.get('title') or parsed.hostname, 'read_status':ref.get('read_status','source_link')})
    record = dict(goal_id=goal_id, question=question, status=receipt['status'],
                  answer=receipt.get('answer',''), references=references, reason=receipt.get('reason',''),
                  authorization_url=receipt.get('authorization_url'))
    reports = data.setdefault('diandian_reports', [])
    reports[:] = [r for r in reports if r['goal_id'] != goal_id] + [record]
    reason = next((r['reason'] for r in reports if r['reason']), '')
    if reason:
        data.setdefault('platform_reasons', {})['xiaohongshu'] = reason
    else:
        data.setdefault('platform_reasons', {}).pop('xiaohongshu', None)
    return record


def set_status(data):
    ready = [r['status']=='ready' for r in data.get('diandian_reports',[])]
    data.setdefault('platform_status',{})['xiaohongshu'] = ('completed' if ready and all(ready)
                                                        else 'partial' if any(ready) else 'unavailable')


async def integrate(runtime, request, data):
    """Combine reports with existing answers; only citations observed in this turn can be resolved."""
    if data.get('synthesis_budget_stopped'):
        return
    base = deepcopy(data.setdefault('pre_diandian_answers', data.get('answer_blocks', [])))
    reports = data.get('diandian_reports', [])
    ready = [r for r in reports if r['status']=='ready' and r['answer'] and r['references']]
    from .workflow_synthesis_sources import facts_for_synthesis
    facts = facts_for_synthesis(data)
    platforms = {(m['goal_id'],m['doc_id']):m['platform'] for m in facts}
    required_channels = {(m['goal_id'],m['platform']) for m in facts}
    required_channels.update((r['goal_id'],'xiaohongshu') for r in ready)
    # The same accepted claim can have independent original URLs. Preserve those references
    # on its existing answer once, without printing the same claim several times.
    by_doc = {(m['goal_id'],m['doc_id']):m for m in facts}
    for block in base:
        covered_here = {platforms.get((block['goal_id'],c['doc_id'])) for c in block['citations']}
        supported = set()
        for cite in block['citations']:
            material = by_doc.get((block['goal_id'],cite['doc_id']),{})
            supported.update(c['text'] for c in material.get('contributions',[]) if cite['evidence_id'] in c['evidence_ids'])
        for m in facts:
            if m['goal_id']!=block['goal_id'] or m['platform'] in covered_here:
                continue
            if not all(c['text'] in supported for c in m['contributions']):
                continue
            eid=m['contributions'][0]['evidence_ids'][0]
            block['citations'].append(dict(doc_id=m['doc_id'],evidence_id=eid,url=m['url'],label=m['title']))
            covered_here.add(m['platform'])
    covered = {(b['goal_id'],platforms.get((b['goal_id'],c['doc_id']))) for b in base for c in b['citations']}
    if not ready and required_channels <= covered:
        data['answer_blocks'] = base
        return
    citations = {}
    for m in facts:
        for e in m['evidence']:
            c=dict(doc_id=m['doc_id'],evidence_id=e['evidence_id'],url=m['url'],label=m['title'])
            citations[(m['goal_id'],m['doc_id'],e['evidence_id'])]=c
    materials = []
    for block in base:
        for c in block['citations']:
            citations[(block['goal_id'], c['doc_id'], c['evidence_id'])] = c
    appended = []
    for r in ready:
        did = 'dd' + sha256((r['goal_id']+r['question']).encode()).hexdigest()[:20]
        refs = []
        for i, ref in enumerate(r['references'][:20]):
            c = dict(doc_id=did, evidence_id=f'r{i+1}', url=ref['url'], label=ref['title'])
            citations[(r['goal_id'],did,c['evidence_id'])] = c
            refs.append(c)
        materials.append(dict(goal_id=r['goal_id'], doc_id=did, title='小红书点点回答', platform='xiaohongshu',
                              answer=r['answer'][:3500], references=refs))
        appended.append(dict(goal_id=r['goal_id'], text=('本轮整理暂未完成，可查看原文。' if mentor_answer.instructions(request.question) else ('小红书点点：'+r['answer'])[:2000]), citations=refs))
    materials.extend(facts)
    for m in materials:
        platforms[(m['goal_id'],m['doc_id'])]=m['platform']
    def validate(result):
        if not result.answer_blocks:
            raise ValueError('Empty synthesis')
        used = set()
        for block in result.answer_blocks:
            for cite in block.citations:
                key=(block.goal_id,cite.doc_id,cite.evidence_id)
                if key not in citations:
                    raise ValueError('Unknown synthesis citation')
                used.add((block.goal_id,cite.doc_id))
        used_channels = {(g,platforms.get((g,d))) for g,d in used}
        base_docs = {(b['goal_id'],c['doc_id']) for b in base for c in b['citations']}
        if not required_channels <= used_channels or not base_docs <= used:
            raise ValueError('Synthesis omitted independently supported information from a selected source. Include a concrete fact and an exact valid citation for each goal and available source.')
    try:
        result = await model.call('compose', dict(goals=data['scope']['goals'], approved_materials=materials,
            existing_cited_answers=base, coverage_summary={'instructions':'整合每个有可用材料的来源，写出各自独有的事实、准备建议或经验及对应原文引用。只有候选标题、验证页或登录失败的来源不能补写内容。点点提供的是转述与引用索引，不能假称已阅读这些链接或已独立核验；区分官网事实与经验。保留各已列来源，按原始doc_id/evidence_id引用。'+mentor_answer.instructions(request.question)},
            platform_status={}, budget_status={}),'deepseek-flash',Composition,
            model.Budget(active_seconds=22),runtime.runner,validate)
    except Exception:
        # Preserve an attributable fact if a source could not be included in model synthesis.
        for m in facts:
            channel = (m['goal_id'],m['platform'])
            if channel in covered:continue
            claims=m['contributions']
            refs=list(dict.fromkeys(e for claim in claims for e in claim['evidence_ids']))
            appended.append(dict(goal_id=m['goal_id'], text=' '.join(c['text'] for c in claims)[:2000],
                                 citations=[citations[(m['goal_id'],m['doc_id'],e)] for e in refs]))
            covered.add(channel)
        data['answer_blocks'] = [*base, *appended]
        return
    data['answer_blocks'] = [dict(goal_id=b.goal_id, text=b.text, citations=[
        citations[(b.goal_id,c.doc_id,c.evidence_id)] for c in b.citations]) for b in result.answer_blocks]
