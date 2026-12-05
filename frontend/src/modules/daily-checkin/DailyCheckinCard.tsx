import { useEffect } from 'react';
import { BadgeCheck, Sparkles, Sun, Clover, Flame } from 'lucide-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '../accounts/AuthProvider';
import * as api from './api';
import { Skeleton } from '../../shared/Skeleton';
import './daily-checkin.css';

export default function DailyCheckinCard() {
  const { user } = useAuth();
  const cache = useQueryClient();
  const key = ['daily-checkin', user?.id];
  const state = useQuery({ queryKey: key, queryFn: ({ signal }) => api.today(signal),
    enabled: !!user, retry: false, refetchOnWindowFocus: 'always', refetchInterval: 60000 });
  const draw = useMutation({ mutationFn: api.checkin, onSuccess: data => cache.setQueryData(key, data) });
  useEffect(() => {
    if (!state.data) return;
    const timer = setTimeout(() => void state.refetch(), Math.max(1000,
      Date.parse(state.data.next_reset_at) - Date.now() + 100));
    return () => clearTimeout(timer);
  }, [state.data, state.refetch]);
  const data = state.data;
  return <section className="daily-checkin" aria-labelledby="checkin-title" aria-busy={draw.isPending}>
    <header><h2 id="checkin-title"><Clover size={18} aria-hidden="true" />每日打卡</h2><span className="checkin-tag">一日一签</span></header>
    <div className="checkin-date"><span>TODAY’S LITTLE LUCK</span><time>{data?.date}</time></div>
    <div aria-live="polite">
      {state.isPending ? <div className="checkin-skeleton" role="status"><span className="sr-only">正在读取今日打卡…</span><Skeleton /><Skeleton /><Skeleton /></div> : state.isError ?
        <><p role="alert">暂时无法读取打卡状态。</p><button onClick={() => void state.refetch()}>重新尝试</button></> :
        data?.card ? <div className="checkin-reveal" key={data.date}>
          <div className={`checkin-fortune ${data.card.fortune.includes('凶') ? 'checkin-quiet' : ''}`}>
          <span className="checkin-stamp"><BadgeCheck size={13} aria-hidden="true" /> 今日已打卡</span>
          <h3><span className="sr-only">今日运势：</span>{data.card.fortune}</h3>
          <p>{data.card.message}</p></div>
          <div className="checkin-advice">{(['good', 'bad'] as const).map(direction => <ul key={direction} className={`checkin-${direction}`}>
            {data.card![direction].map(item => <li key={item.id}><strong>{direction === 'good' ? '宜' : '忌'} · {item.title}</strong><p>{item.reason}</p></li>)}
          </ul>)}</div>
        </div> : <div className="checkin-empty"><div className="checkin-sun" aria-hidden="true"><Sun size={76} strokeWidth={1.4} /></div><h3>今天，也会有小幸运</h3><p>给准备中的自己，加一点甜。</p><button className="checkin-button" disabled={draw.isPending || state.isFetching} onClick={() => draw.mutate()}><Sparkles size={16} aria-hidden="true" />{draw.isPending ? '正在揭晓…' : '打卡抽签'}</button><small>每天一次 · 属于你的今日签</small></div>}
      {draw.isError && <p role="alert">打卡暂未完成，请重新尝试。当天结果会保留。</p>}
      {data && <div className="checkin-stats"><span><Flame size={16} aria-hidden="true" />连续打卡 <b>{data.streak_days}</b> 天</span><span>累计 <b>{data.total_days}</b> 天</span></div>}
    </div>
    <footer><Clover size={14} aria-hidden="true" />趣味运势，安排照常。</footer>
  </section>;
}
