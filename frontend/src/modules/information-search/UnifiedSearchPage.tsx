import { LinkBookmark, MessageBookmark } from '../information-library/Organization';
import { useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { ApiError, errorMessage, request } from '../../shared/http';
import { job as getReport } from '../mentor-discovery/api';
import type { components } from './api.generated';
import FollowPanel from './FollowPanel';
import XhsSearchRecovery from './XhsSearchRecovery';
import '../information-library/library.css';

type Result = components['schemas']['SearchResponse'];
type Query = components['schemas']['InformationQuery'];
type Source = components['schemas']['Source'];
const platform = { official: '学校 / 学院官网', wechat: '微信公众号', qq: '我的 QQ 群通知', xiaohongshu: '小红书', zhihu: '知乎' };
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
  login_required: '需要本次搜索专用的账号授权，目前没有可用的扫码会话。',
  verification_required: '原网站要求验证，相关原文待核。',
  not_configured: '工作台尚未配置该来源，请联系管理员。',
  quota_unavailable: '服务授权或额度暂不可用。',
  rate_limited: '该来源请求较频繁，请稍后重试。',
};

function recoveryTaskId(block: Result['blocks'][number]) {
  return 'xhs_recovery_task_id' in block && typeof block.xhs_recovery_task_id === 'string'
    ? block.xhs_recovery_task_id || undefined : undefined;
}

function SourceAccessPanel({ blocks, requested, onRecovered }: {
  blocks: Result['blocks'];
  requested?: Platform[];
  onRecovered: (id: string) => Promise<void>;
}) {
  const unavailable = new Map<Platform, Set<string>>();
  const allowed = (channel: Platform) => !requested || requested.includes(channel);
  let recoveryId: string | undefined;
  for (const block of blocks) {
    if (allowed('xiaohongshu')) recoveryId ??= recoveryTaskId(block);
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
  if (!unavailable.size && !official && !zhihu && !recoveryId) return null;
  return <section className="information-summary" aria-labelledby="source-access-heading">
    <h2 id="source-access-heading">来源与授权</h2>
    <ul>
      {official && <li>学校 / 学院官网 · 公开网页，可直接查看。</li>}
      {zhihu && <li>知乎 · 工作台已通过官方接口取得线索，原文访问以知乎页面为准。</li>}
      {[...unavailable].map(([channel, messages]) => <li key={channel}>
        <strong>{platform[channel]}</strong>
        <ul>{[...messages].map(message =>
          <li key={message}>{channel === 'xiaohongshu' && recoveryId && message === accessMessages.login_required
            ? '需要小红书授权。可以查看本次任务的授权状态。' : message}</li>)}</ul>
        {channel === 'xiaohongshu' && recoveryId && <XhsSearchRecovery key={recoveryId}
          id={recoveryId} onRecovered={() => onRecovered(recoveryId)} />}
      </li>)}
    </ul>
  </section>;
}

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
  </div>;
}

