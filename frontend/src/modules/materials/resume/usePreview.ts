import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../../../shared/http';
import { materialError } from '../api';
import * as api from './api';
import type { Content, TemplateId } from './model';

const DEBOUNCE = 400;
const RATE_RETRY = 10000;

/** Render width in image pixels: about twice the displayed width, in 80 px steps so resizing does not re-render on every pixel. */
export function renderWidth(cssWidth: number) {
  if (!cssWidth) return 1240;
  return Math.min(1600, Math.max(480, Math.round(cssWidth * 2 / 80) * 80));
}

/**
 * Live rendering of unsaved content. Waits for a short pause in typing, keeps the last image while the
 * next one renders, ignores responses that arrive after a newer request, and retries once rate limited.
 */
export function usePreview(content: Content, template: TemplateId, page: number, width: number) {
  const [result, setResult] = useState<api.Rendered | null>(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(true);
  const [retry, setRetry] = useState(0);
  const sequence = useRef(0);
  const first = useRef(true);
  const request = JSON.stringify([content, template, page, width]);
  useEffect(() => {
    const id = ++sequence.current;
    const controller = new AbortController();
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    setPending(true);
    const timer = setTimeout(async () => {
      try {
        const rendered = await api.render(content, template, page, width, controller.signal);
        if (sequence.current !== id) return;
        setResult(rendered); setError('');
      } catch (value) {
        if (controller.signal.aborted || sequence.current !== id) return;
        setError(materialError(value));
        if (value instanceof ApiError && (value.code === 'RENDER_RATE_LIMITED' || value.code === 'RENDER_BUSY')) retryTimer = setTimeout(() => setRetry(n => n + 1), RATE_RETRY);
      } finally {
        if (sequence.current === id) setPending(false);
      }
    }, first.current ? 0 : ['classic', 'modern'].includes(template) ? DEBOUNCE : 1200);
    first.current = false;
    return () => { clearTimeout(timer); clearTimeout(retryTimer); controller.abort(); };
    // `request` stands for content, template, page and width by value.
  }, [request, retry]);
  return { result, error, pending };
}
