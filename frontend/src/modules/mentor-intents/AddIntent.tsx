import { useRef } from 'react';
import { Link } from 'react-router';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import * as api from './api';

export function AddIntent({ discoveryId, index }: { discoveryId: string; index: number }) {
  const request = useRef(crypto.randomUUID());
  const cache = useQueryClient();
  const add = useMutation({ mutationFn: () => api.create({ request_id: request.current, discovery_id: discoveryId, candidate_index: index }),
    retry: false, onSuccess: () => { void cache.invalidateQueries({ queryKey: ['mentor-intents'] }); } });
  return <div className="intent-add">{add.isSuccess ? <Link className="button button--secondary" to={`/mentor-intents?id=${add.data.id}`}>查看已保存的意向{add.data.preferences.archived ? '（已归档）' : ''}</Link> : <button className="button button--secondary" type="button" disabled={add.isPending} onClick={() => add.mutate()}>{add.isPending ? '正在保存…' : '加入意向导师'}</button>}{add.isError && <p role="alert">{api.message(add.error)} <button type="button" className="text-link" onClick={() => add.mutate()}>重试</button></p>}</div>;
}
