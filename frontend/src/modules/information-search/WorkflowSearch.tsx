import { Loading } from '../../shared/Loading';
import { campusChoices } from './campusChoices';
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { ArrowUpLeft, ArrowUpRight, Bookmark, BookMarked, BookOpen, ChevronDown, Mail, MessageSquarePlus, Search, Settings2 } from 'lucide-react';
import { Link, useLocation, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, errorMessage, request } from '../../shared/http';
import { immediateWrite, offlineWrite } from './immediateWrite';
import { Dialog } from '../../shared/Dialog';
import { useAuth } from '../accounts/AuthProvider';
import * as library from '../information-library/api';
import { useCapabilities } from '../xiaohongshu/api';
import { SourceInvitation, WechatSourceInvitation } from './UnifiedSearchPage';
import { Preferences } from '../information-library/ExperienceRecommendations';
import DiandianTurnResult, { DiandianRecovery } from './DiandianTurnResult';
import XhsSearchRecovery from './XhsSearchRecovery';
import CandidateReading from './CandidateReading';
import { suggestedSearch } from './workflowSuggestedSearch';
import { displayedCardIds, linkPlatform, organizeResults, safeWechatArticle, safeZhihuUrl } from './workflowResults';
import type { components } from './api.generated';
import './experience-layout.css';

type Turn = components['schemas']['TurnView'];
type OptionalFields = 'xhs_search_mode'|'diandian_reports'|'diandian_available'|'platform_reasons'|'zhihu_candidates'|'wechat_candidates'|'xiaohongshu_candidates'|'checked_source_links'|'wechat_verification'|'initial_question';
type View = Omit<Required<Turn>, 'questions'|OptionalFields> &
  Partial<Pick<Turn,OptionalFields>> &
  {questions: Required<components['schemas']['Question']>[]};
type Card = components['schemas']['Card'];
type Confirmation = components['schemas']['Confirmation'];
const root='/information-search/workflow';
const labels: Record<string,string>={interpreting:'正在理解问题…',verifying:'正在核对官网…',planning:'正在准备检索…',searching:'正在检索…',reading:'正在读取正文…',assessing:'正在核对内容…',composing:'正在整理结果…'};
const sourceStates: Record<string,string>={searching:'正在检索',completed:'已检索',partial:'部分完成',unavailable:'暂时不可用',reused:'已核对原文'};
const platform: Record<string,string>={official:'院校官网',wechat:'微信公众号',zhihu:'知乎',xiaohongshu:'小红书'};
const sampleQuestions = [
  '计算机学院夏令营通常需要哪些申请材料？',
  '新闻传播专业的预推免面试会问什么？',
  '保研研究计划怎样介绍自己的科研经历？',
];

const sourceProblems: Record<string,string> = {
  timeout:'请求超时',connection_failed:'连接失败',busy:'服务繁忙',rate_limited:'请求受限',
  login_required:'需要登录',verification_required:'需要验证',interrupted:'本轮检索中断',
  not_configured:'连接尚未启用',quota_unavailable:'当前服务额度不足',upstream_unavailable:'来源暂时不可用',
};

const officialHints: Record<string,string> = {
  restart_school:'本轮未开始。换学校请在新搜索中写明学校和学院。',
  separate_person_direction:'本轮未开始。请先输入学校、学院和老师姓名，查询研究方向。',
  separate_intake_direction:'本轮未开始。请分别查询该年招生通知和导师研究方向。',
  official_read_incomplete:'官网资料暂时没能读完，请稍后重试。',
  official_column_only:'通知正文暂时无法读取，可到学校招生栏目查看。',
  no_matching_direction:'已读取的官网资料里没有找到符合这一方向的导师。可以换个关键词再试。',
  no_application_checklist:'已读资料里没找到申请材料清单。请查看同年招生简章或申请通知。',
  specify_intake:'请在新搜索中写明招生年份。',
  no_additional_originals:'这次没有读到新的官网资料。',
};

function sourceProblem(view:View,key:string) {
  if(key==='xiaohongshu'&&view.platform_reasons?.xiaohongshu==='assessment_unavailable')
    return '已找到来源链接，暂未纳入总结';
  if(key==='wechat'&&view.platform_reasons?.wechat==='verification_required') return '暂未读到原文';
  return sourceProblems[view.platform_reasons?.[key]||''];
}

