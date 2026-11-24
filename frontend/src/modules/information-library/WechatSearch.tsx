import { LinkBookmark } from './Organization';
import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { ApiError, errorMessage, request } from '../../shared/http';
import type { paths } from '../information-messages/api.generated';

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
    if (error.code === 'MODEL_NOT_CONFIGURED') return '微信公开搜索尚未配置，请联系管理员。';
    if (error.code === 'MODEL_QUOTA_OR_AUTH') return '检索服务授权或额度暂不可用，请联系管理员。';
    if (error.code === 'WECHAT_SEARCH_CONFIGURATION') return '公众号来源配置有误，请联系管理员。';
  }
  return errorMessage(error);
}

export default function WechatSearch() {
  const [query, setQuery] = useState('');
  const [bucket, setBucket] = useState<Bucket>('university');
  const search = useMutation({
    mutationFn: (term: string) => request<Results>('/information-messages/wechat/search', {
      method: 'POST', body: JSON.stringify({ query: term }),
    }),
    onSuccess: result => {
      const first = (Object.keys(groups) as Bucket[]).find(group =>
        result.items.some(item => item.bucket === group));
      if (first) setBucket(first);
    },
  });
  const items = search.data?.items ?? [];
  const visible = items.filter(item => item.bucket === bucket);
  return (
    <section className="wechat-search" aria-labelledby="wechat-search-title">
      <h2 id="wechat-search-title">搜微信公众号</h2>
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
            <LinkBookmark url={item.url} title={item.title} excerpt={item.excerpt ?? undefined}/>
            {item.excerpt && <p>{item.excerpt}</p>}
            {item.evidence_url && <a href={item.evidence_url} target="_blank" rel="noreferrer">查看来源核验依据</a>}
          </article>)}
        </>}
      </>}
    </section>
  );
}
