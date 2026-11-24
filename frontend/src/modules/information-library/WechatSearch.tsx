import { followStatus } from '../information-search/followStatus';
import { LinkBookmark } from './Organization';
import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, errorMessage, request } from '../../shared/http';
import type { paths } from '../information-messages/api.generated';

import type { components as FollowTypes } from '../information-search/api.generated';
import { following } from '../notices/api';
type FollowList = FollowTypes['schemas']['FollowList'];
type Search = paths['/web-api/information-messages/wechat/search']['post'];
type Results = Search['responses'][200]['content']['application/json'];
type Bucket = Results['items'][number]['bucket'];
const groups: Record<Bucket, string> = {
  university: '高校 / 学院官方',
  selected: '精选保研号',
  unverified: '其他待核',
};

function searchError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.code === 'VERIFICATION_REQUIRED') return '微信要求验证，请在微信中打开原文查看。';
    if (error.code === 'FOLLOW_ARTICLE_UNAVAILABLE') return '暂时无法读取并核验这篇原文。';
    if (error.code === 'FOLLOW_TARGET_INVALID') return '此发布账号尚不在可关注的来源名单中。';
    if (error.code === 'MODEL_NOT_CONFIGURED') return '微信公开搜索尚未配置，请联系管理员。';
    if (error.code === 'MODEL_QUOTA_OR_AUTH') return '检索服务授权或额度暂不可用，请联系管理员。';
    if (error.code === 'WECHAT_SEARCH_CONFIGURATION') return '公众号来源配置有误，请联系管理员。';
  }
  return errorMessage(error);
}

