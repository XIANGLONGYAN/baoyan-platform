import { QRCodeSVG } from 'qrcode.react';
import { Dialog } from '../../shared/Dialog';
import { xhsCandidateTitle } from '../xiaohongshu/CandidateClue';
import { LinkBookmark } from '../information-library/Organization';
import { useEffect, useState } from 'react';
import { keepOpenableXhsSource, openExternalHref } from '../../shared/xhsNoteUrl';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router';
import { ApiError, errorMessage, request } from '../../shared/http';
import { job as getReport } from '../mentor-discovery/api';
import type { components } from './api.generated';
import FollowPanel from './FollowPanel';
import '../information-library/library.css';

type Result = components['schemas']['SearchResponse'];
type Query = components['schemas']['InformationQuery'];
const experienceSources: NonNullable<Query['sources']> = ['xiaohongshu', 'zhihu', 'wechat', 'official'];
type Source = components['schemas']['Source'];
const platform = { official: '学校 / 学院官网', wechat: '微信公众号', xiaohongshu: '小红书', zhihu: '知乎' };
type Platform = keyof typeof platform;
export type SourceChoice = Platform | '' | 'public';
const publicSources: Platform[] = ['official', 'wechat', 'xiaohongshu', 'zhihu'];

export function sourceChoice(value: string | null): SourceChoice {
  return value === 'public' || (value && Object.hasOwn(platform, value)) ? value as SourceChoice : '';
}

export function requestedSources(choice: SourceChoice): Platform[] | undefined {
  return choice === 'public' ? publicSources : choice ? [choice] : undefined;
}
const accessMessages: Partial<Record<string, string>> = {
  login_required: '需要登录授权，暂时无法读取该来源。',
  verification_required: '原网站要求验证，相关原文待核。',
  not_configured: '服务配置或授权不可用，需要平台处理。你可以先查看其他来源的结果。',
  quota_unavailable: '服务授权或额度暂不可用。',
  rate_limited: '该来源请求较频繁，请稍后重试。',
};

function SourceAccessPanel({ blocks, requested }: {
  blocks: Result['blocks'];
  requested?: Platform[];
}) {
  const unavailable = new Map<Platform, Set<string>>();
  const allowed = (channel: Platform) => !requested || requested.includes(channel);
  for (const block of blocks) {
    for (const channel of block.blocked_sources) {
      if (!allowed(channel)) continue;
      const messages = unavailable.get(channel) ?? new Set<string>();
      const reason: string | undefined = block.unavailable_reasons?.[channel];
      messages.add((reason && accessMessages[reason]) || '该来源暂不可用。');
      unavailable.set(channel, messages);
    }
  }
  const sources = blocks.flatMap(block => [...block.sources, ...(block.unattributed_sources ?? [])]);
  for (const source of sources) {
    if (!allowed(source.platform) || source.read_status !== 'verification_required') continue;
    const messages = unavailable.get(source.platform) ?? new Set<string>();
    messages.add('原网站要求验证，相关原文待核。');
    unavailable.set(source.platform, messages);
  }
  const official = allowed('official') && sources.some(source => source.platform === 'official');
  const zhihu = allowed('zhihu') && sources.some(source => source.platform === 'zhihu');
  if (!unavailable.size && !official && !zhihu) return null;
  return <section className="information-summary" aria-labelledby="source-access-heading">
    <h2 id="source-access-heading">来源与授权</h2>
    <ul>
      {official && <li>学校 / 学院官网 · 公开网页，可直接查看。</li>}
      {zhihu && <li>知乎 · 工作台已通过官方接口取得线索，原文访问以知乎页面为准。</li>}
      {[...unavailable].map(([channel, messages]) => <li key={channel}>
        <strong>{platform[channel]}</strong>
        <ul>{[...messages].map(message =>
          <li key={message}>{message}</li>)}</ul>
      </li>)}
    </ul>
  </section>;
}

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

function dedupeSources(sources: Source[]) {
  const map = new Map<string, Source>();
  for (const source of sources) {
    const key = sourceKey(source);
    const previous = map.get(key);
    map.set(key, previous ? keepOpenableXhsSource(previous, source) : source);
  }
  return [...map.values()];
}

