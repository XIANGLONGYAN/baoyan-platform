import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as api from './api';

export function Favorite({ libraryId, version, discoveryId, index }: { libraryId?: string; version?: string; discoveryId?: string; index?: number }) {
  const cache = useQueryClient();
  const saved = useQuery({ queryKey: ['mentor-intents', 'all'], queryFn: () => api.list(new URLSearchParams({ state: 'all', limit: '1000' })) });
  const item = saved.data?.items.find(row => libraryId ? row.library_id === libraryId : row.discovery_id === discoveryId && row.candidate_index === index);
  const selected = !!item && !item.preferences.archived;
  const toggle = useMutation({ mutationFn: () => item
    ? api.edit(item.id, { request_id: crypto.randomUUID(), expected_revision: item.revision, preferences: { ...item.preferences, archived: selected } })
    : api.create({ request_id: crypto.randomUUID(), ...(libraryId ? { library_id: libraryId, dataset_version: version } : { discovery_id: discoveryId, candidate_index: index }) }),
    onSuccess: () => { void cache.invalidateQueries({ queryKey: ['mentor-intents'] }); },
    onError: () => { void cache.invalidateQueries({ queryKey: ['mentor-intents'] }); }, retry: false });
  return <div><button className="button button--secondary" type="button" aria-pressed={selected} disabled={saved.isPending || saved.isError || toggle.isPending} onClick={() => toggle.mutate()}>{toggle.isPending ? '正在保存…' : selected ? '取消收藏' : '收藏导师'}</button>{(saved.isError || toggle.isError) && <p role="alert">{api.message(saved.error || toggle.error)}<button type="button" onClick={() => saved.refetch()}>重新读取</button></p>}</div>;
}
