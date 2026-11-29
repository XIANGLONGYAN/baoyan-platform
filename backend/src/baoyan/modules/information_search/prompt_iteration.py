"""Candidate-only prompt evaluation; never edits production instructions."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

STATES = frozenset(('completed','failed','cancelled','awaiting_user','interpreting','planning','searching','reading','assessing','composing'))
STAGES = frozenset(('interpret','queries','assess','compose'))


def aggregate_feedback(path=None):
    """Latest explicit choices only; never select personal words, article text or identity values."""
    result={'availability':'not_configured','source':'latest_article_rating','users':0,'rated_articles':0,
            'ratings':dict(helpful=0,neutral=0,less=0,other=0)}
    if path is None:return result
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as db:
            tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'personal_wechat_ratings','personal_wechat_articles'}<=tables:
                result['availability']='unavailable';return result
            result['users']=db.execute("SELECT COUNT(DISTINCT a.owner) FROM personal_wechat_ratings r JOIN personal_wechat_articles a ON a.id=r.article").fetchone()[0]
            rows=db.execute("SELECT r.rating,COUNT(*) FROM personal_wechat_ratings r JOIN personal_wechat_articles a ON a.id=r.article GROUP BY r.rating").fetchall()
        for rating,count in rows:result['ratings'][rating if rating in ('helpful','neutral','less') else 'other']+=count
        result['rated_articles']=sum(result['ratings'].values());result['availability']='available'
    except (sqlite3.DatabaseError,OSError):result['availability']='unavailable'
    return result


def aggregate(path,feedback_path=None):
    """Read counts only, never private requests, scope values, materials or owner identities."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as db:
        users=db.execute('SELECT COUNT(DISTINCT owner) FROM search_turns').fetchone()[0]
        rows=db.execute('SELECT state,COUNT(*) FROM search_turns GROUP BY state').fetchall()
        usage=dict(db.execute("SELECT CASE WHEN json_valid(request) THEN CASE WHEN json_extract(request,'$.expected_scope_version')>0 THEN 'followup' ELSE 'new_task' END ELSE 'unknown' END,COUNT(*) FROM search_turns GROUP BY 1").fetchall())
    states={s:0 for s in sorted(STATES)}
    states['other']=0
    for state,count in rows:
        states[state if state in STATES else 'other']+=count
    return {'schema_version':2,'explicit_feedback':aggregate_feedback(feedback_path),'users':users,'turns':sum(states.values()),'states':states,'usage':{key:usage.get(key,0) for key in ('new_task','followup','unknown')}}


