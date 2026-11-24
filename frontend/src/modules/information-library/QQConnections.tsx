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
const bindingKey = [...messageKey, 'qq-connections'];
const status = { unbound: '待绑定', active: '已绑定', paused: '已暂停', departed: '机器人已离群' };
const failure = {
  role_unavailable: '腾讯回调暂未提供发送者角色，需团队管理员核查平台权限。',
  administrator_required: '请由群主或群管理员使用 QQ 发送指令。',
  different_administrator: '请用完成绑定时的 QQ 管理员账号发送测试指令。',
};

type Rule = components['schemas']['QQRules'];
type Group = components['schemas']['QQGroup'];

function GroupRules({ group, refresh }: { group: Group; refresh: () => void }) {
  const [mode, setMode] = useState<Rule['mode']>(group.rules?.mode ?? 'default');
  const [includes, setIncludes] = useState(group.rules?.includes?.join('，') ?? '');
  const [excludes, setExcludes] = useState(group.rules?.excludes?.join('，') ?? '');
  const [targets, setTargets] = useState(group.rules?.targets?.join('，') ?? '');
  const words = (value: string) => [...new Set(value.split(/[,，、]/).map(term => term.trim()).filter(Boolean))];
  const save = useMutation({
    mutationFn: () => request<Connections>(endpoint + '/' + group.code + '/rules', {
      method: 'PUT', body: JSON.stringify({ mode, includes: words(includes), excludes: words(excludes), targets: words(targets) }),
    }),
    onSuccess: refresh,
  });
  return <details><summary>设置本群提醒规则</summary>
    <p>{group.rules ? '按本群规则生成个人提醒。' : '保存新规则后将使用这里的设置。已有关键词订阅可继续使用。'}</p>
    <form onSubmit={e => { e.preventDefault(); save.mutate(); }}>
      <label>匹配方式<select value={mode} onChange={e => setMode(e.target.value as Rule['mode'])}>
        <option value="default">报名、入营、复试、材料与截止调整等通知</option><option value="custom">自定义关注词（任一命中）</option>
      </select></label>
      {mode === 'custom' && <label>关注词<input required value={includes} onChange={e => setIncludes(e.target.value)} /></label>}
      <label>排除词<input value={excludes} onChange={e => setExcludes(e.target.value)} /></label>
      <label>优先提醒的学校和学院<input value={targets} onChange={e => setTargets(e.target.value)} /></label>
      <p>多项用逗号分隔，每项最多 80 字，每栏最多 20 项。</p>
      <button className="button button--secondary" disabled={save.isPending}>保存本群规则</button>
      {save.isError && <p role="alert">规则未保存，请检查词数和长度后重试。</p>}
      {save.isSuccess && <p role="status">本群规则已保存。</p>}
    </form>
  </details>;
}

export default function QQConnections() {
  const cache = useQueryClient();
  const [command, setCommand] = useState<(Challenge & { group: string }) | null>(null);
  const [adding, setAdding] = useState(false);
  const [number, setNumber] = useState('');
  const [selected, setSelected] = useState('');
  const requests = '/information-messages/qq/group-requests';
  const add = useMutation({
    mutationFn: (value: string) => request<Connections>(requests, { method: 'POST', body: JSON.stringify({ number: value }) }),
    onSuccess: (data, value) => {
      cache.setQueryData(bindingKey, data);
      setSelected(value);
      setAdding(false);
      setNumber('');
      requestAnimationFrame(() => document.getElementById('qq-request-' + value)?.focus());
    },
  });
  const handoff = useMutation({
    mutationFn: (value: string) => request<Challenge>(requests + '/' + value + '/challenge', { method: 'POST' }),
  });
  const removeRequest = useMutation({
    mutationFn: (value: string) => request<void>(requests + '/' + value, { method: 'DELETE' }),
    onSuccess: () => { handoff.reset(); void cache.invalidateQueries({ queryKey: bindingKey }); },
  });
  const connections = useQuery({
    queryKey: bindingKey,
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
    <button type="button" className="button button--secondary" aria-expanded={adding} onClick={() => setAdding(!adding)}>＋ 添加群聊</button>
    {adding && <form onSubmit={e => { e.preventDefault(); add.mutate(number.trim()); }}>
      <label>QQ群号<input inputMode="numeric" pattern="[1-9][0-9]{4,11}" required maxLength={12} value={number}
        onChange={e => setNumber(e.target.value)} /></label>
      <button className="button button--primary" disabled={add.isPending}>查找群聊</button>
      {add.isError && <p role="alert">群申请未保存，请核对群号并重试。</p>}
    </form>}
    {data.requests.map(item => {
      const group = data.groups.find(g => g.code === item.code);
      return <article key={item.number} id={'qq-request-' + item.number} tabIndex={-1}>
        <h3>{group?.label ?? '待核验群聊'} · {item.number}</h3>
        {item.failure && <p role="alert">{failure[item.failure]}</p>}
        {selected === item.number && <p role="status">已定位到该群申请。</p>}
        {group ? <a href={'#qq-group-' + group.code}>查看接入范围与绑定状态</a>
          : <p>待团队核验群号与平台群标识。请交给管理员接入，其他群继续提醒。</p>}
        {(!group || group.state === 'unbound') && <>
          <button type="button" className="text-link" disabled={handoff.isPending || !data.enabled}
            onClick={() => handoff.mutate(item.number)}>生成管理员一次性接入指令</button>
          {handoff.variables === item.number && handoff.data && <p>群号核验后，请群管理员在该群 @ 机器人发送
            <code>{handoff.data.command}</code>，10 分钟内有效。确认后启用该群的默认通知规则。</p>}
          <button type="button" className="text-link" disabled={removeRequest.isPending}
            onClick={() => removeRequest.mutate(item.number)}>撤回申请</button>
        </>}
      </article>;
    })}
    {(handoff.isError || removeRequest.isError) && <p role="alert">操作未完成，请刷新后重试。</p>}
    {data.card_url && <div>
      <QRCodeSVG value={data.card_url} size={188} marginSize={4} level="M"
        role="img" title="团队机器人资料卡二维码" style={{ display: 'block', maxWidth: '100%', height: 'auto' }} />
      <a href={data.card_url} target="_blank" rel="noopener noreferrer">打开团队机器人资料卡</a>
    </div>}
    {!data.enabled && <p>团队机器人接入待配置，当前可查看已有连接状态。</p>}
    {!data.groups.length && <p>目前没有开放的试点群。</p>}
    {data.groups.map(group => <article key={group.code} id={'qq-group-' + group.code}>
      <h3>{group.label} · {status[group.state]}</h3>
      <p>{group.full_state === 'verified' && group.monitoring && data.enabled ? '普通群消息监听中（已收到平台事件）'
        : group.full_state === 'awaiting_event' ? '已配置普通消息接收，等待真实未 @ 消息验证'
        : group.full_state === 'mentions_only' ? '接收范围：仅 @ 机器人' : '普通消息通道已验证，个人提醒已暂停'}</p>
      {(group.state === 'active' || group.state === 'paused') && <GroupRules key={JSON.stringify(group.rules)} group={group} refresh={invalidate} />}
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
