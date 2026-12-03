import { followNextCheck, followStatus, wechatRateLimitMessage } from '../information-search/followStatus';
import FollowPanel from '../information-search/FollowPanel';
import OpportunityImport from './OpportunityImport';
import { useId, useLayoutEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, errorMessage, request } from '../../shared/http';

import type { components } from '../information-search/api.generated';
type Article = components['schemas']['Article'];
type Suggestion = components['schemas']['Suggestion'];
type ProviderDiscovery = components['schemas']['ProviderDiscovery'];
type ProviderStatus = components['schemas']['ProviderStatus'];
type FollowedAccount = components['schemas']['FollowedAccount'];
type FollowList = components['schemas']['FollowList'];
function warningMessage(code: string) {
  const messages: Record<string, string> = {
    MODEL_NOT_CONFIGURED: '公开文章检索尚未配置，本次只查已收录的文章。',
    MODEL_QUOTA_OR_AUTH: '公开文章检索的授权或额度暂不可用，本次只查已收录的文章。',
    WERSS_RATE_LIMITED: wechatRateLimitMessage,
    WERSS_AUTH_REQUIRED: '公众号服务需要重新扫码授权，请联系管理员。',
    WERSS_UNAVAILABLE: '公众号服务暂时无法连接，请稍后重试。',
    FOLLOW_DESKTOP_SYNC_REQUIRED: '已到每日同步时间，正在等待绑定此账号的桌面助手提交公众号列表。',
    FOLLOW_TEMPORARILY_UNAVAILABLE: '上次检查未完成，服务恢复后会再次检查。',
  };
  return messages[code] ?? '部分来源本次未能完成检索，可稍后重试。';
}
function searchError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.code === 'WERSS_RATE_LIMITED') return wechatRateLimitMessage;
    if (error.code === 'WERSS_AUTH_REQUIRED') return '公众号服务需要重新扫码授权，请联系管理员。';
    if (error.code === 'WERSS_NOT_CONFIGURED') return '公众号查找服务尚未配置，请联系管理员。';
    if (error.code === 'WERSS_UNAVAILABLE') return '公众号服务暂时无法连接，请稍后重试。';
    if (error.code === 'FOLLOW_NOT_FOUND') return '匹配结果已失效，请重新查找。';
    if (error.code === 'VERIFICATION_REQUIRED') return '微信要求验证，请在微信中打开原文查看。';
    if (error.code === 'FOLLOW_ARTICLE_UNAVAILABLE') return '暂时无法读取并核验这篇原文。';
    if (error.code === 'FOLLOW_TARGET_INVALID') return '暂时无法确认这个发布账号，请重新查找。';
    if (error.code === 'MODEL_NOT_CONFIGURED') return '微信公开搜索尚未配置，请联系管理员。';
    if (error.code === 'MODEL_QUOTA_OR_AUTH') return '检索服务授权或额度暂不可用，请联系管理员。';
    if (error.code === 'WECHAT_SEARCH_CONFIGURATION') return '公众号来源配置有误，请联系管理员。';
  }
  return errorMessage(error);
}

