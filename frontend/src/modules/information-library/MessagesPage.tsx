import { FileInput } from 'lucide-react';
import { Dialog } from '../../shared/Dialog';
import OpportunityImport from './OpportunityImport';
import CaptureButton from './CaptureButton';
import { LinkBookmark, MessageBookmark } from './Organization';
import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, request } from '../../shared/http';
import { formatDate } from '../../shared/format';
import * as notices from '../notices/api';
import WechatSearch from './WechatSearch';
import LatestMessages from './LatestMessages';
import { useAuth } from '../accounts/AuthProvider';
import ScheduledFollowSettings from './ScheduledFollowSettings';
import type { components } from '../information-messages/api.generated';
import type { components as SearchComponents } from '../information-search/api.generated';
import './library.css';

import type { components as FollowTypes } from '../information-search/api.generated';
type WechatInbox = FollowTypes['schemas']['WechatInboxItem'][];
type Sources = components['schemas']['Sources'];
type Alerts = components['schemas']['Alerts'];
type Alert = components['schemas']['Alert'];
type Imported = components['schemas']['Imported'];
type ZhihuInbox = SearchComponents['schemas']['ZhihuInbox'];
const key = ['information-messages'];
const zhihuInboxPath = '/information-search/zhihu-inbox';
const readableError =
  '暂时无法读取消息或保存设置，请重试。公众号正文不可读时可改用转入文本。';
const date = (value: string) =>
  formatDate(value.includes('T') ? value : value.replace(' ', 'T') + 'Z');

export default function MessagesPage() {
  const { user } = useAuth();
  const [params] = useSearchParams();
  const { hash, pathname, search } = useLocation();
  const navigate = useNavigate();

  if (params.has('alert') || params.get('tools') === 'wechat') {
    return <MessageArchive />;
  }
  return <>
    <LatestMessages owner={user?.id ?? ''} channel="wechat" />
    {hash === '#source-follows' && <Dialog open title="管理定时关注" onClose={() => navigate(pathname + search, { replace: true })}>
      <ScheduledFollowSettings />
    </Dialog>}
  </>;
}

