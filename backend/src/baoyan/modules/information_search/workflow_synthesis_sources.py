"""Prepare attributable source facts without promoting unverified candidates to evidence."""
def capture(data, pairs):
    materials = data.setdefault('synthesis_materials', {})
    from .workflow_models import Card
    for doc, assessment in pairs:
        if doc['doc_id'] not in materials:
            data.setdefault('documents',[]).append(doc)
            card=Card(doc_id=doc['doc_id'],goal_id=doc['goal_id'],title=doc['title'],url=doc['url'],
                      platform=doc['platform'],publisher=doc.get('publisher',''),invitation=doc.get('invitation'),
                      wechat_invitation=doc.get('wechat_invitation'),summary=' '.join(c.text for c in assessment.contributions)[:800],
                      read_text=doc['body'],text_truncated=bool(doc.get('text_truncated')))
            data.setdefault('cards',[]).append(card.model_dump())
        materials[doc['doc_id']] = dict(doc_id=doc['doc_id'],goal_id=doc['goal_id'],title=doc['title'],
            platform=doc['platform'],url=doc['url'], evidence=[e.model_dump() for e in assessment.evidence],
            contributions=[c.model_dump() for c in assessment.contributions])


def facts_for_synthesis(data):
    """Select a bounded, balanced set of quoted claims across goals and sources."""
    grouped = {}
    card_order={c['doc_id']:i for i,c in enumerate(data.get('cards',[]))}
    items=sorted(data.get('synthesis_materials', {}).values(), key=lambda m:card_order.get(m['doc_id'],len(card_order)))
    for item in items:
        evidence = {e['evidence_id']:e for e in item.get('evidence',[]) if e.get('quote')}
        facts = []
        for c in item.get('contributions',[]):
            cited = [evidence[eid] for eid in c['evidence_ids'] if eid in evidence]
            if cited and c['text'].strip():
                facts.append(dict(text=c['text'][:400], evidence_ids=[e['evidence_id'] for e in cited[:3]]))
        if not facts:continue
        ids = {eid for f in facts[:4] for eid in f['evidence_ids']}
        grouped.setdefault((item['goal_id'],item['platform']),[]).append(dict(
            doc_id=item['doc_id'],goal_id=item['goal_id'],title=item['title'],platform=item['platform'],url=item['url'],
            evidence=[dict(evidence_id=eid,quote=e['quote'][:320]) for eid,e in evidence.items() if eid in ids],
            contributions=facts[:4]))
    result = []
    for index in range(3):
        for values in grouped.values():
            if len(values)>index:
                result.append(values[index])
    return result
