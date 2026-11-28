import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { request } from '../../shared/http';
import * as api from './api';

const channel = 'yanlu-local-reader-v2';
const enqueueEvent = 'yanlu-reader-queue';
export const completedEvent = 'yanlu-reader-complete';
const statusEvent = 'yanlu-reader-status';
const status = new Map<string, string>();
const resumptions = new Map<string, () => void>();
export function resumeArticle(id: string) { resumptions.get(id)?.(); }

function report(id: string, message: string) {
  status.set(id, message);
  window.dispatchEvent(new Event(statusEvent));
}

export function useReaderStatus(id: string) {
  const [value, setValue] = useState(status.get(id) || '');
  useEffect(() => {
    const update = () => setValue(status.get(id) || '');
    update();
    window.addEventListener(statusEvent, update);
    return () => window.removeEventListener(statusEvent, update);
  }, [id]);
  return value;
}

export function queueArticle(entry: api.Item) {
  if (entry.active && !entry.snapshot.text && ['wechat', 'xhs', 'zhihu'].includes(entry.kind)) {
    window.dispatchEvent(new CustomEvent(enqueueEvent, { detail: entry.id }));
  }
}

type Reply = { requestId: string; status: string; url?: string; text?: string; truncated?: boolean };

function exchange(userId: string, item: api.Item, signal: AbortSignal) {
  const requestId = crypto.randomUUID();
  return new Promise<Reply>((resolve) => {
    const ports = new MessageChannel();
    function finish(result: Reply) {
      resumptions.delete(item.id);
      clearTimeout(timer);
      signal.removeEventListener('abort', cancel);
      ports.port1.close();
      resolve(result);
    }
    function cancel() {
      ports.port1.postMessage({ action: 'cancel' });
      finish({ requestId, status: 'cancelled' });
    }
    let timer = window.setTimeout(() => {
      ports.port1.postMessage({ action: 'cancel' });
      finish({ requestId, status: 'unpaired' });
    }, 6000);
    ports.port1.onmessage = ({ data }) => {
      if (data?.requestId !== requestId) return;
      if (data.status === 'reading' || data.status === 'login_required') {
        if (data.status === 'login_required' && item.kind === 'zhihu') {
          resumptions.set(item.id, () => ports.port1.postMessage({action:'resume'}));
        }
        clearTimeout(timer);
        timer = window.setTimeout(cancel, 10 * 60 * 1000);
        report(item.id, data.status === 'reading' ? '正在用本机浏览器读取正文…' : item.kind === 'zhihu' ? '原平台要求验证。请在官方页面完成登录或确认原文可读，再继续补读。' : '原平台要求验证。原链接已保存，正文待补。');
      } else {
        finish(data);
      }
    };
    signal.addEventListener('abort', cancel, { once: true });
    window.postMessage({ channel, action: 'read', requestId, userId, itemId: item.id, url: item.url },
      location.origin, [ports.port2]);
  });
}

export function useArticleReader(owner?: string) {
  const cache = useQueryClient();
  useEffect(() => {
    if (!owner) return;
    document.documentElement.dataset.yanluReaderUser = owner;
    const key = 'baoyan.reader.' + owner;
    const controller = new AbortController();
    const signal = controller.signal;
    let pending: Set<string>;
    try { pending = new Set(JSON.parse(sessionStorage.getItem(key) || '[]')); }
    catch { pending = new Set(); }
    const restored = new Set(pending);
    const userId = owner;
    function persist() {
      try { sessionStorage.setItem(key, JSON.stringify([...pending])); } catch { /* Private browsing. */ }
    }
    let running = false;
    const attempted = new Set<string>();
    async function run() {
      if (running || signal.aborted) return;
      running = true;
      try {
        for (const id of pending) {
          if (signal.aborted || attempted.has(id)) continue;
          attempted.add(id);
          try {
            const item = await api.item(id, signal);
            if (!item.active || item.snapshot.text || (item.kind === 'zhihu' && restored.has(id))) {
              pending.delete(id);
              persist();
              continue;
            }
            const result = await exchange(userId, item, signal);
            if (signal.aborted) return;
            if (result.status === 'ok' && result.text?.trim() && result.url) {
              const points = Array.from(result.text);
              const updated = await request<api.Item>('/information-library/items/' + id + '/body', {
                method: 'PATCH', signal, body: JSON.stringify({ text: points.slice(0, 40000).join(''),
                  expected_revision: item.revision, browser_source: result.url,
                  truncated: !!result.truncated || points.length > 40000 }),
              });
              cache.setQueryData([...api.key, 'item', id], updated);
              void cache.invalidateQueries({ queryKey: api.key });
              window.dispatchEvent(new CustomEvent(completedEvent, { detail: updated }));
              report(id, '已从个人浏览器补齐正文。');
              pending.delete(id);
            } else if (result.status === 'verification_required') {
              report(id, '原平台要求验证。原链接已保存，正文待补。');
              pending.delete(id);
            } else if (result.status === 'unpaired') {
              report(id, '公开页面未取到全文。可连接本机阅读器后自动补读。');
            } else {
              report(id, '暂时无法自动读取。原链接已保存，正文待补。');
              if (result.status === 'unavailable') pending.delete(id);
            }
          } catch {
            if (!signal.aborted) report(id, '本次补读未完成，已保留收藏。');
          }
          if (!signal.aborted) persist();
        }
      } finally { running = false; }
    }
    const add = (event: Event) => {
      const id = (event as CustomEvent<string>).detail;
      if (typeof id !== 'string' || signal.aborted) return;
      if (restored.delete(id) || !pending.has(id)) attempted.delete(id);
      pending.add(id);
      persist();
      void run();
    };
    const reconnect = () => { attempted.clear(); void run(); };
    window.addEventListener(enqueueEvent, add);
    window.addEventListener('yanlu-reader-connected', reconnect);
    void run();
    return () => {
      controller.abort();
      delete document.documentElement.dataset.yanluReaderUser;
      status.clear();
      window.removeEventListener(enqueueEvent, add);
      window.removeEventListener('yanlu-reader-connected', reconnect);
    };
  }, [cache, owner]);
}
