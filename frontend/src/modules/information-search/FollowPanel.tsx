import { accountStatus, batchNames, invalidName, isNameList, planFollows, submitFollows, type BatchResult } from './wechatFollowPlan';
import PublisherTopics from './PublisherTopics';
import WechatFollowSchedule from './WechatFollowSchedule';
import { followStatus } from './followStatus';
import { LinkBookmark } from '../information-library/Organization';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useAuth } from '../accounts/AuthProvider';
import { QRCodeSVG } from 'qrcode.react';
import { Sparkles } from 'lucide-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { ApiError, errorMessage, request } from '../../shared/http';
import { immediateWrite, offlineWrite } from './immediateWrite';
import { formatDate } from '../../shared/format';
import type { components } from './api.generated';

type FollowInput = components['schemas']['FollowInput'];
type FollowList = components['schemas']['FollowList'];
type AccountMatch = components['schemas']['WechatAccountMatch'];
type Candidate = { name: string; school: string; department: string; index: number };
const path = '/information-search/follows';
export const personalWechatKey = ['information-follows', 'personal-wechat', 'follows'];
export async function fetchPersonalWechat({signal}: {signal: AbortSignal}, expectedUser?: string) {
  const rows = await request<components['schemas']['FollowedAccount'][]>('/information-search/wechat-accounts', {signal, expectedUser});
  if (!Array.isArray(rows) || rows.some(row => typeof row?.id !== 'string'
      || typeof row.label !== 'string' || typeof row.target !== 'string')) throw new Error('公众号列表读取失败。');
  return rows;
}
export const sourceFollowsKey = ['information-follows', 'management'];

export async function fetchSourceFollows(signal:AbortSignal, expectedUser?:string) {
  const data = await request<FollowList>(path, {signal, expectedUser});
  // This query is shared by the connection panel and the inbox. Keep a
  // malformed response out of the cache so neither observer crashes on it.
  if (!Array.isArray(data?.follows) || data.follows.some(row =>
    !row || typeof row.id !== 'string' || !Array.isArray(row.evidence))) {
    throw new Error('关注列表读取失败。');
  }
  return data;
}

type LookupMode = NonNullable<components['schemas']['WechatAccountLookup']['mode']>;
async function lookupAccounts(query: string, mode: LookupMode = 'account', expectedUser?: string, signal?: AbortSignal,
                              originalName?: string) {
  const items = await request<AccountMatch[]>('/information-search/wechat-account-lookup', {
    method: 'POST', body: JSON.stringify({ query, mode, ...(originalName ? { original_name: originalName } : {}) }),
    expectedUser, signal,
  });
  // An incomplete candidate list cannot establish that an exact name is unique.
  if (!Array.isArray(items) || items.some(item => !publisherId(item?.publisher_id)
      || typeof item.label !== 'string' || !item.label.trim() || !draftOriginal(item.url))) {
    throw new ApiError('FOLLOW_TEMPORARILY_UNAVAILABLE', 503);
  }
  return items;
}

function followAccount(match: AccountMatch, expectedUser?: string) {
  return request<{ id: string }>('/information-search/wechat-article-follows', {
    method: 'POST', expectedUser, body: JSON.stringify({
      url: match.url, enable_on_create: true, recurring_on_create: true, expected_publisher_id: match.publisher_id,
    }),
  });
}

function exactMatch(name: string, matches: AccountMatch[]) {
  // Search can suggest related names. Auto-follow only the exact displayed name.
  const expected = name.trim().normalize('NFC');
  const exact = matches.filter(match => match.label.trim().normalize('NFC') === expected);
  return exact.length === 1 ? exact[0] : undefined;
}

