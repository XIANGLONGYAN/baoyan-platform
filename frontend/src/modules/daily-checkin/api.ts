import { request } from '../../shared/http';
import type { components } from './api.generated';

export type Today = components['schemas']['Today'];
export const today = (signal?: AbortSignal) => request<Today>('/daily-checkin/today', { signal });
export const checkin = () => request<Today>('/daily-checkin', { method: 'POST' });
