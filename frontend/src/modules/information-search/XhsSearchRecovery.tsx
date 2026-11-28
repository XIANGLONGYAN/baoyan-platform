import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ApiError, request } from '../../shared/http';
import { Dialog } from '../../shared/Dialog';

type RecoveryTask = {
  status: string;
  login_retry_available?: boolean;
  login_demo_qr_available?: boolean;
};
type RecoveryQr = { qr_id?: string | null; image?: string | null; expires_at?: number | null };

export default function XhsSearchRecovery({ id, onRecovered }: {
  id: string;
  onRecovered: () => Promise<void>;
}) {
  const path = '/xhs/tasks/' + encodeURIComponent(id);
  const [open, setOpen] = useState(false);
  const [manual, setManual] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [notice, setNotice] = useState('');
  const autoShown = useRef(false);
  const callback = useRef(onRecovered);
  callback.current = onRecovered;
  const task = useQuery({
    queryKey: ['information-search-recovery', id],
    queryFn: ({ signal }) => request<RecoveryTask>(path, { signal }),
    retry: false,
  });
  const lastQrId = useRef<string | undefined>(undefined);
  const qr = useMutation({
    mutationFn: (replace: string | undefined) => request<RecoveryQr>(path + '/demo-login-qr' + (replace ? '?replace_qr=' + encodeURIComponent(replace) : ''), { method: 'POST' }),
    onSuccess: data => { lastQrId.current = data.qr_id ?? undefined; },
    onMutate: () => setNotice(''),
  });

  useEffect(() => {
    if (!task.data?.login_demo_qr_available || autoShown.current) return;
    autoShown.current = true;
    setOpen(true);
    qr.mutate(undefined);
  }, [task.data?.login_demo_qr_available]);

  function close() {
    setOpen(false);
    if (!processing) { qr.reset(); setNotice(''); setManual(false); }
  }

  useEffect(() => {
    if ((!open || !qr.data) && !manual && !processing) return;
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
          if (!signal.aborted) { setOpen(false); setManual(false); setProcessing(false); }
        } else if (['queued', 'running'].includes(record.status)) {
          setNotice('授权已确认，正在继续本次搜索。');
          setProcessing(true);
          timer = window.setTimeout(() => void check(true), 3000);
        } else {
          setNotice('本次小红书读取未完成。可以保留其他来源的结果。');
          setManual(false);
          setProcessing(false);
        }
      } catch (error) {
        if (signal.aborted) return;
        if (error instanceof ApiError && error.code === 'LOGIN_NOT_READY') {
          if (Date.now() < scanDeadline) {
            timer = window.setTimeout(() => void check(), 6000);
          } else {
            setNotice(manual ? '尚未检测到登录，请在小红书 App 中确认。' : '二维码已过期，可以重新获取。');
            setManual(false);
          }
        } else {
          setNotice('暂时无法继续本次搜索，请稍后重试。');
          setManual(false);
          setProcessing(false);
        }
      }
    }
    timer = window.setTimeout(() => void check(processing), processing ? 3000 : qr.data?.image ? 3000 : 0);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [open, manual, path, qr.data, processing]);

  if (task.isPending) return <p role="status">正在检查小红书登录状态…</p>;
  if (!task.data?.login_demo_qr_available && !processing) return <>
    <p>暂时无法连接小红书，请联系管理员。</p>
    {task.data?.login_retry_available && <button type="button" className="button button--secondary"
      disabled={manual} onClick={() => { setNotice(''); setManual(true); }}>检查授权并继续</button>}
    {notice && <p role="status">{notice}</p>}
  </>;
  return <>
    {processing && !open && <p role="status">授权已确认，正在后台继续本次小红书搜索。</p>}
    <button type="button" className="button button--secondary" disabled={processing} onClick={() => { setOpen(true); if (!processing && !qr.data && !qr.isPending) qr.mutate(undefined); }}>{processing ? '查看本次小红书搜索进度' : '连接小红书并继续搜索'}</button>
    <Dialog open={open} onClose={close} title="扫码后继续本次搜索">
      <p>请用小红书 App 扫码并确认登录，随后自动继续搜索。</p>
      {qr.isPending && <p role="status">正在获取小红书官方登录二维码…</p>}
      {qr.isSuccess && qr.data?.image && notice !== '二维码已过期，可以重新获取。' && !notice && <img
        width={216} height={216} style={{ display: 'block', maxWidth: '100%', objectFit: 'contain' }}
        src={'data:image/png;base64,' + qr.data.image} alt="小红书官方登录二维码" />}
      {notice && <p role="status">{notice}</p>}
      {qr.isError && <p role="alert">暂时无法获取授权二维码，请稍后重试。</p>}
      <button type="button" className="button button--secondary"
        disabled={processing || qr.isPending}
        onClick={() => qr.mutate(lastQrId.current)}>{qr.isPending ? '正在获取…' : '刷新二维码'}</button>
      <button type="button" className="button button--secondary" onClick={close}>先看其他来源</button>
    </Dialog>
  </>;
}
