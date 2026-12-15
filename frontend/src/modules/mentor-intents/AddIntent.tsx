import { Star } from 'lucide-react';
import { useRef } from 'react';
import { Link } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as api from './api';

export function AddIntent({ discoveryId, index, originalIndices = [index] }: { discoveryId: string; index: number; originalIndices?: number[] }) {
  const request = useRef(crypto.randomUUID());
  const cache = useQueryClient();
  const records = useQuery({ queryKey: ['mentor-intents', 'favorites'], queryFn: () => api.list(new URLSearchParams({ state: 'all', limit: '1000' })) });
  const item = records.data?.items.find(row => (row.discovery_id === discoveryId && row.candidate_index != null && originalIndices.includes(row.candidate_index)) || row.matches?.some(m => m.discovery_id === discoveryId && originalIndices.includes(m.candidate_index)));
  const active = !!item && !item.preferences.archived;
  const add = useMutation({ mutationFn: () => item
    ? api.edit(item.id, { request_id: crypto.randomUUID(), expected_revision: item.revision, preferences: { ...item.preferences, archived: active } })
    : api.create({ request_id: request.current, discovery_id: discoveryId, candidate_index: originalIndices[0] }),
    retry: false, onSuccess: result => { request.current = crypto.randomUUID(); cache.setQueryData(['mentor-intent', result.id], result); void cache.invalidateQueries({ queryKey: ['outreach-intents'] }); void cache.invalidateQueries({ queryKey: ['mentor-intents'] }); void cache.invalidateQueries({ queryKey: ['mentor-intents-compare'] }); } });
  return <div className="intent-add"><button className="button button--secondary" type="button" aria-pressed={active} disabled={!records.data || records.isFetching || add.isPending} onClick={() => add.mutate()}><Star size={16} aria-hidden="true" fill={active ? 'currentColor' : 'none'} />{add.isPending ? '正在保存…' : active ? '取消收藏' : '收藏'}</button>{active && <Link className="text-link" to={`/mentor-intents?id=${item.id}`}>查看意向导师</Link>}{records.isError && <button type="button" onClick={() => records.refetch()}>重试读取收藏</button>}{add.isError && <p role="alert">{api.message(add.error)}</p>}</div>;
}
