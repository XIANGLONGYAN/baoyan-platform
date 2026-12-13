import { Loading } from '../../shared/Loading';
import type { ReactNode } from 'react';
import XhsSearchRecovery from './XhsSearchRecovery';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useSearchParams, useLocation, Link } from 'react-router';
import { useMutation, useQuery } from '@tanstack/react-query';
import { request, errorMessage } from '../../shared/http';
import { hasArticleUrl, SourceCard } from './UnifiedSearchPage';
import { useCapabilities } from '../xiaohongshu/api';
import type { components } from './api.generated';
import type { SourcePage, Page } from '../information-library/api';
import { Bookmark, Search } from 'lucide-react';
import './experience-layout.css';
import CaptureButton from '../information-library/CaptureButton';
import SearchClarifier from './SearchClarifier';

type Round = components['schemas']['ExperienceRound'] & {preference_key?:string};
type Preferences = components['schemas']['ExperiencePreferences'];
function validRound(row:Round, session:string|null) {
  return row?.session_id===session && Number.isInteger(row.round) && typeof row.query==='string'
    && Array.isArray(row.sources) && row.sources.every(source=>typeof source?.url==='string')
    && (!row.leads || Array.isArray(row.leads) && row.leads.every(source=>typeof source?.url==='string'))
    && (!row.recovery_tasks || Array.isArray(row.recovery_tasks));
}

async function privatePage<T extends SourcePage|Page>(path:string, signal:AbortSignal) {
  const page=await request<T>(path,{signal});
  if(!Array.isArray(page?.items)||!Number.isInteger(page.total)||page.items.some(row=>!row))
    throw new Error('资料读取失败。');
  return page;
}

const platformNames: Record<string, string> = { official: '院校官网', wechat: '微信公众号', xiaohongshu: '小红书', zhihu: '知乎' };
function SearchProgress({ session, round, hasMoreResults }: { session: string; round: number; hasMoreResults: boolean }) {
  const { data } = useQuery({
    queryKey: ['experience-progress', session, round],
    queryFn: ({signal}) => request<{ stage?: string; pending?: string[] }>(
      '/information-search/experience-progress/' + session + '/' + round, {signal}),
    refetchInterval: 1200, retry: false, gcTime: 0,
  });
  const names = (values?: string[]) => values?.map(p => platformNames[p] ?? p).join('、');
  let label = hasMoreResults ? '正在整理更多结果…' : '正在准备搜索…';
  if (data?.stage === 'cache') label = '正在查找已有资料…';
  if (data?.stage === 'query') label = '正在理解本次要求…';
  if (data?.stage === 'search') label = data.pending?.length ? '正在搜索：' + names(data.pending) : '正在整理结果…';
  return <div className="experience-progress">
    <div className="experience-progress-label" role="status">
      <strong>{label}</strong>
    </div>
    <div className="experience-progress-track" role="progressbar" aria-label="资料检索进度"><i /></div>
  </div>;
}
export default function LegacyExperienceSearch({ history }: { history?: ReactNode }) {
  const location = useLocation();
  const committed = useRef({key:location.key, instance:location.key});
  const ownNavigation = useRef<string | null>(null);
  const onOwnNavigation = useCallback((search:string) => { ownNavigation.current = search; }, []);
  // A render may be interrupted while the URL replacement and a fast response
  // are both pending. Only a committed navigation can consume this marker.
  const instance = location.key === committed.current.key || location.search === ownNavigation.current
    ? committed.current.instance : location.key;
  useLayoutEffect(() => {
    if (location.key !== committed.current.key) {
      committed.current = {key:location.key, instance};
      ownNavigation.current = null;
    }
  }, [location.key, instance]);
  return <ExperienceSession history={history} key={instance} onOwnNavigation={onOwnNavigation} />;
}

