"""Interpret -> verified queries -> body assessment -> cited composition."""
import asyncio
from calendar import monthrange
from datetime import date, datetime, timezone, timedelta
from hashlib import sha256
import json
import re
from uuid import uuid4

from fastapi import HTTPException

from . import mentor_answer, workflow_diandian, workflow_synthesis_sources
from . import workflow_model as model
from .workflow_models import (Assessment, Assessments, Card, Composition, Goal, Interpretation,
    Question, Query, QueryPlan, TurnRequest, TurnView, Value)
from .workflow_store import WorkflowStore

FIELDS = set(Goal.model_fields)-{'goal_id'}
PUBLIC = ('official','wechat','xiaohongshu','zhihu')


def combine_keyword_queries(queries, verified_links, diandian):
    """Fit complementary model-proposed keywords in one call per goal and source."""
    result, indices = [], {}
    for query in queries:
        key = (query.goal_id, query.platform)
        if query.source_url or query.query in verified_links or (diandian and query.platform == 'xiaohongshu'):
            result.append(query)
        elif key not in indices:
            indices[key] = len(result)
            result.append(query)
        else:
            index = indices[key]
            previous = result[index]
            if previous.post_filters != query.post_filters:
                raise ValueError('Use one query per goal and platform with consistent post_filters')
            left, right = previous.query.split(), query.query.split()
            common = 0
            while common < min(len(left), len(right)) and left[common] == right[common]:
                common += 1
            combined = ' '.join(left + right[common:])
            result[index] = Query(**{**previous.model_dump(), 'query': combined})
    return result


def field_path(field):
    match = re.fullmatch(r'goals\.(g[0-9]+)\.([a-z_]+)',field)
    if not match or match[2] not in FIELDS:
        raise HTTPException(502,detail={'code':'SEARCH_SCOPE_PATCH_INVALID'})
    return match[1],match[2]


def platform_selection(value):
    from .api import source_plan
    if not isinstance(value, str):
        return value
    text = value.strip()
    if text in ('全部', '都可以', '全部渠道', '全部平台', '不限', '不限平台', '不限渠道'):
        return list(PUBLIC)
    for key, label in zip(PUBLIC, ('官网', '微信公众号', '小红书', '知乎')):
        text = re.sub(r'\b' + key + r'\b', label, text, flags=re.I)
    return list(source_plan(text, defaults=())) or value


def apply_patch(scope, patch, turn, confirmations, official):
    goals = {g['goal_id']:Goal.model_validate(g) for g in scope.get('goals',[])}
    for path, value in sorted(patch.items(),key=lambda item:not item[0].endswith('.school')):
        goal_id, key = field_path(path)
        if value.source not in {f'turn:{turn}',*(f'confirmation:{c["id"]}' for c in confirmations)}:
            if value.status != 'official_verified' or path not in official:
                raise HTTPException(502,detail={'code':'SEARCH_PATCH_SOURCE_INVALID'})
        if value.status == 'official_verified' and path not in official:
            raise HTTPException(502,detail={'code':'SEARCH_OFFICIAL_EVIDENCE_REQUIRED'})
        if key=='platforms':
            value = value.model_copy(update={'value': platform_selection(value.value)})
        if value.status=='confirmed' and not any(c['field']==path and not c['skipped']
                and (platform_selection(c['value']) if key=='platforms' else c['value']) == value.value
                and value.source=='confirmation:'+c['id'] for c in confirmations):
            raise HTTPException(502,detail={'code':'SEARCH_CONFIRMATION_EVIDENCE_REQUIRED'})
        if value.status=='official_verified' and (key not in ('school','department') or value.value!=official[path].get(key)):
            raise HTTPException(502,detail={'code':'SEARCH_OFFICIAL_VALUE_MISMATCH'})
        goal = goals.setdefault(goal_id,Goal(goal_id=goal_id))
        if key=='school' and goal.school.value != value.value and goal.department.value:
            goal.department = Value(value=goal.department.value,status='needs_recheck',source=f'turn:{turn}')
        if key=='department' and value.status not in ('missing','skipped','unrestricted') and goal.department.status=='needs_recheck' and value.status not in ('official_verified','confirmed'):
            value = Value(value=value.value,status='needs_recheck',source=value.source)
        setattr(goal,key,value)
    if not goals:
        goals['g1'] = Goal(goal_id='g1')
    return {'goals':[goal.model_dump() for goal in goals.values()]}


def time_bounds(value, today=None):
    text = str(value or '')
    today = today or datetime.now(timezone(timedelta(hours=8))).date()
    if '级' in text or not text or '不限' in text:
        return None
    if match:=re.fullmatch(r'近(两|2|五|5)年',text):
        year=today.year-(2 if match[1] in ('两','2') else 5)
        return (date(year,today.month,min(today.day,monthrange(year,today.month)[1])),today)
    iso = re.findall(r'20\d{2}-\d{2}-\d{2}',text)
    if iso:
        return date.fromisoformat(iso[0]),date.fromisoformat(iso[-1])
    years = re.findall(r'(?<!\d)20\d{2}(?!\d)',text)
    if years:
        return date(int(years[0]),1,1),date(int(years[-1]),12,31)
    return None


def paragraphs(text):
    return [{'paragraph_id':f'p{i+1}','text':p.strip()} for i,p in enumerate(re.split(r'\n\s*\n|\n',text)) if p.strip()]


def reading_view(doc, selected=None, requested=()):
    """Use temporary window IDs; never renumber persisted source paragraph IDs."""
    parts=[]
    for paragraph in doc['paragraphs']:
        text=paragraph['text'];original=paragraph['paragraph_id']
        for start in range(0,len(text),800):
            identifier=original if len(text)<=800 else f'{original}~{start}'
            parts.append({'paragraph_id':identifier,'source_paragraph_id':original,'text':text[start:start+800]})
    selected=list(selected or [])
    selected_ids={part['paragraph_id'] for part in selected}
    remaining=[part for part in parts if part['paragraph_id'] not in selected_ids]
    priority=set(requested)
    candidates=sorted(remaining,key=lambda part:part['paragraph_id'] not in priority) if priority else remaining
    used=sum(len(part['text']) for part in selected);added=0
    for part in candidates:
        cost=len(part['text'])
        if used+cost>20000 or added+cost>8000:break
        selected.append(part);selected_ids.add(part['paragraph_id']);used+=cost;added+=cost
    unread=[part for part in parts if part['paragraph_id'] not in selected_ids]
    return {**{key:value for key,value in doc.items() if key!='body'},'paragraphs':selected,
            'has_unread':bool(unread),
            'unread_segments':[{'paragraph_id':part['paragraph_id'],'heading':part['text'][:60]} for part in unread[:128]]}


