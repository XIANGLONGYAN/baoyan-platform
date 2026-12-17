export class ApiError extends Error {
  constructor(public code: string, public status: number, public verificationUrl?: string,
              public verificationLookupUrl?: string) {
    super(code);
    this.name = 'ApiError';
  }
}

export const sessionExpiredEvent = 'baoyan:session-expired';
export const sessionChangedEvent = 'baoyan:session-changed';
let privateRequests = new AbortController();
let expectedUser: string | null = null;

// Private requests name the account this tab confirmed; the server refuses them if the shared cookie
// now belongs to someone else, so an old page can never write into another account.
export function setExpectedUser(id: string | null) {
  expectedUser = id;
}

// Cancel requests from the previous identity before its cached data is discarded.
export function cancelPrivateRequests() {
  privateRequests.abort();
  privateRequests = new AbortController();
}

/** `expectedUser`: the account an operation started under. A request sent after an await names that account
 * instead of whichever one this tab confirms now, so a session that changed meanwhile is refused, not written to. */
export async function request<T>(path: string, options: RequestInit & { responseType?: 'json' | 'blob'; expectedUser?: string; onServerDate?: (ms: number) => void } = {}): Promise<T> {
  const { responseType, expectedUser: pinnedUser, onServerDate, ...fetchOptions } = options;
  const isPrivate = !path.startsWith('/auth/');
  const sessionSignal = privateRequests.signal;
  const headers = new Headers(options.headers);
  headers.set('Accept', 'application/json');
  headers.set('X-Workspace-Client', 'web');
  const account = pinnedUser ?? expectedUser;
  if (isPrivate && account) headers.set('X-Workspace-User', account);
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', options.body instanceof URLSearchParams ? 'application/x-www-form-urlencoded' : 'application/json');
  }
  const response = await fetch(`/web-api${path}`, {
    ...fetchOptions,
    signal: isPrivate ? AbortSignal.any([sessionSignal, ...(options.signal ? [options.signal] : [])]) : options.signal,
    credentials: 'same-origin',
    cache: 'no-store',
    headers,
  });
  if (isPrivate) sessionSignal.throwIfAborted();
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    if (isPrivate) {
      // A retired poll can receive the headers just before its body is aborted.
      // It no longer owns the session-expired or account-changed notification.
      sessionSignal.throwIfAborted();
      options.signal?.throwIfAborted();
    }
    const code = typeof body?.detail === 'string' ? body.detail : body?.detail?.code || body?.code || 'REQUEST_FAILED';
    if (isPrivate && response.status === 401) window.dispatchEvent(new Event(sessionExpiredEvent));
    if (isPrivate && response.status === 409 && code === 'SESSION_CHANGED') window.dispatchEvent(new Event(sessionChangedEvent));
    throw new ApiError(code, response.status, body?.detail?.verification_url, body?.detail?.verification_lookup_url);
  }
  const date = Date.parse(response.headers.get('Date') || '');
  if (Number.isFinite(date)) onServerDate?.(date);
  if (response.status === 204 || response.headers.get('Content-Length') === '0') return undefined as T;
  if (responseType === 'blob') {
    const blob = await response.blob();
    if (isPrivate) sessionSignal.throwIfAborted();
    return blob as T;
  }
  const body = await response.text();
  if (isPrivate) sessionSignal.throwIfAborted();
  return (body ? JSON.parse(body) : undefined) as T;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'LOGIN_QR_STALE') return '小红书暂未返回新的有效二维码，请稍后点击重新获取。';
    if (error.code === 'MODEL_NOT_CONFIGURED') return '智能整理尚未启用，可以先使用关键词采集。';
    if (error.code === 'TASK_NOT_FOUND' || error.status === 404) return '没有找到这条调研记录，可以返回创建新的调研。';
    if (error.status === 401) return '登录已过期，请重新登录后继续。';
    if (error.status === 403) return '你没有权限执行这项操作，请检查当前登录账号。';
    if (error.status === 422) return '填写的内容不符合要求，请检查后重试。';
    if (error.code === 'TASK_LIMIT_REACHED') return '正在进行的任务已达到上限，请等待已有任务完成后再提交。';
    if (error.status === 429) return '操作较频繁，请稍等片刻再试。';
    if (error.code === 'QUEUE_UNAVAILABLE') return '查询暂时无法开始，请稍后重试。';
  }
  return '暂时连接不上工作台。请检查网络连接，然后重试。';
}
