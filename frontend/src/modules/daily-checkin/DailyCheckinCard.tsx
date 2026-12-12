import { useEffect } from 'react';
import { BadgeCheck, Sparkles } from 'lucide-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '../accounts/AuthProvider';
import * as api from './api';
import { Skeleton } from '../../shared/Skeleton';
import './daily-checkin.css';

const issueDate = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'short', timeZone: 'Asia/Shanghai' });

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
    <header><h2 id="checkin-title">每日打卡</h2>{data && <time className="checkin-date" dateTime={data.date}>{issueDate.format(new Date(data.date))}</time>}</header>
    <div aria-live="polite">
      {state.isPending ? <div className="checkin-skeleton" role="status"><span className="sr-only">正在读取今日打卡…</span><Skeleton /><Skeleton /><Skeleton /></div> : state.isError ?
        <><p role="alert">暂时无法读取打卡状态。</p><button onClick={() => void state.refetch()}>重新尝试</button></> :
        data?.card ? <div className="checkin-reveal" key={data.date}>
          <div className={`checkin-fortune ${data.card.fortune.includes('凶') ? 'checkin-quiet' : ''}`}>
          <span className="checkin-stamp"><BadgeCheck size={15} aria-hidden="true" /> 今日已打卡</span>
          <h3><span className="sr-only">今日运势：</span>{data.card.fortune}</h3>
          <p>{data.card.message}</p></div>
          <div className="checkin-advice">{(['good', 'bad'] as const).map(direction => <ul key={direction} className={`checkin-${direction}`}>
            {data.card![direction].map(item => <li key={item.id}><strong>{direction === 'good' ? '宜' : '忌'} · {item.title}</strong><p>{item.reason}</p></li>)}
          </ul>)}</div>
        </div> : <div className="checkin-empty">
          <div className="checkin-cover"><span className="checkin-seal" aria-hidden="true"><b>签</b></span>
            <div><h3>今日小签</h3><p>打卡后揭晓今日宜忌</p></div></div>
          <button className="button button--primary" type="button" disabled={draw.isPending || state.isFetching} onClick={() => draw.mutate()}>
            <Sparkles size={16} aria-hidden="true" />{draw.isPending ? '正在揭晓…' : '打卡抽签'}</button>
        </div>}
      {draw.isError && <p role="alert">打卡暂未完成，请重新尝试。当天结果会保留。</p>}
      {data && <div className="checkin-stats"><span>连续打卡 <b>{data.streak_days}</b> 天</span><span>累计 <b>{data.total_days}</b> 天</span></div>}
    </div>
  </section>;
}
