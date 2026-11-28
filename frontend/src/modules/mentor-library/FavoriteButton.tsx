import { useRef } from 'react';
import { Star } from 'lucide-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as intents from '../mentor-intents/api';

export default function FavoriteButton({ id, version, name }: { id: string; version: string; name: string }) {
  const cache = useQueryClient();
  const records = useQuery({ queryKey: ['mentor-intents', 'favorites'], queryFn: () => intents.list(new URLSearchParams({ state: 'all', limit: '1000' })) });
  const item = records.data?.items.find(i => i.library_id === id);
  const active = !!item && !item.preferences.archived;
  const pending = useRef<{ operation: string; id: string } | null>(null);
  const update = useMutation({ mutationFn: async () => {
    const operation = active ? `remove:${item.id}:${item.revision}` : 'save';
    if (pending.current?.operation !== operation) pending.current = { operation, id: crypto.randomUUID() };
    return active ? intents.edit(item.id, { request_id: pending.current.id, expected_revision: item.revision, preferences: { ...item.preferences, archived: true } })
      : intents.create({ request_id: pending.current.id, library_id: id, dataset_version: version });
  }, retry: false, onSuccess: async item => {
    pending.current = null;
    cache.setQueryData(['mentor-intent', item.id], item);
    await cache.invalidateQueries({ queryKey: ['mentor-intents'] });
  } });
  return <span><button type="button" className="button button--secondary" aria-label={`${active ? '取消收藏' : '收藏'}${name}`} aria-pressed={active}
    disabled={!records.data || update.isPending || records.isFetching} onClick={() => update.mutate()}>
    <Star size={16} fill={active ? 'currentColor' : 'none'} aria-hidden="true" />{update.isPending ? '正在保存…' : active ? '已收藏' : '收藏'}</button>
    {records.isError && <button type="button" onClick={() => void records.refetch()}>重试读取收藏</button>}
    {update.isError && <span role="alert">{intents.message(update.error)}</span>}</span>;
}