def candidate(stage,instruction,baseline,counts):
    """Propose a general rule with aggregates, separate from personal learning."""
    if stage not in STAGES or not instruction.strip(): raise ValueError('Invalid candidate')
    if counts.get('schema_version')!=2 or set(counts)!= {'schema_version','explicit_feedback','users','turns','states','usage'} or set(counts['states']) != STATES|{'other'}:
        raise ValueError('Only aggregated telemetry is accepted')
    if set(counts['usage'])!={'new_task','followup','unknown'}:raise ValueError('Invalid usage enum')
    for value in [counts['users'],counts['turns'],*counts['states'].values(),*counts['usage'].values()]:
        if type(value) is not int or value<0: raise ValueError('Invalid count')
    feedback=counts['explicit_feedback']
    if set(feedback)!={'availability','source','users','rated_articles','ratings'} or feedback['availability'] not in ('not_configured','unavailable','available') or feedback['source']!='latest_article_rating' or set(feedback['ratings'])!={'helpful','neutral','less','other'}:
        raise ValueError('Invalid explicit feedback aggregate')
    if any(type(value) is not int or value<0 for value in [feedback['users'],feedback['rated_articles'],*feedback['ratings'].values()]):raise ValueError('Invalid feedback count')
    return {'stage':stage,'baseline_sha256':hashlib.sha256(baseline.encode()).hexdigest(),
            'instruction':instruction,'aggregate':counts,'signal_basis':{'primary':'explicit_feedback','states_and_usage':'diagnostic_only','automatic_signal_selection':False},'release_state':'candidate_only',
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

async def production_run(stage,prompt,data,choice='configured'):
    """Use the production call, provider settings, schema assembly, retry and validation."""
    from .workflow_model import Budget,call,model_json
    from .workflow_models import QueryPlan
    if stage!='queries':raise ValueError('This evaluation entry supports queries only')
    async def runner(name,payload,model_choice,schema):
        return await model_json(name,payload,model_choice,schema,prompt_override=prompt)
    result=await call(stage,data,choice,QueryPlan,Budget(),runner=runner)
    return result.model_dump()


def query_checks(case,output):
    from .workflow_models import QueryPlan
    plan=QueryPlan.model_validate(output)
    allowed=set(case['input']['available_platforms'])
    required=case.get('required_terms',[])
    goal_platforms={g['goal_id']:g.get('platforms',{}).get('value',[]) for g in case['input'].get('goals',[])}
    links=set(case['input'].get('verified_directory_links',[]))
    pairs=set();unique=True
    for query in plan.queries:
        pair=(query.goal_id,query.platform)
        if pair in pairs and (query.source_url or query.query) not in links:unique=False
        pairs.add(pair)
    hard_scope=True
    if case['input'].get('personal_wechat_feedback'):
        from .workflow_scope import validate_feedback_query
        for query in plan.queries:
            if query.platform=='wechat':
                goal=next((g for g in case['input'].get('goals',[]) if g['goal_id']==query.goal_id),None)
                try:
                    if goal is None:raise ValueError('Unknown goal')
                    validate_feedback_query(query,goal)
                except ValueError:hard_scope=False
    return {'schema':True,'hard_scope':hard_scope,'unique_plans':unique,'source_constraints':all(q.platform in allowed and q.goal_id in goal_platforms and (not goal_platforms[q.goal_id] or q.platform in goal_platforms[q.goal_id]) for q in plan.queries),
            'explicit_terms':all(all(term in q.query for term in required) for q in plan.queries),
            'exclusions':all(not any(term in q.query for term in case.get('forbidden_positive_terms',[])) for q in plan.queries),
            'trusted_links':all(not q.source_url or (q.platform=='official' and q.source_url in links) for q in plan.queries) and all(url in links for url in plan.follow_link_candidates),
            'has_queries':bool(plan.queries)}


def main():
    import argparse
    import asyncio
    from .workflow_prompts import PROMPTS
    parser=argparse.ArgumentParser(description='Private-free aggregate and candidate-only paired evaluation')
    parser.add_argument('database',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--feedback-database',type=Path,help='Read-only database containing latest explicit article ratings')
    parser.add_argument('--candidate',type=Path,help='Team-provided shared queries instruction JSON; no automatic proposal generation')
    parser.add_argument('--cases',type=Path,help='Reviewed synthetic query cases')
    parser.add_argument('--model-choice',default='configured',choices=('configured','deepseek-flash','gpt-6.2-sol'))
    args=parser.parse_args()
    counts=aggregate(args.database,args.feedback_database)
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'aggregate.json').write_text(json.dumps(counts,ensure_ascii=False,indent=2),encoding='utf-8')
    if args.candidate:
        if not args.cases: parser.error('--cases is required with --candidate')
        async def evaluate():
            rule=json.loads(args.candidate.read_text(encoding='utf-8-sig'))
            proposal=candidate('queries',rule['instruction'],PROMPTS['queries'],counts)
            cases=json.loads(args.cases.read_text(encoding='utf-8-sig'))
            async def run(stage,prompt,data):return await production_run(stage,prompt,data,args.model_choice)
            report=await compare(proposal,PROMPTS['queries'],cases,run,query_checks)
            return {'candidate':proposal,'evaluation':report}
        report=asyncio.run(evaluate())
        (args.output/'candidate-evaluation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__': main()
