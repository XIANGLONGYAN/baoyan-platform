import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ApiError, request } from '../../shared/http';
import { Dialog } from '../../shared/Dialog';

type RecoveryTask = {
  status: string;
  login_retry_available?: boolean;
  login_demo_qr_available?: boolean;
};
type RecoveryQr = { image?: string | null; expires_at?: number | null };

export default function XhsSearchRecovery({ id, onRecovered }: {
  id: string;
  onRecovered: () => Promise<void>;
}) {
  const path = '/xhs/tasks/' + encodeURIComponent(id);
  const [open, setOpen] = useState(false);
  const [manual, setManual] = useState(false);
  const [notice, setNotice] = useState('');
  const callback = useRef(onRecovered);
  callback.current = onRecovered;
  const task = useQuery({
    queryKey: ['information-search-recovery', id],
    queryFn: ({ signal }) => request<RecoveryTask>(path, { signal }),
    retry: false,
  });
  const qr = useMutation({
    mutationFn: () => request<RecoveryQr>(path + '/demo-login-qr', { method: 'POST' }),
    onMutate: () => setNotice(''),
  });

  useEffect(() => {
    if ((!open || !qr.data) && !manual) return;
    const controller = new AbortController();
    const signal = controller.signal;
    const scanDeadline = qr.data?.expires_at ? qr.data.expires_at * 1000 : 0;
    let timer: number;
    async function check(queued = false) {
      try {
        const record = await request<RecoveryTask>(queued ? path : path + '/retry-login',
          { method: queued ? 'GET' : 'POST', signal });
        if (signal.aborted) return;
        if (['succeeded', 'partial'].includes(record.status)) {
          await callback.current();
          if (!signal.aborted) { setOpen(false); setManual(false); }
        } else if (['queued', 'running'].includes(record.status)) {
          setNotice('授权已确认，正在继续本次搜索。');
          timer = window.setTimeout(() => void check(true), 3000);
        } else {
          setNotice('本次小红书读取未完成。可以保留其他来源的结果。');
          setManual(false);
        }
      } catch (error) {
        if (signal.aborted) return;
        if (error instanceof ApiError && error.code === 'LOGIN_NOT_READY') {
          if (Date.now() < scanDeadline) {
            timer = window.setTimeout(() => void check(), 6000);
          } else {
            setNotice(manual ? '尚未检测到服务端授权恢复。' : '二维码已过期，可以重新获取。');
            setManual(false);
          }
        } else {
          setNotice('暂时无法继续本次搜索，请稍后重试。');
          setManual(false);
        }
      }
    }
    timer = window.setTimeout(() => void check(), qr.data?.image ? 3000 : 0);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [open, manual, path, qr.data]);

  if (task.isPending) return <p role="status">正在核对本次授权条件…</p>;
  if (!task.data?.login_demo_qr_available) return <>
    <p>当前没有可用的个人扫码会话。请联系工作台管理员。</p>
    {task.data?.login_retry_available && <button type="button" className="button button--secondary"
      disabled={manual} onClick={() => { setNotice(''); setManual(true); }}>检查授权并继续</button>}
    {notice && <p role="status">{notice}</p>}
  </>;
  return <>
    <button type="button" className="button button--secondary" onClick={() => setOpen(true)}>授权小红书</button>
    <Dialog open={open} onClose={() => { setOpen(false); qr.reset(); setNotice(''); }} title="授权小红书">
      <p>授权成功后将在本页继续当前搜索。</p>
      {qr.data?.image && notice !== '二维码已过期，可以重新获取。' && !notice && <img
        width={216} height={216} style={{ display: 'block', maxWidth: '100%', objectFit: 'contain' }}
        src={'data:image/png;base64,' + qr.data.image} alt="小红书官方登录二维码" />}
      {notice && <p role="status">{notice}</p>}
      {qr.isError && <p role="alert">暂时无法获取授权二维码，请稍后重试。</p>}
      <button type="button" className="button button--secondary"
        disabled={qr.isPending || (Boolean(qr.data) && !notice)}
        onClick={() => qr.mutate()}>{qr.isPending ? '正在获取…' : '获取官方二维码'}</button>
    </Dialog>
  </>;
}
