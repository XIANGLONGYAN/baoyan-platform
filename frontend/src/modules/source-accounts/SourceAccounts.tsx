import { useState } from 'react';
import { Link } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Dialog } from '../../shared/Dialog';
import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';
import './source-accounts.css';

type Status = components['schemas']['IdentityStatus'];
type Authorization = components['schemas']['Authorization'];
type Provider = Status['provider'];
const names = { qq: 'QQ', wechat: '微信' };
const key = ['message-identities'];

export function SourceAccountConnections({ provider, inDialog = false }: {
  provider?: Provider;
  inDialog?: boolean;
}) {
  const cache = useQueryClient();
  const [open, setOpen] = useState(false);
  const accounts = useQuery({ queryKey: key, queryFn: ({ signal }) => request<Status[]>('/message-identities', { signal }),
    retry: false, refetchInterval: open ? 4000 : false });
  const begin = useMutation({
    mutationFn: (p: Provider) => request<Authorization>('/message-identities/' + p + '/start', { method: 'POST' }),
    onSuccess: () => setOpen(true),
  });
  const unlink = useMutation({
    mutationFn: (p: Provider) => request<void>('/message-identities/' + p, { method: 'DELETE' }),
    onSuccess: () => cache.invalidateQueries({ queryKey: key }),
  });
  const unavailable = accounts.error instanceof ApiError && accounts.error.status === 404;
  const active = open && !unavailable && (!provider || provider === begin.variables) ? begin.variables : undefined;
  const linked = accounts.data?.some(row => row.provider === active && row.linked);
  const title = active ? names[active] + '账号授权' : '';
  const authorization = active && begin.data && <>
    {linked ? <p role="status">已绑定，可以关闭此窗口。</p> : <>
      {begin.data.embedded_url && <>
        <p>使用微信扫码授权，完成后将在这里显示绑定结果。</p>
        <iframe className="source-authorization-frame" title="微信官方扫码授权" src={begin.data.embedded_url} />
      </>}
      <a className="button button--primary" href={begin.data.url} target="_blank" rel="noopener noreferrer">
        打开{names[active]}官方授权页
      </a>
      <p>请保留此工作台页面，授权后会更新绑定状态。</p>
    </>}
  </>;
  return <section className="source-account-connections" aria-label="平台身份连接">
    {accounts.isPending && <p role="status">正在读取账号状态…</p>}
    {unavailable && <p role="status">网站授权尚未启用。</p>}
    {accounts.isError && !unavailable && <button type="button" onClick={() => accounts.refetch()}>重试读取账号状态</button>}
    {!unavailable && accounts.data?.filter(row => !provider || row.provider === provider).map(row => <div className="source-account-status" key={row.provider}>
      <strong>{names[row.provider]}</strong><span>{row.linked ? '已绑定身份' : row.configured ? '未绑定' : '网站授权待配置'}</span>
      {row.linked ? <button type="button" className="button button--secondary" disabled={unlink.isPending} onClick={() => unlink.mutate(row.provider)}>解除{names[row.provider]}身份绑定</button>
        : row.configured && <button type="button" className="button button--secondary" disabled={begin.isPending || Boolean(active)} onClick={() => begin.mutate(row.provider)}>连接{names[row.provider]}</button>}
    </div>)}
    {(begin.isError || unlink.isError) && <p role="alert">账号连接操作未完成，请刷新状态后重试。</p>}
    {authorization && (inDialog ? <section className="source-authorization" aria-label={title}>
      {authorization}
      <button type="button" className="button button--secondary" onClick={() => setOpen(false)}>返回身份连接</button>
    </section> : <Dialog className="source-authorization" open onClose={() => setOpen(false)} title={title}>
      {authorization}
    </Dialog>)}
  </section>;
}

export default function SourceAccounts() {
  return <section id="source-accounts" className="information-page">
    <header className="information-header">
      <h1>账号连接</h1>
      <Link to="/research/messages">查看关注动态</Link>
    </header>
    <SourceAccountConnections />
  </section>;
}