function sourceDate(value: number | null | undefined) {
  const date = new Date((value ?? 0) * 1000);
  return value && Number.isFinite(date.getTime()) ? dateFormat.format(date) : '';
}

export function SourceInvitation({ source }: { source: Source }) {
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

export function WechatSourceInvitation({ source }: { source: Source }) {
  const invite = source.wechat_invitation;
  const [stage, setStage] = useState<'offered' | 'confirm' | 'skip' | 'done'>('offered');
  const mutation = useMutation({
    mutationFn: () => request('/information-search/wechat-source-invitations/'+invite!.id+'/confirm', {method:'POST'}),
    onSuccess: () => setStage('done'),
  });
  if (!invite?.id) return null;
  const campus = invite.destination === 'notices';
  if (stage === 'done' || invite.subscribed) return <Link to={campus ? '/notices#following-title' : '/research/messages#source-follows'}>已关注 · 查看{campus ? '公告跟踪' : '来源关注'}</Link>;
  if (stage === 'skip') return null;
  return <div className="information-actions">
    <span>{invite.label}</span>
    {!campus && <span>保存后可在来源关注中启用首次文章核验</span>}
    {stage === 'offered' ? <button type="button" className="button button--secondary" onClick={()=>setStage('confirm')}>
      {campus ? '跟踪该院系公告' : '关注该来源'}</button> :
      <button type="button" className="button button--primary" disabled={mutation.isPending}
        onClick={()=>mutation.mutate()}>{campus ? '确认加入公告跟踪' : '确认关注该来源'}</button>}
    <button type="button" className="text-link" disabled={mutation.isPending} onClick={()=>setStage('skip')}>跳过</button>
    {mutation.isError && <p role="alert">{errorMessage(mutation.error)}</p>}
  </div>;
}


function ArticleTitle({ source }: { source: Source }) {
  const [open, setOpen] = useState(false);
  const [phone, setPhone] = useState(false);
  const [copy, setCopy] = useState('');
  if (!['xiaohongshu', 'wechat', 'zhihu'].includes(source.platform))
    return <h4><a href={openExternalHref(source.url)} target="_blank" rel="noreferrer">{source.title}</a></h4>;
  const text = source.read_status === 'readable' && source.read_text;
  const isNote = source.platform === 'xiaohongshu';
  const noteTitle = isNote && xhsCandidateTitle(source.title);
  const displayTitle = isNote ? noteTitle || "小红书链接" : source.title;
  const url = new URL(source.url, window.location.origin);
  const shareLink = url.protocol === 'https:' && (
    (['xhslink.com', 'xhslink.cn', 'www.xhslink.com'].includes(url.hostname) && url.pathname.length > 1)
    || (['www.xiaohongshu.com', 'xiaohongshu.com', 'www.rednote.com', 'rednote.com'].includes(url.hostname)
      && /^\/(?:explore|discovery\/item)\/[0-9a-f]{24}\/?$/i.test(url.pathname)
      && url.searchParams.getAll('xsec_token').length <= 1)
  );
  return <><h4><button className="article-title-link" onClick={() => setOpen(true)}>{displayTitle}</button></h4>
    {open && <Dialog open={open} title={displayTitle} onClose={() => {setOpen(false); setPhone(false); setCopy('');}}>
      {text ? <div style={{whiteSpace:'pre-wrap', overflowWrap:'anywhere'}}>{text}</div>
        : <><p>{source.excerpt ? '来源摘要' : source.read_status === 'verification_required' ? '原文需要平台验证' : '暂无已读取正文'}</p>{source.excerpt && <p>{source.excerpt}</p>}</>}
      <div className="information-actions">
        {(!isNote || shareLink) && <a href={openExternalHref(source.url)} target="_blank" rel="noreferrer">{isNote ? '打开小红书原文' : '打开平台原文'}</a>}
        {(!isNote || shareLink) && <button type="button" className="text-link" onClick={() => setPhone(!phone)}>{phone ? '收起二维码' : '手机打开'}</button>}
        {(!isNote || shareLink) && <button type="button" className="text-link" onClick={async () => {
          try {await navigator.clipboard.writeText(source.url); setCopy('已复制原文链接');}
          catch {setCopy('复制失败，请使用原文链接');}
        }}>复制链接</button>}
        {isNote && shareLink && /^\/(?:explore|discovery\/item)\//.test(url.pathname) && !url.searchParams.get('xsec_token') && <p>原文打不开时，可复制标题到小红书搜索。</p>}
        {noteTitle && <button type="button" className="text-link" onClick={async () => {try {await navigator.clipboard.writeText(noteTitle); setCopy('已复制标题');} catch {setCopy('请选中标题复制');}}}>复制标题</button>}
      </div>
      {phone && <QRCodeSVG value={source.url} size={176} marginSize={4} title="原文链接"/>}
      {copy && <p role="status">{copy}</p>}
    </Dialog>}</>;
}

export function SourceCard({ source, savedId, userSuppliedText }: {
  source: Source;
  savedId?: string | null;
  userSuppliedText?: boolean;
}) {
  if (source.platform === 'xiaohongshu' && source.read_status !== 'readable' && !userSuppliedText) {
    const title = xhsCandidateTitle(source.title);
    return <div className="wechat-result">
      <p>小红书</p>
      <ArticleTitle source={{...source,title:title || ''}}/>

      {source.excerpt && <p>{source.excerpt}</p>}
      <div className="result-bookmark">{savedId ? <Link to={'/research/library?item=' + encodeURIComponent(savedId)}>查看已收藏资料</Link>
        : <LinkBookmark url={source.url} title={title} excerpt={source.excerpt ?? undefined}/>}</div>
    </div>;
  }

  const created = sourceDate(source.created_at);
  const edited = sourceDate(source.edited_at);
  return <div className="wechat-result">
    <p>{platform[source.platform]}{userSuppliedText && " · 个人收藏正文"}</p>
    <ArticleTitle source={source}/>
    {(created || edited) && <p>{[created && `创建时间 ${created}`, edited && `发布或更新时间 ${edited}`].filter(Boolean).join(' · ')}</p>}
    {source.excerpt && <p>{source.excerpt}</p>}

    <div className="result-bookmark">{savedId ? <Link to={'/research/library?item='+encodeURIComponent(savedId)}>查看已收藏资料</Link>
      : <LinkBookmark url={source.url} title={source.title} excerpt={source.excerpt ?? undefined}/>}</div>


    {source.platform === 'wechat' && <WechatSourceInvitation key={source.wechat_invitation?.id ?? source.url} source={source} />}
    {source.platform === 'official' && <SourceInvitation key={source.invitation?.id ?? source.url} source={source} />}

  </div>;
}

export function useFederatedSearch(params: URLSearchParams, query: string, source: SourceChoice, experience = false) {
  const scoped = params.has('discovery') || params.has('candidate');
  const discovery = params.get('discovery') || '';
  const indices = params.getAll('candidate');
  const selected = indices.map(Number);
  const validScope = !scoped || (discovery && params.getAll('discovery').length === 1 &&
    selected.length > 0 && selected.length <= 3 && new Set(selected).size === selected.length &&
    indices.every(value => /^(0|[1-9]\d*)$/.test(value) && Number.isSafeInteger(Number(value))));
  const report = useQuery({ queryKey: ['unified-search-scope', discovery], queryFn: () => getReport(discovery),
    enabled: Boolean(scoped && validScope), retry: false });
  const candidates = selected.map(index => report.data?.result?.candidates?.[index]);
  const ready = !scoped || (validScope && ['succeeded', 'partial'].includes(report.data?.status ?? '') && candidates.every(Boolean));
  const followCandidates = ready ? candidates.flatMap((item, i) => item?.department ? [{ ...item, index: selected[i] }] : []) : [];
  type Progress = {platform:Platform; status:'搜索中'|'已完成'|'需处理'|'失败'; seconds?:number};
  const [progress,setProgress] = useState<Progress[]>([]);
  const [cached,setCached] = useState<components['schemas']['CachedSource'][]>([]);
  const [partial,setPartial] = useState<Result>({blocks:[]});
  const savedBySource = new Map(cached.filter(hit=>hit.saved_item_id).map(hit=>[sourceKey(hit.source),hit.saved_item_id]));
  const privateSavedSourceKeys = new Set(cached.filter(hit => hit.user_supplied_text).map(hit => sourceKey(hit.source)));
  const [covered,setCovered] = useState<Platform[]>([]);
  const search = useMutation({
    mutationFn: async (body: Query) => {
      setPartial({blocks:[]}); setCached([]); setProgress([]); setCovered([]);
      const plan = await request<components['schemas']['TopicPlan']>('/information-search/topic-plan',{
        method:'POST',body:JSON.stringify(body),
      });
      const allowed = (channel: Platform) => !body.sources || body.sources.includes(channel);
      const online = plan.online.filter(allowed);
      const unique = new Map<string,components['schemas']['CachedSource']>();
      for (const item of plan.cached) {
        if (!allowed(item.source.platform)) continue;
        if (item.source.platform === 'xiaohongshu' && item.source.read_status !== 'readable' && !item.user_supplied_text) continue;
        const key=sourceKey(item.source);
        const previous=unique.get(key);
        if (!previous || (!previous.saved_item_id && item.saved_item_id)) unique.set(key,item);
      }
      setCached([...unique.values()]);
      setCovered(plan.covered.filter(allowed));
      setProgress(online.map(p=>({platform:p,status:'搜索中',seconds:plan.estimates[p]})));
      const settled = await Promise.allSettled(online.map(async p=>{
        let status:Progress['status']='已完成';
        try {
          const result = await request<Result>('/information-search/topic-source',{
            method:'POST',body:JSON.stringify({...body,sources:[p]}),
          });
          if(result.blocks.some(b=>b.blocked_sources.length || b.busy_sources?.length)) status='需处理';
          setPartial(old=>({blocks:result.blocks.map((block,index)=>{
            const previous=old.blocks[index];
            if(!previous)return {...block,sources:dedupeSources(block.sources)};
            const sources=dedupeSources([...previous.sources,...block.sources]);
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
  const displayProgress = progress.map(row =>
    row.platform === 'xiaohongshu' && row.status === '已完成' &&
    partial.blocks.some(block => block.blocked_sources.includes('xiaohongshu'))
      ? { ...row, status: '需处理' } : row
  );
  const output = <>
    {scoped && <section className="information-summary" aria-label="导师检索范围">
      <h2>本次检索的导师</h2>
      {ready ? <ul>{candidates.map((c, i) => c && <li key={selected[i]}>{c.name} · {c.school} · {c.department}</li>)}</ul>
        : scoped && validScope && report.isPending ? <p role="status">正在核对推荐名单…</p>
        : <p role="alert">无法核对这份推荐名单，请回到导师报告重新选择。</p>}
      <Link to="/mentor-discovery">返回导师发现</Link>
    </section>}
    {search.isPending && !progress.length && <p role="status">正在检查可访问的已存资料…</p>}
    {!!progress.length && <div aria-live="polite"><p>已结束 {displayProgress.filter(row=>row.status!=='搜索中').length}/{displayProgress.length} 个来源</p>
      {displayProgress.map(row=><span key={row.platform}>{platform[row.platform]} · {row.status}{row.status==='搜索中' && row.seconds ? '（历史平均 '+row.seconds+' 秒）' : ''}　</span>)}</div>}
    {!!covered.length && <p>已从近期缓存取得：{covered.map(p=>platform[p]).join('、')}</p>}
    {!!cached.length && <section aria-label="已存资料"><h2>已存资料</h2>{cached.filter(c=>c.user_supplied_text || !partial.blocks.some(b=>b.sources.some(s=>sourceKey(s)===sourceKey(c.source)))).map(c=>
      <article key={c.source.url}><span>取得于 {sourceDate(c.fetched_at)}</span>
        <SourceCard source={c.source} savedId={c.saved_item_id} userSuppliedText={c.user_supplied_text ?? false}/>
      </article>)}</section>}
    {search.isError && <p role="alert">{search.error instanceof ApiError && search.error.code === 'INFORMATION_SEARCH_SOURCE_CONFLICT'
      ? '所选来源与问题中指定的来源不同，请调整其中一项后重试。'
      : search.error instanceof ApiError && [404, 409, 422].includes(search.error.status) && scoped
      ? '无法按本次名单检索，请回到导师报告重新核对。' : errorMessage(search.error)}</p>}
    <SourceAccessPanel blocks={partial.blocks} requested={search.variables?.sources ?? undefined} />
    {!experience && <FollowPanel discovery={discovery} candidates={followCandidates} />}
    {partial.blocks.length > 0 && <section aria-label="检索结果">
      <h2>{search.variables?.query}</h2>
      {partial.blocks.map((block, index) => <article className="information-summary" key={index}>
        <h3>{block.mentor ? [block.mentor.name, block.mentor.school, block.mentor.department].filter(Boolean).join(' · ') : '本次找到的资料'}</h3>
        {block.points.map(point => <blockquote key={point.topic+'|'+point.source_url}>
          <strong>{point.topic}</strong><p>{point.excerpt}</p>
          <a href={openExternalHref(point.source_url)} target="_blank" rel="noreferrer">核对这条依据</a>
        </blockquote>)}
        {!!block.busy_sources?.length && <p>采集队列繁忙，请稍后重试：{block.busy_sources.map(name => platform[name]).join('、')}</p>}
        {!block.sources.length && <p>{block.status === 'source_blocked' && !block.busy_sources?.length ? '该来源暂不可用，请稍后重试。' : '没有找到相关资料。'}</p>}
        {block.sources.filter(source => source.read_status === 'readable' || !privateSavedSourceKeys.has(sourceKey(source)))
          .map(source => <SourceCard key={source.url} source={source} savedId={savedBySource.get(sourceKey(source))} />)}
      </article>)}
      {unattributed.length > 0 && <section className="information-summary" aria-label="待核对知乎线索">
        <h3>待核对知乎线索</h3><p>这些索引摘要尚未核实导师身份。</p>
        {unattributed.map(source => <SourceCard key={source.url} source={source} savedId={savedBySource.get(sourceKey(source))} />)}
      </section>}
    </section>}
  </>;
  function submit() {
    if (!ready || !query.trim() || search.isPending) return;
    const sources = requestedSources(source) ?? (experience ? experienceSources : undefined);
    search.mutate({ query: query.trim(), ...(experience ? { exclude_saved: true } : {}), ...(sources ? { sources } : {}),
      ...(scoped ? { discovery_id: discovery, candidate_indices: selected } : {}) });
  }
  return { ready: Boolean(ready), pending: search.isPending, submit, output };
}

export function SearchForm({ params, initialQuery = '', experience = false }: {
  params: URLSearchParams; initialQuery?: string; experience?: boolean;
}) {
  const location = useLocation();
  const draftKey = 'baoyan.source-search.' + JSON.stringify([location.key, location.pathname, location.search, experience, initialQuery]);
  const [saved] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem(draftKey) || 'null'); } catch { return null; }
  });
  const [query, setQuery] = useState<string>(typeof saved?.query === 'string' ? saved.query : initialQuery);
  const [source, setSource] = useState<SourceChoice>(() => sourceChoice(saved?.source));
  useEffect(() => {
    try { sessionStorage.setItem(draftKey, JSON.stringify({query, source})); } catch { /* Storage is optional. */ }
  }, [draftKey, query, source]);
  const search = useFederatedSearch(params, query, source, experience);
  return <section className="information-page"><form className="information-filters" onSubmit={event => {
    event.preventDefault();
    search.submit();
  }}>
    <label>想找哪方面的经验？<textarea rows={3} maxLength={1000} value={query} onChange={e => setQuery(e.target.value)} /></label>
    <label>检索来源<select value={source} onChange={e => setSource(sourceChoice(e.target.value))}>
      <option value="">跨公开来源搜索</option>
      {(Object.keys(platform) as Platform[]).map(key => <option key={key} value={key}>{platform[key]}</option>)}
    </select></label>
    <button className="button button--primary" disabled={!search.ready || !query.trim() || search.pending}>搜索新经验</button>
  </form>{search.output}</section>;
}
