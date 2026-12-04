import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ApiError, errorMessage, request } from '../../shared/http';
import { Dialog } from '../../shared/Dialog';
import { getLoginDemoQr, isActive, type LoginDemoQr, type Task } from '../xiaohongshu/api';

type CheckMode = 'idle' | 'manual' | 'queued' | 'ready';

function loginIssue(task?: Task) {
  if (task?.error) {
    const { code } = task.error;
    return code === 'LOGIN_REQUIRED' || code === 'VERIFICATION_REQUIRED' ? code : undefined;
  }
  if (task?.status === 'partial') {
    return [...(task.result?.warnings ?? [])].reverse()
      .find(warning => warning.code === 'LOGIN_REQUIRED' || warning.code === 'VERIFICATION_REQUIRED')?.code;
  }
}

function sourceComplete(task?: Task) {
  return !task?.error && (task?.status === 'succeeded' || (task?.status === 'partial' && !loginIssue(task)));
}

function canRequestQr(task?: Task) {
  return task?.login_demo_qr_available === true && !sourceComplete(task) && loginIssue(task) !== 'VERIFICATION_REQUIRED';
}

export default function XhsSearchRecovery({ id, onRecovered }: {
  id: string;
  onRecovered: () => Promise<void>;
}) {
  const path = '/xhs/tasks/' + encodeURIComponent(id);
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<CheckMode>('idle');
  const [notice, setNotice] = useState('');
  const [loadedQr, setLoadedQr] = useState<LoginDemoQr>();
  const [brokenQr, setBrokenQr] = useState<LoginDemoQr>();
  const [expiredQr, setExpiredQr] = useState<LoginDemoQr>();
  const autoShown = useRef(false);
  const lastQrId = useRef<string | undefined>(undefined);
  const callback = useRef(onRecovered);
  callback.current = onRecovered;
  const task = useQuery({
    queryKey: ['information-search-recovery', id],
    queryFn: ({ signal }) => request<Task>(path, { signal }),
    retry: false,
  });
  const { refetch: refetchTask } = task;
  const record = task.isError ? undefined : task.data;
  const issue = loginIssue(record);
  const verificationRequired = issue === 'VERIFICATION_REQUIRED';
  const ready = sourceComplete(record);
  const qrAllowed = canRequestQr(record);
  const retryAvailable = record?.login_retry_available === true;
  const qr = useMutation({
    mutationFn: (replace: string | undefined) => getLoginDemoQr(id, replace),
    onSuccess: data => { if (data?.qr_id) lastQrId.current = data.qr_id; },
    onMutate: () => setNotice(''),
  });

  const { reset: resetQr } = qr;
  const code = qr.data;
  const deadline = code?.expires_at ? code.expires_at * 1000 : 0;
  const hasImage = Boolean(code?.qr_id && code.image && deadline > 0 && Number.isFinite(deadline));
  const expired = hasImage && (code === expiredQr || deadline <= Date.now());
  const currentQr = open && qrAllowed && code && hasImage && !expired && code !== brokenQr ? code : undefined;
  const canScan = currentQr !== undefined && currentQr === loadedQr;
  const processing = mode === 'queued' || mode === 'ready';
  const automaticCheck = mode === 'idle' && canScan && !notice && !task.isFetching;

  useEffect(() => {
    if (!qrAllowed) {
      autoShown.current = false;
      return;
    }
    if (autoShown.current) return;
    autoShown.current = true;
    setOpen(true);
    qr.mutate(undefined);
  }, [qrAllowed]);

  useEffect(() => {
    if (ready) setMode('ready');
    else if (isActive(record)) setMode('queued');
  }, [ready, record]);

  useEffect(() => {
    if (!currentQr) return;
    const timer = window.setTimeout(
      () => setExpiredQr(currentQr), Math.min(deadline - Date.now(), 2_147_483_647),
    );
    return () => window.clearTimeout(timer);
  }, [currentQr, deadline]);

  useEffect(() => {
    if (mode === 'idle' && !automaticCheck) return;
    const controller = new AbortController();
    const signal = controller.signal;
    let timer: number;
    async function check(queued: boolean) {
      try {
        const result = mode === 'ready' ? undefined : await request<Task>(queued ? path : path + '/retry-login',
          { method: queued ? 'GET' : 'POST', signal });
        if (signal.aborted) return;
        if (mode === 'ready' || sourceComplete(result)) {
          await callback.current();
          if (!signal.aborted) { setOpen(false); setMode('idle'); }
        } else if (isActive(result)) {
          setMode('queued');
          timer = window.setTimeout(() => void check(true), 3000);
        } else {
          resetQr();
          setNotice('本次小红书读取未完成。');
          setMode('idle');
          void refetchTask({ cancelRefetch: false });
        }
      } catch (error) {
        if (signal.aborted) return;
        if (error instanceof ApiError && error.code === 'LOGIN_NOT_READY') {
          if (mode === 'idle' && Date.now() < deadline) {
            timer = window.setTimeout(() => void check(false), 6000);
            return;
          }
          if (mode === 'manual') setNotice(verificationRequired ? '尚未确认验证完成，请稍后再检查。' : '暂未检测到可用登录，请稍后再检查。');
        } else {
          setNotice('暂时无法继续本次搜索，请稍后再检查。');
        }
        setMode('idle');
      }
    }
    timer = window.setTimeout(() => void check(processing), mode === 'manual' || mode === 'ready' ? 0 : 3000);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [automaticCheck, mode, path, deadline, processing, verificationRequired, resetQr, refetchTask]);

  function close() {
    setOpen(false);
    if (mode === 'idle') {
      resetQr();
      setNotice('');
    }
  }

  async function checkLogin() {
    setNotice('');
    const updated = await refetchTask({ cancelRefetch: false });
    if (updated.isError) {
      setNotice('暂时无法确认小红书登录状态，请稍后再检查。');
      return;
    }
    const latest = updated.data;
    if (sourceComplete(latest)) setMode('ready');
    else if (isActive(latest)) setMode('queued');
    else if (!qrAllowed && canRequestQr(latest)) return; // The eligibility effect opens the in-page dialog.
    else if (latest?.login_retry_available) setMode('manual');
  }

  if (task.isPending) return <p role="status">正在检查小红书登录状态…</p>;
  const unavailable = ready ? '小红书读取已完成，可以继续整理本次结果。'
    : verificationRequired ? '请完成小红书的安全验证后再检查登录状态。' : '小红书登录暂不可用。';
  const checkButton = <button type="button" className="button button--secondary"
    disabled={mode !== 'idle' || task.isFetching} onClick={() => void checkLogin()}>
    {mode === 'manual' || task.isFetching ? '正在检查登录状态…' : ready ? '继续本次搜索' : retryAvailable ? '检查授权并继续' : '重新检查登录状态'}
  </button>;
  if (!qrAllowed && !open && !processing) return <>
    <p>{unavailable}</p>
    {checkButton}
    {notice && <p role="status">{notice}</p>}
  </>;
  return <>
    {processing && !open && <p role="status">授权已确认，正在后台继续本次小红书搜索。</p>}
    {qrAllowed && !processing && <button type="button" className="button button--secondary" onClick={() => {
      setOpen(true);
      if (!qr.isPending) qr.mutate(lastQrId.current);
    }}>连接小红书并继续搜索</button>}
    <Dialog open={open} onClose={close} title="连接小红书">
      {processing ? <p role="status">授权已确认，正在继续本次搜索。</p> : <>
        {!qrAllowed && <p>{unavailable}</p>}
        {qrAllowed && qr.isPending && <p role="status">正在获取小红书登录二维码…</p>}
        {canScan && <p>请用小红书 App 扫码并确认登录，随后自动继续搜索。</p>}
        {currentQr && <img
          width={216} height={216} style={{ display: 'block', maxWidth: '100%', objectFit: 'contain' }}
          src={'data:image/png;base64,' + currentQr.image} alt="小红书官方登录二维码"
          onLoad={() => setLoadedQr(currentQr)} onError={() => setBrokenQr(currentQr)} />}
        {qrAllowed && expired && <p role="status">二维码已过期。</p>}
        {qrAllowed && (qr.isError || (qr.isSuccess && (!hasImage || code === brokenQr))) &&
          <p role="status">{qr.error instanceof ApiError && qr.error.code === 'LOGIN_QR_STALE'
            ? errorMessage(qr.error) : '暂未取得可用二维码。'}</p>}
        {notice && <p role="status">{notice}</p>}
        {qrAllowed && <button type="button" className="button button--secondary"
          disabled={mode === 'manual' || qr.isPending} onClick={() => qr.mutate(lastQrId.current)}>刷新二维码</button>}
        {((!canScan && !qr.isPending) || !!notice) && checkButton}
      </>}
      <button type="button" className="button button--secondary" onClick={close}>先看其他来源</button>
    </Dialog>
  </>;
}