function ExperienceSession({ onOwnNavigation, history }: { onOwnNavigation: (search: string) => void; history?: ReactNode }) {
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState(params.has('session') ? '' : params.get('q') ?? '');
  const [model, setModel] = useState(params.has('session') ? '' : params.get('model') ?? '');
  const [rounds, setRounds] = useState<Round[]>([]);
  const [session, setSession] = useState(params.get('session') ?? crypto.randomUUID());
  const restoreSession = useRef(params.get('session'));
  const [followup, setFollowup] = useState('');
  const [followOpen, setFollowOpen] = useState(false);
  const [clarify, setClarify] = useState<'专业方向'|'学校'|null>(null);
  const [clarifyText, setClarifyText] = useState('');
  const [activeRound, setActiveRound] = useState(0);
  const [confirmQuestion,setConfirmQuestion]=useState<string|null>(null);
  const requestPath = useRef(window.location.pathname);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const lock = useRef(false);
  const attempt = useRef<{signature:string; id:string} | null>(null);
  const capabilities = useCapabilities();
  const preferences=useQuery({queryKey:['experience-preferences'],queryFn:()=>request<Preferences>('/information-search/experience-preferences')});
  const preferenceKey=JSON.stringify({interests:preferences.data?.interests??[],majors:preferences.data?.majors??[],schools:preferences.data?.schools??[],stages:preferences.data?.stages??[]});
  const privateSearch = params.get('scope') === 'private';
  const selectedModel = model || capabilities.data?.default_model || 'configured';
  const restore = useQuery({queryKey:['experience-session',params.get('session')],
    enabled:Boolean(params.get('session')) && restoreSession.current===params.get('session'),
    retry:false, queryFn:async({signal})=>{
      const id=params.get('session');
      const data=await request<{rounds:Round[]}>('/information-search/experience-sessions/'+id,{signal});
      if(!Array.isArray(data?.rounds)||!data.rounds.every(row=>validRound(row,id))) throw new Error('搜索记录读取失败。');
      return data;
    }});
  useEffect(() => {
    if (params.has('session') && (params.has('q') || params.has('model'))) {
      const next = new URLSearchParams(params); next.delete('q'); next.delete('model');
      onOwnNavigation('?' + next.toString()); setParams(next, {replace:true});
    }
  }, [params, setParams, onOwnNavigation]);
  useEffect(()=>{
    const first=restore.data?.rounds[0];
    if(first && first.session_id===restoreSession.current && first.session_id===params.get('session') && !lock.current) {
      setQuery(first.query); setModel(first.model_choice); setSession(first.session_id);
      if (first.preference_key===preferenceKey) {
        setRounds(restore.data!.rounds);
        setFollowup(restore.data!.rounds.at(-1)?.followup ?? '');
      }
    }
  },[restore.data,preferenceKey]);
  type Input = {more:boolean; text?:string; preparedQuery?:string};
  // A second mutate() would replace the observer of the still-running request.
  function runRound(input:Input) {
    if (!mounted.current || lock.current || window.location.pathname !== requestPath.current) return;
    lock.current = true;
    mutation.mutate(input);
  }
  const mutation = useMutation({ mutationFn: async ({more, text='', preparedQuery}:Input) => {
    try {
      const root = more ? rounds[0].query : preparedQuery ?? query.trim();
      const signature=JSON.stringify([root,selectedModel,preferenceKey]);
      // Displayed results carry their own immutable session identity. An unrelated
      // failed request must never replace the identity used to continue them.
      const id = more ? rounds[0].session_id : attempt.current?.signature===signature ? attempt.current.id : crypto.randomUUID();
      attempt.current={signature,id};
      const round = more ? rounds.at(-1)!.round + 1 : 0;
      setActiveRound(round);
      if (!more) { setRounds([]); setFollowup(''); setFollowOpen(false); setClarify(null); }
      if (!mounted.current) return;
      restoreSession.current=null;
      setSession(id);
      if (params.get('session') !== id) {
        const pendingParams = new URLSearchParams({session:id});
        onOwnNavigation('?' + pendingParams.toString());
        setParams(pendingParams,{replace:true});
      }
      const result = await request<Round>('/information-search/experience-round', {method:'POST',body:JSON.stringify({session_id:id, query:root, followup:text, round, model_choice:selectedModel})});
      if (!mounted.current || window.location.pathname !== requestPath.current || new URLSearchParams(window.location.search).get('session') !== id) return;
      setSession(id);
      if (!validRound(result,id)||result.round!==round) throw new Error('本轮资料读取失败。');
      setRounds(old => more ? [...old.filter(row=>row.round!==result.round), result] : [result]);
      attempt.current=null;
      if(text) setFollowup(text);
    } finally {lock.current = false;}
  }});
  const continueDisabled = mutation.isPending || !rounds.length || rounds.at(-1)!.round>=30 || rounds[0]?.model_choice!==selectedModel || rounds[0]?.preference_key!==preferenceKey || preferences.isPending || preferences.isError;
  function sendFollowup(text: string) {
    if (!text.trim() || continueDisabled) return;
    if (/换个?(?:专业)?方向|换个?专业/.test(text)) { setClarify('专业方向'); setClarifyText(''); return; }
    if (/换个?学校|换个?院校/.test(text)) { setClarify('学校'); setClarifyText(''); return; }
    runRound({more:true,text:text.trim()});
  }
  const folder=params.get('folder');
  const stored = useQuery({queryKey:['experience-private', query], enabled:privateSearch && !folder && Boolean(query.trim()),retry:false,
    queryFn:({signal})=>privatePage<SourcePage>('/information-library/sources?'+new URLSearchParams({query:query.trim().slice(0,200),limit:'20'}),signal)});
  const saved = useQuery({queryKey:['experience-saved', query, folder], enabled:privateSearch && Boolean(query.trim()),retry:false,
    queryFn:({signal})=>privatePage<Page>('/information-library/items?'+new URLSearchParams({query:query.trim().slice(0,200),limit:'20',folder:folder??''}),signal)});
  const readingPrivate=privateSearch&&(saved.isFetching||(!folder&&stored.isFetching));
  const failedPrivate=privateSearch&&(saved.isError||(!folder&&stored.isError));
  const restoreFailed=restoreSession.current&&restore.isError;
  return <div className="experience-desk">
    <aside className="experience-controls"><form className="experience-compose" onSubmit={event => {
      event.preventDefault();
      if(privateSearch) {
        if(!query.trim()||readingPrivate)return;
        void saved.refetch({cancelRefetch:false});
        if(!folder)void stored.refetch({cancelRefetch:false});
        return;
      }
      if(lock.current)return;
      setRounds([]); setFollowup(''); setFollowOpen(false); setClarify(null); setConfirmQuestion(query.trim());
    }}>
      <label className="field-label" htmlFor="experience-question">{privateSearch ? '搜索我的资料' : '你想了解什么？'}</label>
      <textarea id="experience-question" rows={2} maxLength={1000} value={query}
        placeholder="例如：目标学院的夏令营面试通常考什么？"
        disabled={mutation.isPending || confirmQuestion!==null} onChange={e => {restoreSession.current=null;setQuery(e.target.value);}}/>
      <div className="experience-actions">
        {!privateSearch && <label>调研模型 <select id="experience-model" value={selectedModel}
          disabled={mutation.isPending || confirmQuestion!==null} onChange={e => setModel(e.target.value)}>
          {(capabilities.data?.model_options ?? ['configured']).map(value => <option key={value} value={value}>
            {value === 'configured' ? '工作台默认' : value}
          </option>)}
        </select></label>}
        <div className="experience-search-buttons">
        {!privateSearch && <button type="button" className="button button--secondary" disabled={!rounds.length || mutation.isPending || confirmQuestion!==null} aria-expanded={followOpen} aria-controls="experience-followup" onClick={()=>setFollowOpen(value=>!value)}>我想追问</button>}
        <button className="button button--primary" disabled={!query.trim() || readingPrivate || mutation.isPending || confirmQuestion!==null || (!privateSearch && (preferences.isPending || preferences.isError))}>
          <Search size={15} aria-hidden="true"/>{readingPrivate?'正在查找…':failedPrivate?'重试搜索':privateSearch?'重新搜索':mutation.isPending?'正在寻找…':'开始搜索'}
        </button>
        </div>
      </div>
    </form>
    {history}</aside>
    <div className="experience-results"><Loading active={mutation.isPending} label="正在寻找…" />
    {confirmQuestion!==null && <p role="status">正在准备新搜索：{confirmQuestion}</p>}
    {confirmQuestion!==null && <SearchClarifier question={confirmQuestion} model={selectedModel} onReady={preparedQuery=>{setQuery(preparedQuery);setConfirmQuestion(null);runRound({more:false,preparedQuery});}} onCancel={()=>setConfirmQuestion(null)}/>}
    {!privateSearch && followOpen && <section id="experience-followup" className="experience-followup" aria-label="继续当前搜索">
      <div className="experience-followup-heading"><strong>继续当前搜索</strong><button className="text-link" type="button" onClick={()=>setFollowOpen(false)}>收起</button></div>
      <p>沿用已确认条件，可继续补充或修改要求。</p>
      {clarify ? <form onSubmit={event=>{event.preventDefault();if(clarifyText.trim()) {const text=clarify==='学校' ? `只看${clarifyText.trim()}` : `专业方向改为${clarifyText.trim()}`;setClarify(null);setFollowup(text);runRound({more:true,text});}}}>
        <label htmlFor="experience-clarification">{clarify==='学校'?'这次想看哪些学校？':'这次想看哪个专业方向？'}</label>
        <div className="experience-followup-options">{[...(clarify==='学校'?preferences.data?.schools??[]:preferences.data?.majors??[]),clarify==='学校'?'不限学校':'不限专业'].map(value=><button key={value} type="button" className="button button--secondary" aria-pressed={clarifyText===value} onClick={()=>setClarifyText(value)}>{value}</button>)}</div>
        <input id="experience-clarification" value={clarifyText} onChange={event=>setClarifyText(event.target.value)} placeholder="选择上方选项，或输入其他内容" maxLength={800}/>
        <div className="experience-followup-options"><button type="button" className="button button--secondary" onClick={()=>setClarify(null)}>返回</button><button className="button button--primary" disabled={!clarifyText.trim() || continueDisabled}>确认并继续</button></div>
      </form> : <form onSubmit={event=>{event.preventDefault();sendFollowup(followup);}}>
        <label htmlFor="experience-followup-text">追问内容</label>
        <div className="experience-followup-entry"><textarea id="experience-followup-text" rows={2} value={followup} onChange={event=>setFollowup(event.target.value)} maxLength={1000} disabled={mutation.isPending} placeholder="例如：只看近两年，重点找英语面试的亲历内容"/><button className="button button--primary" disabled={!followup.trim() || continueDisabled}>{mutation.isPending?'正在搜索…':'发送追问'}</button></div>
        <div className="experience-followup-options">{['再找一些','只看近两年','换个专业方向看看'].map(value=><button key={value} type="button" className="button button--secondary" disabled={mutation.isPending} onClick={()=>setFollowup(value)}>{value}</button>)}</div>
      </form>}
    </section>}
    {restoreFailed&&<p role="alert">搜索记录读取失败。<button type="button" disabled={restore.isFetching} onClick={()=>void restore.refetch()}>重新读取记录</button></p>}
    {!privateSearch && preferences.isError && <p role="alert">{errorMessage(preferences.error)}</p>}
    {!privateSearch && <div className="experience-results-title"><h2>搜索结果</h2><Link to="/research/library"><Bookmark size={15} aria-hidden="true"/>收藏夹</Link></div>}
    {!privateSearch && mutation.isPending && <SearchProgress session={session} round={activeRound} hasMoreResults={Boolean(mutation.variables?.more && !mutation.variables?.text && rounds.at(-1)?.pending_count)} />}
    {!privateSearch && !mutation.isPending && !rounds.length && !restoreFailed && !mutation.isError && <div className="experience-results-empty"><Search size={21} aria-hidden="true"/><span role="status">输入问题后，在这里查看和收藏资料。</span></div>}
  {mutation.isError && <p role="alert">搜索未完成，请重试。</p>}
  {privateSearch ? <section><h2>我的资料</h2>{failedPrivate&&<p role="alert">部分资料未能读取，请重试。</p>}{saved.data?.items.map(item=><article key={item.id}><Link to={'/research/library?item='+item.id}>{item.title}</Link><p>{item.excerpt}</p></article>)}{!params.get('folder') && <>{stored.data?.items.filter(item=>!item.saved_id).map(item=><article key={item.origin_path+item.title}><Link to={item.origin_path}>{item.title}</Link><p>{item.excerpt}</p><CaptureButton source={item.capture}/></article>)}</>}{!failedPrivate && (folder||stored.data?.total===0) && saved.data?.total===0 && <p>没有匹配的已存资料，可切换到跨来源找新经验。</p>}</section> : <>

    {rounds.slice(-1).map(round => {
      const sources = round.sources.filter(source => hasArticleUrl(source.url));
      const articles = sources.filter(source => source.read_status === 'readable');
      const leads = [...sources.filter(source => source.read_status !== 'readable'),
        ...(round.leads ?? []).filter(source => hasArticleUrl(source.url))];
      const recoveryTasks = round.recovery_tasks ?? [];
      return <section className="experience-round" key={round.session_id + round.round}>
        {recoveryTasks.map(id=><XhsSearchRecovery key={id} id={id} onRecovered={async()=>{
          const updated=await request<Round>('/information-search/experience-recover',{method:'POST',body:JSON.stringify({session_id:round.session_id,round:round.round,task_id:id})});
          if (!validRound(updated,round.session_id)||updated.round!==round.round) throw new Error('恢复资料读取失败。');
          setRounds(old=>old.map(row=>row.session_id===updated.session_id && row.round===updated.round ? updated : row));
        }}/>)}
        <h3>第 {round.round + 1} 轮 · 已读取正文 {articles.length} 篇</h3>
        {!articles.length && !leads.length && !recoveryTasks.length && <p role="status">暂无相关资料。</p>}
        <div className="experience-card-grid">{articles.map(source => <SourceCard key={source.url} source={source}/>)}</div>
        {!!leads.length && <section aria-label="搜索线索"><h3>相关链接</h3>
          <div className="experience-card-grid">{leads.map(source => <SourceCard key={source.url} source={source}/>)}</div></section>}
      </section>;
    })}
    {rounds.at(-1)?.exhausted && <p role="status">当前条件下没有更多结果，可在追问区修改要求继续。</p>}
    {rounds.length>0 && <button className="button button--secondary" disabled={continueDisabled || rounds.at(-1)?.exhausted} onClick={()=>runRound({more:true})}>{rounds.at(-1)?.pending_count ? '查看更多结果' : '继续寻找更多'}</button>}
  </>}
    </div>
  </div>;
}
