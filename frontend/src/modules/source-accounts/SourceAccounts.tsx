import { useState } from 'react';
import { Link } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Dialog } from '../../shared/Dialog';
import { request } from '../../shared/http';
import type { components } from './api.generated';

type Status = components['schemas']['IdentityStatus'];
type Authorization = components['schemas']['Authorization'];
const names = { qq: 'QQ', wechat: '微信' };
const key = ['message-identities'];

export default function SourceAccounts() {
  const cache = useQueryClient();
  const [open, setOpen] = useState(false);
  const accounts = useQuery({ queryKey: key, queryFn: ({ signal }) => request<Status[]>('/message-identities', { signal }),
    retry: false, refetchInterval: open ? 4000 : false });
  const begin = useMutation({
    mutationFn: (p: Status['provider']) => request<Authorization>('/message-identities/' + p + '/start', { method: 'POST' }),
    onSuccess: () => setOpen(true),
  });
  const unlink = useMutation({
    mutationFn: (p: Status['provider']) => request<void>('/message-identities/' + p, { method: 'DELETE' }),
    onSuccess: () => cache.invalidateQueries({ queryKey: key }),
  });
  const linked = accounts.data?.some(row => row.provider === begin.variables && row.linked);
  return <section id="source-accounts" className="information-summary" aria-label="账号连接">
    <h1>账号连接</h1>
    <p>扫码确认你的平台身份。QQ群和公众号的订阅状态可到<Link to="/research/messages">关注动态</Link>查看。</p>
    {accounts.isPending && <p role="status">正在读取账号状态…</p>}
    {accounts.isError && <button type="button" onClick={() => accounts.refetch()}>重试读取账号状态</button>}
    {accounts.data?.map(row => <div className="information-actions" key={row.provider}>
      <strong>{names[row.provider]}</strong><span>{row.linked ? '已绑定身份' : row.configured ? '未绑定' : '网站扫码授权待配置'}</span>
      {row.linked ? <button type="button" disabled={unlink.isPending} onClick={() => unlink.mutate(row.provider)}>解除{names[row.provider]}身份绑定</button>
        : row.configured && <button type="button" disabled={begin.isPending} onClick={() => begin.mutate(row.provider)}>{names[row.provider]}扫码授权</button>}
    </div>)}
    <p>小红书使用工作台采集账号，知乎公开搜索使用工作台开发者凭据。可在<Link to="/research/unified">跨来源检索</Link>查看每次查询的来源状态。</p>
    {(begin.isError || unlink.isError) && <p role="alert">账号连接操作未完成，请刷新状态后重试。</p>}
    {open && begin.data && begin.variables && <Dialog open onClose={() => setOpen(false)} title={names[begin.variables] + '账号授权'}>
      {linked ? <p role="status">已绑定，可以关闭此窗口。</p> : <>
        <p>在官方授权页确认账号后返回工作台。授权入口十分钟内有效。</p>
        <a className="button button--primary" href={begin.data.url} target="_blank" rel="noopener noreferrer">打开{names[begin.variables]}官方扫码窗口</a>
      </>}
    </Dialog>}
  </section>;
}
