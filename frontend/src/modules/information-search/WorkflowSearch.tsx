import { Loading } from '../../shared/Loading';
import type { ReactNode } from 'react';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUpLeft, BookMarked, ChevronDown, Mail, MessageSquarePlus, Search, Settings2 } from 'lucide-react';
import { errorMessage, request } from '../../shared/http';
import { Dialog } from '../../shared/Dialog';
import { useAuth } from '../accounts/AuthProvider';
import * as library from '../information-library/api';
import { useCapabilities } from '../xiaohongshu/api';
import { SourceInvitation, WechatSourceInvitation } from './UnifiedSearchPage';
import { Preferences } from '../information-library/ExperienceRecommendations';
import DiandianTurnResult, { DiandianRecovery } from './DiandianTurnResult';
import XhsSearchRecovery from './XhsSearchRecovery';
import type { components } from './api.generated';
import './experience-layout.css';

type Turn = components['schemas']['TurnView'];
type View = Omit<Required<Turn>, 'questions'|'xhs_search_mode'|'diandian_reports'|'diandian_available'|'platform_reasons'> &
  Partial<Pick<Turn,'xhs_search_mode'|'diandian_reports'|'diandian_available'|'platform_reasons'>> &
  {questions: Required<components['schemas']['Question']>[]};
type Card = components['schemas']['Card'];
type Confirmation = components['schemas']['Confirmation'];
const root='/information-search/workflow';
const labels: Record<string,string>={interpreting:'正在理解问题…',verifying:'正在核对官网…',planning:'正在准备检索…',searching:'正在检索…',reading:'正在读取正文…',assessing:'正在核对内容…',composing:'正在整理结果…'};
const sourceStates: Record<string,string>={searching:'正在检索',completed:'已检索',partial:'部分完成',unavailable:'暂时不可用'};
const platform: Record<string,string>={official:'院校官网',wechat:'微信公众号',zhihu:'知乎',xiaohongshu:'小红书笔记'};
const sampleQuestions = [
  '计算机学院夏令营通常需要哪些申请材料？',
  '新闻传播专业的预推免面试会问什么？',
  '保研研究计划怎样介绍自己的科研经历？',
];

function sourceLabel(view:View,key:string) {
  return key==='xiaohongshu' && view.xhs_search_mode==='diandian' ? '小红书' : platform[key];
}

