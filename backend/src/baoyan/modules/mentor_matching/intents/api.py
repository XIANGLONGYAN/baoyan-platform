"""Additive owner-bound choices; old discovery/outreach contracts stay intact."""
import copy
import csv
import io
import json
from uuid import UUID, NAMESPACE_URL, uuid5
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from baoyan.web_sources import WebError, official_url
from ..discovery import CandidateRead, SourceSnapshot
from ..provenance import personal_homepage, repair_intent_homepage
from ..candidate_identity import saved_candidate
from .handoff import for_outreach, matches
from . import homepage as homepage_service
from ..outreach.schemas import Start, Job
from ..outreach.store import Conflict as OutreachConflict
from .schemas import Create, Edit, Intent, IntentPage, Link, Related, Prepare, Export, Coverage, CoverageSchool, Reorder, HomepageRead, HomepageDraft
from .store import Conflict


def create_router(store, discoveries, outreach, materials, applications, owner_dependency, enqueue, library=None, network_enqueue=None):
    router = APIRouter(prefix='/web-api/mentor-intents', tags=['mentor-intents'])
    from .collaboration_store import NetworkStore
    from .collaboration_api import create_router as network_router
    networks = NetworkStore(store)
    router.include_router(network_router(networks, store, owner_dependency, network_enqueue))

    def require(owner, identifier):
        row = store.get(owner, identifier)
        if not row:
            raise HTTPException(404, detail={'code': 'INTENT_NOT_FOUND'})
        return repair_intent_homepage(row)

    def conflict(error):
        return HTTPException(409, detail={'code': str(error)})

    @router.get('', response_model=IntentPage)
    def listing(owner: str = Depends(owner_dependency), query: str = Query(default='', max_length=160),
                school: str = Query(default='', max_length=150), tag: str = Query(default='', max_length=30),
                state: str = Query(default='active', pattern='^(active|archived|all)$'),
                sort: str = Query(default='priority', pattern='^(priority|position|name|school|recent)$'),
                offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=1000)):
        all_rows = store.all(owner)
        active = sum(not r['preferences']['archived'] for r in all_rows)
        rows = []
        for r in all_rows:
            p, target = r['preferences'], r['target']
            personal = p.get('personal_info') or {}
            target = target | {key: personal.get(key) or target[key] for key in ('name', 'school', 'department')}
            text = ' '.join([target['name'], target['school'], target['department'], target['fit_reason'], p['note'], *p['tags']]).casefold()
            if state != 'all' and p['archived'] != (state == 'archived'):
                continue
            if query.casefold().strip() not in text or school.strip() and school.strip() != target['school'] or tag.strip() and tag.strip() not in p['tags']:
                continue
            rows.append(r)
        keys = {
            'priority': lambda r: (-r['preferences']['priority'], r['preferences']['position'], r['id']),
            'position': lambda r: (r['preferences']['position'], -r['preferences']['priority'], r['id']),
            'name': lambda r: ((r['preferences'].get('personal_info') or {}).get('name') or r['target']['name'], r['id']),
            'school': lambda r: ((r['preferences'].get('personal_info') or {}).get('school') or r['target']['school'], r['id']),
            'recent': lambda r: (r['updated_at'], r['id']),
        }
        rows.sort(key=keys[sort], reverse=sort == 'recent')
        return IntentPage(items=[store.public(r) for r in rows[offset:offset+limit]], total=len(rows), active=active, archived=len(all_rows)-active)

    @router.post('', response_model=Intent, status_code=201)
    def create(payload: Create, owner: str = Depends(owner_dependency)):
        try:
            old = store.replay(owner, 'create', payload)
            if old:
                return store.public(old)
            if payload.library_id:
                from ..library.repository import LibraryError
                if library is None:
                    raise HTTPException(503, detail={'code': 'LIBRARY_UNAVAILABLE'})
                try:
                    mentor = library.detail(payload.library_id, payload.dataset_version)
                except LibraryError as error:
                    raise HTTPException(error.status, detail={'code': error.code}) from None
                profile = mentor['profile']
                target = CandidateRead(name=mentor['name'], school=mentor['institution'], department=mentor.get('department') or '',
                    identity_evidence=[], research_evidence=[], fit_reason=str(profile.get('directions') or ''),
                    preparation='', profile_fact_ids=[], unknowns=mentor.get('warnings', [])).model_dump(mode='json')
                snapshot = dict(origin='library', library_id=payload.library_id, dataset_version=mentor['dataset_version'],
                    target=target, homepage=official_url(str(profile.get('official_profile') or '')) or '', sources=[], profile_facts=[])
            elif payload.discovery_id:
                job = discoveries.get(payload.discovery_id, owner)
                if not job:
                    raise HTTPException(404, detail={'code': 'DISCOVERY_NOT_FOUND'})
                candidates = job['result'].get('candidates', [])
                if job['status'] in ('queued', 'running') or payload.candidate_index >= len(candidates):
                    raise HTTPException(409, detail={'code': 'INTENT_TARGET_UNAVAILABLE'})
                target = CandidateRead.model_validate(saved_candidate(job['result'], payload.candidate_index)).model_dump(mode='json')
                refs = {q['source_id'] for q in target['identity_evidence']+target['research_evidence']}
                sources = [SourceSnapshot.model_validate(s).model_dump(mode='json') for s in job['result'].get('sources', []) if s['id'] in refs]
                if {s['id'] for s in sources} != refs or not target['identity_evidence']:
                    raise HTTPException(409, detail={'code': 'INTENT_NO_EVIDENCE'})
                homepage = personal_homepage(target, sources)
                target['official_profile'] = homepage or None
                snapshot = dict(origin='discovery', discovery_id=str(payload.discovery_id), candidate_index=payload.candidate_index,
                                profile_revision=job['request']['profile_revision'], profile_hash=(job.get('_profile') or {}).get('profile_hash'),
                                target=target, homepage=homepage, match_question=job['request']['question'],
                                profile_facts=[f for f in job['result'].get('profile_facts', []) if f['id'] in target['profile_fact_ids']],
                                sources=sources, _profile=copy.deepcopy(job['_profile']))
            else:
                manual = payload.manual
                target = CandidateRead(name=manual.name, school=manual.school, department=manual.department,
                                       identity_evidence=[], research_evidence=[], fit_reason=manual.research,
                                       preparation='请先通过官网查找核对身份和研究依据。', profile_fact_ids=[],
                                       unknowns=['本人手工登记；身份、研究方向和当年招生均未核验。']).model_dump(mode='json')
                snapshot = dict(origin='manual', target=target, homepage=manual.homepage, sources=[], profile_facts=[])
            return store.public(store.create(owner, payload, snapshot))
        except Conflict as error:
            raise conflict(error) from None

    @router.get('/coverage', response_model=Coverage)
    def coverage(owner: str = Depends(owner_dependency)):
        rows = store.all(owner)
        grouped = {}
        all_urls = set()
        for row in rows:
            school = row['target']['school']
            group = grouped.setdefault(school, {'count': 0, 'manual': 0, 'urls': set(), 'dates': []})
            group['count'] += 1
            group['manual'] += row['origin'] == 'manual'
            for source in row['sources']:
                group['urls'].add(source['url'])
                all_urls.add(source['url'])
                group['dates'].append(source['fetched_at'])
        return Coverage(saved_targets=len(rows), source_pages=len(all_urls), schools=[
            CoverageSchool(school=school, saved_targets=g['count'], manual_targets=g['manual'],
                           source_pages=len(g['urls']), last_fetched_at=max(g['dates']) if g['dates'] else None)
            for school, g in sorted(grouped.items())])

    @router.get('/compare', response_model=list[Intent])
    def compare(ids: list[UUID] = Query(min_length=2, max_length=4), owner: str = Depends(owner_dependency)):
        if len(set(ids)) != len(ids):
            raise HTTPException(422, detail={'code': 'INTENT_DUPLICATE_SELECTION'})
        return [store.public(require(owner, identifier)) for identifier in ids]

    @router.post('/export')
    def export(payload: Export, owner: str = Depends(owner_dependency)):
        ids, format = payload.ids, payload.format
        if len(set(ids)) != len(ids):
            raise HTTPException(422, detail={'code': 'INTENT_DUPLICATE_SELECTION'})
        rows = [store.public(require(owner, identifier)).model_dump(mode='json') for identifier in ids]
        if format == 'json':
            content = json.dumps({'schema': 'mentor-intents.v1', 'private_data': True, 'items': rows}, ensure_ascii=False, indent=2)
            media = 'application/json'
        else:
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(['意向编号', '姓名', '院校', '院系', '本人优先级', '标签', '私人备注', '归档', '来源', '保存时画像版本', '资料状态'])
            def safe(value):
                value = str(value)
                return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value
            for r in rows:
                t, p = r['target'], r['preferences']
                writer.writerow([safe(v) for v in [r['id'], t['name'], t['school'], t['department'], p['priority'], '、'.join(p['tags']), p['note'], p['archived'], r['homepage'], r['profile_revision'] or '', '仅保留已有资料，招生待核实']])
            content, media = '\ufeff' + buffer.getvalue(), 'text/csv'
        return Response(content, media_type=media, headers={'Content-Disposition': f'attachment; filename="mentor-intents.{format}"', 'Cache-Control': 'no-store'})

    @router.post('/reorder', response_model=list[Intent])
    def reorder(payload: Reorder, owner: str = Depends(owner_dependency)):
        try:
            return [store.public(row) for row in store.reorder(owner, payload)]
        except Conflict as error:
            raise conflict(error) from None

    @router.get('/{identifier}', response_model=Intent)
    def read(identifier: UUID, owner: str = Depends(owner_dependency)):
        return store.public(require(owner, identifier))

    @router.patch('/{identifier}', response_model=Intent)
    def edit(identifier: UUID, payload: Edit, owner: str = Depends(owner_dependency)):
        try:
            result = store.edit(owner, identifier, payload)
            if not result:
                raise HTTPException(404, detail={'code': 'INTENT_NOT_FOUND'})
            return store.public(result)
        except Conflict as error:
            raise conflict(error) from None

    @router.post('/{identifier}/homepage-draft', response_model=HomepageDraft)
    async def homepage_draft(identifier: UUID, payload: HomepageRead, owner: str = Depends(owner_dependency)):
        row = require(owner, identifier)
        if row['revision'] != payload.expected_revision:
            raise conflict(Conflict('INTENT_REVISION_CONFLICT'))
        try:
            draft = await homepage_service.read_homepage(row, payload)
        except WebError as error:
            raise HTTPException(502, detail={'code': error.code}) from None
        if require(owner, identifier)['revision'] != payload.expected_revision:
            raise conflict(Conflict('INTENT_REVISION_CONFLICT'))
        return draft

    @router.get('/{identifier}/versions', response_model=list[Intent])
    def versions(identifier: UUID, owner: str = Depends(owner_dependency)):
        require(owner, identifier)
        return [store.public(r) for r in store.versions(owner, identifier)]

    @router.get('/{identifier}/sources/{source_id}', response_model=SourceSnapshot)
    def source(identifier: UUID, source_id: str, owner: str = Depends(owner_dependency)):
        row = require(owner, identifier)
        result = next((s for s in row['sources'] if s['id'] == source_id), None)
        if not result:
            raise HTTPException(404, detail={'code': 'SOURCE_NOT_FOUND'})
        return result

    @router.get('/{identifier}/related', response_model=Related)
    def related(identifier: UUID, owner: str = Depends(owner_dependency)):
        row = require(owner, identifier)
        with outreach.db() as db:
            jobs = [json.loads(r[0]) for r in db.execute('SELECT body FROM outreach_jobs WHERE owner=?', (owner,))]
        origins={(m['discovery_id'],m['candidate_index']) for m in matches(row)}
        jobs = [j for j in jobs if j.get('_intent_id') == str(identifier) or
                (j['request'].get('discovery_id'),j['request'].get('candidate_index')) in origins]
        preparation_ids = {j['id'] for j in jobs}
        with materials.connection() as db:
            docs = [json.loads(r[0]) for r in db.execute('SELECT body FROM documents WHERE owner=?', (owner,))]
        def matches_document(document):
            context = document.get('mentor_context') or {}
            return (context.get('preparation_id') in preparation_ids or context.get('intent_id')==str(identifier)
                    or (context.get('discovery_id'),context.get('candidate_index')) in origins)
        docs = [d for d in docs if matches_document(d)]
        document_ids = {d['id'] for d in docs}
        with outreach.db() as db:
            linked = {r['project_id'] for r in db.execute('SELECT project_id,job_id FROM outreach_adoptions WHERE owner=? AND project_id IS NOT NULL', (owner,)) if r['job_id'] in preparation_ids}
        # Preparations can be deleted without deleting derived materials/applications.
        # Follow the immutable material contexts and exact material IDs as well.
        with applications.db() as db:
            project_rows = [json.loads(r[0]) for r in db.execute('SELECT body FROM application_projects WHERE owner=?', (owner,))]
        for p in project_rows:
            if any(item.get('material_id') in document_ids for item in p['data'].get('checklist', [])):
                linked.add(p['id'])
        projects = [applications.read(owner, i) for i in sorted(linked)]
        return Related(preparations=[Link(id=j['id'], title=j['target']['name'], status=j['status']) for j in jobs],
                       materials=[Link(id=d['id'], title=d['title'], revision=d['revision']) for d in docs],
                       applications=[Link(id=str(p.id), title=p.data.school+' · '+p.data.program, revision=p.revision, status=p.data.stage) for p in projects if p])

    @router.post('/{identifier}/preparations', response_model=Job, status_code=202)
    def prepare(identifier: UUID, payload: Prepare, owner: str = Depends(owner_dependency)):
        row = require(owner, identifier)
        if row['origin'] != 'discovery':
            raise HTTPException(409, detail={'code': 'INTENT_RESEARCH_REQUIRED'})
        # A namespaced request preserves old Start fingerprints, routes and downstream context.
        start = Start(request_id=uuid5(NAMESPACE_URL, f'intent:{owner}:{identifier}:{payload.request_id}'),
                      discovery_id=row['discovery_id'], candidate_index=row['candidate_index'],
                      profile_revision=row['profile_revision'], max_searches=payload.max_searches, max_pages=payload.max_pages)
        try:
            old = outreach.replay(owner, start)
            if old:
                return outreach.public(old)
            if row['preferences']['archived']:
                raise HTTPException(409, detail={'code': 'INTENT_ARCHIVED'})
            target, sources, snapshot = for_outreach(row, row['profile_revision'], networks=networks, owner=owner)
            for s in sources:
                s['id'] = 'D' + s['id']
            for q in target['identity_evidence']+target['research_evidence']:
                q['source_id'] = 'D' + q['source_id']
            job, replay = outreach.create(owner, start, copy.deepcopy(row['_profile']), target, sources, intent_snapshot=snapshot)
            if not replay:
                job['_intent_id'] = str(identifier)
                outreach.save(job)
                try:
                    enqueue(job['id'])
                except Exception:
                    job.update(status='interrupted', stage='interrupted', error='QUEUE_UNAVAILABLE')
                    outreach.save(job)
            return outreach.public(job)
        except OutreachConflict as error:
            raise conflict(error) from None

    return router
