const TOKEN = /^[A-Za-z0-9+/_-]{8,512}={0,2}$/;
const SOURCE = /^[a-z][a-z0-9_]{0,31}$/;
const NOTE_PATH = /^\/(?:explore|discovery\/item)\/([A-Za-z0-9_-]{1,128})\/?$/;

function encodeToken(token: string): string {
  return encodeURIComponent(token).replace(/%3D/g, '=');
}

/** Openable Xiaohongshu note URL. Other addresses, including short links, are unchanged by the caller. */
export function xhsNoteHref(value: string): string | undefined {
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    return undefined;
  }
  if (url.protocol !== 'https:' || url.username || url.password) return undefined;
  if (url.hostname !== 'www.xiaohongshu.com' && url.hostname !== 'xiaohongshu.com') return undefined;
  const match = url.pathname.match(NOTE_PATH);
  if (!match) return undefined;
  const token = url.searchParams.get('xsec_token');
  const source = url.searchParams.get('xsec_source');
  const id = match[1];
  if (token && TOKEN.test(token)) {
    const channel = source && SOURCE.test(source) ? source : 'pc_search';
    const path = url.pathname.startsWith('/discovery/') ? `/discovery/item/${id}` : `/explore/${id}`;
    return `https://www.xiaohongshu.com${path}?xsec_token=${encodeToken(token)}&xsec_source=${channel}`;
  }
  return `https://www.xiaohongshu.com/explore/${id}`;
}

export function openExternalHref(url: string): string {
  return xhsNoteHref(url) ?? url;
}

function opensNote(url: string): boolean {
  return Boolean(xhsNoteHref(url)?.includes('xsec_token='));
}

type SearchSource = {
  platform: string;
  url: string;
  read_status?: string;
  excerpt?: string | null;
};

function evidenceQuality(source: SearchSource): number {
  if (source.read_status === 'readable' && source.excerpt?.trim()) return 2;
  return source.excerpt?.trim() ? 1 : 0;
}

export function keepOpenableXhsSource<T extends SearchSource>(current: T, incoming: T): T {
  if (current.platform !== 'xiaohongshu' || incoming.platform !== 'xiaohongshu') return incoming;
  const evidence = evidenceQuality(current) > evidenceQuality(incoming) ? current : incoming;
  const url = opensNote(current.url) && !opensNote(incoming.url) ? current.url : incoming.url;
  return { ...evidence, url };
}
