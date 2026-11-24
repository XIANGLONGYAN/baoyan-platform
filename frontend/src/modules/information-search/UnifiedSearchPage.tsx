import { LinkBookmark, MessageBookmark } from '../information-library/Organization';
import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import { ApiError, errorMessage, request } from '../../shared/http';
import { job as getReport } from '../mentor-discovery/api';
import type { components } from './api.generated';
import FollowPanel from './FollowPanel';
import '../information-library/library.css';

type Result = components['schemas']['SearchResponse'];
type Query = components['schemas']['InformationQuery'];
const experienceSources: NonNullable<Query['sources']> = ['xiaohongshu', 'zhihu', 'wechat', 'official'];
type Source = components['schemas']['Source'];
const platform = { official: '学校 / 学院官网', wechat: '微信公众号', qq: '我的 QQ 群通知', xiaohongshu: '小红书', zhihu: '知乎' };
const publisherGroup = { university: '高校 / 学院官方', selected: '精选保研号', unverified: '发布账号待核' };
const readStatus = { readable: '已读材料', verification_required: '原文需验证', unavailable: '原文暂不可读', excerpt_only: '索引摘要 · 原文未读取' };
const dateFormat = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'numeric', day: 'numeric', timeZone: 'Asia/Shanghai' });

function sourceKey(source:Source) {
  const url=new URL(source.url,window.location.origin);
  url.hash='';
  if(source.platform==='wechat' && /^\/s\/[a-zA-Z0-9_-]+$/.test(url.pathname))return 'wechat:'+url.pathname;
  if(source.platform==='wechat' && url.pathname==='/s' && ['__biz','mid','idx'].every(k=>url.searchParams.getAll(k).length===1)) {
    return JSON.stringify(['wechat',...['__biz','mid','idx'].map(k=>url.searchParams.get(k))]);
  }
  if(source.platform==='xiaohongshu') {
    const match=url.pathname.match(/^\/(?:explore|discovery\/item)\/([a-f0-9]{24})\/?$/i);
    if(match)return 'xhs:'+match[1].toLowerCase();
  }
  for(const key of Array.from(url.searchParams.keys())) if(key.startsWith('utm_'))url.searchParams.delete(key);
  return url.href;
}

function sourceDate(value: number | null | undefined) {
  const date = new Date((value ?? 0) * 1000);
  return value && Number.isFinite(date.getTime()) ? dateFormat.format(date) : '';
}

function QQSourceBookmark({ url }: { url: string }) {
  const match = /^\/research\/messages\?alert=([1-9]\d{0,18})#source-message$/.exec(url);
  return match ? <MessageBookmark id={match[1]} /> : null;
}

function SourceInvitation({ source }: { source: Source }) {
  const invite = source.invitation;
  const [stage, setStage] = useState<'offered' | 'confirm' | 'skip' | 'done'>('offered');
  const mutation = useMutation({
    mutationFn: () => request('/information-search/source-invitations/'+invite!.id+'/confirm', {method:'POST'}),
    onSuccess: () => setStage('done'),
  });
  if (!invite?.id) return source.platform === 'official' ? <p>跟踪来源待核</p> : null;
  if (stage === 'done' || invite.subscribed) return <Link to="/notices#following-title">已关注 · 查看公告跟踪</Link>;
  if (stage === 'skip') return null;
  return <div className="information-actions">
    <span>{invite.label}</span>
    {invite.source_url ? <a href={invite.source_url} target="_blank" rel="noreferrer">跟踪此官网栏目</a> : <span>按该单位官网检索公告</span>}
    {stage === 'offered' ? <button type="button" className="button button--secondary" onClick={()=>setStage('confirm')}>
      跟踪该院系公告</button> :
      <button type="button" className="button button--primary" disabled={mutation.isPending}
        onClick={()=>mutation.mutate()}>确认加入公告跟踪</button>}
    <button type="button" className="text-link" disabled={mutation.isPending} onClick={()=>setStage('skip')}>跳过</button>
    {mutation.isError && <p role="alert">{errorMessage(mutation.error)}</p>}
  </div>;
}