export function useFederatedSearch(params: URLSearchParams, query: string, source: SourceChoice) {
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
  const [covered,setCovered] = useState<Platform[]>([]);
  const searchAttempt = useRef(0);
  const search = useMutation({
    mutationFn: async (body: Query) => {
      searchAttempt.current += 1;
      setPartial({blocks:[]}); setCached([]); setProgress([]); setCovered([]);
      const plan = await request<components['schemas']['TopicPlan']>('/information-search/topic-plan',{
        method:'POST',body:JSON.stringify(body),
      });
      const allowed = (channel: Platform) => !body.sources || body.sources.includes(channel);
      const online = plan.online.filter(allowed);
      const unique = new Map<string,components['schemas']['CachedSource']>();
      for (const item of plan.cached) {
        if (!allowed(item.source.platform)) continue;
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
            if(!previous)return {...block,sources:[...new Map(block.sources.map(s=>[sourceKey(s),s])).values()]};
            const sources=[...new Map([...previous.sources,...block.sources].map(s=>[sourceKey(s),s])).values()];
            const blocked=[...new Set([...previous.blocked_sources,...block.blocked_sources])];
            return {...block,sources,status:sources.some(s=>s.read_status==='readable')?'evidence':blocked.length?'source_blocked':'no_evidence',
              points:[...new Map([...previous.points,...block.points].map(point=>[point.topic+'|'+point.source_url,point])).values()],blocked_sources:blocked,
              busy_sources:[...(previous.busy_sources??[]),...(block.busy_sources??[])],
              unavailable_reasons:{...previous.unavailable_reasons,...block.unavailable_reasons},
              xhs_recovery_task_id: recoveryTaskId(block) ?? recoveryTaskId(previous),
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
  async function recover(id: string) {
    if (!search.variables) return;
    const attempt = searchAttempt.current;
    const result = await request<Result>('/information-search/topic-recover', {
      method: 'POST',
      body: JSON.stringify({ ...search.variables, sources: ['xiaohongshu'], recovery_task_id: id }),
    });
    if (attempt !== searchAttempt.current) return;
    setPartial(current => ({ blocks: current.blocks.map((old, index) => {
      const recovered = result.blocks[index];
      if (!recovered || recoveryTaskId(old) !== id) return old;
      const sources = [...new Map([...old.sources, ...recovered.sources].map(hit => [sourceKey(hit), hit])).values()];
      const blocked_sources = old.blocked_sources.filter(value => value !== 'xiaohongshu');
      const unavailable_reasons = { ...old.unavailable_reasons };
      delete unavailable_reasons.xiaohongshu;
      return { ...old, sources, blocked_sources, unavailable_reasons, xhs_recovery_task_id: null,
        status: sources.some(hit => hit.read_status === 'readable') ? 'evidence' : blocked_sources.length ? 'source_blocked' : 'no_evidence',
        points: [...new Map([...old.points, ...recovered.points].map(point => [point.topic + '|' + point.source_url, point])).values()] };
    }) }));
    setProgress(old => old.map(row => row.platform === 'xiaohongshu' ? { ...row, status: '已完成' } : row));
  }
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
    {!!cached.length && <section aria-label="已存资料"><h2>已存资料</h2>{cached.filter(c=>!partial.blocks.some(b=>b.sources.some(s=>sourceKey(s)===sourceKey(c.source)))).map(c=>
      <article key={c.source.url}><span>{c.user_supplied_text ? '用户提供正文 · 待核对 · ' : ''}取得于 {sourceDate(c.fetched_at)}</span><SourceCard source={c.source} savedId={c.saved_item_id}/></article>)}</section>}
    {search.isError && <p role="alert">{search.error instanceof ApiError && search.error.code === 'INFORMATION_SEARCH_SOURCE_CONFLICT'
      ? '所选来源与问题中指定的来源不同，请调整其中一项后重试。'
      : search.error instanceof ApiError && [404, 409, 422].includes(search.error.status) && scoped
      ? '无法按本次名单检索，请回到导师报告重新核对。' : errorMessage(search.error)}</p>}
    <SourceAccessPanel blocks={partial.blocks} requested={search.variables?.sources ?? undefined}
      onRecovered={recover} />
    <FollowPanel discovery={discovery} candidates={followCandidates} />
    {partial.blocks.length > 0 && <section aria-label="检索结果">
      <h2>{search.variables?.query}</h2>
      {partial.blocks.map((block, index) => <article className="information-summary" key={index}>
        <h3>{block.mentor ? [block.mentor.name, block.mentor.school, block.mentor.department].filter(Boolean).join(' · ') : '本次找到的资料'}</h3>
        {block.points.map(point => <blockquote key={point.topic+'|'+point.source_url}>
          <strong>{point.topic}</strong><p>{point.excerpt}</p>
          <a href={point.source_url} target="_blank" rel="noreferrer">核对这条依据</a>
        </blockquote>)}
        {!!block.busy_sources?.length && <p>采集队列繁忙，请稍后重试：{block.busy_sources.map(name => platform[name]).join('、')}</p>}
        {!block.sources.length && <p>{block.status === 'source_blocked' && !block.busy_sources?.length ? '来源暂不可用，暂时无法给出可核验的结论。' : '没有找到能支持本次问题的证据。'}</p>}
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
    const sources = requestedSources(source);
    search.mutate({ query: query.trim(), ...(sources ? { sources } : {}),
      ...(scoped ? { discovery_id: discovery, candidate_indices: selected } : {}) });
  }
  return { ready: Boolean(ready), pending: search.isPending, submit, output };
}
