"""Turn-local integration of Diandian answers and their displayed references."""
import asyncio
from copy import deepcopy
from hashlib import sha256
import json
import os
import re
import time

from fastapi import HTTPException

from . import mentor_answer, workflow_model as model
from .workflow_models import Composition
from .public_terms import public_terms


def configured_mode():
    mode = os.getenv('EXPERIENCE_XHS_SEARCH_MODE')
    if mode in ('notes', 'diandian'):
        return mode
    return 'diandian' if os.getenv('XHS_DIANDIAN_ENABLED') == '1' else 'notes'


def question_for(request, goal, planned, data):
    steering = data.get('steering_context', {})
    original = steering.get('original_question') or request.question
    lines = ['用户原问题：' + public_terms(original)]
    if original != request.question:
        lines += ['用户补充：' + clean for text in [*steering.get('recent_supplements', []), request.question]
                  if (clean := public_terms(text))]
    labels = dict(school='学校', department='学院', content='所需内容', direction='方向', stage='阶段',
                  time_range='时间', focus='侧重', exclusions='排除')
    conditions = []
    for key, label in labels.items():
        field = goal.get(key, {})
        value = field.get('value')
        if value and field.get('status') not in ('missing','skipped','unrestricted'):
            conditions.append(label + '：' + ('、'.join(map(str,value)) if isinstance(value,list) else str(value)))
    return '\n'.join([*lines, *map(public_terms, conditions), '本轮检索问题：' + public_terms(planned),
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
    return record_report(data, goal_id, question, receipt)


def record_report(data, goal_id, question, receipt):
    from .diandian import citation_url
    references = []
    for ref in receipt.get('references', []):
        if hasattr(ref, 'model_dump'):
            ref = ref.model_dump()
        url = citation_url(ref.get('url'))
        if url and (ref.get('title') or '').strip():
            references.append({'url':url,'title':ref['title'], 'read_status':ref.get('read_status','source_link')})
    record = dict(goal_id=goal_id, question=question, status=receipt['status'],
                  answer=receipt.get('answer',''), references=references, reason=receipt.get('reason',''),
                  authorization_url=receipt.get('authorization_url'))
    if record['status'] == 'ready' and (not record['answer'].strip() or not references):
        record.update(status='unavailable', reason='DIANDIAN_REFERENCES_MISSING', answer='', references=[])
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


_SECTION = re.compile(r'(?m)(?=^(?:#{1,6}\s+|[📋🔬📝🎯⚠📌]|[一二三四五六七八九十]+、))')
_EXAMPLE = re.compile(r'(?m)(?=^(?:\*\*)?(?:例|案例|示例)\s*[一二三四五六七八九十\d]+[：:、.])')
_NOTICE = re.compile(r'使用的来源链接|信息可靠性说明|通知中的原文摘录|学院规定(?:/|层面)|文件要求|强制要求')


def _admission_report(report, question, goal):
    """Select experiences before paraphrasing can erase their admissions track."""
    answer = report['answer']
    refs = list(enumerate(report['references'][:20], 1))
    tracks = model._admission_tracks({'question': question}, goal)
    # A comparison can mention multiple tracks even with an inherited stage.
    if len(tracks) != 1 or len(model._admission_tracks({'question': question}, {})) > 1:
        return answer, refs
    topic = question + str(goal.get('content') or '')
    if re.search('导师|课题组|教授|研究方向', topic) and not re.search('面试|复试|考核|招考|录取', topic):
        return answer, refs
    target = tracks[0]
    other = [t for t in model._TRACKS if t != target]
    allow_camp = model._camp_requested(question, goal)
    if target == model._TRACKS[0] and not allow_camp:
        other.append(re.compile('夏令营'))

    def conflicting(text):
        text = model._EXCLUDED_TRACK.sub('', text)
        return any(t.search(text) for t in other)

    def matches(text):
        return target.search(model._EXCLUDED_TRACK.sub('', text)) or (allow_camp and '夏令营' in text)

    # Keep the original receipt and reference numbers intact, including gaps.
    refs = [(n, ref) for n, ref in refs if not conflicting(ref['title']) or matches(ref['title'])]
    text = re.sub('[\u200b\u200c\u200d\ufeff]', '', answer)
    if not conflicting(text):
        return answer, refs
    output = []
    for section in _SECTION.split(text):
        if not section.strip():
            continue
        heading = section.splitlines()[0]
        if _NOTICE.search(heading):
            continue
        if not conflicting(section):
            output.append(section)
            continue
        examples = _EXAMPLE.split(section)
        if len(examples) > 1:
            # In a mixed set, an unlabeled example cannot be reassigned to the
            # user's stage. Keep the title and all paragraphs of each valid case.
            kept = [example for example in examples[1:] if not conflicting(example)
                    and not _NOTICE.search(example.splitlines()[0])
                    and (matches(example) or matches(heading))]
            if kept:
                output.extend([examples[0] if not conflicting(examples[0]) else '', *kept])
            continue
        # In unnumbered prose the next sentence often continues the same
        # story. A new stage or heading starts a fresh context.
        excluded = False
        for line in re.split(r'\n|(?<=[；;。！？])(?=[^；;。！？\n]{0,22}(?:统考|考研|保研|推免|夏令营|直博))', section):
            if conflicting(line):
                if not matches(line):
                    excluded = True
                continue
            if matches(line):
                excluded = False
            if not excluded:
                output.append(line)
    # A leftover heading must not force the model to invent a source fact.
    selected = '\n'.join(output).strip()
    if not any(line.strip() and not _SECTION.match(line) for line in selected.splitlines()):
        return '', refs
    return selected, refs


def _key(ref):
    from urllib.parse import urlsplit
    from .diandian import citation_url, is_note

    url = citation_url(ref.get('url') or '')
    if not url:
        return ''
    # The access token and entry path may change for the same note. Keep other
    # websites' content query parameters intact. Never copy access URLs to history keys.
    key = re.search(r'/([a-f0-9]{24})(?:/|$)', urlsplit(url).path) if is_note(url) else None
    return sha256((key[1] if key else url).encode()).hexdigest()


def remember_shown(data, old, matching):
    # Called only for explicit continuation, on completed turns of this owner/task.
    for report in old.get('diandian_reports') or []:
        if not isinstance(report, dict):
            continue
        gid = report.get('goal_id')
        if (gid not in matching or report.get('status') != 'ready' or not report.get('answer')
                or not report.get('references') or not old.get('raw_question')
                or any(not isinstance(ref, dict) or not ref.get('title') for ref in report['references'])):
            continue
        answer, refs = _admission_report(report, old['raw_question'], matching[gid])
        if answer.strip() and refs:
            seen = data.setdefault('previous_report_keys', {}).setdefault(gid, [])
            seen.extend(key for _, ref in refs if (key := _key(ref)) and key not in seen)


def _scoped_report(data, report, question, goal, *, display=False):
    answer, refs = _admission_report(report, question, goal)
    if not answer.strip():
        return '', []
    seen = data.get('previous_report_keys', {}).get(report['goal_id'])
    if not seen or question.strip() != '再找一些':
        return answer, refs
    fresh = [(i, ref) for i, ref in refs if _key(ref) not in seen]
    if not fresh or len(fresh) == len(refs):
        return (answer if fresh else ''), fresh
    # Never reattribute an old paragraph to the remaining URL. Accept only a
    # stand-alone sentence ending in an unambiguous original citation number.
    indices = {i for i, _ in fresh}
    lines, used = [], set()
    for line in answer.splitlines():
        mark = re.fullmatch(r'[^。\[\]【】！？!?]{4,260}[。！？!?]?\s*\[(\d{1,2})\][。！？!?]?', line.strip())
        if mark and int(mark[1]) in indices:
            lines.append(line)
            used.add(int(mark[1]))
    return '\n'.join(lines), fresh if display else [(i, ref) for i, ref in fresh if i in used]


def prepare_display(data, question):
    """Scope a decoded view only. Keep archived sources and original citation indices intact."""
    goals = {g['goal_id']: g for g in data.get('scope', {}).get('goals', [])}
    changed = links_only = False
    for report in data.get('diandian_reports', []):
        if report['status'] != 'ready':
            continue
        answer, refs = _scoped_report(data, report, question, goals.get(report['goal_id'], {}), display=True)
        if refs:
            links_only |= not answer.strip()
            report.update(answer=answer, references=[ref for _, ref in refs])
        else:
            report.update(status='unavailable', reason='DIANDIAN_NO_MATCH', answer='', references=[])
            changed = True
    if changed:
        set_status(data)
        data.setdefault('platform_reasons', {}).setdefault('xiaohongshu', 'DIANDIAN_NO_MATCH')
    if links_only:
        data.setdefault('platform_status', {})['xiaohongshu'] = 'partial'
        data.setdefault('platform_reasons', {}).setdefault('xiaohongshu', 'assessment_unavailable')


def _merge_stamp(request, blocks, materials):
    """Reuse only this turn's validated answer with unchanged cited source material."""
    originals = {(m['goal_id'], m['doc_id']): m for m in materials}
    keys = {(b['goal_id'], c['doc_id']) for b in blocks for c in b['citations']}
    turn = getattr(request, 'turn_id', None)
    if not turn or not keys or not keys <= originals.keys():
        return None
    signed = [str(request.task_id), str(turn), request.question, blocks, [originals[k] for k in sorted(keys)]]
    return sha256(json.dumps(signed, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


async def integrate(runtime, request, data, *, before_call=None):
    """Combine reports with existing answers; only citations observed in this turn can be resolved."""
    base = deepcopy(data.setdefault('pre_diandian_answers', data.get('answer_blocks', [])))
    reports = data.get('diandian_reports', [])
    goals = {g['goal_id']: g for g in data.get('scope', {}).get('goals', [])}
    ready = []
    for report in reports:
        if report['status'] != 'ready' or not report['answer'] or not report['references']:
            continue
        answer, refs = _scoped_report(data, report, request.question, goals.get(report['goal_id'], {}))
        if answer and refs:
            ready.append({**report, 'answer': answer, 'references': refs})
    from .workflow_synthesis_sources import facts_for_synthesis, fit_composition, original_instructions
    facts = facts_for_synthesis(data)
    platforms = {(m['goal_id'],m['doc_id']):m['platform'] for m in facts}
    requested_ids = set(data.get('requested_original_ids', []))
    required_docs = {(g,d) for g,d in platforms if d in requested_ids}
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
    covered_docs = {(b['goal_id'],c['doc_id']) for b in base for c in b['citations']}
    covered = {(g,platforms.get((g,d))) for g,d in covered_docs}
    if not ready and required_channels <= covered and required_docs <= covered_docs:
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
        for index, ref in r['references']:
            c = dict(doc_id=did, evidence_id=f'r{index}', url=ref['url'], label=ref['title'])
            citations[(r['goal_id'],did,c['evidence_id'])] = c
            refs.append(c)
        materials.append(dict(goal_id=r['goal_id'], doc_id=did, title='小红书来源材料', platform='xiaohongshu',
                              answer=r['answer'], references=refs))
        answer = '小红书原文链接，暂未纳入总结。'
        appended.append(dict(goal_id=r['goal_id'], text=answer, citations=refs))
    materials.extend(facts)
    for m in materials:
        platforms[(m['goal_id'],m['doc_id'])]=m['platform']
    def validate(result):
        if not result.answer_blocks:
            raise ValueError('Empty synthesis')
        used = set()
        for block in result.answer_blocks:
            if '点点' in block.text or 'diandian' in block.text.casefold():
                raise ValueError('Present findings without naming upstream services')
            for cite in block.citations:
                key=(block.goal_id,cite.doc_id,cite.evidence_id)
                if key not in citations or key not in shown:
                    raise ValueError('Unknown synthesis citation')
                used.add((block.goal_id,cite.doc_id))
        used_channels = {(g,platforms.get((g,d))) for g,d in used}
        if not required_channels <= used_channels or not (covered_docs | required_docs) <= used:
            raise ValueError('Synthesis omitted independently supported information from a selected source. Include a concrete fact and an exact valid citation for each goal and available source.')
    def preserve_supported_results():
        previous = base
        # A newly verified article can fail to merge even after other sources succeeded.
        # The previous merge, if still valid, precedes any later fallback-only additions.
        saved = data.get('validated_merge', {})
        prior = data.get('answer_blocks', [])[:saved.get('count', 0)]
        if prior and saved.get('stamp') and _merge_stamp(request, prior, materials) == saved['stamp']:
            previous = prior
            covered_docs.update((b['goal_id'], c['doc_id']) for b in prior for c in b['citations'])
            covered.update((g, platforms.get((g, d))) for g, d in covered_docs)
            appended[:] = [b for b in appended if (b['goal_id'], 'xiaohongshu') not in covered]
        if appended:
            data.setdefault('platform_status', {})['xiaohongshu'] = 'partial'
            data.setdefault('platform_reasons', {}).setdefault('xiaohongshu', 'assessment_unavailable')
        # Preserve an attributable fact if a source could not be included in model synthesis.
        for m in facts:
            channel = (m['goal_id'],m['platform'])
            key = (m['goal_id'],m['doc_id'])
            if channel in covered and (key not in required_docs or key in covered_docs):
                continue
            lines = []
            for claim in m['contributions']:
                if len(' '.join([*lines, claim['text']])) > 2000:
                    break
                lines.append(claim['text'])
            refs=list(dict.fromkeys(e for claim in m['contributions'][:len(lines)] for e in claim['evidence_ids']))
            appended.append(dict(goal_id=m['goal_id'], text=' '.join(lines),
                                 citations=[citations[(m['goal_id'],m['doc_id'],e)] for e in refs]))
            covered.add(channel)
        data['answer_blocks'] = [*previous, *appended]
    if data.get('synthesis_budget_stopped'):
        preserve_supported_results()
        return
    scope_note = ''
    if any(re.search('不同学院|跨学院|其他学院|不专指', report['answer']) for report in ready):
        scope_note = ('材料提到不同学院时，仅可概括为“有不同学院的考生提到”，不要扩大为全校或各学院通行要求。'
                      '只问某个学院时，省略其他学院的具体题目、专业名与流程，不归给该学院。')
    try:
        payload = dict(question=request.question, goals=data['scope']['goals'], approved_materials=materials,
            existing_cited_answers=base, coverage_summary={'instructions':'整合每个有可用材料的来源，写出各自独有的事实、准备建议或经验及对应原文引用。只有候选标题、验证页或登录失败的来源不能补写内容。小红书来源材料包含转述与引用索引，不能假称已阅读这些链接或已独立核验；区分官网事实与经验。保留各已列来源，按原始doc_id/evidence_id引用。直接呈现结论，不提上游助手名称、采集过程或系统说明。'+scope_note+original_instructions(sorted(d for _,d in required_docs))+mentor_answer.instructions(request.question)},
            platform_status={}, budget_status={})
        budget = model.Budget(active_seconds=22, before_call=before_call)
        payload = fit_composition(payload, model.context_limit('compose', budget), requested_ids)
        shown = {(m['goal_id'], m['doc_id'], e['evidence_id']) for m in payload['approved_materials']
                 for e in m.get('references', m.get('evidence', []))}
        result = await model.call('compose', payload, 'deepseek-flash', Composition, budget, runtime.runner, validate)
    except Exception as exc:
        from .workflow_source_recovery import provider_problem
        if problem := provider_problem(exc):
            data.setdefault('platform_reasons', {})['model'] = problem
        preserve_supported_results()
        return
    data['answer_blocks'] = [dict(goal_id=b.goal_id, text=b.text, citations=[
        citations[(b.goal_id,c.doc_id,c.evidence_id)] for c in b.citations]) for b in result.answer_blocks]
    if stamp := _merge_stamp(request, data['answer_blocks'], materials):
        data['validated_merge'] = dict(count=len(data['answer_blocks']), stamp=stamp)
    if ready and data.get('platform_reasons', {}).get('xiaohongshu') == 'assessment_unavailable':
        data['platform_reasons'].pop('xiaohongshu')
        set_status(data)
