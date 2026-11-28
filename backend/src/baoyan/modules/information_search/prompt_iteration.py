"""Candidate-only prompt evaluation; never edits production instructions."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

STATES = frozenset(('completed','failed','cancelled','awaiting_user','interpreting','planning','searching','reading','assessing','composing'))
STAGES = frozenset(('interpret','queries','assess','compose'))


def aggregate(path):
    """Read counts only, never private requests, scope values, materials or owner identities."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as db:
        users=db.execute('SELECT COUNT(DISTINCT owner) FROM search_turns').fetchone()[0]
        rows=db.execute('SELECT state,COUNT(*) FROM search_turns GROUP BY state').fetchall()
        usage=dict(db.execute("SELECT CASE WHEN json_valid(request) THEN CASE WHEN json_extract(request,'$.expected_scope_version')>0 THEN 'followup' ELSE 'new_task' END ELSE 'unknown' END,COUNT(*) FROM search_turns GROUP BY 1").fetchall())
    states={s:0 for s in sorted(STATES)}
    states['other']=0
    for state,count in rows:
        states[state if state in STATES else 'other']+=count
    return {'schema_version':1,'users':users,'turns':sum(states.values()),'states':states,'usage':{key:usage.get(key,0) for key in ('new_task','followup','unknown')}}


def candidate(stage,instruction,baseline,counts):
    """Propose a general rule with aggregates, separate from personal learning."""
    if stage not in STAGES or not instruction.strip(): raise ValueError('Invalid candidate')
    if counts.get('schema_version')!=1 or set(counts)!= {'schema_version','users','turns','states','usage'} or set(counts['states']) != STATES|{'other'}:
        raise ValueError('Only aggregated telemetry is accepted')
    if set(counts['usage'])!={'new_task','followup','unknown'}:raise ValueError('Invalid usage enum')
    for value in [counts['users'],counts['turns'],*counts['states'].values(),*counts['usage'].values()]:
        if type(value) is not int or value<0: raise ValueError('Invalid count')
    return {'stage':stage,'baseline_sha256':hashlib.sha256(baseline.encode()).hexdigest(),
            'instruction':instruction,'aggregate':counts,'release_state':'candidate_only',
            'publication':'team_review_required'}


async def compare(proposal,baseline,cases,run,check):
    """Same frozen synthetic cases and validators; no automatic release or score threshold."""
    if hashlib.sha256(baseline.encode()).hexdigest()!=proposal['baseline_sha256']:
        raise ValueError('Baseline changed; regenerate candidate')
    if not cases or any(c.get('origin')!='synthetic' for c in cases):
        raise ValueError('Use separately reviewed synthetic evaluation cases')
    results=[]
    for case in cases:
        pair={'case_id':case['id']}
        for label,prompt in [('baseline',baseline),('candidate',baseline+'\n'+proposal['instruction'])]:
            try:
                output=await run(proposal['stage'],prompt,case['input'])
                pair[label]={'checks':check(case,output)}
            except Exception as exc:
                pair[label]={'error_type':type(exc).__name__}
        results.append(pair)
    return {'release_state':'candidate_only','publication':'team_review_required',
            'baseline_sha256':proposal['baseline_sha256'],'cases':results,
            'case_set_sha256':hashlib.sha256(json.dumps(cases,sort_keys=True,ensure_ascii=False).encode()).hexdigest()}

async def propose(stage,baseline,counts,run):
    # The optimization model sees counts and shared instructions, no personal profile or examples.
    candidate(stage,'validation only',baseline,counts)
    response=await run('proposal',
        '根据枚举聚合提出一条通用提示词改进候选，不推断个人事实，不复述用户用词。无充分依据可返回空instruction。只输出JSON {"instruction":"...","rationale":"..."}。不声称少量样本证明有效。',
        {'stage':stage,'baseline':baseline,'aggregate':counts})
    if not response.get('instruction','').strip(): return None
    return candidate(stage,response['instruction'],baseline,counts)


async def provider_run(stage,prompt,data):
    """Explicit offline invocation through the project's configured model, not a live prompt override."""
    from ..xiaohongshu.connector.model import ModelSettings,create_model_client,run_model
    class NoTools:
        def tool_definitions(self): return []
        async def call_tool(self,*args,**kwargs): return {'ok':False}
    settings=ModelSettings.for_choice('deepseek-flash')
    async with create_model_client(settings,timeout=25) as client:
        result=await run_model(json.dumps(data,ensure_ascii=False),connector=NoTools(),model_client=client,
            model_name=settings.model,max_rounds=1,max_tool_calls=0,skill_instructions=prompt,
            thinking_mode=settings.thinking_mode,use_responses=settings.uses_responses)
    if result.status!='completed' or not result.answer: raise ValueError('Incomplete model output')
    return json.loads(result.answer)


def query_checks(case,output):
    from .workflow_models import QueryPlan
    plan=QueryPlan.model_validate(output)
    allowed=set(case['input']['available_platforms'])
    required=case.get('required_terms',[])
    goal_platforms={g['goal_id']:g.get('platforms',{}).get('value',[]) for g in case['input'].get('goals',[])}
    return {'schema':True,'source_constraints':all(q.platform in allowed and q.goal_id in goal_platforms and (not goal_platforms[q.goal_id] or q.platform in goal_platforms[q.goal_id]) for q in plan.queries),
            'explicit_terms':all(all(term in q.query for term in required) for q in plan.queries),
            'has_queries':bool(plan.queries)}


def main():
    import argparse
    import asyncio
    from .workflow_prompts import PROMPTS
    parser=argparse.ArgumentParser(description='Private-free aggregate and candidate-only paired evaluation')
    parser.add_argument('database',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--model-proposal',action='store_true',help='Explicitly spend model calls on a generic queries-stage candidate')
    parser.add_argument('--cases',type=Path,help='Reviewed synthetic query cases, required to evaluate proposal')
    args=parser.parse_args()
    counts=aggregate(args.database)
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'aggregate.json').write_text(json.dumps(counts,ensure_ascii=False,indent=2),encoding='utf-8')
    if args.model_proposal:
        if not args.cases: parser.error('--cases is required with --model-proposal')
        async def evaluate():
            proposal=await propose('queries',PROMPTS['queries'],counts,provider_run)
            if proposal is None: return {'release_state':'no_candidate'}
            cases=json.loads(args.cases.read_text(encoding='utf-8-sig'))
            report=await compare(proposal,PROMPTS['queries'],cases,provider_run,query_checks)
            return {'candidate':proposal,'evaluation':report}
        report=asyncio.run(evaluate())
        (args.output/'candidate-evaluation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__': main()
