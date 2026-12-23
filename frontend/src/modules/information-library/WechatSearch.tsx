import { useId, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { ApiError, errorMessage, request } from '../../shared/http';
import type { paths } from '../information-messages/api.generated';

type Search = paths['/web-api/information-messages/wechat/search']['post'];
type Results = Search['responses'][200]['content']['application/json'];

function searchError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.code === 'VERIFICATION_REQUIRED') return '工作台暂未读到原文，可直接打开原文查看。';
    if (error.code === 'MODEL_NOT_CONFIGURED') return '微信公开搜索尚未配置，请联系管理员。';
    if (error.code === 'MODEL_QUOTA_OR_AUTH') return '检索服务授权或额度暂不可用，请联系管理员。';
    if (error.code === 'WECHAT_SEARCH_CONFIGURATION') return '公众号来源配置有误，请联系管理员。';
  }
  return errorMessage(error);
}

export default function WechatSearch() {
  const heading = useId();
  const [query, setQuery] = useState('');
  const search = useMutation({
    mutationFn: (term: string) => request<Results>('/information-messages/wechat/search', {
      method: 'POST', body: JSON.stringify({ query: term }),
    }),
  });
  const items = search.data?.items ?? [];
  const attempted = search.variables?.trim() ?? '';
  const directUrl = /^https:\/\/mp\.weixin\.qq\.com\//i.test(attempted) ? attempted : null;
  return (
    <section className="wechat-search" aria-labelledby={heading}>
      <div className="digest-section-heading">
        <h2 id={heading}>查找公众号</h2>
        <span>按名称、文章标题或原文链接查找</span>
      </div>
      <form className="information-filters" onSubmit={event => {
        event.preventDefault();
        if (query.trim() && !search.isPending) search.mutate(query.trim());
      }}>
        <label>公众号名称、文章标题或微信原文链接
          <input type="search" value={query} maxLength={2000}
            placeholder="例如：分子+研究院，或粘贴微信原文链接"
            onChange={event => setQuery(event.target.value)} />
        </label>
        <button className="button button--primary" disabled={!query.trim() || search.isPending}>
          {search.isPending ? '正在查找…' : '查找'}
        </button>
      </form>
      {search.isPending && <p role="status">正在查找…</p>}
      {search.isError && <p role="alert">{searchError(search.error)}
        {directUrl && <> <a href={directUrl} target="_blank" rel="noreferrer">打开微信原文</a></>}
      </p>}
      {search.data && <>
        <p role="status">“{search.variables}”找到 {items.length} 篇相关文章。</p>
        {items.length === 0 && <p>暂未找到相关文章。可以换用公众号完整名称、文章标题，或直接粘贴微信原文链接。</p>}
        {items.map(item => <article className="wechat-result" key={item.url}>
          <h3><a href={item.url} target="_blank" rel="noreferrer">{item.title || '打开微信原文'}</a></h3>
          <p>微信公众号{item.publisher ? ' · ' + item.publisher : ''}{item.read_status === 'readable' ? ' · 已读取原文' : ' · 可打开原文查看'}</p>
          {item.excerpt && <p>{item.excerpt}</p>}
          <a href={item.url} target="_blank" rel="noreferrer">打开原文</a>
        </article>)}
      </>}
    </section>
  );
}