function WechatSourceInvitation({ source }: { source: Source }) {
  const invite = source.wechat_invitation;
  const [stage, setStage] = useState<'offered' | 'confirm' | 'skip' | 'done'>('offered');
  const mutation = useMutation({
    mutationFn: () => request('/information-search/wechat-source-invitations/'+invite!.id+'/confirm', {method:'POST'}),
    onSuccess: () => setStage('done'),
  });
  if (!invite?.id) return source.platform === 'wechat' ? <p>跟踪来源待核</p> : null;
  const campus = invite.destination === 'notices';
  if (stage === 'done' || invite.subscribed) return <Link to={campus ? '/notices#following-title' : '/research/messages#source-follows'}>已关注 · 查看{campus ? '公告跟踪' : '来源关注'}</Link>;
  if (stage === 'skip') return null;
  return <div className="information-actions">
    <span>{invite.label}</span>
    {!campus && <span>保存到我的来源，持续更新尚未开放</span>}
    {stage === 'offered' ? <button type="button" className="button button--secondary" onClick={()=>setStage('confirm')}>
      {campus ? '跟踪该院系公告' : '关注该来源'}</button> :
      <button type="button" className="button button--primary" disabled={mutation.isPending}
        onClick={()=>mutation.mutate()}>{campus ? '确认加入公告跟踪' : '确认关注该来源'}</button>}
    <button type="button" className="text-link" disabled={mutation.isPending} onClick={()=>setStage('skip')}>跳过</button>
    {mutation.isError && <p role="alert">{errorMessage(mutation.error)}</p>}
  </div>;
}

function SourceCard({ source, savedId }: { source: Source; savedId?: string | null }) {
  const created = sourceDate(source.created_at);
  const edited = sourceDate(source.edited_at);
  return <div className="wechat-result">
    <p>{[platform[source.platform], source.retrieval_method === 'browser' ? '浏览器读取' : source.retrieval_method === 'official_reader' ? '官网直读' : '',
      source.bucket && publisherGroup[source.bucket], source.publisher, readStatus[source.read_status]].filter(Boolean).join(' · ')}</p>
    <h4><a href={source.url} target="_blank" rel="noreferrer">{source.title}</a></h4>
    {(created || edited) && <p>{[created && `创建时间 ${created}`, edited && `发布或更新时间 ${edited}`].filter(Boolean).join(' · ')}</p>}
    {savedId ? <Link to={'/research/library?item='+encodeURIComponent(savedId)}>查看已收藏资料</Link>
      : source.platform==='qq' ? <QQSourceBookmark url={source.url}/>
      : <LinkBookmark url={source.url} title={source.title} excerpt={source.excerpt ?? undefined}/>}
    {source.excerpt && <p>{source.excerpt}</p>}
    {source.platform === 'wechat' && <WechatSourceInvitation key={source.wechat_invitation?.id ?? source.url} source={source} />}
    {source.platform === 'official' && <SourceInvitation key={source.invitation?.id ?? source.url} source={source} />}
  </div>;
}

export default function UnifiedSearchPage() {
  const [params] = useSearchParams();
  return <SearchForm key={params.toString()} params={params} />;
}