export default function WechatSearch({ onFollowed, onDirtyChange, managementOpen = false }: { managementOpen?: boolean; onFollowed?: () => void; onDirtyChange?: (dirty: boolean) => void } = {}) {
  const heading = useId();
  const base = '/information-search';
  const cache = useQueryClient();
  const key = ['information-follows', 'personal-wechat'];
  const [name, setName] = useState('');
  const [confirmed, setConfirmed] = useState<string[]>([]);
  const articles = useQuery({queryKey: [...key,'articles'], queryFn: () => request<Article[]>(base+'/wechat-articles'), refetchInterval: 15000});
  const follows = useQuery({queryKey: [...key,'follows'], queryFn: () => request<FollowedAccount[]>(base+'/wechat-accounts'), refetchInterval: 15000});
  const provider = useQuery({queryKey: [...key, 'provider'], queryFn: () => request<ProviderStatus>(base+'/wechat-provider/status'), enabled: managementOpen});
  const suggested = useQuery({queryKey: [...key, 'suggestions'], queryFn: () => request<Suggestion[]>(base+'/wechat-suggestions'), enabled: managementOpen});
  const action = useMutation({
    mutationFn: ({url,method,body}: {url:string; method:string; body?:object}) =>
      request(base+url,{method,body:body && JSON.stringify(body)}),
    onSuccess: async (_, {url}) => {
      const confirmed = url === '/wechat-suggestions/confirm' || url === '/wechat-provider/confirm';
      const updates = [cache.invalidateQueries({queryKey: confirmed ? ['information-follows'] : key})];
      if (url.endsWith('/read')) {
        updates.push(cache.invalidateQueries({queryKey: ['information-messages', 'wechat-inbox']}));
      }
      if (confirmed) onFollowed?.();
      await Promise.all(updates);
    }
  });
  const lookup = useMutation({
    mutationFn: (term:string) => request<ProviderDiscovery>(base+'/wechat-provider/discover', {method:'POST',body:JSON.stringify({query:term})}),
    onSuccess: () => setConfirmed([])
  });
  const confirm = (candidate_id:string) => action.mutate({url:'/wechat-provider/confirm',method:'POST',body:{candidate_id}}, {onSuccess: () => setConfirmed(ids => [...ids, candidate_id])});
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
  const already = (id:string) => confirmed.includes(id) || accounts.some(f=>f.target===id);
  const tracking = useQuery({queryKey: ['information-follows','management'], queryFn: () => request<FollowList>(base+'/follows'), refetchInterval:60000});
  const update = useMutation({
    mutationFn: (action: {id: string; enabled?: boolean; recurring?: boolean}) => request(base + '/follows/' + action.id,
      action.enabled === undefined ? {method:'DELETE'} : {method:'PATCH', body: JSON.stringify({enabled: action.enabled, recurring: action.recurring})}),
    onSuccess: () => cache.invalidateQueries({queryKey:['information-follows']}),
  });
  useLayoutEffect(() => { onDirtyChange?.(!!name.trim()); }, [name, onDirtyChange]);
  return (
    <section className="wechat-search" aria-labelledby={heading}>
      <div className="digest-section-heading"><h2 id={heading}>{managementOpen ? '关注公众号' : '公众号动态'}</h2>{!managementOpen && <span>{articles.data?.length ?? 0} 篇文章</span>}</div>
      {!managementOpen && <p className="information-muted">每天北京时间12:00开始依次检查新文章，已推送过的文章不再重复提醒。首次获取的历史文章会收入下方列表，后续新文章进入消息。</p>}
      {(!managementOpen || provider.data?.configured === true) && accounts.map(f=>{
        const rows=articles.data?.filter(a=>a.target===f.target) ?? [];
        const state=tracking.data?.follows.find(row=>row.id===f.id);
        return <section className="digest-publisher" key={f.id} id={'wechat-follow-'+f.id} tabIndex={-1}><h3>{f.label} · {rows.filter(a=>!a.is_read).length} 篇未读</h3>
          {state && <div className="digest-follow-controls">
            <span>{followStatus(state).label}{state.error && <small className="digest-follow-error">{warningMessage(state.error)}{state.enabled && state.error === 'WERSS_RATE_LIMITED' && state.due !== null && <><br/>{followNextCheck(state.due)}</>}</small>}</span>
            <button className="button button--secondary" type="button" disabled={update.isPending} onClick={()=>update.mutate({id:f.id,enabled:!state.enabled})}>{state.enabled ? '暂停检查' : followStatus(state).action || '启用'}</button>
            {managementOpen && state.recurring_available && !state.recurring_enabled && <button
              className="button button--secondary" type="button" disabled={update.isPending}
              onClick={()=>update.mutate({id:f.id,enabled:true,recurring:true})}>启用持续更新</button>}
            <button className="button button--secondary" type="button" disabled={update.isPending} onClick={()=>update.mutate({id:f.id})}>解除关注</button>
          </div>}
          {!managementOpen && !rows.length && <p className="information-muted">尚无已收录文章。</p>}
          {!managementOpen && rows.map(a=><article key={a.id}><a href={a.url} target="_blank" rel="noreferrer" onClick={()=>read(a)}>{a.title}</a>
            <p>{a.excerpt}</p>{ratings(a)}<OpportunityImport title={a.title} url={a.url} excerpt={a.excerpt}/></article>)}</section>;
      })}
      {!managementOpen && !accounts.length && follows.isSuccess && <p className="digest-empty">暂无公众号动态，可在顶部「管理关注」添加公众号。</p>}
      {managementOpen && suggested.data?.map(suggestion => <article className="digest-tools" key={suggestion.target}>
        <h3>需要关注「{suggestion.label}」吗？</h3><p>{suggestion.reason}</p>
        <a href={suggestion.url} target="_blank" rel="noreferrer">{suggestion.title}</a>
        <div className="information-actions">
          <button type="button" disabled={action.isPending} onClick={()=>action.mutate({
            url:'/wechat-suggestions/confirm',method:'POST',body:{target:suggestion.target}
          })}>关注公众号</button>
          <button type="button" disabled={action.isPending} onClick={()=>action.mutate({
            url:'/wechat-suggestions?target='+encodeURIComponent(suggestion.target),method:'DELETE'
          })}>暂不关注</button>
        </div>
      </article>)}
      {managementOpen && provider.data?.configured === false && <FollowPanel discovery="" candidates={[]} initialOpen embedded wechatOnly />}
      {managementOpen && provider.data?.configured !== false && <div className="digest-tools"><h3>查找并关注公众号</h3>
      <form className="information-filters" onSubmit={e=>{e.preventDefault();if(name.trim()) lookup.mutate(name.trim());}}>
        <label>公众号名称、文章标题或文章链接<input type="search" placeholder="输入你想关注的公众号或一篇文章" value={name} maxLength={2000} onChange={e=>setName(e.target.value)}/></label>
        <button className="button button--primary" disabled={!name.trim()||lookup.isPending||!provider.data?.configured}>查找公众号</button></form>
      <p className="information-muted">输入公众号名称、文章标题或微信文章链接，查找发布账号后关注。</p>
      {lookup.data?.article_title_scope === 'provider_library' && <p className="information-muted" role="status">本次标题查找仅覆盖服务已收录的文章，公开文章检索暂不可用。</p>}
      {provider.isPending && <p role="status">正在读取公众号服务状态…</p>}
      {lookup.data?.warning && <p role="status" className="information-muted">{warningMessage(lookup.data.warning)}</p>}
      {lookup.isPending && <p role="status">正在查找匹配公众号…</p>}
      {(tracking.isError || update.isError || provider.isError) && <p role="alert">{searchError(tracking.error || update.error || provider.error)}</p>}
      {lookup.variables===name.trim() && lookup.data?.candidates.map(m=><article key={m.id}><h3>{m.label}</h3>
        {m.description && <p>{m.description}</p>}
        {m.article_url && <a href={m.article_url} target="_blank" rel="noreferrer">{m.article_title || '查看匹配文章'}</a>}
        <div className="information-actions"><button className="button button--primary" disabled={already(m.id)||action.isPending}
          onClick={()=>confirm(m.id)}>{already(m.id)?'已关注':'关注并接收更新'}</button></div></article>)}
      {lookup.isSuccess && lookup.variables===name.trim() && !lookup.data.candidates.length && <p role="status">暂未找到匹配公众号，可换用名称或文章链接重试。</p>}
      </div>}
      {(action.isError||lookup.isError||articles.isError||follows.isError||(managementOpen&&suggested.isError)) &&
        <p role="alert">{searchError(action.error||lookup.error||articles.error||follows.error||suggested.error)}</p>}
      {!managementOpen && otherArticles.length>0 && <details><summary>我读到的其他公众号文章</summary>
        {otherArticles.map(a=><article key={a.id}><a href={a.url} target="_blank" rel="noreferrer" onClick={()=>read(a)}>{a.title}</a>
          <p>{a.label}</p>{ratings(a)}<OpportunityImport title={a.title} url={a.url} excerpt={a.excerpt}/></article>)}</details>}
    </section>
  );
}