function ResultSources({view}:{view:View}) {
  const links=new Map<string,string>();
  const add=(url:string,label:string)=>{if(/^https?:\/\//i.test(url)&&!links.has(url))links.set(url,label||'查看原文');};
  view.cards.forEach(card=>add(card.url,card.title));
  view.answer_blocks.forEach(block=>block.citations.forEach(c=>add(c.url,c.label)));
  view.diandian_reports?.forEach(report=>report.references?.forEach(r=>add(r.url,r.title)));
  const unread=new Set(view.diandian_reports?.flatMap(report=>(report.references||[]).filter(r=>r.read_status==='source_link').map(r=>r.url)));
  const items=[...links].map(([url,label])=><span key={url}><a href={url} target="_blank" rel="noreferrer">{label}</a>{unread.has(url)?' · 正文待核':''}</span>);
  return items.length ? <nav className="experience-source-links" aria-label="本轮原文"><strong>原文来源</strong>{items.slice(0,3)}
    {items.length>3&&<details><summary>其余 {items.length-3} 条</summary>{items.slice(3)}</details>}</nav> : null;
}

export default function WorkflowSearch({ history }: { history?: ReactNode }) {
  const {user}=useAuth();
  return <OwnedWorkflow key={user?.id||'guest'} history={history}/>;
}

function OwnedWorkflow({ history }: { history?: ReactNode }) {
  const {user}=useAuth();
  const [params,setParams]=useSearchParams();
  const stateKey='baoyan.workflow-search.'+user?.id;
  const [restored]=useState<{question:string;model:string;current:View|null;display:View|null;offset:number;saved:Record<string,string>}|null>(()=>{
    if(params.has('q'))return null;
    try {
      const value=JSON.parse(sessionStorage.getItem(stateKey)||'null');
      if(params.has('task')&&(value?.current?.task_id!==params.get('task')||value?.current?.turn_id!==params.get('turn')))return null;
      return value;
    } catch {return null;}
  });
  const [question,setQuestion]=useState(restored?.question??(params.has('task')?'':params.get('q')||''));
  const [followup,setFollowup]=useState('');
  const [followOpen,setFollowOpen]=useState(false);
  const [model,setModel]=useState(restored?.model??'deepseek-flash');
  const [current,setCurrent]=useState<View|null>(restored?.current??null);
  const [display,setDisplay]=useState<View|null>(restored?.display??null);
  const [answers,setAnswers]=useState<Record<string,string>>({});
  const [skipped,setSkipped]=useState<Record<string,boolean>>({});
  const [reading,setReading]=useState<Card|null>(null);
  const [inline,setInline]=useState(false);
  const [guidance,setGuidance]=useState('');
  const [guidanceError,setGuidanceError]=useState('');
  const [sentGuidance,setSentGuidance]=useState('');
  const [sendingGuidance,setSendingGuidance]=useState(false);
  const guidanceLock=useRef(false);
  const guidanceAttempt=useRef<{parent:string;text:string;id:string}|null>(null);
  const [offset,setOffset]=useState(restored?.offset??0);
  const [saved,setSaved]=useState<Record<string,string>>(restored?.saved??{});
  const composer = useRef<HTMLTextAreaElement>(null);
  const followupField = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (followOpen) followupField.current?.focus();
  }, [followOpen]);
  const cache=useQueryClient();
  const mounted=useRef(true);
  const selected=useRef(taskKey(params));
  useEffect(()=>{
    if(!params.has('task')&&!params.has('q')&&restored?.current){
      setParams({task:restored.current.task_id,turn:restored.current.turn_id},{replace:true});
    }
  },[]);
  useEffect(()=>{
    try {sessionStorage.setItem(stateKey,JSON.stringify({question,model,current,display,offset,saved}));} catch { /* Storage may be unavailable. */ }
  },[stateKey,question,model,current,display,offset,saved]);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  useEffect(()=>{selected.current=taskKey(params);},[params.get('task'),params.get('turn')]);
  const lock=useRef(false);
  const confirming=useRef(false);
  const submissionSequence=useRef(0);
  const attempt=useRef<{signature:string;body:{task_id:string;turn_id:string;expected_scope_version:number;question:string;model_choice:string;displayed_turn_id?:string|null;displayed_doc_ids:string[]}}|null>(null);
  const preferences=useQuery({queryKey:['experience-preferences'],queryFn:()=>request<components['schemas']['ExperiencePreferences']>('/information-search/experience-preferences')});
  const capabilities=useCapabilities();
  const task=params.get('task'), turn=params.get('turn');
  const pageOffset=display?.task_id===task&&display?.turn_id===turn?offset:0;
  const poll=useQuery({queryKey:['search-workflow',user?.id,task,turn,pageOffset],enabled:Boolean(task&&turn),retry:false,
    queryFn:({signal})=>request<View>(`${root}/tasks/${task}/turns/${turn}?offset=${pageOffset}`,{signal}),
    refetchInterval:q=>{
      const state=q.state.data?.state;
      if(state==='completed'||state==='failed'||state==='cancelled')return false;
      return lock.current||confirming.current||(state&&labels[state])?1000:false;
    }});
  function accept(view:View) {
    if(!mounted.current || selected.current!==view.task_id+':'+view.turn_id)return;
    if(attempt.current?.body.turn_id===view.turn_id&&['failed','cancelled'].includes(view.state))attempt.current=null;
    setCurrent(view);
    if(view.state==='completed'){
      if(display?.task_id!==view.task_id||display?.turn_id!==view.turn_id)setOffset(0);
      setDisplay(view);
    }
    if(view.state==='awaiting_user'){
      setAnswers(Object.fromEntries(view.questions.map(q=>[q.field,q.options[0]||''])));setSkipped({});
    }
  }
  useEffect(()=>{if(poll.data)accept(poll.data);},[poll.data]);
  function acceptResponse(view:View){
    accept(view);
    if(view.state==='completed'&&attempt.current?.body.turn_id===view.turn_id)attempt.current=null;
  }
  const submit=useMutation({mutationFn:async(body:object)=>request<View>(root+'/turns',{method:'POST',body:JSON.stringify(body)}),onSuccess:acceptResponse,
    onError:(_error,body)=>{
      const ids=body as {task_id:string;turn_id:string};
      if(mounted.current&&selected.current===ids.task_id+':'+ids.turn_id)
        setCurrent(old=>old?{...old,state:'failed'}:old);
    }});
  const bookmark=useMutation({mutationFn:({view,card}:{view:View;card:Card})=>request<library.Item>(`${root}/tasks/${view.task_id}/turns/${view.turn_id}/cards/${card.doc_id}`,{method:'POST'}),
    onSuccess:(item,{card})=>{if(mounted.current){setSaved(old=>({...old,[card.doc_id]:item.id}));void cache.invalidateQueries({queryKey:library.key});}}});
  const confirm=useMutation({mutationFn:async()=>{
    confirming.current=true;
    const confirmations: Confirmation[]=(current?.questions||[]).map(q=>({field:q.field,value:answers[q.field]||'',skipped:!!skipped[q.field],remember_term:q.field.startsWith('term.')&&!skipped[q.field]?q.field.slice(5):'',context:'admission'}));
    return request<View>(`${root}/tasks/${current!.task_id}/turns/${current!.turn_id}/confirm`,{method:'POST',body:JSON.stringify({confirmations})});
  },onSuccess:acceptResponse,onSettled:()=>{confirming.current=false;}});
  const busy=submit.isPending||confirm.isPending||Boolean(current&&labels[current.state]);
  const pendingRecovery=Boolean(current?.recovery_tasks?.length);
  async function start(more:boolean,text?:string) {
    if(lock.current||busy)return;
    const sequence=++submissionSequence.current;
    lock.current=true;
    try {
      const input=(text??(more?followup:question)).trim();if(!input)return;
      confirm.reset();
      setSentGuidance('');setGuidanceError('');setGuidance('');
      setInline(more);
      const task_id=more?current?.task_id:undefined;
      const signature=JSON.stringify([task_id,input,model,more]);
      let scopeVersion=more?current?.scope_version||0:0;
      if(attempt.current?.signature===signature&&submit.isError){
        const previous=attempt.current.body;
        const persisted=await request<View>(`${root}/tasks/${previous.task_id}/turns/${previous.turn_id}`).catch(()=>null);
        if(!mounted.current||selected.current!==previous.task_id+':'+previous.turn_id)return;
        if(persisted){
          if(persisted.state!=='failed'&&persisted.state!=='cancelled'){
            submit.reset();
            acceptResponse(persisted);
            return;
          }
          attempt.current=null;
          if(more)scopeVersion=persisted.scope_version;
        }
      }
      if(attempt.current?.signature!==signature){
        const id=task_id||crypto.randomUUID();
        attempt.current={signature,body:{task_id:id,turn_id:crypto.randomUUID(),expected_scope_version:scopeVersion,question:input,model_choice:model,
          displayed_turn_id:more?display?.turn_id:null,displayed_doc_ids:more?display?.cards.map(c=>c.doc_id)||[]:[]}};
      }
      const body=attempt.current.body;
      selected.current=body.task_id+':'+body.turn_id;
      setCurrent({task_id:body.task_id,turn_id:body.turn_id,scope_version:body.expected_scope_version,state:'interpreting',questions:[],cards:[],answer_blocks:[],platform_status:{},has_more:false,can_continue:false,recovery_tasks:[]});
      const next=new URLSearchParams({task:body.task_id,turn:body.turn_id});setParams(next,{replace:true});
      await submit.mutateAsync(body).catch(()=>undefined);
    } finally {if(submissionSequence.current===sequence)lock.current=false;}
  }
  async function guide() {
    const text=guidance.trim();
    if (!current || !text || guidanceLock.current) return;
    const parent=current.task_id+':'+current.turn_id;
    if (selected.current!==parent) return;
    if (guidanceAttempt.current?.parent!==parent || guidanceAttempt.current.text!==text) {
      guidanceAttempt.current={parent,text,id:crypto.randomUUID()};
    }
    guidanceLock.current=true;
    setSendingGuidance(true);
    setGuidanceError('');
    try {
      const next=await request<View>(`${root}/tasks/${current.task_id}/turns/${current.turn_id}/steer`,{
        method:'POST',body:JSON.stringify({turn_id:guidanceAttempt.current.id,question:text,model_choice:model})
      });
      if (!mounted.current || selected.current!==parent) return;
      submissionSequence.current++;
      lock.current=false;
      selected.current=next.task_id+':'+next.turn_id;
      submit.reset();
      confirm.reset();
      setParams(new URLSearchParams({task:next.task_id,turn:next.turn_id}),{replace:true});
      setInline(false);
      accept(next);
      setSentGuidance(text);

      setGuidance(value=>value.trim()===text?'':value);
      guidanceAttempt.current=null;
    } catch (error) {
      if (mounted.current && selected.current===parent) setGuidanceError(errorMessage(error));
    } finally {
      guidanceLock.current=false;
      if (mounted.current) setSendingGuidance(false);
    }
  }
  async function cancel(){
    if(!current)return;
    await request(`${root}/tasks/${current.task_id}/turns/${current.turn_id}`,{method:'DELETE'});
    if(mounted.current&&selected.current===current.task_id+':'+current.turn_id){setCurrent({...current,state:'cancelled',questions:[]});attempt.current=null;}
  }
  const questions=current?.state==='awaiting_user'?<form onSubmit={(e:FormEvent)=>{e.preventDefault();confirm.mutate();}}>
    <h2>先确认搜索范围</h2>
    {current.questions.map(q=><fieldset key={q.field} disabled={confirm.isPending}><legend>{q.question}</legend>
      {q.source_url&&<a href={q.source_url} target="_blank" rel="noreferrer">查看官方依据</a>}
      {!!q.options.length&&<div className="experience-followup-options">{q.options.map(option=><button key={option} type="button" className="button button--secondary" aria-pressed={!skipped[q.field]&&answers[q.field]===option} onClick={()=>{setAnswers({...answers,[q.field]:option});setSkipped({...skipped,[q.field]:false});}}>{option}</button>)}</div>}
      <label>你的补充<input aria-label={q.question} maxLength={1000} disabled={!!skipped[q.field]} value={answers[q.field]||''} onChange={e=>setAnswers({...answers,[q.field]:e.target.value})}/></label>
      {q.can_skip&&<label><input type="checkbox" checked={!!skipped[q.field]} onChange={e=>setSkipped({...skipped,[q.field]:e.target.checked})}/>暂时跳过这一项</label>}
    </fieldset>)}
    <div className="information-actions"><button type="button" className="button" onClick={()=>void cancel()}>返回修改</button><button className="button button--primary" disabled={confirm.isPending||current.questions.some(q=>!skipped[q.field]&&!answers[q.field]?.trim())}>{confirm.isPending?'正在确认…':'确认并搜索'}</button></div>
  </form>:null;
  const starting = !task && !turn && !current && !display;
  return <div className={'workflow-desk' + (starting ? ' is-starting' : '')}>
    <div className="workflow-launch">
      <div className="workflow-input-area">
        <form className="workflow-compose" onSubmit={e=>{e.preventDefault();void start(false);}}>
          <label htmlFor="workflow-question"><Search size={24} aria-hidden="true" />你想了解什么？</label>
          <div className="workflow-input">
            <textarea id="workflow-question" ref={composer} value={question} rows={2} maxLength={1000}
              placeholder="输入院校、专业，或一个具体的问题…" onChange={e=>setQuestion(e.target.value)} disabled={busy}/>
            <button className="button button--primary" disabled={!question.trim()||busy}><Search size={15} aria-hidden="true" />开始搜索</button>
          </div>
        </form>
        <div className="workflow-utilities">
          <details className="experience-preferences">
            <summary><Settings2 size={15} aria-hidden="true" />检索偏好<ChevronDown size={13} aria-hidden="true" /></summary>
            <label className="workflow-model">调研模型<select value={model} onChange={e=>setModel(e.target.value)} disabled={busy}>{(capabilities.data?.model_options?.length?capabilities.data.model_options:['deepseek-flash']).map(value=><option key={value} value={value}>{value==='configured'?'工作台默认':value}</option>)}</select></label>
            {preferences.data&&<Preferences settings={preferences.data} className="experience-preference-fields"/>}
          </details>
          {history}
        </div>
      </div>
      {starting && <aside className="workflow-examples" aria-labelledby="sample-searches">
        <h2 id="sample-searches">问题示例</h2>
        {sampleQuestions.map(sample => <button key={sample} type="button" onClick={() => {
          setQuestion(sample);
          composer.current?.focus();
        }}>{sample}<ArrowUpLeft size={15} aria-hidden="true" /></button>)}
      </aside>}
    </div>
    <div className="experience-results">
    {busy&&current&&Object.keys(current.platform_status||{}).length>0&&<ul aria-label="各来源进度" className="experience-source-progress">
      {Object.entries(current.platform_status).filter(([key,value])=>platform[key]&&sourceStates[value]).map(([key,value])=>
        <li key={key}>{sourceLabel(current,key)} · {sourceStates[value]}</li>)}
    </ul>}
    <Loading active={busy} label={(labels[current?.state||'']||'正在整理结果…')+(display?' 正在更新，下面仍是上轮结果。':'')} />
    {busy&&<div className="experience-progress"><div className="experience-progress-track" role="progressbar" aria-label="资料检索进度"><i/></div></div>}
    {current?.xhs_search_mode==='diandian' && !!current.diandian_reports?.length && user?.id &&
        <DiandianRecovery key={current.turn_id} owner={user.id} task={current.task_id} turn={current.turn_id}
          reports={current.diandian_reports} completed={current.state==='completed'}
          onRetry={async()=>{
            const next=await request<View>(`${root}/tasks/${current.task_id}/turns/${current.turn_id}/diandian/retry`,{method:'POST',expectedUser:user.id});
            const key=['search-workflow',user.id,next.task_id,next.turn_id];
            await cache.cancelQueries({queryKey:key});
            cache.removeQueries({queryKey:key,type:'inactive'});
            cache.setQueryData([...key,0],next);
            if(selected.current===next.task_id+':'+next.turn_id)setOffset(0);
            accept(next);
          }}/>}
    {busy&&<button type="button" className="text-link" onClick={()=>void cancel()}>取消本次搜索</button>}
    {current?.state==='failed'&&!pendingRecovery&&<p role="alert">本轮未完成。{display?'下面保留的是上轮结果。':'请调整问题后重试。'}</p>}
    {(submit.isError||confirm.isError)&&<p role="alert">搜索未完成，请重试。</p>}
    {busy&&current&&labels[current.state]&&<form className="experience-followup" aria-label="补充搜索要求" onSubmit={e=>{e.preventDefault();void guide();}}>
      <label>补充搜索要求<textarea value={guidance} onChange={e=>setGuidance(e.target.value)} maxLength={1000}/></label>
      <button className="button button--primary" disabled={!guidance.trim()||sendingGuidance}>{sendingGuidance?'正在发送…':'发送引导'}</button>
      {guidanceError&&<p role="alert">{guidanceError}</p>}
    </form>}
    {sentGuidance&&<p role="status">已发送引导：{sentGuidance}</p>}
    <Dialog open={!!questions&&!inline} title="确认搜索范围" onClose={()=>void cancel()}>{!inline&&questions}</Dialog>
    {!starting && <div className="experience-results-title"><h2>搜索结果</h2><div className="workflow-result-actions">
      {display && <button type="button" className="text-link" disabled={busy} aria-expanded={followOpen} aria-controls="workflow-followup" onClick={()=>setFollowOpen(!followOpen)}><MessageSquarePlus size={16} aria-hidden="true" />我想追问</button>}
      <Link to="/research/library"><BookMarked size={16} aria-hidden="true" />收藏夹</Link>
    </div></div>}
    {followOpen&&<section id="workflow-followup" className="experience-followup" aria-label="继续当前搜索"><h2>继续当前搜索</h2><form onSubmit={e=>{e.preventDefault();void start(true);}}><label>追问内容<textarea ref={followupField} value={followup} onChange={e=>setFollowup(e.target.value)} maxLength={1000} disabled={busy}/></label><div className="information-actions"><button className="button button--primary" disabled={!followup.trim()||busy}>发送追问</button><button type="button" className="button" disabled={busy} onClick={()=>{setFollowup('再找一些');void start(true,'再找一些');}}>再找一些</button></div></form>{inline&&questions}</section>}
    {current?.recovery_tasks?.map(id=><XhsSearchRecovery key={id} id={id} onRecovered={async()=>{accept(await request<View>(`${root}/tasks/${current.task_id}/turns/${current.turn_id}/recover`,{method:'POST',body:JSON.stringify({task_id:id})}));}}/>)}
    {starting && <nav className="workflow-shelf" aria-label="继续浏览资料">
      <Link to="/research/library"><BookMarked size={18} aria-hidden="true" />查看收藏的资料</Link>
      <Link to="/research/messages"><Mail size={18} aria-hidden="true" />阅读消息速递</Link>
    </nav>}
    {display&&<section aria-label="已核对的搜索结果">{display.answer_blocks.map((block,i)=>{
      const [first,...rest]=block.text.trim().split(/\n+/);
      const profile=rest.some(line=>line.startsWith('研究方向：'));
      const direction=rest.find(line=>line.startsWith('研究方向：'))?.slice(5);
      const body=<>
        {(profile?rest:[first,...rest]).map((line,n)=><p key={n}>{line}</p>)}
      </>;
      return profile?<details className="experience-answer experience-mentor" key={i}><summary><strong>{first}</strong>
        {direction&&<span>{direction}</span>}</summary>{body}</details>:<details className="experience-answer" key={i} open><summary>回答摘要</summary>{body}</details>;
    })}
      {display.xhs_search_mode==='diandian'&&!!display.diandian_reports?.length&&<DiandianTurnResult reports={display.diandian_reports} hasAnswer={display.answer_blocks.length>0}/>}
      <ResultSources view={display}/>
      {!display.cards.length&&!display.answer_blocks.length&&!(display.xhs_search_mode==='diandian'&&display.diandian_reports?.length)&&!pendingRecovery&&!busy&&display.turn_id===current?.turn_id&&<p role="status">本次没有找到符合要求的可读资料。</p>}
      <div className="experience-card-grid">{display.cards.map(card=><article className="wechat-result" key={card.doc_id}>
        <p>{sourceLabel(display,card.platform)}{card.publisher?' · '+card.publisher:''}</p>
        <h3><a title={card.title} href={card.url} target="_blank" rel="noreferrer">{card.title}</a></h3><p>{card.summary}</p>
        {card.platform==='official'&&<SourceInvitation source={{...card,excerpt:card.summary,read_status:'readable'}}/>}
        {card.platform==='wechat'&&<WechatSourceInvitation source={{...card,excerpt:card.summary,read_status:'readable'}}/>}
        <div className="information-actions result-bookmark">{card.platform==='official'?<a className="text-link" href={card.url} target="_blank" rel="noreferrer">查看原文</a>:<button className="text-link" type="button" onClick={()=>setReading(card)}>阅读正文</button>}{saved[card.doc_id]?<Link to={'/research/library?item='+saved[card.doc_id]}>查看已收藏资料</Link>:<button className="text-link" disabled={bookmark.isPending} onClick={()=>bookmark.mutate({view:display,card})}>收藏</button>}</div>
      </article>)}</div>
      {bookmark.isError&&<p role="alert">{errorMessage(bookmark.error)}</p>}
      {display.has_more&&<button className="button" onClick={async()=>{const next=offset+10;const view=await request<View>(`${root}/tasks/${display.task_id}/turns/${display.turn_id}?offset=${next}`);if(mounted.current&&selected.current===view.task_id+':'+view.turn_id){setDisplay(view);setOffset(next);}}}>查看更多结果</button>}
      {display.can_continue&&<button className="button" disabled={busy} onClick={()=>{setFollowOpen(true);setFollowup('再找一些');void start(true,'再找一些');}}>继续寻找</button>}
    </section>}
    <Dialog open={!!reading} title={reading?.title||'原文'} onClose={()=>setReading(null)}><div style={{whiteSpace:'pre-wrap'}}>{reading?.read_text}</div>{reading&&<a href={reading.url} target="_blank" rel="noreferrer">打开原文</a>}</Dialog>
    </div>
  </div>;
}

function taskKey(params:URLSearchParams){return (params.get('task')||'')+':'+(params.get('turn')||'');}
