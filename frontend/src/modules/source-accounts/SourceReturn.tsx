import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router';
import { ApiError, request } from '../../shared/http';
import { useAuth } from '../accounts/AuthProvider';

export default function SourceReturn() {
  const { provider } = useParams();
  const { status } = useAuth();
  const [params] = useState(() => new URLSearchParams(window.location.search));
  const started = useRef(false);
  const [message, setMessage] = useState('正在核对账号…');
  useEffect(() => {
    window.history.replaceState(window.history.state, '', window.location.pathname);
    if (started.current || status === 'checking') return;
    if (status !== 'authenticated') {
      setMessage('请回到原工作台登录，再重新发起授权。');
      return;
    }
    if (provider !== 'qq' && provider !== 'wechat') { setMessage('未识别的账号来源。'); return; }
    if (params.getAll('code').length !== 1 || params.getAll('state').length !== 1) {
      setMessage('本次授权未完成，可回到工作台重试。'); return;
    }
    started.current = true;
    void request('/message-identities/' + provider + '/finish', {
      method: 'POST', body: JSON.stringify({ code: params.get('code'), state: params.get('state') }),
    }).then(() => setMessage('账号身份已绑定，可以关闭此窗口。')).catch((error: unknown) => {
      setMessage(error instanceof ApiError && error.code === 'IDENTITY_ALREADY_LINKED'
        ? '该身份已有绑定记录，请先在原工作台账号核对。'
        : '本次授权未完成或已过期，请从工作台重新发起。');
    });
  }, [params, provider, status]);
  return <main className="information-page"><h1>账号连接</h1><p role="status">{message}</p>
    <Link to="/research/accounts">返回账号连接</Link></main>;
}
