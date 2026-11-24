import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { QRCodeSVG } from 'qrcode.react';
import { request } from '../../shared/http';
import { formatDate } from '../../shared/format';
import type { components } from '../information-messages/api.generated';

type Connections = components['schemas']['QQConnections'];
type Challenge = components['schemas']['QQChallenge'];
type Action = components['schemas']['QQState']['state'];
type Kind = components['schemas']['QQChallengeRequest']['kind'];

const endpoint = '/information-messages/qq/connections';
const messageKey = ['information-messages'];
export const qqConnectionsKey = [...messageKey, 'qq-connections'];
const status = { unbound: '待绑定', active: '已绑定', paused: '已暂停', departed: '机器人已离群' };
const failure = {
  role_unavailable: '腾讯回调暂未提供发送者角色，需团队管理员核查平台权限。',
  administrator_required: '请由群主或群管理员使用 QQ 发送指令。',
  different_administrator: '请用完成绑定时的 QQ 管理员账号发送测试指令。',
};

export default function QQConnections() {
  const cache = useQueryClient();
  const [command, setCommand] = useState<(Challenge & { group: string }) | null>(null);
  const connections = useQuery({
    queryKey: qqConnectionsKey,
    queryFn: ({ signal }) => request<Connections>(endpoint, { signal }),
    refetchInterval: current => current.state.data?.groups.some(group => group.pending) ? 3000 : 15000,
  });
  const groupStates = connections.data?.groups.map(group => `${group.code}:${group.state}`).join();
  useEffect(() => {
    if (groupStates === undefined) return;
    void cache.invalidateQueries({ queryKey: [...messageKey, 'sources'] });
    void cache.invalidateQueries({ queryKey: [...messageKey, 'alerts'] });
    void cache.invalidateQueries({ queryKey: [...messageKey, 'alert'] });
  }, [cache, groupStates]);
  const invalidate = () => { void cache.invalidateQueries({ queryKey: messageKey }); };
  const start = useMutation({
    mutationFn: ({ group, kind }: { group: string; kind: Kind }) =>
      request<Challenge>(endpoint + '/' + group + '/challenge', { method: 'POST', body: JSON.stringify({ kind }) }),
    onSuccess: (issued, args) => {
      setCommand({ ...issued, group: args.group });
      invalidate();
    },
  });
  const setState = useMutation({
    mutationFn: ({ group, state }: { group: string; state: Action }) =>
      request<Connections>(endpoint + '/' + group, { method: 'PUT', body: JSON.stringify({ state }) }),
    onSuccess: () => {
      setCommand(null);
      invalidate();
    },
  });

  if (connections.isPending) return <p role="status">正在读取 QQ 连接…</p>;
  if (connections.isError) return <p role="alert">QQ 连接设置暂不可用。</p>;
  const data = connections.data;
  return <section className="information-summary" aria-label="QQ 团队机器人绑定">
    <h2>QQ 群连接</h2>
    <p>团队机器人可接入下列试点群。由群主或群管理员添加机器人，再在对应群中 @ 机器人发送绑定指令。</p>
    {data.card_url && <div>
      <QRCodeSVG value={data.card_url} size={188} marginSize={4} level="M"
        role="img" title="团队机器人资料卡二维码" style={{ display: 'block', maxWidth: '100%', height: 'auto' }} />
      <a href={data.card_url} target="_blank" rel="noopener noreferrer">打开团队机器人资料卡</a>
    </div>}
    {!data.enabled && <p>团队机器人接入待配置，当前可查看已有连接状态。</p>}
    {!data.groups.length && <p>目前没有开放的试点群。</p>}
    {data.groups.map(group => <article key={group.code}>
      <h3>{group.label} · {status[group.state]}</h3>
      {group.last_test_at !== null && <p>最近测试收件于 {formatDate(new Date(group.last_test_at * 1000).toISOString())}</p>}
      {group.pending?.failure && <p role="alert">{failure[group.pending.failure]}</p>}
      {command?.group === group.code && (group.pending || start.isPending || connections.isFetching) &&
        <p>请在该群 @ 团队机器人后粘贴 <code>{command.command}</code>。有效至 {formatDate(new Date(command.expires_at * 1000).toISOString())}。</p>}
      {group.pending && command?.group !== group.code && <p>有一个指令待核验。可重新生成指令后再试。</p>}
      {group.state === 'departed' && <p>请由群管理员重新添加机器人，平台收到入群事件后可重新绑定。</p>}
      <div className="information-actions">
        {group.state === 'unbound' && <button className="button button--secondary" disabled={!data.enabled || start.isPending}
          type="button" onClick={() => start.mutate({ group: group.code, kind: 'bind' })}>生成绑定指令</button>}
        {group.state === 'active' && <>
          <button className="button button--secondary" disabled={!data.enabled || start.isPending} type="button"
            onClick={() => start.mutate({ group: group.code, kind: 'test' })}>测试连接</button>
          <button className="button button--secondary" disabled={setState.isPending} type="button"
            onClick={() => setState.mutate({ group: group.code, state: 'paused' })}>暂停</button>
        </>}
        {group.state === 'paused' && <button className="button button--secondary" disabled={setState.isPending}
          type="button" onClick={() => setState.mutate({ group: group.code, state: 'active' })}>恢复</button>}
        {(group.state === 'active' || group.state === 'paused') && <button className="button button--secondary"
          disabled={setState.isPending} type="button" onClick={() => setState.mutate({ group: group.code, state: 'unbound' })}>
          解绑
        </button>}
      </div>
    </article>)}
    {(start.isError || setState.isError) && <p role="alert">该操作暂未完成，请刷新状态后重试。</p>}
    <p>连接生效后可添加关键词订阅。暂停期间隐藏相关消息，解绑会取消订阅。</p>
  </section>;
}
