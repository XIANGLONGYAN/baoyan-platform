import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import * as api from './api';
import '../mentor-library/library.css';
export default function FavoritesPage() {
  const cache = useQueryClient();
  const data = useQuery({ queryKey: ['mentor-intents', 'all'], queryFn: () => api.list(new URLSearchParams({state: 'all', limit: '1000'})) });
  const remove = useMutation({ mutationFn: (row: api.Intent) => api.edit(row.id, { request_id: crypto.randomUUID(), expected_revision: row.revision, preferences: {...row.preferences, archived: true} }), onSettled: () => { void cache.invalidateQueries({queryKey: ['mentor-intents']}); } });
  const items = data.data?.items.filter(row => !row.preferences.archived) || [];
  return <div className="ml-page"><h1>意向导师</h1>{data.isPending ? <p role="status">正在读取收藏…</p> : data.isError ? <p role="alert">{api.message(data.error)}<button onClick={() => data.refetch()}>重试</button></p> : !items.length ? <p>还没有收藏导师。前往<Link to="/mentor-library">发现导师</Link>或<Link to="/mentor-library/matching">匹配比较</Link>收藏。</p> : <div className="ml-grid">{items.map(row => <article className="ml-card" key={row.id}><h2>{row.target.name}</h2><p>{row.target.school} · {row.target.department}</p><p>{row.target.fit_reason || '研究方向暂无记录'}</p>{row.library_id && <Link to={`/mentor-library/mentors/${encodeURIComponent(row.library_id)}?dataset_version=${encodeURIComponent(row.dataset_version || '')}`}>查看档案</Link>}{row.discovery_id && <Link to={`/mentor-library/matching?job=${row.discovery_id}`}>查看推荐依据</Link>}<button type="button" className="button button--secondary" disabled={remove.isPending} onClick={() => remove.mutate(row)}>取消收藏</button></article>)}</div>}{remove.isError && <p role="alert">{api.message(remove.error)}</p>}</div>;
}