function BatchWechatFollow({ changed, follows, accounts, initialInput, close }: {
  initialInput: string; close: () => void;
  changed: () => Promise<void>; follows: FollowList['follows']; accounts: components['schemas']['FollowedAccount'][];
}) {
  const owner = useAuth().user?.id;
  const [input, setInput] = useState(initialInput);
  const [rows, setRows] = useState<BatchResult[]>([]);
  const skipped = useRef(new Set<string>());
  const names = [...new Set(batchNames(input))];
  const [offline, setOffline] = useState(false);
  const batchAction = {
    ...immediateWrite,
    onMutate() {
      setOffline(!navigator.onLine);
      immediateWrite.onMutate();
    },
  };
  const check = useMutation({
    ...batchAction,
    mutationFn: async (names: string[]) => {
      const results: BatchResult[] = [];
      const seen = new Set<string>();
      for (let index = 0; index < names.length; index += 3) {
        const group: BatchResult[] = await Promise.all(names.slice(index, index + 3).map(async name => {
          try {
            const match = exactMatch(name, await lookupAccounts(name, 'account', owner));
            return match ? { name, match } : { name, message: '待确认，未找到唯一同名账号。' };
          } catch (error) {
            return { name, message: `待确认。${accountError(error)}`, verificationUrl: verificationUrl(error),
              retryByName: retryNameLookup(error) };
          }
        }));
        for (const row of group) {
          if (row.match && seen.has(row.match.publisher_id)) {
            results.push({ name: row.name, message: '与本批另一行相同。' });
          } else {
            if (row.match) seen.add(row.match.publisher_id);
            results.push(skipped.current.has(row.name) ? { ...row, excluded: true } : row);
          }
        }
        setRows([...results]);
      }
    },
  });
  const add = useMutation({
    ...batchAction,
    mutationFn: (confirmed: BatchResult[]) => submitFollows(confirmed, follows, accounts,
      match => followAccount(match, owner),
      error => ({ message: accountError(error), verificationUrl: verificationUrl(error) }), draftOriginal),
    onSuccess: async result => { await changed(); setRows(result); },
  });
  const verify = useMutation({
    ...batchAction,
    mutationFn: async (row: BatchResult): Promise<BatchResult> => {
      const { name, verificationUrl: url } = row;
      if (!url || !owner) return row;
      try {
        const results = await lookupAccounts(row.retryByName ? name : url, 'account', owner, undefined,
          row.retryByName ? undefined : name);
        const match = exactMatch(name, results.filter(item => draftOriginal(item.url) === url));
        if (!match || (row.match && row.match.publisher_id !== match.publisher_id)) {
          return { name, message: '未核实为同名公众号，未添加关注。' };
        }
        if (rows.some(other => other !== row && other.match?.publisher_id === match.publisher_id)) {
          return { name, message: '与本批另一行相同。' };
        }
        return { name, match, excluded: row.excluded };
      } catch (error) {
        if (readInterrupted(error)) return { ...row, message: '读取中断，可重试这篇原文。' };
        return verificationUrl(error) === url && retryNameLookup(error) === Boolean(row.retryByName)
          ? { ...row, message: '工作台仍未读到原文。你能在浏览器阅读就无需再验证。' }
          : { name, message: accountError(error) };
      }
    },
    onSuccess: (result, prior) => setRows(current => current.map(row => row === prior ? result : row)),
  });
  const busy = check.isPending || add.isPending || verify.isPending;
  const { count, labels, selectable } = planFollows(rows, follows, accounts);
  const invalid = names.some(invalidName);
  return <>
    <form className="information-filters" onSubmit={event => {
      event.preventDefault();
      if (owner && !busy && !invalid && names.length) {
        setRows([]);
        check.mutate(names);
      }
    }}>
      <label>公众号名称列表<textarea autoFocus value={input} disabled={busy}
        placeholder="保研人、清华研招"
        onChange={event => {
          if (!event.target.value.trim()) skipped.current.clear();
          setInput(event.target.value);
          setRows([]);
          setOffline(false);
          }} /></label>
      <button type="button" className="button button--secondary" disabled={busy} onClick={close}>返回单个搜索</button>
      <button type="submit" className="button button--secondary" disabled={!owner || busy || !names.length || invalid}>
        {check.isPending ? `已核对 ${rows.length}/${names.length}` : '核对公众号'}
      </button>
    </form>
    {offline && <p role="alert">{offlineWrite.message}</p>}
    {!rows.length && !invalid && names.length > 0 &&
      <p role="status" style={{overflowWrap:'anywhere'}}>待核对 {names.length} 个公众号 · {names.join('、')}</p>}
    {invalid && <p role="status">请只填写公众号名称，每个 2 至 96 字。</p>}
    {rows.length > 0 && <ul aria-label="公众号导入结果">{rows.map((row, index) => <li key={row.name}>
      {selectable.has(row) && <input type="checkbox" aria-label={`关注${row.name}`} checked={!row.excluded} disabled={busy}
        onChange={event => {
          const excluded = !event.target.checked;
          if (excluded) skipped.current.add(row.name);
          else skipped.current.delete(row.name);
          setRows(current => current.map(item => item === row ? { ...row, excluded } : item));
        }} />}
      <strong>{row.match?.label ?? row.name}</strong> · {labels[index]}
      {row.verificationUrl && <VerificationActions url={row.verificationUrl} label="重试核对"
        disabled={!owner || busy} onRetry={() => verify.mutate(row)} />}
    </li>)}</ul>}
    {!check.isPending && count > 0 && <button type="button" className="button button--secondary" disabled={!owner || busy} onClick={() => add.mutate(rows)}>
      {add.isPending ? '正在加入定时关注…' : `一键关注 ${count} 个`}
    </button>}
  </>;
}
function originalUrl(url: unknown) {
  if (typeof url !== 'string' || url.length > 2000 || /[\p{Cc}\s\\#]/u.test(url)
      || !/^https:\/\/mp\.weixin\.qq\.com\/s(?:\/[a-zA-Z0-9_-]+)?(?:\?.*)?$/.test(url)) return;
  const parsed = new URL(url);
  if (parsed.pathname === '/s') {
    // Long-form originals must identify one article. The connector treats + literally.
    const params = new URLSearchParams(parsed.search.replace(/\+/g, '%2B'));
    const valid = (key: string, pattern: RegExp) => params.getAll(key).length === 1 && pattern.test(params.get(key)!);
    if (!valid('__biz', /^[a-zA-Z0-9_+/=-]{1,80}$/) || !valid('mid', /^\d{1,20}$/) || !valid('idx', /^\d{1,4}$/)) return;
  }
  return url;
}

function readInterrupted(error: unknown) {
  return error === offlineWrite || error instanceof TypeError || (error instanceof ApiError && [502, 503, 504].includes(error.status)
    && ['REQUEST_FAILED', 'FOLLOW_TEMPORARILY_UNAVAILABLE', 'WEB_UNAVAILABLE', 'WEB_PAGE_UNAVAILABLE',
      'OFFICIAL_CONNECTION_FAILED'].includes(error.code));
}

function verificationUrl(error: unknown) {
  if (!(error instanceof ApiError) || error.code !== 'VERIFICATION_REQUIRED') return;
  return draftOriginal(error.verificationLookupUrl ?? error.verificationUrl);
}

function retryNameLookup(error: unknown) {
  return error instanceof ApiError && error.code === 'VERIFICATION_REQUIRED' &&
    !!draftOriginal(error.verificationLookupUrl);
}

// Keep only public article identifiers. Personal share parameters and
// session fields must never enter the tab's draft.
function draftOriginal(input: unknown) {
  const value = originalUrl(input);
  if (!value) return;
  const url = new URL(value);
  const params = new URLSearchParams(url.search.replace(/\+/g, '%2B'));
  const kept = new URLSearchParams();
  for (const [key, pattern] of [
    ['__biz', /^[a-zA-Z0-9_+/=-]{1,80}$/], ['mid', /^\d{1,20}$/], ['idx', /^\d{1,4}$/],
    ['sn', /^[a-zA-Z0-9_-]{1,128}$/], ['chksm', /^[a-zA-Z0-9_-]{1,256}$/],
  ] as const) {
    const values = params.getAll(key);
    if (values.length > 1 || (values.length && !pattern.test(values[0]))) return;
    if (values.length) kept.set(key, values[0]);
  }
  const query = kept.toString();
  return url.origin + url.pathname + (query ? '?' + query : '');
}

const draftLifetime = 10 * 60_000;
type PendingLookup = { name: string; url: string; expires: number; publisher?: string; retryByName?: boolean };
function publisherId(value: unknown): value is string {
  return typeof value === 'string' && /^[a-zA-Z0-9_+/=-]{1,80}$/.test(value);
}
function accountName(value: unknown): value is string {
  return typeof value === 'string' && value.trim() === value && value.length >= 2 && value.length <= 96
    && !/https?:|[\p{Cc}]/iu.test(value);
}

function restoreLookup(key?: string): PendingLookup | undefined {
  if (!key) return;
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return;
    const value = JSON.parse(raw);
    const now = Date.now();
    const url = draftOriginal(value?.url);
    if (url && url === value.url && accountName(value.name) && Number.isSafeInteger(value.expires)
        && (value.retryByName === undefined || (value.retryByName === true && value.publisher === undefined))
        && (value.publisher === undefined || publisherId(value.publisher))
        && value.expires > now && value.expires <= now + draftLifetime) return value;
  } catch { /* Disabled storage or invalid data. */ }
  try { sessionStorage.removeItem(key); } catch { /* Optional storage. */ }
}

