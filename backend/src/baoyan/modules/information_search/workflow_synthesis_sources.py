"""Prepare attributable source facts without promoting unverified candidates to evidence."""
import json

def candidate_instructions(data):
    if not data.get('zhihu_candidates'):
        return ''
    return ('已检索到知乎候选链接。候选标题不作证据，不概括未读内容，也不声称未找到知乎分享。'
            '只写有正文证据的结论，省略检索状态。')


def original_instructions(doc_ids):
    if not doc_ids:
        return ''
    return ('用户指定且有证据的原文逐篇提取事实并分别引用，即使它们同属一个平台。'
            '区分不同导师，不把名单相邻行或其他人的经历混在一起。原文 doc_id 为'
            + '、'.join(doc_ids) + '。')


def capture(data, pairs):
    materials = data.setdefault('synthesis_materials', {})
    from .workflow_models import Card
    for doc, assessment in pairs:
        card=Card(doc_id=doc['doc_id'],goal_id=doc['goal_id'],title=doc['title'],url=doc['url'],
                  platform=doc['platform'],publisher=doc.get('publisher',''),invitation=doc.get('invitation'),
                  wechat_invitation=doc.get('wechat_invitation'),summary=' '.join(c.text for c in assessment.contributions)[:800],
                  read_text=doc['body'],retrieval_method=doc.get('retrieval_method'),text_truncated=bool(doc.get('text_truncated')))
        # A live read can supersede this turn's cached copy at the same URL.
        # Keep the accepted body with its claims even if final composition fails.
        for key, item in (('documents', doc), ('cards', card.model_dump())):
            rows = data.setdefault(key, [])
            for index, row in enumerate(rows):
                if row['doc_id'] == doc['doc_id']:
                    rows[index] = item
                    break
            else:
                rows.append(item)
        materials[doc['doc_id']] = dict(doc_id=doc['doc_id'],goal_id=doc['goal_id'],title=doc['title'],
            platform=doc['platform'],url=doc['url'], evidence=[e.model_dump() for e in assessment.evidence],
            contributions=[c.model_dump() for c in assessment.contributions])


def facts_for_synthesis(data):
    """Select a bounded, balanced set of quoted claims across goals and sources."""
    cited = _previous_citations(data.get("pre_diandian_answers", []))
    grouped = {}
    card_order={c['doc_id']:i for i,c in enumerate(data.get('cards',[]))}
    items=sorted(data.get('synthesis_materials', {}).values(), key=lambda m:card_order.get(m['doc_id'],len(card_order)))
    for item in items:
        key = (item['goal_id'], item['doc_id'])
        evidence = {e['evidence_id']: e for e in item.get('evidence', []) if e.get('quote', '').strip()}
        facts = [c for c in item.get('contributions', []) if c['text'].strip() and c['evidence_ids']
                 and set(c['evidence_ids']) <= evidence.keys()]
        if not facts:
            continue
        ids = {eid for fact in facts for eid in fact['evidence_ids']} | cited.get(key, set())
        grouped.setdefault((item['goal_id'], item['platform']), []).append(dict(
            doc_id=item['doc_id'], goal_id=item['goal_id'], title=item['title'], platform=item['platform'], url=item['url'],
            evidence=[dict(evidence_id=eid, quote=e['quote']) for eid, e in evidence.items() if eid in ids],
            contributions=facts))
    result = []
    for index in range(3):
        for values in grouped.values():
            if len(values)>index:
                result.append(values[index])
    # Preserve additional user-supplied originals without widening ordinary sampling.
    requested = set(data.get('requested_original_ids', []))
    for values in grouped.values():
        result.extend(m for m in values[3:] if m['doc_id'] in requested or (m['goal_id'], m['doc_id']) in cited)
    return result


def _previous_citations(blocks):
    cited = {}
    for block in blocks:
        for c in block['citations']:
            cited.setdefault((block['goal_id'], c['doc_id']), set()).add(c['evidence_id'])
    return cited


def fit_composition(payload, limit, requested):
    """Budget whole supported claims, keeping each goal/source and every pinned original."""
    def size(value):
        return len(json.dumps(value, ensure_ascii=False))

    # Leave room for a schema correction when it is possible without losing coverage.
    target = limit - 900
    if size(payload) <= target:
        return payload
    previous = _previous_citations(payload.get('existing_cited_answers', []))
    grouped = {}
    pinned = set()
    originals = payload['approved_materials']
    minima = []
    for index, m in enumerate(originals):
        key = (m['goal_id'], m['doc_id'])
        group = (m['goal_id'], m['platform'])
        grouped.setdefault(group, []).append(index)
        if key in previous or key[1] in requested or 'references' in m:
            pinned.add(index)
        if 'references' in m:
            # A numbered report and its source index stay together.
            minima.append(m)
            continue
        def bundle(claim):
            ids = previous.get(key, set()) | set(claim['evidence_ids'])
            return dict(m, contributions=[claim], evidence=[e for e in m['evidence'] if e['evidence_id'] in ids])
        minima.append(min(map(bundle, m['contributions']), key=size))
    sizes = [size(m) for m in minima]
    required = pinned.copy()
    for indexes in grouped.values():
        if not pinned.intersection(indexes):
            required.add(indexes[0])
    room = limit - size(dict(payload, approved_materials=[])) + 2
    needed = sum(sizes[i] + 2 for i in required)
    if needed > room:
        # A lower ranked source may still fit with all its evidence.
        required = pinned.copy()
        for indexes in grouped.values():
            if not pinned.intersection(indexes):
                required.add(min(indexes, key=sizes.__getitem__))
        needed = sum(sizes[i] + 2 for i in required)
    if needed > room:
        return payload  # No honest full coverage possible; use normal budget fallback.
    room = max(0, room - needed - 900)
    selected = {i: minima[i] for i in required}
    order = [group[n] for n in range(max(map(len, grouped.values()), default=0))
             for group in grouped.values() if n < len(group)]
    for i in order:
        if i not in selected and sizes[i] + 2 <= room:
            selected[i] = minima[i]
            room -= sizes[i] + 2
    for i in order:
        if i in selected:
            extra = size(originals[i]) - sizes[i]
            if extra <= room:
                selected[i] = originals[i]
                room -= extra
    return dict(payload, approved_materials=[selected[i] for i in order if i in selected])
