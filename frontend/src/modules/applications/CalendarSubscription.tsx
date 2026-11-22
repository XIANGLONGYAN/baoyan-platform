import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { CalendarPlus } from 'lucide-react';
import { Dialog } from '../../shared/Dialog';
import { request } from '../../shared/http';
import type { components } from './api.generated';

type Subscription = components['schemas']['Subscription'];
type Options = components['schemas']['SubscriptionOptions'];
const endpoint = '/applications/calendar/subscription';
const queryKey = ['application-calendar-subscription'];

export default function CalendarSubscription() {
  const [open, setOpen] = useState(false);
  return <><button className="button button--primary" onClick={() => setOpen(true)}>
    <CalendarPlus size={17} aria-hidden="true"/>订阅到苹果日历
  </button>{open && <Dialog open title="订阅到苹果日历" onClose={() => setOpen(false)}><Settings /></Dialog>}</>;
}

function Settings() {
  const cache = useQueryClient();
  const current = useQuery({ queryKey, queryFn: () => request<Subscription | null>(endpoint) });
  const [edited, setEdited] = useState<Options | null>(null);
  const [copyStatus, setCopyStatus] = useState('');
  const options = edited ?? current.data ?? {include_tasks: false, include_marks: false};
  const change = useMutation({
    mutationFn: (action: 'save' | 'revoke') => action === 'revoke'
      ? request<null>(endpoint + '/revoke', {method: 'POST'})
      : request<Subscription>(endpoint, {method:'POST', body:JSON.stringify({
          include_tasks: options.include_tasks, include_marks: options.include_marks
        })}),
    onSuccess: (result) => { cache.setQueryData(queryKey, result || null); setEdited(null); setCopyStatus(''); },
  });
  if (current.isPending) return <p role="status">正在读取订阅设置…</p>;
  if (current.isError) return <p role="alert">读取失败。<button onClick={() => current.refetch()}>重试</button></p>;
  const url = current.data && new URL(current.data.path, window.location.origin).href;
  return <div className="calendar-sub-settings">
    <p>订阅所有未归档申请的截止、面试、跟进和 Offer 确认时间。改期后，苹果日历下次刷新时会更新。</p>
    <fieldset disabled={change.isPending}><legend>同时订阅</legend>
      <label><input type="checkbox" checked={!!options.include_tasks} onChange={e => setEdited({...options, include_tasks:e.target.checked})}/>有日期的待办</label>
      <label><input type="checkbox" checked={!!options.include_marks} onChange={e => setEdited({...options, include_marks:e.target.checked})}/>个人日历标记</label>
    </fieldset>
    <small>持有链接的人可以读取所选日程的标题和时间。你可以随时停用链接。</small>
    {(!url || edited) && <button className="button button--primary" disabled={change.isPending} onClick={() => change.mutate('save')}>{url ? '保存订阅范围' : '生成私人订阅链接'}</button>}
    {url && !edited && <><a className="button button--primary" href={url.replace(/^https?:/, 'webcal:')}>在苹果日历中打开</a>
      <label>私人订阅链接<input readOnly value={url} onFocus={e => e.target.select()}/></label>
      <div className="calendar-row-actions"><button className="text-link" onClick={async () => {
        try { await navigator.clipboard.writeText(url); setCopyStatus('已复制订阅链接'); }
        catch { setCopyStatus('请选择上方链接并复制'); }
      }}>复制链接</button><button className="text-link" disabled={change.isPending} onClick={() => {
        if (window.confirm('停用后，已添加此链接的日历将无法继续更新。确定停用？')) change.mutate('revoke');
      }}>停用链接</button></div></>}
    {copyStatus && <small role="status">{copyStatus}</small>}
    {change.isError && <p role="alert">设置未保存，请重试。</p>}
  </div>;
}
