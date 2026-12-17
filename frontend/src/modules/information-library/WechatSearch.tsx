import { followStatus } from '../information-search/followStatus';
import { fetchSourceFollows, sourceFollowsKey, fetchPersonalWechat, personalWechatKey } from '../information-search/FollowPanel';
import { useAuth } from '../accounts/AuthProvider';
import OpportunityImport from './OpportunityImport';
import { LinkBookmark } from './Organization';
import { useId, useLayoutEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, errorMessage, request } from '../../shared/http';
import { immediateWrite, offlineWrite } from '../information-search/immediateWrite';
import type { paths } from '../information-messages/api.generated';

import type { components } from '../information-search/api.generated';
type Article = components['schemas']['Article'];
type Suggestion = components['schemas']['Suggestion'];
import { following } from '../notices/api';
type Search = paths['/web-api/information-messages/wechat/search']['post'];
type Results = Search['responses'][200]['content']['application/json'];
type Bucket = Results['items'][number]['bucket'];
const groups: Record<Bucket, string> = {
  university: '高校 / 学院官方',
  selected: '精选保研号',
  unverified: '其他待核',
};

function searchError(error: unknown) {
  if (error === offlineWrite) return offlineWrite.message;
  if (error instanceof ApiError) {
    if (error.code === 'VERIFICATION_REQUIRED') return '工作台暂未读到原文，可直接打开查看。';
    if (error.code === 'FOLLOW_ARTICLE_UNAVAILABLE') return '暂时无法读取并核验这篇原文。';
    if (error.code === 'FOLLOW_TARGET_INVALID') return '此发布账号尚不在可关注的来源名单中。';
    if (error.code === 'MODEL_NOT_CONFIGURED') return '微信公开搜索尚未配置，请联系管理员。';
    if (error.code === 'MODEL_QUOTA_OR_AUTH') return '检索服务授权或额度暂不可用，请联系管理员。';
    if (error.code === 'WECHAT_SEARCH_CONFIGURATION') return '公众号来源配置有误，请联系管理员。';
  }
  return errorMessage(error);
}

