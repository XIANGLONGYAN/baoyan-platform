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
const publisherGroup = { university: '高校 / 学院官方', selected: '精选保研号', unverified: '发布账号待核' };
const dateFormat = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'numeric', day: 'numeric', timeZone: 'Asia/Shanghai' });

function hasArticleUrl(value: string) {
  try { return ['https:', 'http:'].includes(new URL(value).protocol); } catch { return false; }
}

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
    if (!hasArticleUrl(source.url)) continue;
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
  if (!invite?.id) return null;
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
  const [searching, setSearching] = useState<Platform[]>([]);
  const [cached,setCached] = useState<components['schemas']['CachedSource'][]>([]);
  const [partial,setPartial] = useState<Result>({blocks:[]});
  const savedBySource = new Map(cached.filter(hit=>hit.saved_item_id).map(hit=>[sourceKey(hit.source),hit.saved_item_id]));
  const privateSavedSourceKeys = new Set(cached.filter(hit => hit.user_supplied_text).map(hit => sourceKey(hit.source)));
  const search = useMutation({
    mutationFn: async (body: Query) => {
      setPartial({blocks:[]}); setCached([]); setSearching([]);
      const plan = await request<components['schemas']['TopicPlan']>('/information-search/topic-plan',{
        method:'POST',body:JSON.stringify(body),
      });
      const allowed = (channel: Platform) => !body.sources || body.sources.includes(channel);
      const online = plan.online.filter(allowed);
      const unique = new Map<string,components['schemas']['CachedSource']>();
      for (const item of plan.cached) {
        if (!allowed(item.source.platform) || !hasArticleUrl(item.source.url)) continue;
        if (item.source.platform === 'xiaohongshu' && item.source.read_status !== 'readable' && !item.user_supplied_text) continue;
        const key=sourceKey(item.source);
        const previous=unique.get(key);
        if (!previous || (!previous.saved_item_id && item.saved_item_id)) unique.set(key,item);
      }
      setCached([...unique.values()]);
      setSearching(online);
      const settled = await Promise.allSettled(online.map(async p=>{
        try {
          const result = await request<Result>('/information-search/topic-source',{
            method:'POST',body:JSON.stringify({...body,sources:[p]}),
          });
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
          if(scoped && error instanceof ApiError && [404,409,422].includes(error.status)) throw error;
        } finally {
          setSearching(active => active.filter(channel => channel !== p));
        }
      }));
      const failed = settled.find(r=>r.status==='rejected');
      if (failed?.status==='rejected') throw failed.reason;
    },
  });
  const unattributed = [...new Map(partial.blocks.flatMap(block =>
    (block.unattributed_sources ?? []).filter(hit => hasArticleUrl(hit.url)).map(hit => [hit.url, hit] as const)) ?? []).values()];
  const resultBlocks = partial.blocks.map(block => ({
    ...block,
    points: block.points.filter(point => hasArticleUrl(point.source_url)),
    sources: block.sources.filter(source => source.read_status === 'readable' || !privateSavedSourceKeys.has(sourceKey(source))),
  })).filter(block => block.points.length || block.sources.length);
  const output = <>
    {scoped && <section className="information-summary" aria-label="导师检索范围">
      <h2>本次检索的导师</h2>
      {ready ? <ul>{candidates.map((c, i) => c && <li key={selected[i]}>{c.name} · {c.school} · {c.department}</li>)}</ul>
        : scoped && validScope && report.isPending ? <p role="status">正在核对推荐名单…</p>
        : <p role="alert">无法核对这份推荐名单，请回到导师报告重新选择。</p>}
      <Link to="/mentor-library">返回导师发现</Link>
    </section>}
    {search.isPending && <p role="status">{searching.length ? `正在搜索：${searching.map(channel => platform[channel]).join('、')}…` : '正在搜索…'}</p>}
    {!!cached.length && <section aria-label="已存资料"><h2>已存资料</h2>{cached.filter(c=>c.user_supplied_text || !partial.blocks.some(b=>b.sources.some(s=>sourceKey(s)===sourceKey(c.source)))).map(c=>
      <article key={c.source.url}><span>取得于 {sourceDate(c.fetched_at)}</span>
        <SourceCard source={c.source} savedId={c.saved_item_id} userSuppliedText={c.user_supplied_text ?? false}/>
      </article>)}</section>}
    {search.isError && <p role="alert">{search.error instanceof ApiError && search.error.code === 'INFORMATION_SEARCH_SOURCE_CONFLICT'
      ? '所选来源与问题中指定的来源不同，请调整其中一项后重试。'
      : search.error instanceof ApiError && [404, 409, 422].includes(search.error.status) && scoped
      ? '无法按本次名单检索，请回到导师报告重新核对。' : '搜索未完成，请重试。'}</p>}
    {search.isSuccess && !resultBlocks.length && !cached.length && !unattributed.length && <p role="status">暂无相关资料。</p>}
    {!experience && <FollowPanel discovery={discovery} candidates={followCandidates} />}
    {(resultBlocks.length > 0 || unattributed.length > 0) && <section aria-label="检索结果">
      <h2>{search.variables?.query}</h2>
      {resultBlocks.map((block, index) => <article className="information-summary" key={index}>
        <h3>{block.mentor ? [block.mentor.name, block.mentor.school, block.mentor.department].filter(Boolean).join(' · ') : '本次找到的资料'}</h3>
        {block.points.map(point => <blockquote key={point.topic+'|'+point.source_url}>
          <strong>{point.topic}</strong><p>{point.excerpt}</p>
          <a href={openExternalHref(point.source_url)} target="_blank" rel="noreferrer">核对这条依据</a>
        </blockquote>)}
        {block.sources.map(source => <SourceCard key={source.url} source={source} savedId={savedBySource.get(sourceKey(source))} />)}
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