def visible_text(text):
    if re.search(r'未读全|局部正文|读取覆盖|截断|scope_version|budget|每页\d|候选\d|后台筛选',text,re.I):
        raise ValueError('Internal implementation text in visible result')
    return text


def validate_assessment(item, doc, goal):
    if item.doc_id != doc['doc_id'] or item.goal_id != goal['goal_id']:
        raise ValueError('Assessment identity mismatch')
    if doc.get('text_truncated') and item.coverage != 'truncated':
        raise ValueError('Truncated source snapshot must retain truncated coverage')
    refs = {p['paragraph_id']:p['text'] for p in doc['paragraphs']}
    evidence = {}
    for e in item.evidence:
        if e.evidence_id in evidence: raise ValueError('Duplicate evidence identity')
        if not e.quote:
            if e.paragraph_id not in refs:raise ValueError('Unknown evidence paragraph')
            e.quote=refs[e.paragraph_id]
        if e.quote not in refs.get(e.paragraph_id,''):
            exact=[pid for pid,text in refs.items() if e.quote and e.quote in text]
            if not exact: raise ValueError('Fabricated evidence')
            e.paragraph_id=exact[0]  # Resolve only an exact quote in this same fetched document.
        evidence[e.evidence_id] = e.quote
    for c in item.contributions:
        if not set(c.evidence_ids) <= set(evidence):
            raise ValueError('Unknown contribution evidence')
    if item.decision != 'keep':
        if item.decision=='discard' and item.contributions:
            raise ValueError('Discarded material has claims')
        return False
    if not evidence or not item.contributions or 'conflict' in item.hard_match.values():
        return False
    for dimension in ('school','department','stage','content'):
        field=goal.get(dimension,{})
        if field.get('value') and field.get('status') not in ('skipped','unrestricted','missing'):
            if dimension not in item.hard_match:
                raise ValueError(f'Missing required hard match: {dimension}')
            if item.hard_match[dimension] != 'match':
                return False
    bounds=time_bounds(goal.get('time_range',{}).get('value')) if goal.get('time_range',{}).get('status') not in ('skipped','unrestricted','missing') else None
    if bounds:
        if item.time_basis=='unknown':
            return False
        value = item.time_value if item.time_basis=='event' else doc.get('created_at','')
        years = re.findall(r'(?<!\d)20\d{2}(?!\d)',value or '')
        quotes=' '.join(evidence.values())
        if not years or (item.time_basis=='event' and not re.search(re.escape(years[0])+r'(?!\d|\s*级)',quotes)):
            return False
        if int(years[0]) < bounds[0].year or int(years[0]) > bounds[1].year:
            return False
        if match:=re.search(r'20\d{2}-\d{2}-\d{2}',value):
            if not bounds[0] <= date.fromisoformat(match[0]) <= bounds[1]:
                return False
    return True


def validate_batch(result,documents,goal):
    lookup={d['doc_id']:d for d in documents}
    if len(result.items)!=len(lookup) or {a.doc_id for a in result.items}!=set(lookup):
        raise ValueError('Assessment must return each provided doc_id exactly once')
    for a in result.items:validate_assessment(a,lookup[a.doc_id],goal)