export default function WechatSearch() {
  const cache = useQueryClient();
  const [accountQuery, setAccountQuery] = useState('');
  const [topic, setTopic] = useState('');
  const [selectedId, setSelectedId] = useState('');
  const base = '/information-search';
  const key = ['unified-search-follows'];
  const follows = useQuery({queryKey: key, queryFn: () => request<FollowList>(base + '/follows'), refetchInterval: 60000});
  const feeds = useQuery({queryKey: [...key, 'feeds'], queryFn: () =>
    request<FollowTypes['schemas']['AccountFeed'][]>(base + '/wechat-feeds'), refetchInterval: 15000});
  const accountMatches = useQuery({queryKey: [...key, 'search', accountQuery.trim()],
    enabled: !!accountQuery.trim(), queryFn: () => request<FollowTypes['schemas']['Suggestion'][]>(
      base+'/wechat-account-search?q='+encodeURIComponent(accountQuery.trim()))});
  const findAccount = useMutation({
    mutationFn: (name: string) => request<Results>('/information-messages/wechat/search', {
      method: 'POST', body: JSON.stringify({query: name}),
    }),
    onSuccess: () => cache.invalidateQueries({queryKey: [...key, 'search']}),
  });
  const suggestions = useQuery({queryKey: [...key, 'suggestions'], queryFn: () =>
    request<FollowTypes['schemas']['Suggestion'][]>(base + '/wechat-suggestions')});
  const articleAction = useMutation({
    mutationFn: ({url, method, body}: {url: string; method: string; body?: object}) =>
      request(base + url, {method, body: body && JSON.stringify(body)}),
    onSuccess: () => { void cache.invalidateQueries({queryKey: key}); void cache.invalidateQueries({predicate:
      q => q.queryKey.includes('wechat-inbox')}); },
  });
  const preferences = useQuery({queryKey:['notice-following'], queryFn:following, enabled:true});
  const matchesSchool = (label:string) => preferences.data?.targets?.some(t=>t.school && label.includes(t.school));
  const accounts = [...(follows.data?.accounts ?? [])].sort((a,b)=>Number(Boolean(matchesSchool(b.label)))-Number(Boolean(matchesSchool(a.label))));
  const update = useMutation({
    mutationFn: async (action: {account: string} | {url: string; expected_target?: string} | {topic: string} | {id: string; enabled?: boolean}) => {
      if ('id' in action) {
        await request(base + '/follows/' + action.id, action.enabled === undefined ? {method:'DELETE'} :
          {method:'PATCH', body: JSON.stringify({enabled: action.enabled})});
        return action.id;
      }
      const result = await request<{id:string}>(base + ('url' in action ? '/wechat-article-follows' : 'topic' in action ? '/wechat-discoveries' : '/follows'), {
        method:'POST', body:JSON.stringify('topic' in action || 'url' in action ? action : {platform:'wechat',account:action.account,enable_on_create:true})
      });
      return result.id;
    },
    onSuccess: async id => {
      setSelectedId(id);
      await cache.invalidateQueries({queryKey:key});
      document.getElementById('wechat-follow-' + id)?.focus();
    },
  });
  const [query, setQuery] = useState('');
  const [bucket, setBucket] = useState<Bucket>('university');
  const search = useMutation({
    mutationFn: (term: string) => request<Results>('/information-messages/wechat/search', {
      method: 'POST', body: JSON.stringify({ query: term }),
    }),
    onSuccess: result => {
      void cache.invalidateQueries({queryKey: [...key, 'suggestions']});
      const first = (Object.keys(groups) as Bucket[]).find(group =>
        result.items.some(item => item.bucket === group));
      if (first) setBucket(first);
    },
  });
  const items = search.data?.items ?? [];
  const visible = items.filter(item => item.bucket === bucket);
  function followControls(f: FollowList['follows'][number]) {
    return <>
        {f.enabled ? '每24小时检查公开文章' : followStatus(f).label} · {f.last_checked ? '上次检查：'+new Date(f.last_checked*1000).toLocaleString() : '等待首次检查'}
        {f.error && <span> · 最近检查受阻（{f.error}）</span>}
        <button type="button" disabled={update.isPending} onClick={()=>update.mutate({id:f.id,enabled:!f.enabled})}>{followStatus(f).action}</button>
        <button type="button" disabled={update.isPending} onClick={()=>update.mutate({id:f.id})}>解除关注</button>
        {selectedId===f.id && <span role="status">已定位此关注</span>}
    </>;
  }
  return (
    <section className="wechat-search" aria-labelledby="wechat-search-title">
      <h2 id="wechat-search-title">我关注的公众号</h2>
      {feeds.isError && <p role="alert">{errorMessage(feeds.error)}</p>}
      {feeds.data?.length === 0 && <p>还没有关注公众号。</p>}
      {feeds.data?.map(feed => <section key={feed.id} id={'wechat-follow-'+feed.id} tabIndex={-1}>
        <h3>{feed.label} · {feed.unread} 篇未读</h3>
        {follows.data?.follows.filter(f=>f.id===feed.id).map(f=><div key={f.id}>{followControls(f)}</div>)}
        {feed.articles.map(article => <article className="wechat-result" key={article.id}>
          <a href={article.url} target="_blank" rel="noreferrer" onClick={() => {
            if (!article.is_read) articleAction.mutate({url:'/wechat-inbox/'+article.id+'/read', method:'POST'});
          }}>{article.title}</a> · {article.is_read ? '已读' : '未读'}
          <p>{article.excerpt}</p>
          <div className="information-tabs" role="group" aria-label={'对'+article.title+'的反馈'}>
            {([['helpful','很有帮助'],['neutral','帮助一般'],['less','不想看到此类']] as const).map(([value,label]) =>
              <button type="button" key={value} disabled={articleAction.isPending} aria-pressed={article.rating===value}
                onClick={() => articleAction.mutate({url:'/wechat-inbox/'+article.id+'/rating',method:'PUT',body:{rating:value}})}>{label}</button>)}
          </div>
        </article>)}
      </section>)}
      <form className="information-filters" onSubmit={event => {
        event.preventDefault();
        if (accountQuery.trim()) findAccount.mutate(accountQuery.trim());
      }}>
        <label>还想关注哪个公众号？<input type="search" maxLength={96} value={accountQuery}
          onChange={e=>setAccountQuery(e.target.value)}/></label>
        <button disabled={!accountQuery.trim() || findAccount.isPending}>查找公众号</button>
      </form>
      {findAccount.isPending && <p role="status">正在查找并核验公众号…</p>}
      {findAccount.isError && <p role="alert">{searchError(findAccount.error)}</p>}
      {findAccount.isSuccess && findAccount.variables === accountQuery.trim() &&
        !accountMatches.isFetching && !accountMatches.data?.length &&
        !accounts.some(a=>(a.label+a.id).toLowerCase().includes(accountQuery.trim().toLowerCase())) &&
        <p>暂未找到同名、可核验的公众号。</p>}
      {accountQuery.trim() && <ul>{accounts.filter(a=>(a.label+a.id).toLowerCase().includes(accountQuery.trim().toLowerCase())).map(a=>
        <li key={a.id}>{a.label} <button type="button" disabled={update.isPending || feeds.data?.some(f=>f.target===a.id)}
          onClick={()=>update.mutate({account:a.id})}>{feeds.data?.some(f=>f.target===a.id)?'已关注':'关注'}</button></li>)}</ul>}
      {accountQuery.trim() && accountMatches.data?.filter(item=>!accounts.some(a=>a.id===item.target)).map(item=>
        <p key={item.target}>{item.label} <button type="button" disabled={update.isPending || feeds.data?.some(f=>f.target===item.target)}
          onClick={()=>update.mutate({url:item.url,expected_target:item.target})}>{feeds.data?.some(f=>f.target===item.target)?'已关注':'关注'}</button></p>)}
      {suggestions.data?.map(item=><article key={item.target} className="wechat-result">
        <h3>需要关注「{item.label}」吗？</h3><p>{item.reason}</p>
        <p><a href={item.url} target="_blank" rel="noreferrer">{item.title}</a></p>
        <div className="information-actions">
          <button type="button" className="button button--primary" disabled={update.isPending}
            onClick={()=>update.mutate({url:item.url,expected_target:item.target})}>关注公众号</button>
          <button type="button" className="button button--secondary" disabled={articleAction.isPending}
            onClick={()=>articleAction.mutate({url:'/wechat-suggestions?target='+encodeURIComponent(item.target),
              method:'DELETE'})}>暂不关注</button>
        </div>
      </article>)}
      {articleAction.isError && <p role="alert">{errorMessage(articleAction.error)}</p>}
      <details><summary>按院校或主题发现公开文章</summary><form onSubmit={e=>{e.preventDefault();if(topic.trim()) update.mutate({topic:topic.trim()});}}>
        <label>院校或保研主题<input maxLength={60} required value={topic} onChange={e=>setTopic(e.target.value)}/></label>
        <button disabled={update.isPending || !topic.trim()}>开启公开发现</button></form></details>
      <p>首次成功检查建立基线，后续新发现的文章进入个人收件箱。</p>
      <details><summary>管理公开发现</summary><ul>{follows.data?.follows.filter(f=>f.platform==='wechat' && !feeds.data?.some(feed=>feed.id===f.id)).map(f=><li key={f.id} id={'wechat-setting-'+f.id} tabIndex={-1}>
        <strong>{f.label}</strong> · {followControls(f)}</li>)}</ul></details>
      {follows.isError && <p role="alert">公众号列表读取失败。</p>}
      {update.isError && <p role="alert">{update.error instanceof ApiError && update.error.code==='FOLLOW_LIMIT_REACHED'?'已达到定时关注数量上限，可解除旧关注后再添加。':searchError(update.error)}</p>}
      <form className="information-filters" onSubmit={event => {
        event.preventDefault();
        if (query.trim() && !search.isPending) {
          setBucket('university');
          search.mutate(query.trim());
        }
      }}>
        <label>学校、学院或检索关键词
          <input type="search" value={query} onChange={event => setQuery(event.target.value)}
            placeholder="例如：天津大学 推免 夏令营" required maxLength={96} />
        </label>
        <button className="button button--primary" disabled={search.isPending || !query.trim()}>
          搜索公众号文章
        </button>
      </form>
      {search.isPending && <p role="status">正在检索文章并核对发布账号…</p>}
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
          {visible.map(item => <article className="wechat-result" key={item.url}>
            <h3><a href={item.url} target="_blank" rel="noreferrer">{item.title || '打开微信原文'}</a></h3>
            <p>{groups[item.bucket]} · {item.publisher || '发布账号待核'} · {item.read_status === 'readable' ? '已读取原文'
              : item.read_status === 'verification_required' ? '微信要求验证，可打开原文查看' : '原文暂时无法读取'}</p>
            {item.follow_account && <button type="button" disabled={update.isPending} onClick={()=>update.mutate({url:item.url})}>关注发布公众号</button>}
            <LinkBookmark url={item.url} title={item.title} excerpt={item.excerpt ?? undefined}/>
            {item.excerpt && <p>{item.excerpt}</p>}
            {item.evidence_url && <a href={item.evidence_url} target="_blank" rel="noreferrer">查看来源核验依据</a>}
          </article>)}
        </>}
      </>}
    </section>
  );
}
