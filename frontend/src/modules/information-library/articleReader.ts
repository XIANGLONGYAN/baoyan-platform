import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { request } from '../../shared/http';
import * as api from './api';

const channel = 'yanlu-local-reader-v2';
const enqueueEvent = 'yanlu-reader-queue';
const retryEvent = 'yanlu-reader-retry';
export const completedEvent = 'yanlu-reader-complete';
const statusEvent = 'yanlu-reader-status';
type ReaderAction = 'confirm' | 'verify' | 'retry' | 'pair' | 'busy';
const status = new Map<string, {message: string; action?: ReaderAction}>();
const resumptions = new Map<string, {resume?: () => void; stop: () => void}>();
export function resumeArticle(id: string) { resumptions.get(id)?.resume?.(); }
export function stopArticle(id: string) { resumptions.get(id)?.stop(); }

function report(id: string, message: string, action?: ReaderAction) {
  status.set(id, {message, action});
  window.dispatchEvent(new Event(statusEvent));
}

export function useReaderStatus(id: string) {
  return useReaderState(id)?.message ?? '';
}

export function useReaderState(id: string) {
  const [value, setValue] = useState(status.get(id));
  useEffect(() => {
    const update = () => setValue(status.get(id));
    update();
    window.addEventListener(statusEvent, update);
    return () => window.removeEventListener(statusEvent, update);
  }, [id]);
  return value;
}

export function queueArticle(entry: api.Item, manualRetry=false) {
  if (entry.kind === 'zhihu' && !manualRetry) return;
  if (entry.active && !entry.snapshot.text && ['wechat', 'xhs', 'zhihu'].includes(entry.kind)) {
    window.dispatchEvent(new CustomEvent(manualRetry?retryEvent:enqueueEvent, { detail: entry.id }));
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
    function cancel() { interrupt('cancelled'); }
    function interrupt(status: 'cancelled' | 'stopped') {
      ports.port1.postMessage({ action: 'cancel' });
      finish({ requestId, status });
    }
    let timer = window.setTimeout(() => {
      ports.port1.postMessage({ action: 'cancel' });
      finish({ requestId, status: 'unpaired' });
    }, 6000);
    ports.port1.onmessage = ({ data }) => {
      if (data?.requestId !== requestId) return;
      if (data.status === 'reading' || data.status === 'login_required') {
        if (data.status === 'login_required') {
          resumptions.set(item.id, {
            resume: item.kind === 'zhihu' ? () => ports.port1.postMessage({action:'resume'}) : undefined,
            stop: () => interrupt('stopped'),
          });
        }
        clearTimeout(timer);
        timer = window.setTimeout(cancel, 10 * 60 * 1000);
        if (data.status === 'reading') report(item.id, '正在用本机浏览器读取正文…', 'busy');
        else if (item.kind === 'zhihu') report(item.id, '原平台要求验证。请在官方页面完成登录或确认原文可读，再继续补读。', 'confirm');
        else report(item.id, '请在浏览器的原文页面完成验证，补读会自动继续。', 'verify');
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
    let activeId: string | undefined;
    let repeat = false;
    const attempted = new Set<string>();
    async function run() {
      if (running || signal.aborted) return;
      running = true;
      try {
        for (const id of pending) {
          if (signal.aborted || attempted.has(id)) continue;
          attempted.add(id);
          activeId=id;
          try {
            const item = await api.item(id, signal);
            if (signal.aborted) return;
            if (!item.active || item.snapshot.text || (item.kind === 'zhihu' && restored.has(id))) {
              if (!item.active || item.snapshot.text) {
                cache.setQueryData([...api.key, 'item', id], item);
                report(id, '');
              }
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
              if (signal.aborted) return;
              cache.setQueryData([...api.key, 'item', id], updated);
              void cache.invalidateQueries({ queryKey: api.key });
              window.dispatchEvent(new CustomEvent(completedEvent, { detail: updated }));
              report(id, '已从个人浏览器补齐正文。');
              pending.delete(id);
            } else if (result.status === 'stopped') {
              pending.delete(id);
              report(id, '已停止本次补读，收藏链接已保留。', 'retry');
            } else if (result.status === 'verification_required') {
              report(id, '原平台要求验证。原链接已保存，正文待补。', 'retry');
              pending.delete(id);
            } else if (result.status === 'unpaired') {
              if (item.kind === 'zhihu') {
                pending.delete(id);
                report(id, '链接已保存，可直接打开知乎原文。');
              } else report(id, '公开页面未取到全文。可连接本机阅读器后自动补读。', 'pair');
            } else {
              report(id, '暂时无法自动读取。原链接已保存，正文待补。', 'retry');
              if (result.status === 'unavailable') pending.delete(id);
            }
          } catch {
            if (!signal.aborted) report(id, '本次补读未完成，已保留收藏。', 'retry');
          } finally { activeId=undefined; }
          if (!signal.aborted) persist();
        }
      } finally {
        running = false;
        if(repeat) { repeat=false; void run(); }
      }
    }
    const add = (event: Event) => {
      const id = (event as CustomEvent<string>).detail;
      if (typeof id !== 'string' || signal.aborted) return;
      if (id===activeId) return;
      if (event.type===retryEvent) report(id, '正在准备补读…', 'busy');
      if (restored.delete(id) || !pending.has(id) || event.type===retryEvent) attempted.delete(id);
      if (activeId && resumptions.has(activeId) && !attempted.has(id)) {
        report(id, '前一篇收藏正在等待本人验证。', 'busy');
      }
      pending.add(id);
      persist();
      if(running)repeat=true;
      void run();
    };
    const reconnect = () => {
      attempted.clear();
      // Pairing can finish before the first, unpaired handshake times out.
      if (running) repeat = true;
      else void run();
    };
    window.addEventListener(enqueueEvent, add);
    window.addEventListener(retryEvent, add);
    window.addEventListener('yanlu-reader-connected', reconnect);
    void run();
    return () => {
      controller.abort();
      delete document.documentElement.dataset.yanluReaderUser;
      status.clear();
      window.removeEventListener(enqueueEvent, add);
      window.removeEventListener(retryEvent, add);
      window.removeEventListener('yanlu-reader-connected', reconnect);
    };
  }, [cache, owner]);
}