export function SearchForm({ params, experience = false, initialQuery = '' }: {
  params: URLSearchParams; experience?: boolean; initialQuery?: string;
}) {
  const scoped = params.has('discovery') || params.has('candidate');
  const discovery = params.get('discovery') || '';
  const indices = params.getAll('candidate');
  const selected = indices.map(Number);
  const validScope = !scoped || (discovery && params.getAll('discovery').length === 1 &&
    selected.length > 0 && selected.length <= 3 && new Set(selected).size === selected.length &&
    indices.every(value => /^(0|[1-9]\d*)$/.test(value) && Number.isSafeInteger(Number(value))));
  const [query, setQuery] = useState(scoped ? '查找近期招生信息和学生亲历评价' : initialQuery);
  const [source, setSource] = useState<keyof typeof platform | ''>('');
  const report = useQuery({ queryKey: ['unified-search-scope', discovery], queryFn: () => getReport(discovery),
    enabled: Boolean(scoped && validScope), retry: false });
  const candidates = selected.map(index => report.data?.result?.candidates?.[index]);
  const ready = !scoped || (validScope && ['succeeded', 'partial'].includes(report.data?.status ?? '') && candidates.every(Boolean));
  const followCandidates = ready ? candidates.flatMap((item, i) => item?.department ? [{ ...item, index: selected[i] }] : []) : [];
  type Platform = keyof typeof platform;
  type Progress = {platform:Platform; status:'搜索中'|'已完成'|'需处理'|'失败'; seconds?:number};
  const [progress,setProgress] = useState<Progress[]>([]);
  const [cached,setCached] = useState<components['schemas']['CachedSource'][]>([]);
  const [partial,setPartial] = useState<Result>({blocks:[]});
  const savedBySource = new Map(cached.filter(hit=>hit.saved_item_id).map(hit=>[sourceKey(hit.source),hit.saved_item_id]));
  const [covered,setCovered] = useState<Platform[]>([]);
  const search = useMutation({
    mutationFn: async (body: Query) => {
      setPartial({blocks:[]}); setCached([]); setProgress([]); setCovered([]);
      const plan = await request<components['schemas']['TopicPlan']>('/information-search/topic-plan',{
        method:'POST',body:JSON.stringify(body),
      });
      const unique = new Map<string,components['schemas']['CachedSource']>();
      for (const item of plan.cached) {
        const key=sourceKey(item.source);
        const previous=unique.get(key);
        if (!previous || (!previous.saved_item_id && item.saved_item_id)) unique.set(key,item);
      }
      setCached([...unique.values()]);
      setCovered(plan.covered);
      setProgress(plan.online.map(p=>({platform:p,status:'搜索中',seconds:plan.estimates[p]})));
      const settled = await Promise.allSettled(plan.online.map(async p=>{
        let status:Progress['status']='已完成';
        try {
          const result = await request<Result>('/information-search/topic-source',{
            method:'POST',body:JSON.stringify({...body,sources:[p]}),
          });
          if(result.blocks.some(b=>b.blocked_sources.length || b.busy_sources?.length)) status='需处理';
          setPartial(old=>({blocks:result.blocks.map((block,index)=>{
            const previous=old.blocks[index];
            if(!previous)return {...block,sources:[...new Map(block.sources.map(s=>[sourceKey(s),s])).values()]};
            const sources=[...new Map([...previous.sources,...block.sources].map(s=>[sourceKey(s),s])).values()];
            const blocked=[...new Set([...previous.blocked_sources,...block.blocked_sources])];
            return {...block,sources,status:sources.some(s=>s.read_status==='readable')?'evidence':blocked.length?'source_blocked':'no_evidence',
              points:[...new Map([...previous.points,...block.points].map(point=>[point.topic+'|'+point.source_url,point])).values()],blocked_sources:blocked,
              busy_sources:[...(previous.busy_sources??[]),...(block.busy_sources??[])],
              unavailable_reasons:{...previous.unavailable_reasons,...block.unavailable_reasons},
              unattributed_sources:[...(previous.unattributed_sources??[]),...(block.unattributed_sources??[])]};
          })}));
        } catch(error) {
          status='失败';
          if(scoped && error instanceof ApiError && [404,409,422].includes(error.status)) throw error;
        } finally {
          setProgress(old=>old.map(row=>row.platform===p?{...row,status}:row));
        }
      }));
      const failed = settled.find(r=>r.status==='rejected');
      if (failed?.status==='rejected') throw failed.reason;
    },
  });
  const unattributed = [...new Map(partial.blocks.flatMap(block =>
    (block.unattributed_sources ?? []).map(hit => [hit.url, hit] as const)) ?? []).values()];
  return <section className="information-page">
    {!experience && <header className="information-header"><div>
      <h1>跨来源检索</h1><p>查找学校和学院官网、公众号文章、小红书经验和你已收到的 QQ 群通知。需要知乎线索时，可指定知乎。</p>
    </div></header>}
    {scoped && <section className="information-summary" aria-label="导师检索范围">
      <h2>本次检索的导师</h2>
      {ready ? <ul>{candidates.map((c, i) => c && <li key={selected[i]}>{c.name} · {c.school} · {c.department}</li>)}</ul>
        : scoped && validScope && report.isPending ? <p role="status">正在核对推荐名单…</p>
        : <p role="alert">无法核对这份推荐名单，请回到导师报告重新选择。</p>}
      <Link to="/mentor-discovery">返回导师发现</Link>
    </section>}
    <form className="information-filters" onSubmit={event => {
      event.preventDefault();
      if (!ready || !query.trim() || search.isPending) return;
      search.mutate({ query: query.trim(), ...(experience ? {exclude_saved: true} : {}), ...(source ? { sources: [source] } : experience ? { sources: experienceSources } : {}),
        ...(scoped ? { discovery_id: discovery, candidate_indices: selected } : {}) });
    }}>
      <label>{experience ? '想找哪方面的经验？' : '想了解什么？'}
        <textarea rows={3} value={query} maxLength={1000} onChange={e => setQuery(e.target.value)}
          placeholder={experience ? '例如：厦门大学化工夏令营面试经验' : source === 'official' ? '输入学校、学院和问题，或粘贴官网文章链接' : source === 'zhihu' ? '例如：天津大学软件学院夏令营面经' : '例如：天津大学软件学院今年的夏令营有哪些通知和面试经验？'} />
      </label>
      <label>检索来源
        <select value={source} onChange={e => setSource(e.target.value as keyof typeof platform | '')}>
          <option value="">{experience ? '跨公开来源搜索' : '按问题选择来源'}</option>
          {(Object.keys(platform) as (keyof typeof platform)[]).map(key => <option key={key} value={key}>{platform[key]}</option>)}
        </select>
      </label>
      <button className="button button--primary" disabled={!ready || !query.trim() || search.isPending}>{experience ? '搜索新经验' : '开始跨来源检索'}</button>
    </form>
    {search.isPending && !progress.length && <p role="status">正在检查可访问的已存资料…</p>}
    {!!progress.length && <div aria-live="polite"><p>已结束 {progress.filter(row=>row.status!=='搜索中').length}/{progress.length} 个来源</p>
      {progress.map(row=><span key={row.platform}>{platform[row.platform]} · {row.status}{row.status==='搜索中' && row.seconds ? '（历史平均 '+row.seconds+' 秒）' : ''}　</span>)}</div>}
    {!!covered.length && <p>已从近期缓存取得：{covered.map(p=>platform[p]).join('、')}</p>}
    {!!cached.length && <section aria-label="已存资料"><h2>已存资料</h2>{cached.filter(c=>!partial.blocks.some(b=>b.sources.some(s=>sourceKey(s)===sourceKey(c.source)))).map(c=>
      <article key={c.source.url}><span>{c.user_supplied_text ? '用户提供正文 · 待核对 · ' : ''}取得于 {sourceDate(c.fetched_at)}</span><SourceCard source={c.source} savedId={c.saved_item_id}/></article>)}</section>}
    {search.isError && <p role="alert">{search.error instanceof ApiError && search.error.code === 'INFORMATION_SEARCH_SOURCE_CONFLICT'
      ? '所选来源与问题中指定的来源不同，请调整其中一项后重试。'
      : search.error instanceof ApiError && [404, 409, 422].includes(search.error.status) && scoped
      ? '无法按本次名单检索，请回到导师报告重新核对。' : errorMessage(search.error)}</p>}
    {!experience && <FollowPanel discovery={discovery} candidates={followCandidates} />}
    {partial.blocks.length > 0 && <section aria-label="检索结果">
      <h2>{search.variables?.query}</h2>
      {partial.blocks.map((block, index) => <article className="information-summary" key={index}>
        <h3>{block.mentor ? [block.mentor.name, block.mentor.school, block.mentor.department].filter(Boolean).join(' · ') : '本次找到的资料'}</h3>
        {block.points.map(point => <blockquote key={point.topic+'|'+point.source_url}>
          <strong>{point.topic}</strong><p>{point.excerpt}</p>
          <a href={point.source_url} target="_blank" rel="noreferrer">核对这条依据</a>
        </blockquote>)}
        {!!block.busy_sources?.length && <p>采集队列繁忙，请稍后重试：{block.busy_sources.map(name => platform[name]).join('、')}</p>}
        {block.unavailable_reasons?.zhihu === 'not_configured' && <p role="status">知乎搜索尚未配置，请联系工作台管理员。</p>}
        {block.unavailable_reasons?.zhihu === 'quota_unavailable' && <p role="status">知乎免费额度不足或暂时无法确认，本次未执行知乎搜索。</p>}
        {block.blocked_sources.filter(name => !block.unavailable_reasons?.[name]).length > 0 && <p>来源暂不可用：{block.blocked_sources.filter(name => !block.unavailable_reasons?.[name]).map(name => platform[name]).join('、')}</p>}
        {!block.sources.length && <p>{block.status === 'source_blocked' && !block.busy_sources?.length ? '来源暂不可用，暂时无法给出可核验的结论。' : '没有找到能支持本次问题的证据。'}</p>}
        {block.sources.map(source => <SourceCard key={source.url} source={source} savedId={savedBySource.get(sourceKey(source))} />)}
      </article>)}
      {unattributed.length > 0 && <section className="information-summary" aria-label="待核对知乎线索">
        <h3>待核对知乎线索</h3><p>这些索引摘要尚未核实导师身份。</p>
        {unattributed.map(source => <SourceCard key={source.url} source={source} savedId={savedBySource.get(sourceKey(source))} />)}
      </section>}
    </section>}
  </section>;
}
