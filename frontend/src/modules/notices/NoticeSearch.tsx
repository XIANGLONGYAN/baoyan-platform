import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Search } from 'lucide-react';
import { errorMessage, request } from '../../shared/http';
import type { components } from '../information-search/api.generated';


type Result = components['schemas']['SearchResponse'];
type Source = components['schemas']['Source'];
type Query = components['schemas']['InformationQuery'];

export default function NoticeSearch({ initial, onSave, saving, canSave }: {
  initial: string;
  onSave: (source: Source) => void;
  saving: boolean;
  canSave: boolean;
}) {
  const [query, setQuery] = useState(initial.slice(0, 120));
  const search = useMutation({
    mutationFn: (text: string) => request<Result>('/information-search/search', {
      method: 'POST',
      body: JSON.stringify({ query: text, sources: ['official'], official_notices_only: true } satisfies Query),
    }),
    retry: false,
  });
  const blocks = search.data?.blocks ?? [];
  const unavailable = blocks.some(block => block.blocked_sources.includes('official') || block.status === 'source_blocked');
  const sources = blocks.flatMap(block => block.sources);
  return <section className="notice-search" aria-labelledby="notice-search-heading">
    <h2 id="notice-search-heading">搜索官方公告</h2>
    <form role="search" onSubmit={event => {
      event.preventDefault();
      if (query.trim() && !search.isPending) search.mutate(query.trim());
    }}>
      <label>学校、学院或公告关键词<input type="search" name="notice-search" maxLength={120}
        placeholder="例如：天津大学软件学院夏令营" value={query} onChange={event => setQuery(event.target.value)} /></label>
      <button className="button button--primary" disabled={!query.trim() || search.isPending}>
        <Search size={16} aria-hidden="true" />搜索公告
      </button>
    </form>
    {search.isPending && <p role="status">正在查找并读取官网公告…</p>}
    {search.isError && <p role="alert">{errorMessage(search.error)}</p>}
    {search.data && <div aria-label="本次搜索结果">
      <h3>“{search.variables}”的搜索结果</h3>
      {unavailable && <p role="status">官网来源暂不可用，请稍后再试。</p>}
      {!unavailable && !sources.length && <p role="status">没有找到匹配的官方公告，可换一个学校、学院或关键词。</p>}
      <ul className="notice-record-list">{sources.map(source => <NoticeResult key={source.url} source={source} canSave={canSave} saving={saving} onSave={onSave} />)}</ul>
    </div>}
  </section>;
}

export function NoticeResult({ source, canSave, saving, onSave }: {
  source: Source;
  canSave: boolean;
  saving: boolean;
  onSave: (source: Source) => void;
}) {
  const admissions = /推免|推荐免试|夏令营|招生|招收.*研究生|免试.*研究生/.test(source.title);
  return <li>
        <a href={source.url} target="_blank" rel="noopener noreferrer">{source.title}</a>
        <p>{source.excerpt}</p>
        {canSave && admissions && <button type="button" className="text-link" disabled={saving} onClick={() => onSave(source)}>提取并保存通知</button>}
        {!admissions && <small>可查看官网原文；通知库仅支持提取招生类公告。</small>}
      </li>;
}
