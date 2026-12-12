import { currentFeature } from './navigation.ts';

/** Browser title aliases do not add routes or navigation entries. */
export function pageTitle(pathname: string): string {
  if (pathname === '/workspace' || pathname === '/workspace/') return '工作台';
  if (pathname === '/notices') return '消息速递';
  if (/^\/files\/materials\/[^/]+\/?$/.test(pathname)) return '材料预览';
  return currentFeature(pathname)?.title || (pathname === '/' ? '首页' : '页面未找到');
}
