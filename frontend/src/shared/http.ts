export class ApiError extends Error {
  constructor(public code: string, public status: number) {
    super(code);
    this.name = 'ApiError';
  }
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`/web-api${path}`, {
    ...options,
    credentials: 'same-origin',
    headers: {
      Accept: 'application/json',
      'X-Workspace-Client': 'web',
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(body?.detail?.code || body?.code || 'REQUEST_FAILED', response.status);
  }
  return response.json() as Promise<T>;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'MODEL_NOT_CONFIGURED') return '智能整理尚未启用，可以先使用关键词采集。';
    if (error.code === 'TASK_NOT_FOUND' || error.status === 404) return '没有找到这条调研记录，可以返回创建新的调研。';
    if (error.status === 401 || error.status === 403) return '暂时无法访问工作台，请从本机工作台地址重新打开。';
    if (error.status === 422) return '填写的内容不符合要求，请检查后重试。';
    if (error.code === 'QUEUE_UNAVAILABLE') return '查询暂时无法开始，请稍后重试。';
  }
  return '暂时连接不上工作台。请检查本机服务是否启动，然后重试。';
}