export default function WechatSearch({ onFollowed, onDirtyChange, onOpenVerification, managementOpen = false }: {
  managementOpen?: boolean;
  onFollowed?: () => void;
  onDirtyChange?: (dirty: boolean) => void;
  onOpenVerification?: (followId: string) => void;
} = {}) {
  const heading = useId();
  const base = '/information-search';
  const cache = useQueryClient();
  const key = ['information-follows', 'personal-wechat'];
  const [name, setName] = useState('');
  const [finding, setFinding] = useState('');
  const articles = useQuery({queryKey: [...key,'articles'], queryFn: () => request<Article[]>(base+'/wechat-articles'), refetchInterval: 15000});
  const follows = useQuery({queryKey: personalWechatKey, queryFn: fetchPersonalWechat, retry:false, refetchInterval: 15000});
  const suggested = useQuery({queryKey: [...key,'suggestions'], queryFn: () => request<Suggestion[]>(base+'/wechat-suggestions')});
  const matches = useQuery({queryKey: [...key,'matches',finding], enabled: !!finding,
    queryFn: () => request<Suggestion[]>(base+'/wechat-account-search?q='+encodeURIComponent(finding))});
  const action = useMutation({
    ...immediateWrite,
    mutationFn: ({url,method,body}: {url:string; method:string; body?:object}) =>
      request(base+url,{method,expectedUser:owner,body:body && JSON.stringify(body)}),
    onSuccess: async (_, {url}) => {
      const confirmed = url === '/wechat-suggestions/confirm';
      const updates = [cache.invalidateQueries({queryKey: confirmed ? ['information-follows'] : key})];
      if (url.endsWith('/read')) {
        updates.push(cache.invalidateQueries({queryKey: ['information-messages', 'wechat-inbox']}));
      }
      if (confirmed) onFollowed?.();
      await Promise.all(updates);
    }
  });
  const lookup = useMutation({
    mutationFn: (term:string) => request('/information-messages/wechat/search', {method:'POST',body:JSON.stringify({query:term})}),
    onSuccess: (_,term) => {setFinding(term); void cache.invalidateQueries({queryKey:key});}
  });
  const confirm = (target:string) => action.mutate({url:'/wechat-suggestions/confirm',method:'POST',body:{target}});
  const read = (a:Article) => {if (!a.is_read) action.mutate({url:'/wechat-articles/'+a.id+'/read',method:'POST'});};
  function ratings(a:Article) {
    return <div className="information-tabs" role="group" aria-label={'对'+a.title+'的反馈'}>
      {([['helpful','很有帮助'],['neutral','帮助一般'],['less','不想看到此类']] as const).map(([value,label]) =>
        <button key={value} disabled={action.isPending} aria-pressed={a.rating===value} onClick={()=>action.mutate({
          url:'/wechat-articles/'+a.id+'/rating',method:'PUT',body:{rating:value}})}>{label}</button>)}
    </div>;
  }
  const accounts = follows.data ?? [];
  const otherArticles = articles.data?.filter(a=>!accounts.some(f=>f.target===a.target)) ?? [];
  const already = (id:string) => accounts.some(f=>f.target===id);
  const owner = useAuth().user?.id;
  const tracking = useQuery({queryKey: sourceFollowsKey, queryFn: ({signal}) => fetchSourceFollows(signal,owner), refetchInterval:60000});
  const schools = useQuery({queryKey:['notice-following'],queryFn:following,enabled:!!name.trim()});
  const schoolMatch = (label:string) => schools.data?.targets?.some(t=>t.school && label.includes(t.school));
  const campusMatches = (tracking.data?.accounts ?? []).filter(a=>name.trim() && (a.label+a.id).toLowerCase().includes(name.trim().toLowerCase()))
    .sort((a,b)=>Number(Boolean(schoolMatch(b.label)))-Number(Boolean(schoolMatch(a.label))));
  const update = useMutation({
    ...immediateWrite,
    mutationFn: async (action: {account: string} | {url: string} | {id: string; enabled?: boolean}) => {
      if ('id' in action) {
        await request(base + '/follows/' + action.id, action.enabled === undefined ? {method:'DELETE',expectedUser:owner} :
          {method:'PATCH', expectedUser:owner, body: JSON.stringify({enabled: action.enabled})});
        return action.id;
      }
      const result = await request<{id:string}>(base + ('url' in action ? '/wechat-article-follows' : '/follows'), {
        method:'POST', expectedUser:owner, body:JSON.stringify('url' in action ? action : {platform:'wechat',account:action.account,enable_on_create:true})
      });
      return result.id;
    },
    onSuccess: async (id, action) => {
      await cache.invalidateQueries({queryKey:['information-follows']});
      if ('id' in action) return;
      if (onFollowed) onFollowed();
      else document.getElementById('wechat-follow-' + id)?.focus();
    },
  });
  const [query, setQuery] = useState('');
  useLayoutEffect(() => { onDirtyChange?.(!!name.trim() || !!query.trim()); }, [name, query, onDirtyChange]);
  const [bucket, setBucket] = useState<Bucket>('university');
  const search = useMutation({
    mutationFn: (term: string) => request<Results>('/information-messages/wechat/search', {
      method: 'POST', body: JSON.stringify({ query: term }),
    }),
    onSuccess: result => {
      void cache.invalidateQueries({queryKey:key});
      const first = (Object.keys(groups) as Bucket[]).find(group =>
        result.items.some(item => item.bucket === group));
      if (first) setBucket(first);
    },
  });
  const items = search.data?.items ?? [];
  const visible = items.filter(item => item.bucket === bucket);
  return (
    <section className="wechat-search" aria-labelledby={heading}>
      <div className="digest-section-heading"><h2 id={heading}>公众号动态</h2><span>{articles.data?.length ?? 0} 篇文章</span></div>
      {!managementOpen && accounts.map(f=>{
        const rows=articles.data?.filter(a=>a.target===f.target) ?? [];
        const state=tracking.data?.follows.find(row=>row.id===f.id);
        return <section className="digest-publisher" key={f.id} id={'wechat-follow-'+f.id} tabIndex={-1}><h3>{f.label} · {rows.filter(a=>!a.is_read).length} 篇未读</h3>
          {state && <div className="digest-follow-controls">
            {state.verification ? <>
              <span>{state.verification.rechecking ? '已安排重新查新'
                : state.error === 'FOLLOW_TEMPORARILY_UNAVAILABLE' ? '查新中断' : '暂未读到微信原文'}</span>
              {onOpenVerification && <button className="button button--secondary" type="button" onClick={() => onOpenVerification(f.id)}>查看查新状态</button>}
            </> : <>
              <span>{state.enabled && !state.baseline_only ? '已启用每日检查' : followStatus(state).label}</span>
              {!state.baseline_ready && <button className="button button--secondary" type="button" disabled={update.isPending} onClick={()=>update.mutate({id:f.id,enabled:!state.enabled})}>{followStatus(state).action}</button>}
            </>}
            <button className="button button--secondary" type="button" disabled={update.isPending} onClick={()=>update.mutate({id:f.id})}>解除关注</button>
            {update.isError && 'id' in update.variables && update.variables.id === f.id && <p role="alert">{searchError(update.error)}</p>}
          </div>}
          {rows.map(a=><article key={a.id}><a href={a.url} target="_blank" rel="noreferrer" onClick={()=>read(a)}>{a.title}</a>
            <p>{a.excerpt}</p>{ratings(a)}<OpportunityImport title={a.title} url={a.url} excerpt={a.excerpt}/></article>)}</section>;
      })}
      {!managementOpen && !accounts.length && follows.isSuccess && <p className="digest-empty">暂无公众号动态。</p>}<details className="digest-tools" open={managementOpen || undefined}><summary>添加公众号与来源推荐</summary>
      <form className="information-filters" onSubmit={e=>{e.preventDefault();if(name.trim()) lookup.mutate(name.trim());}}>
        <label>还想关注哪个公众号？<input type="search" value={name} maxLength={96} onChange={e=>setName(e.target.value)}/></label>
        <button disabled={!name.trim()||lookup.isPending}>查找公众号</button></form>
      {campusMatches.map(m=><p key={m.id}>{m.label} {schoolMatch(m.label) && <small>已关注院校</small>} <button disabled={already(m.id)||update.isPending}
        onClick={()=>update.mutate({account:m.id})}>{already(m.id)?'已关注':'关注'}</button></p>)}
      {(tracking.isError || (update.isError && !('id' in update.variables))) && <p role="alert">{searchError(tracking.error || update.error)}</p>}
      {finding===name.trim() && matches.data?.filter(m=>!campusMatches.some(a=>a.id===m.target)).map(m=><p key={m.target}>{m.label} <button disabled={already(m.target)||action.isPending}
        onClick={()=>confirm(m.target)}>{already(m.target)?'已关注':'关注'}</button></p>)}
      {lookup.isSuccess && finding===name.trim() && matches.isSuccess && !matches.data.length && !campusMatches.length && <p>暂未找到可核验的匹配公众号。</p>}
      {suggested.data?.map(m=><article key={m.target}><h3>需要关注「{m.label}」吗？</h3><p>{m.reason}</p>
        <a href={m.url} target="_blank" rel="noreferrer">{m.title}</a>
        <div className="information-actions"><button disabled={action.isPending} onClick={()=>confirm(m.target)}>关注公众号</button>
        <button disabled={action.isPending} onClick={()=>action.mutate({url:'/wechat-suggestions?target='+encodeURIComponent(m.target),method:'DELETE'})}>暂不关注</button></div></article>)}
      </details>
      {follows.isError&&<p role="alert">公众号列表读取失败。<button type="button" disabled={follows.isFetching} onClick={()=>void follows.refetch()}>重试</button></p>}
      {(action.isError||lookup.isError||articles.isError||suggested.isError||matches.isError) &&
        <p role="alert">{action.error===offlineWrite?offlineWrite.message:errorMessage(action.error||lookup.error||articles.error||suggested.error||matches.error)}</p>}
      {!managementOpen && otherArticles.length>0 && <details><summary>我读到的其他公众号文章</summary>
        {otherArticles.map(a=><article key={a.id}><a href={a.url} target="_blank" rel="noreferrer" onClick={()=>read(a)}>{a.title}</a>
          <p>{a.label}</p>{ratings(a)}<OpportunityImport title={a.title} url={a.url} excerpt={a.excerpt}/></article>)}</details>}
      <details className="digest-tools"><summary>查找公众号文章</summary>
      <form className="information-filters" onSubmit={event => {
        event.preventDefault();
        if (query.trim() && !search.isPending) {
          setBucket('university');
          search.mutate(query.trim());
        }
      }}>
        <label>检索关键词
          <input type="search" value={query} onChange={event => setQuery(event.target.value)}
            placeholder="学校、学院或主题" required maxLength={96} />
        </label>
        <button className="button button--primary" disabled={search.isPending || !query.trim()}>
          搜索公众号文章
        </button>
      </form>
      {search.isPending && <p role="status">正在检索…</p>}
      {search.isError && <p role="alert">{searchError(search.error)}</p>}
      {search.data && <>
        <p role="status">“{search.variables}”共找到 {items.length} 篇候选文章。</p>
        {items.length > 0 && <>
          <div className="information-tabs wechat-source-buttons" role="group" aria-label="按公众号来源筛选">
            {(Object.keys(groups) as Bucket[]).map(key =>
              <button key={key} type="button" aria-pressed={key === bucket} onClick={() => setBucket(key)}>
                {groups[key]}（{items.filter(item => item.bucket === key).length}）
              </button>)}
          </div>
          {visible.length === 0 && <p>本次没有归入“{groups[bucket]}”的文章。</p>}
          {visible.map(item => {
            const saved=articles.data?.find(a=>a.url===item.url && a.target===item.follow_account);
            return <article className="wechat-result" key={item.url}>
            <h3><a href={item.url} target="_blank" rel="noreferrer" onClick={()=>{if(saved) read(saved);}}>{item.title || '打开微信原文'}</a></h3>
            <p>{groups[item.bucket]} · {item.publisher || '发布账号待核'} · {item.read_status === 'readable' ? '已读取原文'
              : item.read_status === 'verification_required' ? '工作台暂未读到正文，可打开原文查看' : '原文暂时无法读取'}</p>
            {item.follow_account && <button type="button" disabled={update.isPending} onClick={()=>update.mutate({url:item.url})}>关注发布公众号</button>}
            <LinkBookmark url={item.url} title={item.title} excerpt={item.excerpt ?? undefined}/>
            {item.excerpt && <p>{item.excerpt}</p>}
            {item.evidence_url && <a href={item.evidence_url} target="_blank" rel="noreferrer">查看来源核验依据</a>}
            {saved && ratings(saved)}
          </article>;})}
        </>}
      </>}
      </details>
    </section>
  );
}