function accountError(error: unknown) {
  if (error === offlineWrite) return offlineWrite.message;
  if (error instanceof ApiError) {
    if (error.code === 'VERIFICATION_REQUIRED') return verificationUrl(error) ? '工作台暂未读到微信原文。' : '暂未获取原文链接，请稍后重试。';
    if (error.code === 'FOLLOW_TARGET_INVALID' || error.code === 'FOLLOW_ARTICLE_UNAVAILABLE') return '这篇原文的发布账号暂未核实，可以换一篇公开原文。';
    if (['MODEL_NOT_CONFIGURED', 'MODEL_INSUFFICIENT_BALANCE'].includes(error.code))
      return '暂时无法按名称查找，可以粘贴公开原文链接。';
  }
  return errorMessage(error);
}

function showDate(seconds: number) {
  return formatDate(new Date(seconds * 1000).toISOString());
}

function wechatCheckFailure(follow: components['schemas']['Follow']) {
  const reasons: Record<string, string> = {
    FOLLOW_NO_VERIFIED_ARTICLES: '未找到可核实的新文章',
    FOLLOW_REVIEWED_HISTORY_ONLY: '公开栏目暂无新文章',
    FOLLOW_PUBLICATION_TIME_UNAVAILABLE: '未能确认文章发布时间',
    FOLLOW_SOURCE_BUSY: '来源繁忙',
    FOLLOW_ACCOUNT_STATUS_UNAVAILABLE: '暂时无法核实工作台账号状态',
    FOLLOW_TEMPORARILY_UNAVAILABLE: '暂时无法读取来源',
  };
  const reason = reasons[follow.error ?? ''] ?? '暂未取得结果';
  return `${reason}。${follow.due ? `下次查新：${showDate(follow.due)}。` : ''}`;
}

function verificationMessage(follow: components['schemas']['Follow']) {
  const check = follow.verification;
  if (!check?.rechecking && follow.error === 'FOLLOW_TEMPORARILY_UNAVAILABLE') return '读取中断，已保留待收文章。';
  if (!check?.rechecking) return originalUrl(check?.url)
    ? '工作台暂未读到原文，打开后返回即可重试。'
    : '暂未获取原文链接，稍后可重新查新。';
  if (!follow.error) return check.url ? '已安排重新查新，将重读这篇原文。' : '已安排重新查新，将重新查找公众号文章。';
  return follow.error === 'FOLLOW_SOURCE_BUSY'
    ? wechatCheckFailure(follow)
    : `已重试，${wechatCheckFailure(follow)}`;
}

// Returning to the tab authorizes one retry, never proof of access. The
// server must still verify the article and publisher before saving anything.
function VerificationActions({ url, disabled, label, onRetry, prompt }: {
  url?: string; disabled: boolean; label: string; onRetry: () => void;
  prompt?: { current: string };
}) {
  const popup = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);
  useLayoutEffect(() => {
    const panel = popup.current;
    if (!panel || !prompt || !url || disabled || !panel.showPopover) return;
    if (prompt.current === url && !panel.matches(':popover-open')) return;
    if (!panel.matches(':popover-open')) panel.showPopover();
    prompt.current = url;
    setExpanded(true);
    panel.querySelector('a')?.focus({ preventScroll: true });
  }, [prompt, url, disabled]);
  const armed = useRef(false);
  const left = useRef(false);
  const [waiting, setWaiting] = useState(false);
  function retry() {
    armed.current = false;
    popup.current?.hidePopover?.();
    setWaiting(false);
    if (!disabled) onRetry();
  }
  useLayoutEffect(() => {
    if (!waiting) return;
    const away = () => { left.current = true; };
    const back = () => {
      if (document.hidden) away();
      else if (!disabled && armed.current && left.current && document.hasFocus()) retry();
    };
    // A different verification may have been pending when focus returned.
    back();
    window.addEventListener('blur', away);
    window.addEventListener('focus', back);
    document.addEventListener('visibilitychange', back);
    return () => {
      window.removeEventListener('blur', away);
      window.removeEventListener('focus', back);
      document.removeEventListener('visibilitychange', back);
    };
  }, [waiting, disabled, onRetry]);
  const actions = <>
    {url && <a href={url} target="_blank" rel="noreferrer" onClick={() => {
      left.current = false;
      armed.current = true;
      setWaiting(true);
    }}>打开微信原文</a>}
    {waiting && <span role="status">返回后自动重试一次</span>}
    <button type="button" className="button button--secondary" disabled={disabled} onClick={retry}>{label}</button>
  </>;
  if (!prompt || !url) return actions;
  return <>
    {!expanded && <>
      {actions}
      {typeof HTMLElement.prototype.showPopover === 'function' &&
        <button type="button" className="button button--secondary" onClick={() => {
          popup.current?.showPopover();
          setExpanded(true);
          popup.current?.querySelector('a')?.focus();
        }}>查看读取说明</button>}
    </>}
    <div ref={popup} popover="auto" role="dialog" aria-label="微信原文读取说明"
      onToggle={event => setExpanded(event.currentTarget.matches(':popover-open'))}
      style={{position:'fixed', inset:0, margin:'auto', boxSizing:'border-box', width:'min(390px, 92vw)',
        maxHeight:'85dvh', overflow:'auto', border:'1px solid #cedeDA', borderRadius:16, padding:20,
        color:'#183934', background:'white', boxShadow:'0 12px 48px #153d3838'}}>
      <div style={{display:'flex', alignItems:'center', justifyContent:'space-between'}}>
        <strong style={{fontSize:18}}>微信原文读取说明</strong>
        <button type="button" className="icon-button" aria-label="关闭原文读取说明"
          onClick={() => popup.current?.hidePopover()}>×</button>
      </div>
      <p style={{margin:'12px 0 16px', lineHeight:1.6}}>能看到文章就直接返回，无需验证。只有微信弹出验证时才需要操作。返回后工作台会自动重试一次。</p>
      <div style={{display:'flex', flexWrap:'wrap', alignItems:'center', gap:12}}>{actions}</div>
    </div>
  </>;
}

