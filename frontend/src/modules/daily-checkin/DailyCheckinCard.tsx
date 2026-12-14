import { useEffect } from 'react';
import { ArrowUpRight, Check, Sparkles } from 'lucide-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '../accounts/AuthProvider';
import * as api from './api';
import qinglan from '../../assets/brand/qinglan.svg';
import { Skeleton } from '../../shared/Skeleton';
import './daily-checkin.css';

const calendarMonth = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'long', timeZone: 'Asia/Shanghai' });
const calendarWeekday = new Intl.DateTimeFormat('zh-CN', { weekday: 'long', timeZone: 'Asia/Shanghai' });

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
  const issue = data && new Date(data.date);
  const stamps = data?.streak_days ? (data.streak_days - 1) % 7 + 1 : 0;
  return <section className="daily-checkin" aria-labelledby="checkin-title" aria-busy={draw.isPending}>
    <header><h2 id="checkin-title">每日打卡</h2><Sparkles size={18} aria-hidden="true" /></header>
    {data && issue && <time className="checkin-date" dateTime={data.date} aria-label={calendarMonth.format(issue) + data.date.slice(-2) + '日 ' + calendarWeekday.format(issue)}>
      <b>{data.date.slice(-2)}</b><span>{calendarMonth.format(issue)}<br />{calendarWeekday.format(issue)}</span>
    </time>}
    <div aria-live="polite">
      {state.isPending ? <div className="checkin-skeleton" role="status"><span className="sr-only">正在读取今日打卡…</span><Skeleton /><Skeleton /><Skeleton /></div> : state.isError ?
        <><p role="alert">暂时无法读取打卡状态。</p><button onClick={() => void state.refetch()}>重新尝试</button></> :
        data?.card ? <div className="checkin-reveal" key={data.date}>
          <div className={`checkin-fortune ${data.card.fortune.includes('凶') ? 'checkin-quiet' : ''}`}>
          <span className="checkin-stamp">今日已打卡</span>
          <h3><span className="sr-only">今日运势：</span>{data.card.fortune}</h3>
          <p>{data.card.message}</p></div>
          <div className="checkin-advice">{(['good', 'bad'] as const).map(direction => <ul key={direction} className={`checkin-${direction}`}>
            {data.card![direction].map(item => <li key={item.id}><strong>{direction === 'good' ? '宜' : '忌'} · {item.title}</strong><p>{item.reason}</p></li>)}
          </ul>)}</div>
        </div> : <div className="checkin-empty">
          <div className="checkin-cover"><div className="checkin-print" aria-hidden="true"><img src={qinglan} alt="" width="94" height="108" /><span className="checkin-seal"><b>签</b></span></div>
            <div><h3>今日小签</h3><p>两宜两忌，今天从哪件事开始？</p></div></div>
          <button className="button button--primary" type="button" disabled={draw.isPending || state.isFetching} onClick={() => draw.mutate()}>
            {draw.isPending ? '正在揭晓…' : '打卡抽签'}<ArrowUpRight size={16} aria-hidden="true" /></button>
        </div>}
      {draw.isError && <p role="alert">打卡暂未完成，请重新尝试。当天结果会保留。</p>}
      {data && <div className="checkin-track" aria-label={`本轮连续打卡 ${stamps} / 7 天`}>
        {Array.from({ length: 7 }, (_,i) => <span key={i} aria-hidden="true" data-filled={i < stamps}>
          {i < stamps ? <Check size={16} /> : i+1}
        </span>)}
      </div>}
      {data && <div className="checkin-stats"><span>连续打卡 <b>{data.streak_days}</b> 天</span><span>累计 <b>{data.total_days}</b> 天</span></div>}
    </div>
  </section>;
}