class Workflow:
    def __init__(self,path,execute,*,runner=None,verify=None,tasks=None,cached_plan=None,preference_reader=None,feedback_reader=None,library=None):
        self.store=WorkflowStore(path)
        self.execute=execute
        self.runner=runner
        self.fallback_search=None
        self.verify=verify
        self.tasks=tasks
        self.cached_plan=cached_plan
        self.preference_reader=preference_reader
        self.feedback_reader=feedback_reader
        self.library=library

    def view(self,row,offset=0):
        data=json.loads(row['data'])
        all_cards=data.get('cards',[])
        return TurnView(task_id=row['task'],turn_id=row['id'],scope_version=data.get('scope_version',json.loads(row['request'])['expected_scope_version']),
            state=row['state'],questions=data.get('questions',[]),cards=all_cards[offset:offset+10] if row['state']=='completed' else [],
            answer_blocks=data.get('answer_blocks',[]) if row['state']=='completed' else [],platform_status=data.get('platform_status',{}),
            xhs_search_mode=data.get("xhs_search_mode","notes"),diandian_reports=data.get("diandian_reports",[]),
            platform_reasons=data.get("platform_reasons",{}),diandian_available=bool(data.get("diandian_reports")),
            has_more=offset+10<len(all_cards),can_continue=data.get('can_continue',False),recovery_tasks=data.get('recovery_tasks',[]))

    async def start(self,owner,payload):
        from .experience_sessions import experience_platforms
        experience_platforms(payload.question)  # Reject retired-only sources before any paid call.
        row,new = self.store.start(owner,payload)
        if not new:
            return self.view(row)
        return await self._process(owner,row)

    async def confirm(self,owner,task,turn,payload):
        row=self.store.turn(owner,task,turn)
        data=json.loads(row['data'])
        fingerprint=sha256(payload.model_dump_json().encode()).hexdigest()
        if row['state'] in ('completed','failed') and data.get('confirmation_fingerprint')==fingerprint:
            return self.view(row)
        asked={q['field'] for q in data.get('questions',[])}
        if len({c.field for c in payload.confirmations}) != len(payload.confirmations) or not {c.field for c in payload.confirmations} <= asked:
            raise HTTPException(422,detail={'code':'SEARCH_CONFIRMATION_INVALID'})
        if {c.field for c in payload.confirmations} != asked:
            raise HTTPException(422,detail={'code':'SEARCH_CONFIRMATION_INCOMPLETE'})
        row=self.store.claim_confirmation(owner,task,turn)
        data['confirmations']=[dict(id=uuid4().hex,**c.model_dump()) for c in payload.confirmations]
        data['confirmation_fingerprint']=fingerprint
        self.store.write(owner,task,turn,row['claim'],'interpreting',data)
        return await self._process(owner,self.store.turn(owner,task,turn))

    async def _process(self,owner,row):
        request=TurnRequest.model_validate_json(row['request'])
        task,turn,claim=row['task'],row['id'],row['claim']
        data=json.loads(row['data'])
        data.setdefault('xhs_search_mode',workflow_diandian.configured_mode())
        pending_reports = {}
        budget=model.Budget(data.get('budget'))
        def save(state):
            data['budget']=budget.record()
            self.store.write(owner,task,turn,claim,state,data)
        try:
            version,scope=self.store.scope(owner,task)
            confirmations=data.get('confirmations',[])
            if 'draft_scope' in data:
                scope=data['draft_scope']
            official=data.get('official_evidence',{})
            recent=self.store.recent(owner,task)
            preferences=await asyncio.to_thread(self.preference_reader,owner) if self.preference_reader else {}
            # Task-local conditions, never cross-task history, are the model's authority.
            for c in confirmations:
                if c['field'].startswith('goals.'):
                    gid,key=field_path(c['field'])
                    scope=apply_patch(scope,{c['field']:Value(value=c['value'],status='skipped' if c['skipped'] else 'confirmed',source='confirmation:'+c['id'])},turn,confirmations,official)
            def validate_interpretation(result):
                try:
                    apply_patch(scope, result.scope_patch, turn, confirmations, official)
                except HTTPException as error:
                    raise ValueError(error.detail['code'] + ': omit unchanged inherited fields. Use source_turn_ref for new explicit conditions and only actual confirmation IDs.') from error

            interpretation=await model.call('interpret',dict(mode='followup' if version else 'new',question=request.question,source_turn_ref='turn:'+turn,
                turn_id=turn,scope_state=scope,recent_relevant_turns=recent,
                term_memories=self.store.memories(owner,request.question),preference_candidates=preferences,confirmation_events=confirmations,
                official_evidence=official,skipped_fields=[c['field'] for c in confirmations if c['skipped']]),request.model_choice,Interpretation,budget,self.runner,validate_interpretation)
            for question in interpretation.questions:
                question.source_url=''  # Only the verified reader below may label an official source.
            if interpretation.action=='verify_official':
                save('verifying')
                if not interpretation.official_checks:
                    raise ValueError('Empty verification request')
                from .institution_check import resolve_institution
                verify=self.verify or resolve_institution
                questions=[]
                for check in interpretation.official_checks:
                    if check.field in official:
                        raise ValueError('Repeated official verification')
                    field_path(check.field)
                    if not check.field.endswith('.department'):
                        raise ValueError('Unsupported official check field')
                    candidate=await budget.wait(verify(check.expression,request.model_choice),timeout=45)
                    if candidate is None:
                        questions.append(Question(field=check.field,question='暂未核实这个院系，请补充名称或跳过。'))
                        continue
                    evidence=candidate.model_dump() if hasattr(candidate,'model_dump') else candidate
                    official[check.field]=evidence
                    canonical=evidence['school']+' '+evidence['department']
                    if re.sub(r'\s','',check.expression)==re.sub(r'\s','',canonical):
                        interpretation.scope_patch[check.field]=Value(value=evidence['department'],status='official_verified',source='official:'+check.field)
                    else:
                        questions.append(Question(field=check.field,question='官网查到的是“'+canonical+'”，这是你要找的院系吗？',options=[evidence['department']],source_url=evidence['source_url']))
                interpretation.action='ask_user' if questions else 'ready'
                interpretation.questions=questions
            scope=apply_patch(scope,interpretation.scope_patch,turn,confirmations,official)
            if re.search(r'只(?:看|查|搜)|仅|不要|排除|不(?:看|查|搜)',request.question) and re.search(r'知乎|小红书|公众号|微信|官网|官方|QQ',request.question,re.I):
                from .experience_sessions import experience_platforms
                prior_platforms=[p for g in scope['goals'] for p in (g.get('platforms',{}).get('value') or []) if p in PUBLIC]
                routing=experience_platforms('只看'+('、'.join(prior_platforms)) if prior_platforms else '',(request.question,))
                for g in scope['goals']:
                    g['platforms']=Value(value=list(routing),status='explicit',source='turn:'+turn).model_dump()
            # Skipped/confirmed questions cannot be generated repeatedly by the model.
            answered={c['field'] for c in confirmations}
            questions=[q for q in interpretation.questions if q.field not in answered]
            if interpretation.action=='ask_user' and not questions:
                interpretation.action='ready'
            if any(g['department']['status']=='needs_recheck' for g in scope['goals']) and not questions:
                questions=[Question(field=f"goals.{g['goal_id']}.department",question='学校已变更，请确认该校院系，或跳过。') for g in scope['goals'] if g['department']['status']=='needs_recheck']
            if questions:
                data.update(draft_scope=scope,questions=[q.model_dump() for q in questions],official_evidence=official)
                save('awaiting_user')
                return self.view(self.store.turn(owner,task,turn))
            memories=[]
            for c in confirmations:
                if c['remember_term'] and not c['skipped'] and c['field']=='term.'+c['remember_term'] and c['value'].strip():
                    memories.append(c)
            data['scope_version']=self.store.commit_confirmed_scope(owner,task,turn,claim,request.expected_scope_version,scope,memories)
            data.update(scope=scope,questions=[],official_evidence=official,raw_question=request.question)
            save('planning')
            from .workflow_fallback import supplement
            planning_failure = None
            try:
                await self._search(owner,row,request,scope,data,budget,save,pending_reports)
            except HTTPException as exc:
                code = exc.detail.get('code') if isinstance(exc.detail, dict) else None
                if code != 'SEARCH_MODEL_RESPONSE_INVALID':
                    raise
                planning_failure = exc
            if pending_reports:
                await asyncio.gather(*pending_reports.values())
                workflow_diandian.set_status(data)
            await workflow_diandian.integrate(self,request,data)
            if not data.get('cards') and not data.get('answer_blocks'):
                recovered = await supplement(self,owner,row,request,scope,data,save,
                    'SEARCH_MODEL_RESPONSE_INVALID' if planning_failure else None, budget=budget)
                if planning_failure and not recovered and not pending_reports:
                    raise planning_failure
            save('completed')
            return self.view(self.store.turn(owner,task,turn))
        except BaseException as error:
            data['failure_stage']=self.store.turn(owner,task,turn)['state']
            data['error_code']=error.detail.get('code') if isinstance(error,HTTPException) and isinstance(error.detail,dict) else type(error).__name__
            try: save('failed')
            except HTTPException: pass  # Cancellation changed the claim; it must not be overwritten.
            if isinstance(error,asyncio.CancelledError): raise
            return self.view(self.store.turn(owner,task,turn))

        finally:
            for pending in pending_reports.values():
                if not pending.done():
                    pending.cancel()
            if pending_reports:
                await asyncio.gather(*pending_reports.values(), return_exceptions=True)

    async def _assess_documents(self,request,goal,documents,budget,save=None,accepted=None):
        same=list(documents)
        approved=[]
        # Each assessment sees a bounded body window; acquired snapshots stay intact.
        while same:
            chunk=[];views=[];size=0
            while same:
                view=reading_view(same[0])
                cost=len(json.dumps(view,ensure_ascii=False))
                if chunk and size+cost>26000:break
                doc=same.pop(0);chunk.append(doc);views.append(view);size+=cost
            def payload_for(window):
                # Fit the entire serialized input, including indexes and goal metadata.
                windows=[{**view,'unread_segments':list(view['unread_segments'])} for view in window]
                payload=dict(question=request.question,goal=goal,documents_with_paragraph_ids=windows,
                    body_read_status={view['doc_id']:'truncated' if view.get('text_truncated') else 'partial' if view['has_unread'] else 'readable' for view in windows})
                while len(json.dumps(payload,ensure_ascii=False))>model.context_limit('assess',budget):
                    largest=max(windows,key=lambda view:len(view['unread_segments']))
                    if not largest['unread_segments']:break
                    largest['unread_segments'].pop()
                return payload
            async def assess(payload):
                if save:save('reading')
                return await model.call('assess',payload,request.model_choice,Assessments,budget,self.runner,
                    validator=lambda result:validate_batch(result,payload['documents_with_paragraph_ids'],goal))
            payload=payload_for(views)
            try:
                assessed=await assess(payload)
            except HTTPException as error:
                if approved and model.is_budget_stop(error):break
                raise
            lookup={doc['doc_id']:doc for doc in chunk}
            windows={view['doc_id']:view for view in payload['documents_with_paragraph_ids']}
            for assessment in assessed.items:
                doc=lookup[assessment.doc_id]
                view=windows[assessment.doc_id]
                # Only valuable unfinished material can consume another body window.
                # Sufficient or unavailable sources never cause an additional read.
                while (assessment.decision!='discard' and assessment.read_priority=='high' and not assessment.satisfies_goal
                       and assessment.coverage in ('partial','truncated') and assessment.next_read_segments
                       and view['unread_segments'] and budget.remaining()>=5):
                    allowed={part['paragraph_id'] for part in view['unread_segments']}
                    requested=[pid for pid in assessment.next_read_segments if pid in allowed]
                    if not requested:break
                    expanded=reading_view(doc,view['paragraphs'],requested)
                    if len(expanded['paragraphs'])==len(view['paragraphs']):break
                    payload=payload_for([expanded])
                    if len(json.dumps(payload,ensure_ascii=False))>model.context_limit('assess',budget):break
                    try:
                        revised=await assess(payload)
                    except HTTPException as error:
                        if model.is_budget_stop(error):
                            break  # Retain this document's last validated window and the rest of the assessed batch.
                        raise
                    assessment=revised.items[0];view=payload['documents_with_paragraph_ids'][0]
                original_ids={part['paragraph_id']:part['source_paragraph_id'] for part in view['paragraphs']}
                for evidence in assessment.evidence:evidence.paragraph_id=original_ids[evidence.paragraph_id]
                if validate_assessment(assessment,doc,goal):
                    approved.append((doc,assessment))
                    if accepted:
                        accepted(doc,assessment)
        return approved

    async def _search(self,owner,row,request,scope,data,budget,save,pending_reports):
        from .api import InformationQuery
        from .experience_sessions import experience_platforms
        from .topic import identity
        platforms=experience_platforms('',[r['question'] for r in self.store.recent(owner,row['task'])]+[request.question])
        goals=scope['goals']
        for goal in goals:
            selection = goal.get('platforms', {})
            if isinstance(selection.get('value'), str):
                selection['value'] = platform_selection(selection['value'])
        ids={g['goal_id'] for g in goals}
        constrained=[p for g in goals for p in (g.get('platforms',{}).get('value') or []) if p in PUBLIC]
        if constrained and all(g.get('platforms',{}).get('value') for g in goals): platforms=tuple(dict.fromkeys(constrained))
        data['selected_platforms'] = list(platforms)
        queries=[];seen=set();documents=[];approved=[];status={};recoveries=[];recovery_contexts={}
        reference=None
        if match:=re.search(r'第([一二三四五六七八九十]|\d+)篇',request.question):
            index=int(match[1])-1 if match[1].isdigit() else '一二三四五六七八九十'.index(match[1])
            if request.displayed_turn_id and request.displayed_doc_ids:
                prior=self.store.turn(owner,row['task'],request.displayed_turn_id)
                prior_data=json.loads(prior['data'])
                allowed={c['doc_id'] for c in prior_data.get('cards',[])}
                if not set(request.displayed_doc_ids)<=allowed or index>=len(request.displayed_doc_ids):
                    raise HTTPException(422,detail={'code':'SEARCH_REFERENCE_NOT_FOUND'})
                reference=next((d for d in prior_data.get('documents',[]) if d['doc_id']==request.displayed_doc_ids[index]),None)
            else:
                reference=self.store.reference(owner,row['task'],index)
            if reference is None: raise HTTPException(422,detail={'code':'SEARCH_REFERENCE_NOT_FOUND'})
        cached_batch=[]
        diandian_mode = data.get('xhs_search_mode') == 'diandian'
        if diandian_mode and reference and reference['platform'] == 'xiaohongshu':
            reference = None
        history=self.store.completed(owner,row['task'])

        continuing=request.question.strip()=='再找一些'
        if history and not continuing and not reference:
            for old in history:
                for doc in old.get('documents',[]):
                    if diandian_mode and doc['platform']=='xiaohongshu': continue
                    goal=next((g for g in goals if g['goal_id']==doc['goal_id']),None)
                    if goal and doc['platform'] in platforms and (not goal.get('platforms',{}).get('value') or doc['platform'] in goal['platforms']['value']):cached_batch.append(doc)
            cached_batch=list({d['doc_id']:d for d in cached_batch}.values())
        if continuing:
            exposed={identifier for old in history for identifier in old.get('exposed_doc_ids',old.get('displayed_doc_ids',[]))}
            for old in history:
                queries.extend(q for q in old.get('queries',[]) if q not in queries)
                for doc in old.get('documents',[]):
                    if diandian_mode and doc['platform']=='xiaohongshu': continue
                    seen.add((doc['goal_id'],identity(doc['platform'],doc['url'])))
                    goal=next((g for g in goals if g['goal_id']==doc['goal_id']),None)
                    if doc['doc_id'] not in exposed and goal and (not goal.get('platforms',{}).get('value') or doc['platform'] in goal['platforms']['value']):
                        cached_batch.append(doc)
            cached_batch=list({d['doc_id']:d for d in cached_batch}.values())
        if self.cached_plan and not reference and not continuing:
            save('reading')
            cache_platforms = [p for p in platforms if p!='xiaohongshu' or not diandian_mode]
            plan = (await asyncio.to_thread(self.cached_plan,InformationQuery(query=request.question,sources=cache_platforms),owner)) if cache_platforms else None
            for hit in (plan.cached if plan else []):
                s=hit.source
                if diandian_mode and s.platform=='xiaohongshu': continue
                if hit.user_supplied_text or s.read_status!='readable' or not s.read_text.strip() or s.platform not in platforms: continue
                for goal in goals:
                    if goal.get('platforms',{}).get('value') and s.platform not in goal['platforms']['value']: continue
                    did='d'+sha256((goal['goal_id']+str(identity(s.platform,s.url))).encode()).hexdigest()[:20]
                    cached_batch.append(dict(doc_id=did,goal_id=goal['goal_id'],title=s.title,url=s.url,platform=s.platform,publisher=s.publisher,invitation=s.invitation.model_dump() if s.invitation else None,wechat_invitation=s.wechat_invitation.model_dump() if s.wechat_invitation else None,body=s.read_text,text_truncated=s.text_truncated,paragraphs=paragraphs(s.read_text),created_at=s.created_at))
        rounds=range(1) if reference else ([-1,0,1] if cached_batch else [0,1])
        profile_lock=asyncio.Lock()
        progress = data.setdefault("platform_status", {})
        failed_sources, readable_sources = set(), set()
        for expansion in rounds:
            if reference:
                planned=[]
                if reference['goal_id'] not in ids: raise HTTPException(422,detail={'code':'SEARCH_REFERENCE_SCOPE_CHANGED'})
                batch=[reference]
            elif expansion==-1:
                planned=[]
                batch=cached_batch
            else:
                batch=[]
                data['owner_for_links']=owner
                data['read_documents_for_links']=documents
                try:
                    planned=await self._plan(request,goals,platforms,data,queries,status,expansion,budget)
                except HTTPException as error:
                    if approved and model.is_budget_stop(error):break
                    raise
            if diandian_mode:
                done_goals = set(pending_reports) | {r['goal_id'] for r in data.get('diandian_reports',[])}
                planned = [q for q in planned if q.platform != 'xiaohongshu' or q.goal_id not in done_goals]
                if 'xiaohongshu' in platforms and expansion == 0 and not reference:
                    xhs_goals = {q.goal_id for q in planned if q.platform=='xiaohongshu'} | done_goals
                    for goal in goals:
                        selected = goal.get('platforms',{}).get('value') or platforms
                        if 'xiaohongshu' in selected and goal['goal_id'] not in xhs_goals:
                            planned.append(Query(goal_id=goal['goal_id'],platform='xiaohongshu',query='请依据本轮已确认条件检索并给出引用。'))
            if not planned and not batch: break
            queries.extend(q.model_dump() for q in planned)
            remaining = {}
            for query in planned:
                remaining[query.platform] = remaining.get(query.platform, 0) + 1
                progress[query.platform] = 'searching'
            save('searching' if planned else 'reading')
            async def search(q):
                if diandian_mode and q.platform == 'xiaohongshu':
                    goal = next(g for g in goals if g['goal_id']==q.goal_id)
                    alternatives = data.get('diandian_query_variants',{}).get(q.goal_id,[])
                    question = workflow_diandian.question_for(request,goal,'；'.join(dict.fromkeys([q.query,*alternatives])),data)
                    async def ask(remaining=remaining):
                        async with profile_lock:
                            await workflow_diandian.collect(self,row,owner,q.goal_id,question,data)
                            remaining['xiaohongshu'] -= 1
                            if not remaining['xiaohongshu']:
                                workflow_diandian.set_status(data)
                            # The main coroutine may already be reading or composing other sources.
                            # Publish this receipt without changing its current stage or reviving an old turn.
                            current=self.store.turn(owner,row['task'],row['id'])
                            if current['claim']==row['claim'] and current['state'] not in ('completed','failed','cancelled'):
                                save(current['state'])
                    if q.goal_id not in pending_reports:
                        pending_reports[q.goal_id] = asyncio.create_task(ask())
                    return q,None
                from .official import FACULTY_SCOPE, WORKFLOW_READ_ALL, faculty_direction, institution_domain
                goal = next(g for g in goals if g['goal_id'] == q.goal_id)
                faculty_scope = (goal.get('school', {}).get('value'), goal.get('department', {}).get('value'), faculty_direction(goal))
                confirmed_domains = set()
                use_directory = q.platform == 'official' and all(isinstance(x, str) and x.strip() for x in faculty_scope)
                if use_directory:
                    for old in history:
                        old_ids = {g['goal_id'] for g in old.get('scope', {}).get('goals', [])
                                   if g.get('school', {}).get('value') == faculty_scope[0]
                                   and g.get('department', {}).get('value') == faculty_scope[1]}
                        confirmed_domains.update(institution_domain(c['url']) for c in old.get('cards', [])
                                                 if c.get('platform') == 'official' and c.get('goal_id') in old_ids)
                direction_token = FACULTY_SCOPE.set((*faculty_scope, confirmed_domains) if use_directory else None)
                token=WORKFLOW_READ_ALL.set(True)
                try:
                    response=await budget.wait(self.execute(InformationQuery(query=q.source_url or q.query,sources=[q.platform]),owner,authoritative=True),timeout=45)
                except Exception:
                    status[q.platform]='unavailable'
                    response = None
                finally:
                    FACULTY_SCOPE.reset(direction_token)
                    WORKFLOW_READ_ALL.reset(token)
                if response is None or any(q.platform in [*block.blocked_sources, *block.busy_sources] for block in response.blocks):
                    failed_sources.add(q.platform)
                if response and any(source.platform == q.platform and source.read_status == 'readable' and source.read_text.strip()
                                    for block in response.blocks for source in block.sources):
                    readable_sources.add(q.platform)
                remaining[q.platform] -= 1
                if not remaining[q.platform]:
                    progress[q.platform] = ('completed' if q.platform not in failed_sources else
                                            'partial' if q.platform in readable_sources else 'unavailable')
                    save('searching')
                return q,response
            results=await asyncio.gather(*(search(q) for q in planned))
            save('reading')
            for q,response in results:
                if response is None: continue
                for block in response.blocks:
                    for p in [*block.blocked_sources,*block.busy_sources]: status[p]='unavailable'
                    if block.xhs_recovery_task_id:
                        recoveries.append(block.xhs_recovery_task_id)
                        recovery_contexts[block.xhs_recovery_task_id]=q.model_dump()
                    for source in block.sources:
                        if source.read_status!='readable' or not source.read_text.strip(): continue
                        key=(q.goal_id,identity(source.platform,source.url))
                        if key in seen: continue
                        seen.add(key)
                        doc_id='d'+sha256((q.goal_id+str(key[1])).encode()).hexdigest()[:20]
                        doc=dict(doc_id=doc_id,goal_id=q.goal_id,title=source.title,url=source.url,platform=source.platform,
                            publisher=source.publisher,invitation=source.invitation.model_dump() if source.invitation else None,wechat_invitation=source.wechat_invitation.model_dump() if source.wechat_invitation else None,body=source.read_text,text_truncated=source.text_truncated,paragraphs=paragraphs(source.read_text),created_at=source.created_at)
                        batch.append(doc)
            documents.extend(batch)
            save('assessing')
            for goal in goals:
                same=[d for d in batch if d['goal_id']==goal['goal_id']]
                try:
                    approved.extend(await self._assess_documents(request,goal,same,budget,save,
                        accepted=lambda doc,assessment: workflow_synthesis_sources.capture(data,[(doc,assessment)])))
                except HTTPException as error:
                    if approved and model.is_budget_stop(error):break
                    raise
            sufficient={doc['goal_id'] for doc,a in approved if a.satisfies_goal}
            failed_channels=bool(planned) and all(status.get(q.platform)=='unavailable' for q in planned)
            if (not batch and failed_channels) or sufficient==ids or budget.remaining()<5:
                break
            save('planning')
        def rank(pair):
            year=re.search(r'20\d{2}',pair[1].time_value)
            return (pair[1].read_priority!='high',pair[1].time_basis=='unknown',-int(year[0]) if year else 0,pair[0]['doc_id'])
        approved=list({doc['doc_id']:(doc,a) for doc,a in approved}.values())
        approved.sort(key=rank)
        evidence_ids={doc['doc_id']:{e.evidence_id for e in assessment.evidence} for doc,assessment in approved}
        cards=[Card(doc_id=doc['doc_id'],goal_id=doc['goal_id'],title=doc['title'],url=doc['url'],platform=doc['platform'],publisher=doc['publisher'],invitation=doc.get('invitation'),wechat_invitation=doc.get('wechat_invitation'),
                    summary=' '.join(c.text for c in assessment.contributions)[:800],read_text=doc['body'],text_truncated=bool(doc.get('text_truncated'))).model_dump() for doc,assessment in approved]
        blocks=[]
        if approved:
            save('composing')
            try:
                composed=await model.call('compose',dict(goals=goals,approved_materials=[dict(doc_id=d['doc_id'],goal_id=d['goal_id'],title=d['title'],platform=d['platform'],evidence=a.model_dump()['evidence'],contributions=a.model_dump()['contributions']) for d,a in approved],
                    coverage_summary={'instructions':'综合各来源有依据的信息并附原文。'+mentor_answer.instructions(request.question)},platform_status={},budget_status={}),'deepseek-flash' if mentor_answer.instructions(request.question) or len({d['platform'] for d,_ in approved})>1 else request.model_choice,Composition,budget,self.runner)
            except HTTPException as error:
                if not model.is_budget_stop(error):raise
                data['synthesis_budget_stopped']=True
                composed=None
            for block in (composed.answer_blocks if composed else []):
                doc_goals={d['doc_id']:d['goal_id'] for d,_ in approved}
                if block.goal_id not in ids or any(c.evidence_id not in evidence_ids.get(c.doc_id,set()) or doc_goals[c.doc_id]!=block.goal_id for c in block.citations):
                    raise ValueError('Composition cites nonexistent evidence')
                resolved=block.model_dump()
                by_id={d['doc_id']:d for d,_ in approved}
                for citation in resolved['citations']:
                    source=by_id[citation['doc_id']]
                    citation.update(url=source['url'],label=source['title'])
                blocks.append(resolved)
        for card in cards:
            visible_text(card['summary'])
        for block in blocks:
            visible_text(block['text'])
        data.pop('read_documents_for_links',None)
        data.pop('owner_for_links',None)
        data.update(cards=cards,answer_blocks=blocks,displayed_doc_ids=[c['doc_id'] for c in cards[:10]],
            exposed_doc_ids=[c['doc_id'] for c in cards[:10]],queries=queries,assessments=[a.model_dump() for _,a in approved],documents=documents,
            platform_status={**status, **progress},recovery_tasks=recoveries,recovery_contexts=recovery_contexts,can_continue=bool(cards))

    async def retry_diandian(self,owner,task,turn):
        row = self.store.turn(owner,task,turn)
        data = json.loads(row['data'])
        if data.get('xhs_search_mode') != 'diandian' or not data.get('diandian_reports') or row['state'] != 'completed':
            raise HTTPException(409,detail={'code':'DIANDIAN_TURN_NOT_ELIGIBLE'})
        pending = [r for r in data['diandian_reports'] if r['status']!='ready']
        if not pending:
            return self.view(row)
        row = self.store.claim_recovery(owner,task,turn)
        try:
            for report in pending:
                await workflow_diandian.collect(self,row,owner,report['goal_id'],report['question'],data,retry=True)
            workflow_diandian.set_status(data)
            await workflow_diandian.integrate(self, TurnRequest.model_validate_json(row['request']), data)
        finally:
            self.store.write(owner,task,turn,row['claim'],'completed',data)
        return self.view(self.store.turn(owner,task,turn))

    async def recover(self,owner,task,turn,identifier):
        from .api import InformationQuery
        from .xhs_queue import evidence_records
        from .topic import identity
        original=self.store.turn(owner,task,turn)
        data=json.loads(original['data'])
        if identifier in data.get('recovered_tasks',[]): return self.view(original)
        context=data.get('recovery_contexts',{}).get(identifier)
        if not self.tasks or identifier not in data.get('recovery_tasks',[]) or not context:
            raise HTTPException(404,detail={'code':'SEARCH_RECOVERY_NOT_FOUND'})
        record=await asyncio.to_thread(self.tasks.get,identifier,owner)
        if not record or record.status not in ('succeeded','partial') or record.error or record.request.keywords != [context['query']]:
            raise HTTPException(409,detail={'code':'SEARCH_RECOVERY_NOT_READY'})
        request=TurnRequest.model_validate_json(original['request'])
        version,scope=self.store.scope(owner,task)
        if version != data.get('scope_version'):
            raise HTTPException(409,detail={'code':'SEARCH_SCOPE_CHANGED'})
        row=self.store.claim_recovery(owner,task,turn)
        budget=model.Budget(data.get('budget'))
        def save_recovery(state):
            data['budget']=budget.record()
            self.store.write(owner,task,turn,row['claim'],state,data)
        try:
            async def exact(identity_owner,query):
                return evidence_records(record) if identity_owner==owner and query==context['query'] else []
            from .official import WORKFLOW_READ_ALL
            token=WORKFLOW_READ_ALL.set(True)
            try:
                # Recheck the durable claim before launching any source work, and
                # cancel the in-flight reader promptly if the owner cancels it.
                save_recovery('reading')
                if budget.remaining()<=0:
                    raise HTTPException(422,detail={'code':'SEARCH_ACTIVE_BUDGET'})
                async def read():
                    pending=asyncio.create_task(self.execute(InformationQuery(query=context['query'],sources=['xiaohongshu']),owner,authoritative=True,xhs_handler=exact))
                    try:
                        while not pending.done():
                            save_recovery('reading')
                            await asyncio.wait({pending},timeout=.05)
                        save_recovery('reading')
                        return pending.result()
                    finally:
                        if not pending.done():pending.cancel()
                        await asyncio.gather(pending,return_exceptions=True)
                try:
                    result=await budget.wait(read(),timeout=budget.remaining())
                except TimeoutError:
                    if budget.remaining()<=0:
                        raise HTTPException(422,detail={'code':'SEARCH_ACTIVE_BUDGET'}) from None
                    raise HTTPException(502,detail={'code':'SEARCH_SOURCE_TIMEOUT'}) from None
            finally:WORKFLOW_READ_ALL.reset(token)
            goal=next(g for g in scope['goals'] if g['goal_id']==context['goal_id'])
            docs=[]
            for block in result.blocks:
                for s in block.sources:
                    if s.read_status=='readable' and s.read_text.strip():
                        did='d'+sha256((goal['goal_id']+str(identity(s.platform,s.url))).encode()).hexdigest()[:20]
                        docs.append(dict(doc_id=did,goal_id=goal['goal_id'],title=s.title,url=s.url,platform=s.platform,publisher=s.publisher,invitation=s.invitation.model_dump() if s.invitation else None,wechat_invitation=s.wechat_invitation.model_dump() if s.wechat_invitation else None,body=s.read_text,text_truncated=s.text_truncated,paragraphs=paragraphs(s.read_text),created_at=s.created_at))
            accepted=False
            if docs:
                accepted_docs=await self._assess_documents(request,goal,docs,budget,save_recovery)
                workflow_synthesis_sources.capture(data,accepted_docs)
                for d,a in accepted_docs:
                    accepted=True
                    card=Card(doc_id=d['doc_id'],goal_id=d['goal_id'],title=d['title'],url=d['url'],platform=d['platform'],publisher=d['publisher'],summary=visible_text(' '.join(c.text for c in a.contributions)),read_text=d['body'],text_truncated=bool(d.get('text_truncated'))).model_dump()
                    data['cards']=[c for c in data.get('cards',[]) if c['doc_id']!=d['doc_id']]+[card]
                    data['documents']=[old for old in data.get('documents',[]) if old['doc_id']!=d['doc_id']]+[d]
            data['recovery_tasks']=[i for i in data['recovery_tasks'] if i!=identifier]
            if accepted:
                await workflow_diandian.integrate(self,request,data)
            if accepted and not data['recovery_tasks']:data.get('platform_status',{}).pop('xiaohongshu',None)
            data.setdefault('recovered_tasks',[]).append(identifier)
            data['displayed_doc_ids']=[c['doc_id'] for c in data.get('cards',[])[:10]]
            data['budget']=budget.record()
            self.store.write(owner,task,turn,row['claim'],'completed',data)
        except BaseException:
            data['budget']=budget.record()
            try:self.store.write(owner,task,turn,row['claim'],'completed',data)
            except HTTPException:pass  # A cancelled/replaced claim must remain cancelled.
            raise
        return self.view(self.store.turn(owner,task,turn))

    async def _plan(self,request,goals,platforms,data,queries,status,expansion,budget):
            from baoyan.web_sources import official_url
            from .official import URL_PATTERN
            user_text=request.question+' '+ ' '.join(r['question'] for r in self.store.recent(data['owner_for_links'],request.task_id))
            links={u for u in URL_PATTERN.findall(user_text) if official_url(u)}
            links|={u for d in data.get('read_documents_for_links',[]) for u in URL_PATTERN.findall(d['body']) if official_url(u)}
            feedback=await asyncio.to_thread(self.feedback_reader,data['owner_for_links']) if self.feedback_reader and 'wechat' in platforms else {}
            # Keep private feedback out of every non-WeChat planning context, including expansion history.
            groups=([p for p in platforms if p!='wechat'],['wechat']) if feedback else (list(platforms),)
            plan=QueryPlan()
            for group in groups:
                if not group:continue
                group_goals=[g for g in goals if not g.get('platforms',{}).get('value') or set(g['platforms']['value']) & set(group)]
                if not group_goals:continue
                def validate_group(part):
                    if any(q.platform not in group or q.goal_id not in {g['goal_id'] for g in group_goals} for q in part.queries):
                        raise ValueError('Query crossed isolated source planning boundary')
                    if part.follow_link_candidates and 'official' not in group:
                        raise ValueError('Non-official plan proposed official link reads')
                    pairs=set()
                    for query in part.queries:
                        pair=(query.goal_id,query.platform)
                        goal=next(g for g in group_goals if g['goal_id']==query.goal_id)
                        if feedback and group==['wechat']:
                            from .workflow_scope import validate_feedback_query
                            validate_feedback_query(query,goal)
                        if goal.get('platforms',{}).get('value') and query.platform not in goal['platforms']['value']:
                            raise ValueError('Query expanded explicit goal source constraint')
                        if query.source_url and (query.platform!='official' or query.source_url not in links):
                            raise ValueError('Unverified source URL')
                        if pair in pairs and (query.source_url or query.query) not in links:
                            if query.platform=='xiaohongshu' and data.get('xhs_search_mode')=='diandian':
                                data.setdefault('diandian_query_variants',{}).setdefault(query.goal_id,[]).append(query.query)

                        pairs.add(pair)
                    part.queries = combine_keyword_queries(part.queries, links, data.get('xhs_search_mode') == 'diandian')
                    if data.get('xhs_search_mode')=='diandian':
                        seen_diandian=set()
                        unique=[]
                        for q in part.queries:
                            if q.platform=='xiaohongshu':
                                if q.goal_id in seen_diandian:continue
                                seen_diandian.add(q.goal_id)
                            unique.append(q)
                        part.queries=unique
                    if any(url not in links for url in part.follow_link_candidates):
                        raise ValueError('Unverified directory link')
                try:
                    part=await model.call('queries',dict(original_question=request.question,goals=group_goals,
                        personal_wechat_feedback=feedback if group==['wechat'] else {},available_platforms=group,verified_directory_links=sorted(links) if 'official' in group else [],
                        platform_capabilities={p:({'interaction':'点点对话问题，请完整表达本轮关注点'} if p=='xiaohongshu' and data.get('xhs_search_mode')=='diandian' else {'boolean_syntax':False,'pagination':'adapter_defined'}) for p in group},
                        verified_aliases=data.get('official_evidence',{}),previous_queries=[q for q in queries if q['platform'] in group],
                        failure_summary={p:status[p] for p in group if p in status},
                        budget_remaining={'may_expand':expansion==0}),request.model_choice,QueryPlan,budget,self.runner,validator=validate_group)
                except HTTPException:
                    if group!=['wechat'] or not feedback or not plan.queries:raise
                    # An optional feedback-enhanced plan must not discard healthy source plans.
                    status['wechat']='unavailable'
                    continue
                plan.queries.extend(part.queries)
                if 'official' in group:plan.follow_link_candidates.extend(part.follow_link_candidates)
            explicit_links=[u for u in URL_PATTERN.findall(request.question) if official_url(u)]
            if explicit_links and 'official' in platforms:
                return [q for g in goals for url in explicit_links if not g.get('platforms',{}).get('value') or 'official' in g['platforms']['value'] if (q:=Query(goal_id=g['goal_id'],platform='official',query='官网原文',source_url=url)).model_dump() not in queries]
            if any(url not in links for url in plan.follow_link_candidates):
                raise ValueError('Unverified directory link')
            for url in plan.follow_link_candidates:
                for goal in goals:
                    if 'official' in platforms and (not goal.get('platforms',{}).get('value') or 'official' in goal['platforms']['value']):
                        plan.queries.append(Query(goal_id=goal['goal_id'],platform='official',query='官网原文',source_url=url))
            ids={g['goal_id'] for g in goals};pairs=set()
            for q in plan.queries:
                pair=(q.goal_id,q.platform)
                if q.goal_id not in ids or q.platform not in platforms or (pair in pairs and (q.source_url or q.query) not in links):
                    raise ValueError('Query routing violated scope')
                if q.source_url and (q.platform!='official' or q.source_url not in links):raise ValueError('Unverified source URL')
                goal=next(g for g in goals if g['goal_id']==q.goal_id)
                if goal.get('platforms',{}).get('value') and q.platform not in goal['platforms']['value']:
                    raise ValueError('Query expanded an explicit per-goal source constraint')
                pairs.add(pair)
            planned=[q for q in plan.queries if q.model_dump() not in queries and status.get(q.platform)!='unavailable']
            return planned

    def save_card(self,owner,task,turn,identifier):
        from ..xiaohongshu.library.organization import LinkInput,link_data,with_public_body
        row=self.store.turn(owner,task,turn)
        data=json.loads(row['data'])
        if not self.library or not any(c['doc_id']==identifier for c in data.get('cards',[])):
            raise HTTPException(404,detail={'code':'SEARCH_CARD_NOT_FOUND'})
        document=next((d for d in data.get('documents',[]) if d['doc_id']==identifier),None)
        if not document or not document.get('body'):
            raise HTTPException(404,detail={'code':'SEARCH_CARD_BODY_NOT_FOUND'})
        snapshot=link_data(LinkInput(url=document['url'],title=document['title']))
        snapshot=with_public_body(snapshot,document['title'],document['body'],upstream_truncated=bool(document.get('text_truncated')))
        return self.library.capture(owner,snapshot)