function MessageArchive() {
  const cache = useQueryClient();
  const [params] = useSearchParams();
  const alertId = params.get('alert');
  const selectedAlert = useQuery({
    queryKey: [...key, 'alert', alertId],
    queryFn: ({ signal }) => request<Alert>(`/information-messages/alerts/${alertId}`, { signal }),
    enabled: alertId !== null && /^[1-9][0-9]{0,18}$/.test(alertId),
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });
  const [filter, setFilter] = useState('all');
  const [offset, setOffset] = useState(0);
  const [unread, setUnread] = useState(false);
  const source = 'wechat';
  const legacyFollowLink = window.location.hash === '#source-follows';
  const [tool, setTool] = useState<'follow'|'import'|null>(() => legacyFollowLink ? 'follow' : null);
  const [mode, setMode] = useState<'article'|'text'|'rules'>('article');
  const [keywords, setKeywords] = useState('');
  const [text, setText] = useState('');
  const [textUrl, setTextUrl] = useState('');
  const [url, setUrl] = useState('');
  const [preview, setPreview] = useState<Imported | null>(null);
  const sources = useQuery({
    queryKey: [...key, 'sources'],
    queryFn: ({ signal }) =>
      request<Sources>('/information-messages/sources', { signal }),
  });
  const alerts = useQuery({
    queryKey: [...key, 'alerts', offset, unread],
    queryFn: ({ signal }) =>
      request<Alerts>(
        `/information-messages/alerts?offset=${offset}&limit=20&unread_only=${unread}`,
        { signal },
      ),
    refetchInterval: 15000,
  });
  const wechatInbox = useQuery({queryKey:[...key,'wechat-inbox',unread],
    queryFn:({signal})=>request<WechatInbox>('/information-search/wechat-inbox?unread='+unread,{signal}),refetchInterval:15000});
  const following = useQuery({
    queryKey: ['following-feed'],
    queryFn: notices.followingFeed,
    refetchInterval: 15000,
  });
  const zhihu = useQuery({
    queryKey: [...key, 'zhihu', unread],
    queryFn: ({ signal }) => request<ZhihuInbox>(`${zhihuInboxPath}?unread_only=${unread}`, { signal }),
    refetchInterval: 30000,
  });
  const platform = useQuery({
    queryKey: ['platform-bulletins', 'message-overview'],
    queryFn: () => notices.bulletins(0, false),
    refetchInterval: 30000,
  });
  const selectedSubscription = sources.data?.subscriptions.find((item) => item.source === source);
  const savedKeywords = selectedSubscription?.keywords.join('，') ?? '';
  useEffect(() => setKeywords(savedKeywords), [savedKeywords, source]);
  const changed = () => {
    void cache.invalidateQueries({ queryKey: key });
  };
  const subscribe = useMutation({
    mutationFn: () =>
      request<Sources>('/information-messages/subscriptions', {
        method: 'PUT',
        body: JSON.stringify({
          source,
          keywords: keywords
            .split(/[,，\n]/)
            .map((w) => w.trim())
            .filter(Boolean),
        }),
      }),
    onSuccess: changed,
  });
  const remove = useMutation({
    mutationFn: () =>
      request<void>(
        `/information-messages/subscriptions?${new URLSearchParams({ source })}`,
        { method: 'DELETE' },
      ),
    onSuccess: changed,
  });
  const imported = useMutation({
    mutationFn: (kind: 'text' | 'article') =>
      request<Imported>(`/information-messages/imports/${kind}`, {
        method: 'POST',
        body: JSON.stringify(kind === 'text' ? { text, url: textUrl.trim() || undefined } : { url }),
      }),
    onSuccess: (result) => {
      setPreview(result);
      changed();
    },
  });
  const markRead = useMutation({
    mutationFn: async (row: FeedRow) => {
      if (row.kind === 'wechat-follow') await request<void>('/information-search/wechat-inbox/'+row.id+'/read',{method:'POST'});
      else if (row.kind === 'message')
        await request<void>(`/information-messages/alerts/${row.id}/read`, {
          method: 'POST',
        });
      else if (row.kind === 'zhihu') await request<void>(`${zhihuInboxPath}/${row.id}/read`, { method: 'POST' });
      else if (row.kind === 'following') await notices.markRead(row.id);
      else await notices.readBulletin(row.id);
    },
    onSuccess: (_, row) => {
      changed();
      if (row.kind === 'wechat-follow') {
        void cache.invalidateQueries({ queryKey: ['information-follows', 'personal-wechat', 'articles'] });
      }
      void cache.invalidateQueries({ queryKey: ['following-feed'] });
      void cache.invalidateQueries({ queryKey: ['notice-records'] });
      void cache.invalidateQueries({ queryKey: ['platform-bulletins'] });
    },
  });
  type FeedRow = {
    kind: 'message' | 'wechat-follow' | 'following' | 'platform' | 'zhihu';
    id: string;
    title: string;
    content: string;
    at: string;
    read: boolean;
    path: string;
    backfilled?: boolean;
    collectedAt?: number | null;
    sourceUrl?: string;
    noticeRevision?: number;
    provenance?: components['schemas']['Alert']['provenance'];
    label: string;
  };
  const rows: FeedRow[] = [
    ...(wechatInbox.data ?? []).map(row=>({kind:'wechat-follow' as const,id:String(row.id),sourceUrl:row.url,title:row.title,
      backfilled:row.delivery==='manual',collectedAt:row.collected_at,content:row.excerpt,at:new Date(row.found*1000).toISOString(),read:row.is_read,path:'',label:row.label})),
    ...(alerts.data?.items || []).map((row) => ({
      kind: 'message' as const,
      id: String(row.id),
      sourceUrl: row.url,
      provenance: row.provenance,
      title: row.content.split('\n')[0].slice(0, 100),
      content: row.content,
      at: row.created.includes('T')
        ? row.created
        : row.created.replace(' ', 'T') + 'Z',
      read: !!row.read_at,
      path: '',
      label: '微信转入',
    })),
    ...(following.data?.items || []).map((row) => ({
      kind: 'following' as const,
      id: row.notice.id,
      noticeRevision: row.notice.revision,
      title: row.notice.data.title,
      content: row.notice.data.summary,
      at: row.detected_at,
      read: !row.notice.unread,
      path: `/notices?notice=${row.notice.id}`,
      label: '院校关注',
    })),
    ...(zhihu.data?.items || []).map((row) => ({
      kind: 'zhihu' as const,
      id: row.id,
      title: row.title,
      content: row.excerpt,
      at: new Date(row.found * 1000).toISOString(),
      read: row.read,
      path: '',
      sourceUrl: row.url,
      label: '知乎关注 · 索引摘要',
    })),
    ...(platform.data?.items || []).map((row) => ({
      kind: 'platform' as const,
      id: row.id,
      title: row.title,
      content: row.content,
      at: row.published_at,
      read: !!row.read_at,
      path: '/notices',
      label: '平台通知',
    })),
  ]
    .filter(
      (row) =>
        (filter === 'all' || row.kind === filter || (row.kind === 'wechat-follow' && filter === 'message')) && (!unread || !row.read),
    )
    .sort((a, b) => b.at.localeCompare(a.at));
  const loading = wechatInbox.isPending || sources.isPending || alerts.isPending || following.isPending || platform.isPending || zhihu.isPending;
  const failure = wechatInbox.isError || sources.isError || alerts.isError || following.isError || platform.isError || zhihu.isError;
  return (
    <section className="information-page messages-page">
      <header className="information-header">
        <div>
          <h1>关注与消息</h1>
        </div>
        <div className="information-actions">
          <Link to="/research/library">收藏与笔记</Link>
          <Link to="/notices">官网关注设置</Link>
          <Link to="/research/unified">知乎关注设置</Link>
          <Link to="/research">返回信息搜集</Link>
        </div>
      </header>
      {alertId !== null && (
        <article id="source-message" className="information-import" aria-label="引用消息">
          <h2>引用消息</h2>
          {selectedAlert.fetchStatus === 'fetching' && <p role="status">正在读取引用消息…</p>}
          {selectedAlert.fetchStatus !== 'fetching' && (!selectedAlert.data || selectedAlert.isError) && <p role="alert">该消息不可读取，可能已失去来源权限。</p>}
          {selectedAlert.data && !selectedAlert.isError && !selectedAlert.isFetching && <>
            <p className="information-muted">收到于 {date(selectedAlert.data.created)}</p>
            <pre className="information-source">{selectedAlert.data.content}</pre>
          </>}
        </article>
      )}
      <WechatSearch />
      <div className="message-shortcuts" id="source-follows">
        <button type="button" onClick={()=>setTool('follow')}>管理定时关注</button>
        <button type="button" onClick={()=>setTool('import')}><FileInput size={18} aria-hidden="true"/><span><strong>导入微信消息</strong></span></button>
      </div>
      <Dialog open={tool==='follow'} onClose={()=>setTool(null)} title="管理定时关注">
        {tool==='follow' && <ScheduledFollowSettings />}
      </Dialog>
      <Dialog open={tool==='import'} onClose={()=>setTool(null)} title="导入微信消息">
        <div className="message-import-modes" aria-label="微信消息操作">
          {([['article','文章链接'],['text','微信文本'],['rules','收件关键词']] as const).map(([value,label])=>
            <button key={value} type="button" aria-pressed={mode===value} onClick={()=>setMode(value)}>{label}</button>)}
        </div>
        {mode!=='rules' && !selectedSubscription && sources.isSuccess && <p>先<button className="text-link" onClick={()=>setMode('rules')}>设置收件关键词</button>，匹配的内容会进入收件箱。</p>}
        {sources.isPending && <p role="status">正在读取可用来源…</p>}
        {sources.data && (
          <>
            {mode==='rules' && <form
              className="information-filters"
              onSubmit={(e) => {
                e.preventDefault();
                subscribe.mutate();
              }}
            >
              <label>
                同时命中的关键词
                <input
                  value={keywords}
                  onChange={(e) => setKeywords(e.target.value)}
                  maxLength={1700}
                  placeholder="逗号分隔，最多20个"
                />
              </label>
              <button
                className="button button--primary"
                disabled={subscribe.isPending || !keywords.trim()}
              >
                保存订阅
              </button>
              <button
                type="button"
                className="button button--secondary"
                disabled={
                  remove.isPending ||
                  !sources.data.subscriptions.some((s) => s.source === source)
                }
                onClick={() => remove.mutate()}
              >
                停止此来源提醒
              </button>
            </form>}
            {mode==='rules' && subscribe.isSuccess && <p role="status">订阅已保存。</p>}
            {mode==='rules' && remove.isSuccess && (
              <p role="status">已停止未来匹配提醒，已有记录保留。</p>
            )}
            <div className="message-import-body">
              {mode==='text' && <form
                onSubmit={(e) => {
                  e.preventDefault();
                  imported.mutate('text');
                }}
              >
                <label>
                  本人转入的微信文本
                  <textarea
                    aria-label="本人转入的微信文本"
                    rows={4}
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                    maxLength={50000}
                  />
                </label>
                <label>
                  用户提供的公众号链接（可选）
                  <input
                    type="url"
                    value={textUrl}
                    onChange={(e) => setTextUrl(e.target.value)}
                    maxLength={3000}
                    placeholder="https://mp.weixin.qq.com/s/…"
                  />
                </label>
                <button
                  className="button button--secondary"
                  disabled={!text.trim() || imported.isPending}
                >
                  按订阅筛选转入文本
                </button>
              </form>}
              {mode==='article' && <form
                onSubmit={(e) => {
                  e.preventDefault();
                  imported.mutate('article');
                }}
              >
                <label>
                  微信公众号文章链接
                  <input
                    type="url"
                    value={url}
                    onChange={(e) => setUrl(e.target.value)}
                    maxLength={3000}
                    placeholder="https://mp.weixin.qq.com/s/…"
                  />
                </label>
                <button
                  className="button button--secondary"
                  disabled={
                    !url.trim() ||
                    imported.isPending ||
                    !sources.data.article_available
                  }
                >
                  读取文章并按订阅筛选
                </button>
                {!sources.data.article_available && (
                  <p>服务器未安装文章解析依赖，可先转入文本。</p>
                )}
              </form>}
            </div>
          </>
        )}
        {preview && (
          <div role="status">
            <p>
              {preview.created > 0 ? '已新增 ' + preview.created + ' 条提醒。' : preview.reason
                ? {no_subscription:'尚未设置收件关键词。',paused:'收件订阅已暂停。',no_match:'本次内容未命中全部收件关键词。',duplicate:'这条消息已在收件箱中。'}[preview.reason]
                : '本次未新增提醒。'}
            </p>
            {preview.url && (
              <a href={preview.url} target="_blank" rel="noreferrer">
                {preview.provenance === 'article' ? '打开公众号原文' : '打开用户提供的链接'}
              </a>
            )}
            <details>
              <summary>查看本次输入及截止原话</summary>
              <pre className="information-source">{preview.text}</pre>
              {(preview.deadline_excerpts || []).map((q, i) => (
                <blockquote key={i}>{q}</blockquote>
              ))}
            </details>
          </div>
        )}
        {(subscribe.isError || remove.isError || imported.isError) && (
          <p role="alert">{imported.error instanceof ApiError && imported.error.code === 'VERIFICATION_REQUIRED'
            ? '微信要求验证，请在微信中打开原文查看。' : readableError}</p>
        )}
      </Dialog>
      <div className="information-filters">
        <label>
          消息类型
          <select
            aria-label="消息类型"
            value={filter}
            onChange={(e) => {
              setFilter(e.target.value);
              setOffset(0);
            }}
          >
            <option value="all">全部类型</option>
            <option value="following">院校关注</option>
            <option value="platform">平台通知</option>
            <option value="message">微信转入</option>
            <option value="zhihu">知乎关注</option>
          </select>
        </label>
        <label className="information-pick">
          <input
            type="checkbox"
            checked={unread}
            onChange={(e) => {
              setUnread(e.target.checked);
              setOffset(0);
            }}
          />
          只看未读
        </label>
        <button
          className="button button--secondary"
          onClick={() => {
            changed();
            void following.refetch();
            void platform.refetch();
          }}
        >
          刷新消息
        </button>
      </div>
      {loading && <p role="status">正在读取消息…</p>}
      {!loading && !failure && !rows.length && (
        <p role="status" className="messages-empty">{filter === 'all' && !unread ? '暂无消息。' : '没有符合当前筛选条件的消息。'}</p>
      )}
      {failure && (
        <p role="alert">
          部分消息读取失败，请刷新。
        </p>
      )}
      <div className="information-list">
        <ul>
          {rows.map((row) => (
            <li key={row.kind + row.id}>
              <p className="information-muted">
                {row.provenance === 'article' ? '公众号文章直读' : row.provenance === 'user_text' ? '微信手工转入' : row.label} · {row.kind === 'wechat-follow' && (row.backfilled ? '手动补收 · 入箱时间 ' : '新发现 · 发现时间 ')}{date(row.at)}{row.backfilled && row.collectedAt && ' · 首次收录 ' + date(new Date(row.collectedAt * 1000).toISOString())} · {row.read ? '已读' : '未读'}
              </p>
              <h2>{row.title}</h2>{row.provenance==='article' && row.sourceUrl && <OpportunityImport title={row.title} url={row.sourceUrl} excerpt={row.content}/> }
              <details>
                <summary>查看消息内容</summary>
                <pre className="information-source">{row.content}</pre>
              </details>
              <div className="information-actions">
                {row.provenance==='article' && row.sourceUrl?.startsWith('https://mp.weixin.qq.com/') && <LinkBookmark url={row.sourceUrl} title={row.title} excerpt={row.content}/>}
                {row.kind==='following' && row.noticeRevision && <CaptureButton source={{kind:'notice',notice_id:row.id,source_revision:row.noticeRevision}}/>}
                {row.kind==='message' && row.provenance!=='article' && <MessageBookmark id={row.id}/>}
                {row.path && <Link to={row.path}>查看原记录</Link>}
                {row.sourceUrl && (
                  <a href={row.sourceUrl} target="_blank" rel="noreferrer">
                    {row.kind === 'zhihu' ? '打开知乎原文' : row.provenance === 'article' || row.kind === 'wechat-follow' ? '打开公众号原文' : '打开用户提供的链接'}
                  </a>
                )}
                <button
                  className="button button--secondary"
                  disabled={row.read || markRead.isPending}
                  onClick={() => markRead.mutate(row)}
                >
                  {row.read ? '已读' : '标记已读'}
                </button>
              </div>
            </li>
          ))}
        </ul>
      </div>
      {markRead.isError && <p role="alert">标记已读失败，请刷新后重试。</p>}
      {(filter === 'all' || filter === 'message') &&
        (alerts.data?.total || 0) > 20 && (
          <div className="information-pagination">
            <button
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - 20))}
            >
              上一页微信
            </button>
            <span>微信第{Math.floor(offset / 20) + 1}页</span>
            <button
              disabled={offset + 20 >= (alerts.data?.total || 0)}
              onClick={() => setOffset(offset + 20)}
            >
              下一页微信
            </button>
          </div>
        )}
    </section>
  );
}