export default function FollowPanel({ discovery, candidates, initialOpen=false, embedded=false, wechatOnly=false, accountsOnly=false, connectionOnly=false, focusVerificationId }: { discovery: string; focusVerificationId?: string; candidates: Candidate[]; initialOpen?: boolean; embedded?: boolean; wechatOnly?: boolean; accountsOnly?: boolean; connectionOnly?: boolean }) {
  const owner = useAuth().user?.id;
  const activeLookup = useRef<AbortController | null>(null);
  const promptedArticle = useRef('');
  useLayoutEffect(() => () => activeLookup.current?.abort(), [owner]);
  const [opened, setOpened] = useState(initialOpen);
  // AuthProvider clears baoyan.* drafts on logout and account changes.
  const draftKey = owner && connectionOnly ? 'baoyan.wechat.pending.' + owner : undefined;
  const [restored, setRestored] = useState(() => restoreLookup(draftKey));
  const [confirmedId, setConfirmedId] = useState<string>();
  const [account, setAccount] = useState(restored?.name ?? '');
  const [expired, setExpired] = useState(false);
  function expiredReturn() {
    // A tab can stay mounted while the user is away. Check the live deadline
    // before resuming and again before acting on a slow original response.
    if (!restored || restored.expires > Date.now()) return false;
    resetLookup();
    setExpired(true);
    return true;
  }
  function forgetStoredDraft() {
    if (draftKey) try { sessionStorage.removeItem(draftKey); } catch { /* Optional storage. */ }
  }
  function clearDraft() {
    setRestored(undefined);
    forgetStoredDraft();
  }
  function saveDraft(name: string, original: string, publisher?: string, expires = Date.now() + draftLifetime, retryByName = false) {
    const url = draftOriginal(original);
    if (!owner || !url || !accountName(name) || (publisher !== undefined && !publisherId(publisher))) return;
    const draft = { name, url, publisher, expires, retryByName: retryByName || undefined };
    setRestored(draft);
    if (draftKey) try { sessionStorage.setItem(draftKey, JSON.stringify(draft)); } catch { /* Storage is optional. */ }
  }
  const [alternate, setAlternate] = useState('');
  const [batchInput, setBatchInput] = useState<string>();
  const [lookupMode, setLookupMode] = useState<LookupMode>('account');
  const byTopic = lookupMode === 'topic';
  const [topic, setTopic] = useState('');
  const [candidate, setCandidate] = useState('');
  const [zhihuQuery, setZhihuQuery] = useState('');
  const cache = useQueryClient();
  const data = useQuery({
    queryKey: sourceFollowsKey,
    queryFn: ({signal}) => fetchSourceFollows(signal, owner),
    enabled: opened || embedded,
    refetchInterval: query => query.state.data?.follows.some(follow => follow.verification?.rechecking
      && !follow.error) ? 3000 : 60000,
  });
  const verificationTarget = useRef<HTMLDivElement>(null);
  const focusHandled = useRef(false);
  useEffect(() => {
    if (!focusVerificationId || focusHandled.current || data.isPending || data.isFetching) return;
    // Dialog.showModal runs in the parent's effect. Wait until focus can enter it.
    const frame = requestAnimationFrame(() => {
      focusHandled.current = true;
      const group = verificationTarget.current;
      const dialog = group?.closest('dialog[open]');
      if (!group || !dialog) return;
      // Don't steal focus if the user has started managing another subscription.
      const active = document.activeElement;
      if (active && active !== dialog && dialog.contains(active) && !active.closest('.dialog-heading')) return;
      const action = group.querySelector<HTMLElement>('a[href], button:enabled');
      (action ?? group).focus({ preventScroll: true });
      (group.closest('article') ?? group).scrollIntoView({ block: 'start', inline: 'nearest' });
    });
    return () => cancelAnimationFrame(frame);
  }, [focusVerificationId, data.isPending, data.isFetching]);
  const accountList = accountsOnly || connectionOnly;
  const personal = useQuery({ queryKey: personalWechatKey, queryFn: context => fetchPersonalWechat(context, owner),
    retry:false, enabled: accountList, refetchOnMount: restored?.publisher ? 'always' : true });
  const changed = async () => {
    // An initial list request has no data yet. Invalidating alone can reuse
    // its pre-save response and leave a new subscription invisible.
    await cache.cancelQueries({ queryKey: personalWechatKey, exact: true });
    await cache.invalidateQueries({ queryKey: ['information-follows'] });
  };
  const add = useMutation({
    mutationFn: (body: FollowInput) => request(path, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: changed,
  });
  const lookup = useMutation({
    ...immediateWrite,
    mutationFn: async ({ query, mode, original, signal, alternate }: {
      query: string; mode: typeof lookupMode; original?: string; signal: AbortSignal; alternate: boolean;
    }) => {
      const reviewed = !!original && !alternate && restored?.retryByName && original === restored.url && query === restored.name;
      const items = await lookupAccounts(reviewed ? query : original ?? query, mode, owner, signal,
        original && !reviewed && accountName(query) ? query : undefined);
      signal.throwIfAborted();
      const matching = original ? items.filter(match => (reviewed ? draftOriginal(match.url) : match.url) === original &&
        (!restored?.publisher || match.publisher_id === restored.publisher)) : items;
      if (original && !reviewed && mode === 'account' && accountName(query) && !exactMatch(query, matching)) {
        return {query, mode, items: [], signal};
      }
      return {query, mode, items: matching, signal};
    },
    onError: (error, {query, mode, original, signal}) => {
      if (signal.aborted || (original && expiredReturn())) return;
      const challenge = verificationUrl(error);
      if (!challenge || (original && original !== challenge) || mode !== 'account') return;
      // Another article changes the link, never the publisher or the return deadline.
      saveDraft(query, challenge, original ? restored?.publisher : undefined, original ? restored?.expires : undefined,
        retryNameLookup(error) || (!!original && !!restored?.retryByName));
    },
    onSuccess: async ({query, mode, items, signal}, {original, alternate}) => {
      if (signal.aborted || (original && expiredReturn())) return;
      const match = mode === 'account' && owner && exactMatch(query, items);
      if (match) await addAccount.mutateAsync(match).catch(() => undefined);
      else if (!original || !restored?.publisher) clearDraft();
      // A changed original is no longer a pending verification. Keep the pin
      // in this form for another attempt, but do not restore it on reload.
      else if (!alternate) forgetStoredDraft();
    },
  });
  const addAccount = useMutation({
    ...immediateWrite,
    mutationFn: (match: AccountMatch) => followAccount(match, owner),
    onSuccess: () => {
      if (activeLookup.current && !activeLookup.current.signal.aborted) clearDraft();
      return changed();
    },
    onError: (error, match) => {
      if (accountList && owner && activeLookup.current && !activeLookup.current.signal.aborted &&
          error !== offlineWrite && readInterrupted(error)) return changed();
      if (owner && activeLookup.current && !activeLookup.current.signal.aborted && !readInterrupted(error)) {
        clearDraft();
        // The server can request verification again while saving. Pin both
        // the public original and its verified publisher for the return trip.
        const challenge = verificationUrl(error);
        if (lookupMode === 'account' && challenge && challenge === draftOriginal(match.url) &&
            exactMatch(account, [match]) && publisherId(match.publisher_id)) {
          saveDraft(account.trim(), challenge, match.publisher_id, restored?.expires);
        }
      }
    },
  });
  // A POST may have committed before the connection broke or the page was
  // reloaded. Only a fresh account list with the pinned publisher can settle it.
  const uncertain = addAccount.isError && addAccount.error !== offlineWrite && readInterrupted(addAccount.error);
  const publisher = uncertain ? addAccount.variables.publisher_id : lookup.isIdle ? restored?.publisher : undefined;
  const confirmed = accountList && owner && publisher && personal.isFetchedAfterMount && personal.isSuccess &&
    !personal.isFetching ? personal.data.find(item => item.target === 'biz:' + publisher) : undefined;
  useLayoutEffect(() => {
    if (!confirmed || addAccount.isPending || lookup.isPending) return;
    setConfirmedId(confirmed.id);
    clearDraft();
    if (uncertain) addAccount.reset();
  }, [confirmed, addAccount.isPending, lookup.isPending, uncertain]);
  const savedFollow = data.data?.follows.find(follow => follow.id === (addAccount.data?.id ?? confirmedId));
  const savedAccount = addAccount.isSuccess ? addAccount.variables.url : confirmedId && savedFollow?.id;
  const discover = useMutation({
    mutationFn: (value: string) => request('/information-search/wechat-discoveries', {
      method: 'POST', body: JSON.stringify({topic: value}),
    }),
    onSuccess: () => { setTopic(''); return changed(); },
  });
  const toggle = useMutation({
    ...immediateWrite,
    mutationFn: ({ id, enabled, recurring }: { id: string; enabled: boolean; recurring?: boolean }) => request(`${path}/${id}`, {
      method: 'PATCH', expectedUser: owner, body: JSON.stringify({ enabled, recurring }),
    }),
    onSuccess: changed,
  });
  const resume = useMutation({
    ...immediateWrite,
    mutationFn: ({ id, token, publicColumn }: { id: string; token: string; url?: string; publicColumn?: boolean }) => request(`${path}/${id}/resume-verification`, {
      method: 'POST', expectedUser: owner, body: JSON.stringify({ token, public_column: publicColumn }),
    }),
    onSuccess: changed,
    onError: error => {
      if (error instanceof ApiError && error.code === 'FOLLOW_VERIFICATION_CHANGED') return changed();
    },
  });
  const remove = useMutation({
    ...immediateWrite,
    mutationFn: (id: string) => request(`${path}/${id}`, { method: 'DELETE', expectedUser: owner }),
    onSuccess: () => { addAccount.reset(); return changed(); },
  });
  const staleResume = resume.error instanceof ApiError && resume.error.code === 'FOLLOW_VERIFICATION_CHANGED';
  const error = discover.error || add.error || (!staleResume && resume.error);
  const follows = data.data?.follows.filter(follow => !wechatOnly || follow.platform === 'wechat') ?? [];
  const listed = accountList ? follows.filter(follow => personal.data?.some(account => account.id === follow.id)) : follows;
  const matches = lookup.data?.query === account.trim() && lookup.data.mode === lookupMode ? lookup.data.items : undefined;
  const pending = lookup.isIdle && restored && restored.expires > Date.now() ? restored : undefined;
  const interrupted = lookup.isError && readInterrupted(lookup.error) ? originalUrl(lookup.variables.original) : undefined;
  const challenge = verificationUrl(lookup.error ?? addAccount.error) ?? interrupted ?? pending?.url;
  const expectedArticle = addAccount.isError ? addAccount.variables?.url : lookup.variables?.original;
  const articleToVerify = !expectedArticle || draftOriginal(expectedArticle) === challenge ? challenge : undefined;
  const retryByName = lookupMode === 'account' && accountName(account.trim()) &&
    lookup.variables?.query === account.trim();
  // A refreshed column can point to a different article. Never follow the new
  // link implicitly or let a retry drop an already verified publisher.
  const changedColumn = retryByName && lookup.isError && !!challenge && !articleToVerify &&
    restored?.retryByName && !restored.publisher && restored.url === expectedArticle &&
    restored.name === account.trim() && !lookup.variables.alternate;
  const allowOriginalLookup = lookup.isError && !lookup.variables.original && lookup.error instanceof ApiError
    && ((lookup.error.code === 'VERIFICATION_REQUIRED' && !articleToVerify) ||
      ['MODEL_NOT_CONFIGURED', 'MODEL_INSUFFICIENT_BALANCE', 'FOLLOW_TEMPORARILY_UNAVAILABLE',
        'WEB_UNAVAILABLE', 'WEB_PAGE_UNAVAILABLE'].includes(lookup.error.code));
  const allowAlternate = retryByName && !addAccount.isPending &&
    (allowOriginalLookup || changedColumn || (lookup.isError && !!articleToVerify && !!lookup.variables.original) ||
      (lookup.isSuccess && matches && !exactMatch(account.trim(), matches)));
  const otherArticle = draftOriginal(alternate.trim());
  const multiple = lookupMode === 'account' && isNameList(account);
  function openBatch(text: string) {
    resetLookup();
    setBatchInput(text);
  }
  function startLookup(original?: string, alternate = false) {
    if (!owner || lookup.isPending || addAccount.isPending || (original && expiredReturn())) return;
    setExpired(false);
    setConfirmedId(undefined);
    if (!original) {
      promptedArticle.current = '';
      clearDraft();
    }
    activeLookup.current?.abort();
    activeLookup.current = new AbortController();
    setAlternate('');
    lookup.mutate({ query: account.trim(), mode: lookupMode, original: byTopic ? undefined : original, alternate, signal: activeLookup.current.signal });
  }
  function resetLookup() {
    promptedArticle.current = '';
    setConfirmedId(undefined);
    setExpired(false);
    clearDraft();
    activeLookup.current?.abort();
    setAlternate('');
    lookup.reset();
    addAccount.reset();
  }
  const content = <>
    {!accountsOnly && !connectionOnly && <p><Link to="/notices">查看院校官网订阅</Link></p>}
    {data.isPending && <p role="status">正在读取关注列表…</p>}
    {data.isError && <p role="alert">{errorMessage(data.error)}{' '}
      <button type="button" disabled={data.isFetching} onClick={() => void data.refetch()}>
        {data.isFetching ? '正在读取关注列表…' : '重试读取关注列表'}
      </button>
    </p>}
    {data.data && <>
      {batchInput !== undefined ? <BatchWechatFollow key={owner} initialInput={batchInput}
        close={() => { setBatchInput(undefined); setAccount(''); }}
        changed={changed} follows={data.data.follows} accounts={personal.data ?? []} />
      : <form className={connectionOnly ? 'wechat-lookup' : 'information-filters'} onSubmit={event => {
        event.preventDefault();
        if (multiple) { openBatch(account); return; }
        if (account.trim().length >= 2 && !lookup.isPending && !addAccount.isPending) {
          addAccount.reset();
          startLookup();
        }
      }}>
        <label>查找方式<select value={lookupMode} disabled={addAccount.isPending} onChange={event => {
          resetLookup();
          setAccount('');
          setLookupMode(event.target.value as LookupMode);
        }}>
          <option value="account">按名称</option><option value="topic">AI 找号</option><option value="article">文章标题</option>
        </select></label>
        <label>{byTopic ? '感兴趣的类型' : lookupMode === 'article' ? '文章标题或原文链接' : '公众号名称'}
          <input value={account} maxLength={byTopic ? 60 : 2000} disabled={addAccount.isPending} placeholder={byTopic ? '如 计算机保研' : lookupMode === 'article' ? '输入文章标题，也可粘贴微信原文链接' : '输入完整公众号名称'}
            onPaste={event => {
              const text = event.clipboardData.getData('text');
              if (lookupMode !== 'account' || !/[\r\n]/u.test(text.trim())) return;
              event.preventDefault();
              const field = event.currentTarget;
              openBatch(account.slice(0, field.selectionStart ?? 0) + text + account.slice(field.selectionEnd ?? account.length));
            }}
            onChange={event => { resetLookup(); setAccount(event.target.value); }} />
        </label>
        <button type="submit" className={connectionOnly ? 'button button--primary' : 'button button--secondary'} disabled={account.trim().length < 2 || lookup.isPending || addAccount.isPending}>
          {byTopic && <Sparkles size={16} aria-hidden="true" />}
          {lookup.isPending ? (byTopic ? '正在查找相关公众号…' : '正在处理公众号…') : byTopic ? '推荐公众号' : multiple ? '查看待关注名单' : lookupMode === 'account' ? '搜索并关注' : '搜索公众号'}
        </button>
        {lookupMode === 'account' && !multiple && <button type="button" className="button button--secondary"
          disabled={lookup.isPending || addAccount.isPending} onClick={() => openBatch('')}>批量关注</button>}
      </form>}
      {expired && <p role="status">本次查找已超时，请重新搜索公众号。</p>}
      {pending && <p role="status">「{pending.name}」{pending.publisher ? '关注结果待确认' : '上次查找未完成'}，打开原文后返回可重试。</p>}
      {lookup.isError && <p role="alert">{!byTopic && '关注未完成。'}{changedColumn ? '最新文章已变更，请重新查找公众号。'
        : interrupted ? '读取中断，可重试这篇原文。'
        : articleToVerify && lookup.variables.original === articleToVerify
          ? '工作台仍未读到原文。你能在浏览器阅读就无需再验证。' : accountError(lookup.error)}</p>}
      {changedColumn && <button type="button" className="button button--secondary"
        disabled={!owner || addAccount.isPending}
        onClick={() => { if (!expiredReturn()) startLookup(); }}>重新按名称查找并关注</button>}
      {uncertain && <p role="alert">关注结果待确认，请查看已关注列表。</p>}
      {addAccount.isError && !uncertain && <p role="alert">关注未成功。{articleToVerify && lookup.variables?.original === articleToVerify
        ? '工作台仍未读到原文。你能在浏览器阅读就无需再验证。' : accountError(addAccount.error)}</p>}
      {articleToVerify && <div className="information-actions">
        <VerificationActions key={JSON.stringify([owner, account, lookupMode, articleToVerify, embedded || opened])}
          prompt={!pending && !interrupted && (embedded || opened) ? promptedArticle : undefined}
          url={articleToVerify} label={byTopic && !addAccount.isError ? '重试查找' : '重试关注'} disabled={!owner || lookup.isPending || addAccount.isPending}
          onRetry={() => {
            if (expiredReturn()) return;
            if (addAccount.isError && addAccount.variables && !restored?.publisher) {
              addAccount.mutate({...addAccount.variables, url: articleToVerify});
            } else {
              addAccount.reset();
              startLookup(articleToVerify, lookup.variables?.alternate);
            }
          }}/>
      </div>}
      {allowAlternate && <details open={allowOriginalLookup || lookup.variables?.alternate}>
        <summary>{allowOriginalLookup ? '用公众号原文核验' : '换一篇同号原文核验'}</summary>
        <form className="information-filters" onSubmit={event => {
          event.preventDefault();
          if (otherArticle && otherArticle !== draftOriginal(expectedArticle)) startLookup(otherArticle, true);
        }}>
          <label>「{account.trim()}」的公开原文
            <input value={alternate} type="url" maxLength={2000} placeholder="微信文章链接"
              onChange={event => setAlternate(event.target.value)} />
          </label>
          <button className="button button--secondary" type="submit"
            disabled={!otherArticle || otherArticle === draftOriginal(expectedArticle)}>核验同名公众号并关注</button>
        </form>
      </details>}
      {addAccount.isSuccess && <p role="status">「{savedFollow?.label ?? addAccount.variables.label}」{accountStatus(savedFollow)}。</p>}
      {confirmedId && !addAccount.isSuccess && savedFollow && <p role="status">「{savedFollow.label}」{accountStatus(savedFollow)}。</p>}
      {lookup.isSuccess && matches && !matches.length && <p role="status">{byTopic ? '暂未找到相关公众号。' : retryByName && lookup.variables?.original
        ? '未核实为同名公众号，未添加关注。'
        : '未添加关注，暂未找到可核实的账号。可试试公众号完整名称，或粘贴公开原文链接。'}</p>}
      {!savedAccount && lookupMode === 'account' && matches && matches.length > 0 && !exactMatch(account.trim(), matches)
        && <p role="status">请核对下面的账号，再选择要关注的公众号。</p>}
      {(byTopic || !accountList || !savedAccount) && matches?.map(match => {
        const saved = savedAccount === match.url || (byTopic && personal.data?.some(item => item.target === 'biz:' + match.publisher_id));
        return <article className="wechat-result" key={match.url}>
        <h3>{match.label}</h3>
        <p>{match.official_evidence_url
          ? <a target="_blank" rel="noreferrer" href={match.official_evidence_url}>查看院校官方认证来源</a>
          : '微信发布者已核验'}</p>
        {byTopic ? <p style={{overflowWrap:'anywhere'}}><a target="_blank" rel="noreferrer" href={draftOriginal(match.url)}>{match.title || '查看原文'}</a></p>
        : connectionOnly ? <a target="_blank" rel="noreferrer" href={draftOriginal(match.url)}>打开原文核对</a> : <>
        <p><a target="_blank" rel="noreferrer" href={draftOriginal(match.url)}>{match.title}</a></p>
        <details><summary>用微信扫码打开原文</summary>
          <QRCodeSVG value={draftOriginal(match.url)!} size={128} title="微信原文二维码" />
        </details></>}
        {!match.official_evidence_url && match.discovery_url && <p><a target="_blank" rel="noreferrer" href={match.discovery_url}>查看公开引用页面</a></p>}
        <button type="button" className="button button--secondary" disabled={addAccount.isPending || saved}
          onClick={() => addAccount.mutate(match)}>{saved ? (byTopic ? '已关注' : '已保存到工作台') : '关注该公众号'}</button>
      </article>})}
      {!accountsOnly && !connectionOnly && <>
      <form className="information-filters" onSubmit={event => {
        event.preventDefault();
        if (topic.trim()) discover.mutate(topic.trim());
      }}>
        <label>公开文章关注主题<input value={topic} maxLength={60} onChange={event=>setTopic(event.target.value)} /></label>
        <button className="button button--secondary" disabled={!topic.trim() || discover.isPending}>添加主题关注</button>
      </form>
      {discover.isSuccess && <p role="status">主题已保存，可在列表启用。</p>}
      {!wechatOnly && (candidates.length > 0 ? <div className="information-filters">
        <label>小红书导师证据
          <select value={candidate} onChange={e => setCandidate(e.target.value)}>
            <option value="">选择报告中的导师</option>
            {candidates.map(item => <option key={item.index} value={item.index}>{item.school} · {item.department} · {item.name}</option>)}
          </select>
        </label>
        <button type="button" className="button button--secondary" disabled={candidate === '' || add.isPending}
          onClick={() => add.mutate({ platform: 'xiaohongshu', discovery_id: discovery, candidate_index: Number(candidate) })}>
          添加导师关注
        </button>
      </div> : <p><Link to="/mentor-library">查阅导师库</Link></p>)}
      {!wechatOnly && <>
        <div className="information-filters">
          <label>知乎关注关键词
            <input value={zhihuQuery} maxLength={96} placeholder="例如：天津大学 夏令营 面经"
              onChange={event => setZhihuQuery(event.target.value)} />
          </label>
          <button type="button" className="button button--secondary" disabled={zhihuQuery.trim().length < 2 || add.isPending}
            onClick={() => add.mutate({ platform: 'zhihu', query: zhihuQuery.trim() })}>添加知乎关注</button>
        </div>
        <p>可输最多六个以空格隔开的词。相关知乎线索会进入<Link to="/research/messages">关注与消息</Link>，可打开原链接核对。</p>
      </>}
      </>}
      {error && <p role="alert">{error === offlineWrite ? offlineWrite.message : errorMessage(error)}</p>}
      {staleResume && !data.isError && <p role="status">查新状态已变化，已重新获取关注列表。</p>}
      {add.isSuccess && <p role="status">关注已保存，可在列表启用。</p>}
      {accountList && <h3>已关注公众号{personal.isSuccess ? `（${listed.length}）` : ''}</h3>}
      {accountList && personal.isPending && <p role="status">正在读取公众号列表…</p>}
      {accountList && personal.isError && <p role="alert">公众号列表读取失败。<button type="button" onClick={() => void personal.refetch()}>重试</button></p>}
      {(!accountList || personal.isSuccess) && listed.length === 0 && <p>{wechatOnly ? '还没有关注的公众号。' : '还没有关注的对象。'}</p>}
      {listed.map(follow => <article className="wechat-result" key={follow.id}>
        <h3>{follow.label}</h3>
        {!connectionOnly && follow.recurring_available && <><PublisherTopics id={follow.id} topics={follow.publisher_topics ?? []}/><WechatFollowSchedule follow={follow}/></>}
        <p>{follow.platform === 'wechat' ? '微信公众号' : follow.platform === 'zhihu' ? '知乎索引线索' : '小红书公开证据'} · {follow.recurring_enabled ? '持续更新已启用' : followStatus(follow).label}</p>
        {follow.platform === 'wechat' && !follow.enabled && !follow.verification && follow.error === 'OFFICIAL_ACCESS_RESTRICTED' &&
          <p role="status">微信暂时限制工作台读取，查新已暂停。稍后可手动恢复更新。</p>}
        {follow.public_column_only && <p>通过已核验的公开栏目查新</p>}
        {follow.platform === 'wechat' && follow.enabled && !follow.verification && follow.error
          && <p role="status">本次查新：{wechatCheckFailure(follow)}</p>}
        {!follow.verification && !follow.error && (follow.enabled || follow.baseline_ready)
          && follow.last_checked != null && resume.isSuccess && resume.variables.id === follow.id
          && <p role="status">本次查新已完成。</p>}
        {follow.verification && <div className="information-actions"
          ref={follow.id === focusVerificationId ? verificationTarget : undefined}
          tabIndex={follow.id === focusVerificationId ? -1 : undefined}>
          <p role="status">{!follow.verification.rechecking && follow.error === 'VERIFICATION_REQUIRED' && resume.isSuccess
            && resume.variables.id === follow.id && resume.variables.url && originalUrl(follow.verification.url)
            && resume.variables.token !== follow.verification.token
            ? resume.variables.url === follow.verification.url ? '工作台仍未读到原文。你能在浏览器阅读就无需再验证。' : '下一篇原文暂未读到。'
            : verificationMessage(follow)}</p>
          {!follow.verification.rechecking && <VerificationActions key={JSON.stringify([owner, follow.id, follow.verification.token, embedded || opened])}
            url={originalUrl(follow.verification.url)} label="继续本次查新" disabled={!owner || resume.isPending}
            onRetry={() => resume.mutate({ id: follow.id, token: follow.verification!.token, url: originalUrl(follow.verification!.url) })}/>}
          {follow.public_column_available && <>
            <p>切换后只查公开栏目里的微信推文，跳过本批待验证链接。</p>
            <button type="button" className="button button--secondary" disabled={resume.isPending}
              onClick={() => resume.mutate({ id: follow.id, token: follow.verification!.token, publicColumn: true })}>改用公开栏目查新</button>
          </>}
        </div>}
        <div className="information-actions">
          {(!follow.verification || follow.verification.rechecking) && follow.updates_available && <button type="button" className="button button--secondary" disabled={toggle.isPending || remove.isPending}
            onClick={() => toggle.mutate({ id: follow.id, enabled: !follow.enabled })}>{follow.recurring_enabled ? '暂停持续更新' : followStatus(follow).action}</button>}
          {!follow.verification && follow.recurring_available && !follow.recurring_enabled && <button type="button" className="button button--secondary"
            disabled={toggle.isPending || remove.isPending} onClick={() => toggle.mutate({ id: follow.id, enabled: true, recurring: true })}>
            启用持续更新
          </button>}
          <button type="button" className="button button--secondary" disabled={remove.isPending || toggle.isPending}
            onClick={() => { if (window.confirm('移除此关注和已发现的历史链接？')) remove.mutate(follow.id); }}>移除</button>
        </div>
        {toggle.isError && toggle.variables.id === follow.id && <p role="alert">{toggle.error === offlineWrite ? offlineWrite.message : errorMessage(toggle.error)}</p>}
        {remove.isError && remove.variables === follow.id && <p role="alert">{remove.error === offlineWrite ? offlineWrite.message : errorMessage(remove.error)}</p>}
        {!accountList && follow.evidence.length > 0 && <ul>{follow.evidence.map(item => <li key={item.url}>
          <a href={item.url} target="_blank" rel="noreferrer">{item.title}</a>
          <LinkBookmark url={item.url} title={item.title} excerpt={item.excerpt ?? undefined}/>
          <p>{item.excerpt}</p><small>{follow.platform === 'zhihu' && '索引摘要 · '}发现于 {showDate(item.found)}</small>
        </li>)}</ul>}
      </article>)}
    </>}
  </>;
  return embedded ? content : <details open={opened} className="information-summary" onToggle={event => setOpened(event.currentTarget.open)}>
    <summary>{wechatOnly ? '公众号关注' : '定时关注与近期来源'}</summary>{content}
  </details>;
}