function hasUnreadLinks(view:View) {
  return Boolean(view.zhihu_candidates?.some(c=>safeZhihuUrl.test(c.url)) ||
    view.wechat_candidates?.some(c=>safeWechatArticle.test(c.url)) ||
    view.xiaohongshu_candidates?.some(c=>/^https?:\/\//i.test(c.url)) ||
    view.diandian_reports?.some(r=>r.references?.some(c=>c.read_status==='source_link'&&/^https?:\/\//i.test(c.url))));
}

function hasResults(view:View) {
  return Boolean(view.cards.length || view.answer_blocks.length || hasUnreadLinks(view) ||
    view.diandian_reports?.some(r=>r.status==='ready'&&r.references?.some(c=>/^https?:\/\//i.test(c.url))));
}

function emptyResultMessage(view:View) {
  if(view.platform_reasons?.model)return '暂时无法生成总结。';
  if(view.checked_source_links?.some(item=>/^https?:\/\//i.test(item.url)))
    return '已核对的原文里没有足够信息回答这个问题。';
  const states=Object.entries(view.platform_status).filter(([key])=>platform[key]);
  if(states.length===1&&states[0][1]==='unavailable')
    return sourceProblem(view,states[0][0])
      ? '本轮未能取得可读资料。'
      : platform[states[0][0]]+'暂时不可用，请稍后重试。';
  if(states.length>0&&states.every(([,state])=>state==='unavailable'))
    return '本轮搜索来源暂时不可用，请稍后重试。';
  return '本次没有找到符合要求的可读资料。';
}

function resultText(text='') {
  return text.replace(/小红书\s*(?:[·（(]\s*)?点点[）)]?|\bdiandian\b|(?<!一)点点(?:所引(?:用)?(?=笔记|原文)|(?=的?(?:回答|搜索|检索|助手|提供|给出|显示|[：:])))/gi,'小红书')
    .replace(/知乎\s*直答(?:\s*agent)?/gi,'知乎');
}

function SourceExcerpt({text,compact=false}:{text:string;compact?:boolean}) {
  const [expanded,setExpanded] = useState(false);
  if (!text) return null;
  const portions = resultText(text).split('\n…\n');
  if (compact) {
    const label=expanded?'收起摘录':'展开摘录';
    return <>
      <button type="button" className="source-toggle" aria-expanded={expanded} aria-label={label}
        title={label} onClick={()=>setExpanded(open=>!open)}>摘录<ChevronDown size={14} aria-hidden="true"/></button>
      {expanded&&<div className="experience-excerpt"><div className="excerpt-full">
        {portions.map((part,i)=><p key={i}>{part}</p>)}
      </div></div>}
    </>;
  }
  const long = text.length > 88 || portions.length > 1 || text.split('\n').length > 3;
  return <div className="experience-excerpt">
    <div className={long&&!expanded?'excerpt-preview':'excerpt-full'}>
      {portions.map((part,i)=><p key={i}>{part}</p>)}
    </div>
    {long&&<button type="button" className="text-link" aria-expanded={expanded}
      onClick={()=>setExpanded(open=>!open)}>{expanded?'收起摘录':'展开摘录'}</button>}
  </div>;
}

function PointLinks({point}:{point:components['schemas']['AnswerBlock']}) {
  const originals=[...new Map(point.citations.filter(c=>/^https?:\/\//i.test(c.url)).map(c=>[c.url,c])).values()];
  return <span className="source-point-links">{originals.map((c,i)=><a key={c.url}
    href={c.url} target="_blank" rel="noreferrer" title={resultText(c.label)}>
    原文{originals.length>1?' '+(i+1):''}
  </a>)}</span>;
}

function LinkBookmark({url,title}:{url:string;title:string}) {
  const {user}=useAuth();
  const owner=user?.id;
  const cache=useQueryClient();
  const queryKey=[...library.key,'source-link',owner,url];
  const lookup=(signal?:AbortSignal)=>request<library.Entry|null>(
    '/information-library/saved-link?'+new URLSearchParams({url}),{expectedUser:owner,signal});
  const saved=useQuery({queryKey,queryFn:({signal})=>lookup(signal),enabled:!!owner,retry:false});
  const save=useMutation({
    ...immediateWrite,
    mutationFn:async()=>{
      try {
        return await request<library.Item>('/information-library/links',{
          method:'POST',expectedUser:owner,body:JSON.stringify({url,title:Array.from(title).slice(0,500).join('')}),
        });
      } catch(error) {
        // A failed body read can still leave a valid link in the owner's library.
        if(error instanceof ApiError&&error.status===409) {
          const existing=await lookup();
          if(existing?.active)return existing;
        }
        throw error;
      }
    },
    onSuccess:async item=>{
      await cache.cancelQueries({queryKey});
      cache.setQueryData(queryKey,item);
      void cache.invalidateQueries({queryKey:library.key,predicate:q=>q.queryKey[1]!=='source-link'});
    },
  });
  if(!owner)return null;
  if(saved.data?.active)return <Link className="source-save" title="打开收藏" to={'/research/library?item='+saved.data.id}>
    <Bookmark size={15} fill="currentColor" aria-hidden="true"/>已收藏</Link>;
  return <>
    <button type="button" className="source-save" disabled={save.isPending} onClick={()=>save.mutate()}>
      <Bookmark size={15} aria-hidden="true"/>{save.isPending?'保存中…':save.isError?'重试':'收藏'}
    </button>
    {save.isError&&<span role="alert">{save.error===offlineWrite?offlineWrite.message:library.message(save.error)}</span>}
  </>;
}

function sourceBookmark(platform:string,item:{url:string;title:string}){
  if(platform!=='wechat'&&platform!=='xiaohongshu')return null;
  return <LinkBookmark key={item.url} url={item.url} title={resultText(item.title)}/>;
}

function ResultSources({view}:{view:View}) {
  const links=new Map<string,string>();
  const add=(url:string,label:string)=>{if(/^https?:\/\//i.test(url)&&!links.has(url))links.set(url,label||'查看原文');};
  view.cards.forEach(card=>add(card.url,resultText(card.title)));
  view.answer_blocks.forEach(block=>block.citations.forEach(c=>add(c.url,resultText(c.label))));
  view.diandian_reports?.forEach(report=>report.references?.forEach(r=>add(r.url,resultText(r.title))));
  const indexed=new Set(view.cards.filter(card=>card.retrieval_method==='official_index').map(card=>card.url));
  const items=[...links].map(([url,label])=><span key={url}><a href={url} target="_blank" rel="noreferrer">{label}</a>{indexed.has(url)?' · 网页索引':''}
    {!view.cards.some(card=>card.url===url)&&sourceBookmark(linkPlatform(url),{url,title:label})}</span>);
  return <SourceList title="原文来源" label="本轮原文" items={items}/>;
}

function SourceList({title,label=title,items}:{title:string;label?:string;items:ReactNode[]}) {
  return items.length ? <nav className="experience-source-links" aria-label={label}><strong>{title}</strong>{items.slice(0,3)}
    {items.length>3&&<details><summary>其余 {items.length-3} 条</summary>{items.slice(3)}</details>}</nav> : null;
}

function WechatRecovery({challenge, onRetry,owner,task,turn,savedId,onSaved,prompt,dismiss}:{
  prompt:boolean; dismiss:()=>void;
  challenge:NonNullable<Turn['wechat_verification']>;
  onRetry:(token:string)=>Promise<void>;
  owner:string; task:string; turn:string; savedId?:string; onSaved:(id:string)=>void;
}) {
  const opened=useRef(false);
  const retrying=useRef(false);
  const [waiting,setWaiting]=useState(false);
  const retry=useMutation({mutationFn:()=>onRetry(challenge.token),retry:false,
    onSettled:()=>{retrying.current=false;}});
  function resume(){
    if(retrying.current)return;
    opened.current=false;
    setWaiting(false);
    retrying.current=true;
    retry.mutate();
  }
  useEffect(()=>{
    if(!waiting)return;
    const back=()=>{
      if(opened.current&&document.visibilityState==='visible'&&document.hasFocus())resume();
    };
    window.addEventListener('focus',back);
    document.addEventListener('visibilitychange',back);
    return ()=>{
      window.removeEventListener('focus',back);
      document.removeEventListener('visibilitychange',back);
    };
  },[waiting]);
  if(!safeWechatArticle.test(challenge.url))return null;
  return <section className="experience-wechat-recovery" aria-label="微信公众号验证">
    {prompt&&<Dialog open title="工作台暂未读到微信原文" onClose={dismiss}>
      <p>能看到文章就直接返回，无需验证。只有微信弹出验证时才需要操作。返回后工作台会自动重试一次。</p>
      <div className="dialog-actions">
        <button type="button" className="button button--secondary" onClick={dismiss}>先看结果</button>
        <a className="button" href={challenge.url} target="_blank" rel="noreferrer"
          onClick={()=>{opened.current=true;setWaiting(true);dismiss();}}>打开微信原文</a>
      </div>
    </Dialog>}
    <span role="status">{retry.isPending?'正在读取微信原文…':waiting?'返回后将继续搜索':retry.isSuccess?'工作台仍未读到原文，无需反复验证':'工作台暂未读到微信原文'}</span>
    {!retry.isPending&&<a href={challenge.url} target="_blank" rel="noreferrer"
      onClick={()=>{opened.current=true;setWaiting(true);}}>打开微信原文</a>}
    <button className="button button--secondary" type="button" aria-label="返回后，继续搜索" disabled={retry.isPending} onClick={resume}>
      <span className="workflow-retry-prefix">返回后，</span>继续搜索
    </button>
    {retry.isError&&<span role="alert">微信原文读取失败，请重试。</span>}
    {(savedId||retry.isSuccess||retry.isError)&&<CandidateReading
      owner={owner} task={task} turn={turn} kind="wechat" url={challenge.url} title="微信公众号文章"
      savedId={savedId} onSaved={onSaved}/>}
  </section>;
}

export default function WorkflowSearch({ history }: { history?: ReactNode }) {
  const {user}=useAuth();
  const location=useLocation();
  // Keep cards across our own turn replacements. Opening another history
  // entry must detach all old drafts, in-flight callbacks and result actions.
  const entry=location.key+location.search;
  const committed=useRef({entry,instance:entry});
  const pending=useRef<string|null>(null);
  const instance=entry===committed.current.entry||location.search===pending.current
    ? committed.current.instance : entry;
  useLayoutEffect(()=>{
    if(entry===committed.current.entry)return;
    committed.current={entry,instance};
    pending.current=null;
  },[entry,instance]);
  return <OwnedWorkflow history={history} key={(user?.id||'guest')+':'+instance} onReplace={value=>{pending.current=value;}}/>;
}

type PendingGuidance={parent:string;text:string;id:string};

function OwnedWorkflow({history,onReplace}:{history?:ReactNode;onReplace:(value:string)=>void}) {
  const {user}=useAuth();
  const [params,setParams]=useSearchParams();
  function replaceTurn(next:URLSearchParams){
    onReplace(next.size?'?'+next.toString():'');
    setParams(next,{replace:true});
  }
  const stateKey='baoyan.workflow-search.'+user?.id;
  const [restored]=useState<{question:string;followup?:string;followOpen?:boolean;guidance?:string;sentGuidance?:string;pendingGuidance?:PendingGuidance;model:string;current:View|null;display:View|null;offset:number;saved:Record<string,string>}|null>(()=>{
    if(params.has('q'))return null;
    try {
      const value=JSON.parse(sessionStorage.getItem(stateKey)||'null');
      if(params.has('task')&&(value?.current?.task_id!==params.get('task')||value?.current?.turn_id!==params.get('turn')))return null;
      return value;
    } catch {return null;}
  });
  const [question,setQuestion]=useState(restored?.question??(params.has('task')?'':params.get('q')||''));
  const [choosingSchool,setChoosingSchool]=useState(false);
  const restoreQuestion=useRef(!restored?.question && params.has('task') && !params.has('q'));
  const [followup,setFollowup]=useState(restored?.followup??'');
  const [followOpen,setFollowOpen]=useState(Boolean(restored?.followOpen&&restored.display));
  const [model,setModel]=useState(restored?.model??'deepseek-flash');
  const [current,setCurrent]=useState<View|null>(restored?.current??null);
  const [display,setDisplay]=useState<View|null>(restored?.display??null);
  const [answers,setAnswers]=useState<Record<string,string>>({});
  const [skipped,setSkipped]=useState<Record<string,boolean>>({});
  const [reading,setReading]=useState<Card|null>(null);
  const [inline,setInline]=useState(false);
  const [guidance,setGuidance]=useState(restored?.guidance??'');
  const [guidanceError,setGuidanceError]=useState('');
  const [sentGuidance,setSentGuidance]=useState(restored?.sentGuidance??'');
  const [sendingGuidance,setSendingGuidance]=useState(false);
  const [cancellingId,setCancellingId]=useState('');
  const cancelling=cancellingId!==''&&cancellingId===taskKey(params);
  const guidanceInput=useRef<HTMLTextAreaElement>(null);
  const [cancelError,setCancelError]=useState('');
  const cancelLock=useRef('');
  const guidanceLock=useRef(false);
  // Refresh can happen after the server replaced the parent but before
  // the child reached the browser. Only recover by reading that exact turn.
  const pending=restored?.pendingGuidance;
  const guidanceAttempt=useRef<PendingGuidance|null>(pending&&restored.current&&
    pending.parent===restored.current.task_id+':'+restored.current.turn_id&&
    typeof pending.text==='string'&&/^[a-f0-9-]{36}$/i.test(pending.id)?pending:null);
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
      replaceTurn(new URLSearchParams({task:restored.current.task_id,turn:restored.current.turn_id}));
    }
  },[]);
  useEffect(()=>{
    try {sessionStorage.setItem(stateKey,JSON.stringify({question,followup,followOpen,guidance,
      sentGuidance,pendingGuidance:guidanceAttempt.current,model,current,display,offset,saved}));} catch { /* Storage may be unavailable. */ }
  },[stateKey,question,followup,followOpen,guidance,sentGuidance,sendingGuidance,model,current,display,offset,saved]);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  useEffect(()=>{selected.current=taskKey(params);},[params.get('task'),params.get('turn')]);
  const lock=useRef(false);
  const confirming=useRef('');
  const submissionSequence=useRef(0);
  const polledTerminal=useRef('');
  const attempt=useRef<{accepted?:boolean;signature:string;body:{task_id:string;turn_id:string;expected_scope_version:number;question:string;model_choice:string;displayed_turn_id?:string|null;displayed_doc_ids:string[]}}|null>(null);
  const [sentFollow,setSentFollow]=useState<{turn:string; text:string} | null>(null);
  const preferences=useQuery({queryKey:['experience-preferences'],queryFn:()=>request<components['schemas']['ExperiencePreferences']>('/information-search/experience-preferences')});
  const capabilities=useCapabilities();
  const task=params.get('task'), turn=params.get('turn');
  const pageOffset=display?.task_id===task&&display?.turn_id===turn?offset:0;
  const activeTurn=current?.task_id===task&&current?.turn_id===turn&&Boolean(labels[current.state]);
  const loadedPage=useRef<View|undefined>(undefined);
  const poll=useQuery<View>({queryKey:['search-workflow',user?.id,task,turn,pageOffset],enabled:Boolean(task&&turn),retry:false,
    // Switching to a page we just loaded must not trigger the same GET again.
    staleTime:q=>q.state.data && q.state.data===loadedPage.current ? 1000 : 0,
    queryFn:({signal})=>request<View>(`${root}/tasks/${task}/turns/${turn}?offset=${pageOffset}`,{signal:AbortSignal.any([signal,AbortSignal.timeout(15000)])}),
    refetchInterval:q=>{
      // The first GET may arrive before the POST commits. Keep polling an
      // accepted turn even when the query cache holds a 404 or an old question.
      if(!activeTurn&&!lock.current&&confirming.current!==task+':'+turn)return false;
      return q.state.status==='error'?Math.min(8000,1000*2**Math.min(q.state.errorUpdateCount,3)):1000;
    }});
  const [recoveryTurn,setRecoveryTurn]=useState('');
  const [wechatPromptTurn,setWechatPromptTurn]=useState('');
  function accept(view:View,verified=true) {
    if(!mounted.current || selected.current!==view.task_id+':'+view.turn_id)return;
    if(attempt.current?.body.turn_id===view.turn_id&&['failed','cancelled'].includes(view.state))attempt.current=null;
    if(verified&&view.state==='completed'&&view.recovery_tasks?.length)setRecoveryTurn(selected.current);
    setCurrent(view);
    if(['completed','failed','cancelled'].includes(view.state))setCancelError('');
    if(view.state==='completed'){
      // A failed replacement still shows the previous task and its draft.
      if(display&&display.task_id!==view.task_id){setFollowup('');setFollowOpen(false);}
      // Keep the latest scope for sending, but reference the documents still on screen.
      if(display?.task_id===view.task_id&&display.turn_id!==view.turn_id&&hasResults(display)&&!hasResults(view))return;
      if(display?.task_id!==view.task_id||display?.turn_id!==view.turn_id)setOffset(0);
      setDisplay(view);
    }
    if(view.state==='awaiting_user'){
      setAnswers(Object.fromEntries(view.questions.map(q=>[q.field,q.options[0]||''])));setSkipped({});
    }
  }
  function acceptResponse(view:View){
    const id=view.task_id+':'+view.turn_id;
    if(selected.current!==id||polledTerminal.current===id)return;
    if(['completed','failed','cancelled'].includes(view.state))polledTerminal.current=id;
    accept(view);
    if(view.state==='completed'&&attempt.current?.body.turn_id===view.turn_id)attempt.current=null;
  }
  // Do not let a paused mutation send a cancelled search after reconnecting.
  const [offline,setOffline]=useState(false);
  function canSend(){
    setOffline(!navigator.onLine);
    return navigator.onLine;
  }
  const offlineNotice=offline&&<p role="alert">提交时未联网，内容未发送。联网后请重新提交。</p>;
  const submit=useMutation({networkMode:'always',mutationFn:async(body:object)=>request<View>(root+'/turns',{method:'POST',expectedUser:user?.id,body:JSON.stringify(body)}),
    onSuccess:view=>{
      // A late POST must not replace progress or reset the answers being edited.
      const pending=attempt.current;
      if(['completed','failed','cancelled'].includes(view.state)||
        (pending?.body.turn_id===view.turn_id&&(!pending.accepted||view.state==='awaiting_user')))acceptResponse(view);
    },
    onError:(_error,body)=>{
      const ids=body as {task_id:string;turn_id:string};
      if(mounted.current&&attempt.current?.body.turn_id===ids.turn_id&&!attempt.current.accepted&&
        selected.current===ids.task_id+':'+ids.turn_id&&polledTerminal.current!==selected.current)
        setCurrent(old=>old?{...old,state:'failed'}:old);
    }});
  const bookmark=useMutation({...immediateWrite,mutationFn:({view,card}:{view:View;card:Card})=>request<library.Item>(`${root}/tasks/${view.task_id}/turns/${view.turn_id}/cards/${card.doc_id}`,{method:'POST',expectedUser:user?.id}),
    onSuccess:(item,{card})=>{if(mounted.current){setSaved(old=>({...old,[card.doc_id]:item.id}));void cache.invalidateQueries({queryKey:library.key});}}});
  const confirm=useMutation({networkMode:'always',mutationFn:async(skipOptional: boolean)=>{
    const confirmations: Confirmation[]=(current?.questions||[]).map(q=>({field:q.field,value:skipOptional?'':answers[q.field]||'',skipped:skipOptional||!!skipped[q.field],remember_term:q.field.startsWith('term.')&&!skipOptional&&!skipped[q.field]?q.field.slice(5):'',context:'admission'}));
    return request<View>(`${root}/tasks/${current!.task_id}/turns/${current!.turn_id}/confirm`,{method:'POST',expectedUser:user?.id,body:JSON.stringify({confirmations})});
  },onSuccess:acceptResponse,onSettled:(_data,_error,_variables,context)=>{
    if(context===confirming.current)confirming.current='';
  },onMutate:()=>{confirming.current=selected.current;return selected.current;}});
  const verifiedReceipt=Boolean(poll.isFetchedAfterMount&&!poll.isError&&poll.data?.state==='completed'&&poll.data.recovery_tasks?.length);
  useEffect(()=>{
    const view=poll.data;
    if(!view||selected.current!==view.task_id+':'+view.turn_id)return;
    // An older GET may finish after the POST has already returned a final answer.
    if(polledTerminal.current===selected.current&&!['completed','failed','cancelled'].includes(view.state))return;
    if(restoreQuestion.current && view.initial_question){
      restoreQuestion.current=false;
      setQuestion(view.initial_question);
    }
    // A fresh GET proves that this turn was accepted, even when the initial
    // POST hangs or disconnects. Keep polling or show the questions immediately.
    const terminal=['completed','failed','cancelled'].includes(view.state);
    const posted=attempt.current?.body.turn_id===view.turn_id?attempt.current:null;
    if(terminal||(poll.isFetchedAfterMount&&!poll.isError&&posted&&
      ((!posted.accepted&&labels[view.state])||view.state==='awaiting_user'))){
      if(posted){
        if(terminal||view.state==='awaiting_user')attempt.current=null;
        else posted.accepted=true;
      }
      submissionSequence.current++;
      lock.current=false;
      submit.reset();
    }
    if(terminal){
      polledTerminal.current=selected.current;
      confirming.current='';
      confirm.reset();
    }
    accept(view,verifiedReceipt);
  },[poll.data,verifiedReceipt]);
  const busy=submit.isPending||confirm.isPending||sendingGuidance||Boolean(current&&labels[current.state]);
  const resultStart=useRef<HTMLDivElement>(null);
  const seenAnswer=useRef('');
  const answeredFollow=!!sentFollow && display?.turn_id===sentFollow.turn && current?.turn_id===sentFollow.turn &&
    current.state==='completed' && !busy && sentFollow.text===followup.trim() && hasResults(display);
  useLayoutEffect(()=>{
    if(!answeredFollow||!sentFollow||seenAnswer.current===sentFollow.turn)return;
    seenAnswer.current=sentFollow.turn;
    const title=resultStart.current;
    if(title && title.getBoundingClientRect().top>window.innerHeight*.4 && !document.querySelector('dialog[open]'))
      title.scrollIntoView({block:'start'});
  },[answeredFollow,sentFollow]);
  // A failed child is a completed request at the HTTP layer. Recover the
  // actual steering text, not the earlier follow-up which started its parent.
  useEffect(()=>{
    if(busy||current?.state!=='failed'||selected.current!==current.task_id+':'+current.turn_id)return;
    if(display&&display.task_id!==current.task_id)return;
    const draft=guidance.trim()||sentGuidance;
    if(draft){
      setFollowOpen(true);
      setFollowup(draft);
      setGuidance('');
      setSentGuidance('');
    }
  },[busy,current?.state,current?.turn_id,display,guidance,sentGuidance]);
  useEffect(()=>{
    if(!busy&&guidance.trim()&&!sendingGuidance&&display&&current?.state==='completed'&&selected.current===current.task_id+':'+current.turn_id){
      setFollowOpen(true);
      setFollowup(guidance);
      setGuidance('');
    }
  },[busy,current?.state,display,guidance,sendingGuidance]);
  // Mounting recovery can issue a QR or submit a retry. A saved snapshot
  // can predate a cancellation or an already running recovery in another tab.
  const pendingRecovery=Boolean(current?.state==='completed'&&current.recovery_tasks?.length);
  const unverifiedRecovery=pendingRecovery&&recoveryTurn!==taskKey(params);
  const pendingWechatSummary=current?.state==='completed'&&current.platform_reasons?.wechat==='assessment_unavailable';
  const showingVerification=current?.state==='completed'&&user?.id&&current.wechat_verification
    &&safeWechatArticle.test(current.wechat_verification.url);
  const unavailableSources=display?Object.entries(display.platform_status).filter(([key,state])=>
    !(key==='wechat'&&showingVerification&&display.platform_reasons?.wechat==='verification_required')&&
    (state==='unavailable'||state==='partial')&&platform[key]&&sourceProblem(display,key)):[];
  const pageRequest=useRef<AbortController|null>(null);
  const [paging,setPaging]=useState(false);
  const [pageError,setPageError]=useState(false);
  useLayoutEffect(()=>{
    setPageError(false);
    setPaging(false);
    return ()=>{
      pageRequest.current?.abort();
      pageRequest.current=null;
    };
  },[task,turn,display,busy]);
  async function changePage(next:number) {
    if(!user||!display||busy||next<0||pageRequest.current)return;
    // A failed or empty follow-up can keep another turn's materials on screen.
    // Validate the selected conversation and displayed page independently.
    const selection=selected.current;
    const {task_id,turn_id}=display;
    const requestPage=new AbortController();
    pageRequest.current=requestPage;
    setPaging(true);
    setPageError(false);
    try {
      const view=await request<View>(`${root}/tasks/${task_id}/turns/${turn_id}?offset=${next}`,{
        expectedUser:user.id,signal:AbortSignal.any([requestPage.signal,AbortSignal.timeout(15000)]),
      });
      if(requestPage.signal.aborted||selection!==selected.current)return;
      if(view.task_id!==task_id||view.turn_id!==turn_id||view.state!=='completed'||!view.cards.length){
        setPageError(true);
        return;
      }
      if(task===task_id&&turn===turn_id){
        loadedPage.current=cache.setQueryData<View>(['search-workflow',user.id,task,turn,next],view);
      }
      setDisplay(view);
      setOffset(next);
    } catch {
      if(!requestPage.signal.aborted&&selection===selected.current)setPageError(true);
    } finally {
      if(pageRequest.current===requestPage){
        pageRequest.current=null;
        setPaging(false);
      }
    }
  }
  async function start(more:boolean,text?:string) {
    if(lock.current||busy||cancelLock.current===selected.current||!canSend())return;
    const sequence=++submissionSequence.current;
    lock.current=true;
    try {
      const input=(text??(more?followup:question)).trim();if(!input)return;
      confirm.reset();
      guidanceAttempt.current=null;
      setSentGuidance('');setGuidanceError('');setGuidance('');setCancelError('');
      setInline(more);
      if(more&&text){setFollowOpen(true);setFollowup(text);}
      // A failed replacement can leave an earlier, unrelated task on screen.
      // Reference its documents within that task, using the latest scope only
      // when the failed turn itself belonged to that same conversation.
      const parent=display&&display.task_id!==current?.task_id?display:current;
      const task_id=more?parent?.task_id:undefined;
      const signature=JSON.stringify([task_id,input,model,more]);
      let scopeVersion=more?parent?.scope_version||0:0;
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
          displayed_turn_id:more?display?.turn_id:null,displayed_doc_ids:more&&display?displayedCardIds(display):[]}};
      }
      const body=attempt.current.body;
      setWechatPromptTurn(body.turn_id);
      setSentFollow(more?{turn:body.turn_id,text:input}:null);
      if(!more && text)editQuestion(input);
      selected.current=body.task_id+':'+body.turn_id;
      setCurrent({task_id:body.task_id,turn_id:body.turn_id,scope_version:body.expected_scope_version,state:'interpreting',questions:[],cards:[],answer_blocks:[],platform_status:{},has_more:false,can_continue:false,recovery_tasks:[]});
      replaceTurn(new URLSearchParams({task:body.task_id,turn:body.turn_id}));
      await submit.mutateAsync(body).catch(()=>undefined);
    } finally {if(submissionSequence.current===sequence)lock.current=false;}
  }
  async function guide(restore=false) {
    const text=restore?guidanceAttempt.current?.text:guidance.trim();
    if (!current || !text || guidanceLock.current || cancelLock.current===selected.current || !canSend()) return;
    const parent=current.task_id+':'+current.turn_id;
    if (selected.current!==parent || (restore&&guidanceAttempt.current?.parent!==parent)) return;
    if (guidanceAttempt.current?.parent!==parent || guidanceAttempt.current.text!==text) {
      guidanceAttempt.current={parent,text,id:crypto.randomUUID()};
    }
    guidanceLock.current=true;
    setSendingGuidance(true);
    setGuidanceError('');
    try {
      const child=guidanceAttempt.current.id;
      const turns=`${root}/tasks/${current.task_id}/turns`;
      // The server atomically replaces the parent. A lost response must not
      // leave the user on its cancellation page or create a second child.
      const readChild=()=>request<View>(`${turns}/${child}`,{expectedUser:user?.id,signal:AbortSignal.timeout(6000)});
      const next=restore?await readChild():await request<View>(`${turns}/${current.turn_id}/steer`,{
        method:'POST',expectedUser:user?.id,signal:AbortSignal.timeout(15000),
        body:JSON.stringify({turn_id:child,question:text,model_choice:model})
      }).catch(error=>{
        if((error instanceof ApiError&&error.status<500)||!mounted.current||selected.current!==parent)throw error;
        return readChild();
      });
      if(next.task_id!==current.task_id||next.turn_id!==child)throw new Error('Unexpected search turn');
      if (!mounted.current || selected.current!==parent) return;
      submissionSequence.current++;
      lock.current=false;
      selected.current=next.task_id+':'+next.turn_id;
      submit.reset();
      confirm.reset();
      replaceTurn(new URLSearchParams({task:next.task_id,turn:next.turn_id}));
      setInline(false);
      acceptResponse(next);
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
  function returnToEditor(){
    // Only detach the local view. A lost DELETE does not mean the server stopped.
    submissionSequence.current++;
    lock.current=false;
    confirming.current='';
    selected.current=':';
    attempt.current=null;
    guidanceAttempt.current=null;
    restoreQuestion.current=false;
    submit.reset();
    confirm.reset();
    setCancelError('');
    setFollowOpen(false);
    setCurrent(null);
    setInline(false);
    setSentGuidance('');
    replaceTurn(new URLSearchParams());
    requestAnimationFrame(()=>document.getElementById('workflow-question')?.focus());
  }
  async function cancel(){
    if(!current||cancelLock.current===selected.current||guidanceLock.current)return;
    const id=current.task_id+':'+current.turn_id;
    if(!mounted.current||selected.current!==id||polledTerminal.current===id)return;
    cancelLock.current=id;
    setCancellingId(id);
    setCancelError('');
    try {
      await request(root+'/tasks/'+current.task_id+'/turns/'+current.turn_id,{
        method:'DELETE',expectedUser:user?.id,signal:AbortSignal.timeout(8000)});
      if(!mounted.current||selected.current!==id||polledTerminal.current===id)return;
      // A late POST or an older polling response must not restart the cancelled turn.
      polledTerminal.current=id;
      submissionSequence.current++;
      lock.current=false;
      confirming.current='';
      submit.reset();
      confirm.reset();
      guidanceAttempt.current=null;
      setCurrent(latest=>latest?.state==='completed'?latest:{...current,state:'cancelled',questions:[]});
      attempt.current=null;
      // DELETE also succeeds if a result was committed just before cancellation.
      void poll.refetch();
    } catch(error) {
      if(mounted.current&&selected.current===id&&polledTerminal.current!==id){
        setCancelError(error instanceof ApiError&&error.status===404?'未找到这轮搜索。':'取消未确认，请重试。');
      }
    } finally {
      if(cancelLock.current===id){
        cancelLock.current='';
        if(mounted.current)setCancellingId('');
      }
    }
  }
  const recovering=useRef(new Map<string,Promise<void>>());
  async function resumeSource(view:View, owner:string, source:'wechat'|'diandian'|'notes', token?:string) {
    const key=owner+':'+view.task_id+':'+view.turn_id;
    const prior=recovering.current.get(key);
    // All three endpoints return a complete turn. Serialize updates for just
    // this owner and turn so a delayed reply cannot replace another recovery.
    const run=(prior??Promise.resolve()).catch(()=>{}).then(()=>applyRecovery(view,owner,source,token));
    recovering.current.set(key,run);
    try {await run;} finally {
      if(recovering.current.get(key)===run)recovering.current.delete(key);
    }
  }
  async function applyRecovery(view:View, owner:string, source:'wechat'|'diandian'|'notes', token?:string) {
    const id=view.task_id+':'+view.turn_id;
    if(!mounted.current||selected.current!==id)return;
    const suffix=source==='notes'?'recover':source+'/retry';
    const next=await request<View>(`${root}/tasks/${view.task_id}/turns/${view.turn_id}/${suffix}`,{
      method:'POST',expectedUser:owner,body:token?JSON.stringify(source==='notes'?{task_id:token}:{token}):undefined,
    });
    if(!mounted.current||selected.current!==id||next.task_id!==view.task_id||next.turn_id!==view.turn_id)return;
    const key=['search-workflow',owner,next.task_id,next.turn_id];
    await cache.cancelQueries({queryKey:key});
    if(!mounted.current||selected.current!==id)return;
    cache.removeQueries({queryKey:key,type:'inactive'});
    cache.setQueryData([...key,0],next);
    setOffset(0);
    accept(next);
  }
  // Early 404s can race the first POST. Offer a way out only on restored
  // missing turns, sustained polling failures or an unconfirmed cancellation.
  const unreachable=!submit.isError&&((poll.isError&&(!current||unverifiedRecovery||(activeTurn&&poll.errorUpdateCount>1)))||
    (poll.isPaused&&(!current||unverifiedRecovery||activeTurn)));
  const connectionIssue=(cancelError||unreachable)&&!cancelling&&!sendingGuidance&&
    <div role="status" className="information-actions">
      <span>{cancelError||(poll.isPaused?'网络已断开，联网后将重新读取进度。':activeTurn?'正在重新连接搜索任务…':
        poll.error instanceof ApiError&&poll.error.status===404?'未找到这轮搜索。':'暂时无法获取搜索进度。')}</span>
      {unreachable&&(!current||unverifiedRecovery)&&!poll.isPaused&&<button type="button" className="text-link" disabled={poll.isFetching}
        onClick={()=>void poll.refetch({cancelRefetch:false})}>重新读取结果</button>}
      <button type="button" className="text-link" onClick={returnToEditor}>返回编辑问题</button>
    </div>;
  const confirmationForm=useRef<HTMLFormElement>(null);
  const questions=current?.state==='awaiting_user'?<form ref={confirmationForm} onSubmit={(e:FormEvent)=>{e.preventDefault();if(canSend())confirm.mutate(false);}}>
    <h2>先确认搜索范围</h2>
    {current.questions.map(q=><fieldset key={q.field} disabled={confirm.isPending}><legend>{q.question}</legend>
      {q.source_url&&<a href={q.source_url} target="_blank" rel="noreferrer">查看官方依据</a>}
      {!!q.options.length&&<div className="experience-followup-options">{q.options.map(option=><button key={option} type="button" className="button button--secondary" aria-pressed={!skipped[q.field]&&answers[q.field]===option} onClick={()=>{setAnswers({...answers,[q.field]:option});setSkipped({...skipped,[q.field]:false});}}>{option}</button>)}</div>}
      <label>你的补充<input aria-label={q.question} maxLength={1000} disabled={!!skipped[q.field]} value={answers[q.field]||''} onChange={e=>setAnswers({...answers,[q.field]:e.target.value})}/></label>
      {q.can_skip&&<label><input type="checkbox" checked={!!skipped[q.field]} onChange={e=>setSkipped({...skipped,[q.field]:e.target.checked})}/>暂时跳过这一项</label>}
    </fieldset>)}
    {connectionIssue}
    {offlineNotice}
    <div className="information-actions"><button type="button" className="button" disabled={cancelling||sendingGuidance} onClick={()=>void cancel()}>{cancelling?'正在取消…':'返回修改'}</button>{current.questions.every(q=>q.can_skip)&&<button type="button" className="button button--secondary" disabled={confirm.isPending||cancelling} onClick={()=>{if(canSend())confirm.mutate(true);}}>按原问题搜索</button>}<button className="button button--primary" disabled={confirm.isPending||cancelling||current.questions.some(q=>!skipped[q.field]&&!answers[q.field]?.trim())}>{confirm.isPending?'正在确认…':'确认并搜索'}</button></div>
  </form>:null;
  function editQuestion(value:string) {
    restoreQuestion.current=false;
    setChoosingSchool(false);
    setQuestion(value);
  }
  const choices=campusChoices(question);
  const restart = current?.state==='failed' && !busy && !pendingRecovery && !submit.isError &&
    current.task_id===task && current.turn_id===turn && current.task_id===display?.task_id &&
    current.scope_version===1 && current.platform_reasons?.model && sentFollow?.turn===current.turn_id &&
    current.initial_question===question.trim() && sentFollow.text===followup.trim()
      ? suggestedSearch(question.trim(),followup.trim(),current.platform_reasons.official) : undefined;
  const starting = !task && !turn && !current && !display;
  const results=display?organizeResults(display):null;
  return <div className={'workflow-desk' + (starting ? ' is-starting' : '')}>
    <div className="workflow-launch">
      <div className="workflow-input-area">
        <form className="workflow-compose" onSubmit={e=>{
          e.preventDefault();
          if(choices.length) setChoosingSchool(true);
          else void start(false);
        }}>
          <label htmlFor="workflow-question"><Search size={24} aria-hidden="true" />你想了解什么？</label>
          <div className="workflow-input">
            <textarea id="workflow-question" ref={composer} value={question} rows={2} maxLength={1000}
              placeholder="输入院校、专业，或一个具体的问题…" onChange={e=>editQuestion(e.target.value)} disabled={busy}/>
            <button className="button button--primary" disabled={!question.trim()||busy}><Search size={15} aria-hidden="true" />开始搜索</button>
          </div>
          {choosingSchool&&!busy&&choices.length>0&&
            <div className="information-actions" role="group" aria-label="选择要搜索的学校">
              <span role="status">你指的是哪所学校？</span>
              {choices.map(choice=><button type="button" className="button button--secondary" key={choice.name}
                onClick={()=>{setChoosingSchool(false);void start(false,choice.question);}}>{choice.name}</button>)}
              <button type="button" className="text-link" onClick={()=>{setChoosingSchool(false);void start(false);}}>按原问题搜索</button>
            </div>}
        </form>
        <div className="workflow-utilities">
          <details className="experience-preferences">
            <summary><Settings2 size={15} aria-hidden="true" />检索偏好<ChevronDown size={13} aria-hidden="true" /></summary>
            <label className="workflow-model">调研模型<select aria-label="调研模型" value={model} onChange={e=>setModel(e.target.value)} disabled={busy}>{(capabilities.data?.model_options?.length?capabilities.data.model_options:['deepseek-flash']).map(value=><option key={value} value={value}>{value==='configured'?'工作台默认':value}</option>)}</select></label>
            {preferences.data&&<Preferences settings={preferences.data} className="experience-preference-fields"/>}
          </details>
          {history}
        </div>
      </div>
      {starting && <aside className="workflow-examples" aria-labelledby="sample-searches">
        <h2 id="sample-searches">问题示例</h2>
        {sampleQuestions.map(sample => <button key={sample} type="button" onClick={() => {
          editQuestion(sample);
          composer.current?.focus();
        }}>{sample}<ArrowUpLeft size={15} aria-hidden="true" /></button>)}
      </aside>}
    </div>
    <div className="experience-results">
    {!questions&&connectionIssue}
    {!questions&&offlineNotice}
    {busy&&current&&Object.keys(current.platform_status||{}).length>0&&<ul aria-label="各来源进度" className="experience-source-progress">
      {Object.entries(current.platform_status).filter(([key,value])=>platform[key]&&sourceStates[value]).map(([key,value])=>
        <li key={key} data-state={value}>{platform[key]} · {value==='unavailable'&&sourceProblem(current,key)||sourceStates[value]}</li>)}
    </ul>}
    <Loading active={busy} label={(labels[current?.state||'']||'正在整理结果…')+(display?' 正在更新，下面仍是上轮结果。':'')} />
    {busy&&<div className="experience-progress"><div className="experience-progress-track" role="progressbar" aria-label="资料检索进度"><i/></div></div>}
    <div className="workflow-connections">
    {current?.state==='completed'&&current.wechat_verification&&user?.id&&
      <WechatRecovery key={current.turn_id+current.wechat_verification.url}
        prompt={wechatPromptTurn===current.turn_id} dismiss={()=>setWechatPromptTurn('')}
        owner={user.id} task={current.task_id} turn={current.turn_id}
        savedId={saved['wechat:'+current.wechat_verification.url]}
        onSaved={id=>setSaved(old=>({...old,['wechat:'+current.wechat_verification!.url]:id}))}
        challenge={current.wechat_verification} onRetry={token=>resumeSource(current,user.id,'wechat',token)}/>}
    {current?.xhs_search_mode==='diandian' && !['failed','cancelled'].includes(current.state) && !!current.diandian_reports?.length && user?.id &&
        <DiandianRecovery key={user.id+':'+current.task_id+':'+current.turn_id} owner={user.id} task={current.task_id} turn={current.turn_id}
          reports={current.diandian_reports} completed={current.state==='completed'}
          onRetry={()=>resumeSource(current,user.id,'diandian')}/>}
    </div>
    {pendingWechatSummary&&<p role="status">已读取微信原文，暂未纳入总结。</p>}
    {!!current?.checked_source_links?.length&&<SourceList key={current.turn_id}
      title={pendingWechatSummary?'已读取的原文':current.platform_reasons?.official==='official_column_only'?'学校官网':'已核对的原文'}
      items={current.checked_source_links.filter(item=>/^https?:\/\//i.test(item.url)).map((item,index)=>
        <span key={item.url+index}><a href={item.url} target="_blank" rel="noreferrer">{resultText(item.title)||'查看原文'}</a>
          {item.retrieval_method==='official_index'?' · 网页索引':''}{sourceBookmark(linkPlatform(item.url),item)}</span>)}/>}
    {busy&&!questions&&<button type="button" className="text-link" disabled={cancelling||sendingGuidance} onClick={()=>void cancel()}>{cancelling?'正在取消…':'取消本次搜索'}</button>}
    {restart && <div className="workflow-new-question" role="group" aria-label="新搜索建议">
      <span>{current?.platform_reasons?.official==='specify_intake'?'要看上一届的招生信息吗？':'换所学校重新搜'}</span>
      <button type="button" className="button button--secondary" onClick={()=>void start(false,restart)}>
        {restart}<ArrowUpRight size={15} aria-hidden="true"/>
      </button>
    </div>}
    {!restart&&current?.state==='failed'&&!pendingRecovery&&!submit.isError&&<p role="alert">
      {officialHints[current.platform_reasons?.official || ''] || (current.platform_reasons?.model
        ? '搜索服务暂时不可用，请稍后重试。'
        : display?'本轮未完成。':'本轮未完成。请调整问题后重试。')}
      {display?'下面保留的是上轮结果。':''}</p>}
    {current?.state==='cancelled'&&!sendingGuidance&&(guidanceAttempt.current?.parent===selected.current
      ? <div role="alert">还没收到引导后的搜索结果。<button type="button" className="button" onClick={()=>void guide(true)}>找回本次引导</button></div>
      : <p role="status">本轮搜索已取消。{display?'下面保留的是上轮结果。':'原问题已保留，可以重新搜索。'}</p>)}
    {(submit.isError||confirm.isError)&&<p role="alert">搜索未完成，请重试。</p>}
    {busy&&current&&labels[current.state]&&<form id="workflow-guidance" className="experience-followup" aria-label="补充搜索要求" onSubmit={e=>{e.preventDefault();void guide();}}>
      <label>补充搜索要求<textarea ref={guidanceInput} value={guidance} onChange={e=>setGuidance(e.target.value)} maxLength={1000}/></label>
      <button className="button button--primary" disabled={!guidance.trim()||sendingGuidance||cancelling}>{sendingGuidance?'正在发送…':'发送引导'}</button>
      {guidanceError&&<p role="alert">{guidanceError}</p>}
    </form>}
    {sentGuidance&&<p role="status">已发送引导：{sentGuidance}</p>}
    {/* Dialog.close() also fires a native close event. Unmount the old
        dialog with its turn so a successful confirmation never cancels a search. */}
    {questions&&!inline&&current?.task_id===task&&current?.turn_id===turn&&
      <Dialog key={taskKey(params)+':'+cancelError} open title="确认搜索范围" onClose={()=>{
        // Strict Mode may already have reopened the dialog by the time its
        // first close event arrives. Only act on an actual closed dialog.
        if(confirmationForm.current?.closest('dialog')?.open===false)void cancel();
      }}>
        {questions}
      </Dialog>}
    {!starting && <div ref={resultStart} className="experience-results-title" style={{scrollMarginTop:'7rem'}}><h2>搜索结果</h2><div className="workflow-result-actions">
      <button type="button" className="text-link" disabled={busy ? !activeTurn||cancelling : !display}
        aria-expanded={busy ? undefined : followOpen} aria-controls={busy ? 'workflow-guidance' : followOpen ? 'workflow-followup' : undefined}
        onClick={()=>{
          if (busy) guidanceInput.current?.focus();
          else setFollowOpen(!followOpen);
        }}><MessageSquarePlus size={16} aria-hidden="true" />我想追问</button>
      <Link to="/research/library"><BookMarked size={16} aria-hidden="true" />收藏夹</Link>
    </div></div>}
    {followOpen&&!busy&&<section id="workflow-followup" className={'experience-followup'+(answeredFollow?' is-answered':'')} aria-label="继续当前搜索">
      {!answeredFollow&&<h2>继续当前搜索</h2>}
      <form onSubmit={e=>{e.preventDefault();void start(true);}}>
        <label>{!answeredFollow&&'追问内容'}<textarea aria-label="追问内容" ref={followupField} value={followup} onChange={e=>setFollowup(e.target.value)} maxLength={1000}/></label>
        <div className="information-actions">
          <button className="button button--primary" disabled={!followup.trim()}>发送追问</button>
          <button type="button" className="button" onClick={()=>void start(true,'再找一些')}>再找一些</button>
        </div>
      </form>
      {inline&&questions}
    </section>}
    {starting && <nav className="workflow-shelf" aria-label="继续浏览资料">
      <Link to="/research/library"><BookMarked size={18} aria-hidden="true" />查看收藏的资料</Link>
      <Link to="/research/messages"><Mail size={18} aria-hidden="true" />阅读消息速递</Link>
    </nav>}
    {user?.id&&pendingRecovery&&!unverifiedRecovery&&current?.recovery_tasks?.map(id=><XhsSearchRecovery key={id} id={id} onRecovered={()=>resumeSource(current,user.id,'notes',id)}/>)}
    {current?.state==='completed'&&display?.task_id===current.task_id&&display.turn_id!==current.turn_id&&
      <p role="status">本轮没有新增资料，以下是上轮结果。</p>}
    {display&&<section className="workflow-results" aria-label="已核对的搜索结果">
      {!busy&&display.turn_id===current?.turn_id&&!pendingWechatSummary&&display.platform_reasons?.model&&
        !!display.cards.length&&!display.answer_blocks.length&&
        <p role="status">已找到原文，暂时无法生成总结。</p>}
      {results?.summary.map((block,i)=>{
      const [first,...rest]=resultText(block.text).trim().split(/\n+/);
      const profile=rest.some(line=>line.startsWith('研究方向：'));
      const direction=rest.find(line=>line.startsWith('研究方向：'))?.slice(5);
      const body=<>
        {(profile?rest:[first,...rest]).map((line,n)=><p key={n}>{line}</p>)}
        {(results.grouped||results.summary.length>1)&&<PointLinks point={block}/>}
      </>;
      return profile?<details className="experience-answer experience-mentor" key={i}><summary><strong>{first}</strong>
        {direction&&<span>{direction}</span>}</summary>{body}</details>:results?.grouped?<div className="source-overview" key={i}>
          {i===0&&<h3>综合要点</h3>}{body}</div>:<details className="experience-answer" key={i} open><summary>回答摘要</summary>{body}</details>;
    })}
      {!results?.grouped&&<ResultSources view={display}/>}
      {display.xhs_search_mode==='diandian'&&!!display.diandian_reports?.length&&<DiandianTurnResult reports={display.diandian_reports} hasAnswer={display.answer_blocks.length>0}/>}
      {!busy&&display.turn_id===current?.turn_id&&unavailableSources.length>0&&
        <ul aria-label="暂不可用的来源" className="experience-source-progress">
          {unavailableSources.map(([key])=>
            <li key={key}>{platform[key]} · {sourceProblem(display,key)}</li>)}
        </ul>}
      {!display.cards.length&&!display.answer_blocks.length&&!busy&&display.turn_id===current?.turn_id&&(
        hasUnreadLinks(display)?<p role="status">已找到原文链接，点击标题查看。</p>:
        !pendingRecovery&&!pendingWechatSummary&&!hasResults(display)&&!(display.xhs_search_mode==='diandian'&&display.diandian_reports?.some(r=>r.status==='unavailable'))&&
          <p role="status">{emptyResultMessage(display)}</p>)}
      <div className={'workflow-materials'+(results?.grouped?' source-groups':'')}>
        {results?.sections.map(section=>{
          const label=platform[section.platform]||'其他原文';
          const showLabel=results.grouped||!!section.leads.length;
          return <section key={section.platform} aria-label={showLabel?label:undefined} className="source-group">
            {showLabel&&<h3 className="source-heading">{label}</h3>}
            {results.grouped&&!!section.bullets.length&&<ul className="source-points">
              {section.bullets.map((point,i)=><li key={i}>{resultText(point.text)}<PointLinks point={point}/></li>)}
            </ul>}
            {(!!section.cards.length||!!section.originals.length)&&<div role={results.grouped?'navigation':undefined}
              aria-label={results.grouped?'本轮原文':undefined}>
              {results.grouped&&!!section.originals.length&&<ul className="source-originals">
                {section.originals.map(item=><li key={item.url}><a href={item.url} target="_blank" rel="noreferrer">{resultText(item.title)||'查看原文'}<ArrowUpRight size={16} aria-hidden="true"/></a>
                  {sourceBookmark(section.platform,item)}</li>)}
              </ul>}
              {!!section.cards.length&&<div className="experience-card-grid">{section.cards.map(card=><article className="wechat-result" key={card.doc_id}>
                <p className={results.grouped&&!card.publisher&&card.retrieval_method!=='official_index'?'sr-only':undefined}>
                  {results.grouped?<span className="sr-only">{label}</span>:label}
                  {!results.grouped&&(card.publisher||card.retrieval_method==='official_index')?' · ':''}
                  {[card.retrieval_method==='official_index'&&'网页索引',resultText(card.publisher)].filter(Boolean).join(' · ')}
                </p>
                <h3><a title={resultText(card.title)} href={card.url} target="_blank" rel="noreferrer">{resultText(card.title)}</a></h3>
                {(!results.grouped||!results.cited.has(card.doc_id))&&<SourceExcerpt key={display.turn_id+card.doc_id} compact={results.grouped} text={card.summary||''}/>}
                {card.platform==='official'&&<SourceInvitation source={{...card,excerpt:card.summary,read_status:'readable'}}/>}
                {card.platform==='wechat'&&<WechatSourceInvitation source={{...card,excerpt:card.summary,read_status:'readable'}}/>}
                <div className="information-actions result-bookmark">
                  {(card.platform==='official'||card.platform==='zhihu')&&<a className="text-link" href={card.url} target="_blank" rel="noreferrer" aria-label="查看原文" title="查看原文">{results.grouped?<ArrowUpRight size={17}/>: '查看原文'}</a>}
                  {card.platform!=='official'&&(card.platform!=='zhihu'||card.read_text?.trim())&&<button className="text-link" type="button" aria-label="阅读正文" title="阅读正文" onClick={()=>setReading(card)}>{results.grouped?<BookOpen size={16}/>:'阅读正文'}</button>}
                  {saved[card.doc_id]?<Link to={'/research/library?item='+saved[card.doc_id]} aria-label="查看已收藏资料" title="查看已收藏资料">{results.grouped?<Bookmark size={16} fill="currentColor"/>:'查看已收藏资料'}</Link>:<button className="text-link" aria-label="收藏" title="收藏" disabled={bookmark.isPending} onClick={()=>bookmark.mutate({view:display,card})}>{results.grouped?<Bookmark size={16}/>:'收藏'}</button>}
                </div>
                {bookmark.isError&&bookmark.variables.view.task_id===display.task_id&&bookmark.variables.view.turn_id===display.turn_id&&
                  bookmark.variables.card.doc_id===card.doc_id&&<p role="alert">{bookmark.error===offlineWrite?offlineWrite.message:errorMessage(bookmark.error)}</p>}
              </article>)}</div>}
            </div>}
            {!!section.leads.length&&<div className="workflow-leads">
              <ul>{section.leads.map(item=>{
                const savedId=saved['zhihu:'+item.url];
                return <li key={item.url}><a href={item.url} target="_blank" rel="noreferrer">{resultText(item.title)}</a>
                  {sourceBookmark(section.platform,item)}
                  {section.platform==='zhihu'&&item.index_excerpt&&<p>搜索摘录 · {resultText(item.index_excerpt)}</p>}
                  {section.platform==='zhihu'&&user?.id&&display.turn_id===current?.turn_id&&!busy&&
                    <CandidateReading key={display.turn_id+item.url} owner={user.id}
                      task={display.task_id} turn={display.turn_id} kind="zhihu" url={item.url} title={item.title}
                      savedId={savedId} onSaved={id=>setSaved(old=>({...old,['zhihu:'+item.url]:id}))}/>}</li>;
              })}</ul>
            </div>}
          </section>;
        })}
      </div>
      {pageError&&<p role="alert">未能翻页，请重试。</p>}
      {offset>0&&<button type="button" className="button" disabled={busy||paging} onClick={()=>void changePage(offset-10)}>上一页</button>}
      {display.has_more&&<button type="button" className="button" disabled={busy||paging} onClick={()=>void changePage(offset+10)}>查看更多结果</button>}
      {paging&&<span role="status">正在翻页…</span>}
      {display.can_continue&&<button className="button" disabled={busy} onClick={()=>void start(true,'再找一些')}>继续寻找</button>}
    </section>}
    <Dialog open={!!reading} title={resultText(reading?.title)||'原文'} onClose={()=>setReading(null)}><div style={{whiteSpace:'pre-wrap'}}>{reading?.read_text}</div>{reading&&<a href={reading.url} target="_blank" rel="noreferrer">打开原文</a>}</Dialog>
    </div>
  </div>;
}

function taskKey(params:URLSearchParams){return (params.get('task')||'')+':'+(params.get('turn')||'');}
