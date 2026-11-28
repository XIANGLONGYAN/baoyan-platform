import CaptureButton from './CaptureButton';
import { LinkBookmark, MessageBookmark } from './Organization';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, request } from '../../shared/http';
import { formatDate } from '../../shared/format';
import * as notices from '../notices/api';
import FollowPanel from '../information-search/FollowPanel';
import WechatSearch from './WechatSearch';
import type { components } from '../information-messages/api.generated';
import QQConnections from './QQConnections';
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
  const [source, setSource] = useState('wechat');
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
          pause_new: source.startsWith('qq:'),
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
  const monitoring = useMutation({
    mutationFn: (enabled: boolean) =>
      request<Sources>('/information-messages/qq-monitoring', {
        method: 'PUT',
        body: JSON.stringify({ source, enabled }),
      }),
    onSuccess: (updated) => {
      cache.setQueryData([...key, 'sources'], updated);
      changed();
    },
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
    sourceUrl?: string;
    noticeRevision?: number;
    provenance?: components['schemas']['Alert']['provenance'];
    label: string;
  };
  const rows: FeedRow[] = [
    ...(wechatInbox.data ?? []).map(row=>({kind:'wechat-follow' as const,id:String(row.id),sourceUrl:row.url,title:row.title,
      content:row.excerpt,at:new Date(row.found*1000).toISOString(),read:row.is_read,path:'',label:row.label})),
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
      label: row.source === 'wechat' ? '微信转入' : 'QQ 获准群消息',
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
  const failure =
    wechatInbox.isError || sources.isError || alerts.isError || following.isError || platform.isError || zhihu.isError;
  return (
    <section className="information-page">
      <header className="information-header">
        <div>
          <h1>关注与消息</h1>
          <p>汇总本人院校与知乎关注、平台通知、转入微信内容和获准 QQ 群消息。</p>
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
      <section id="source-follows"><FollowPanel discovery="" candidates={[]} initialOpen={window.location.hash === "#source-follows"}/></section>
      <QQConnections />
      <details className="information-import">
        <summary>微信转入与QQ订阅设置</summary>
        <p>
          微信支持提交公众号文章或转入文本。QQ 接收获准群中 @ 机器人的消息，群内普通消息需要管理员另行启用。所有关键词均命中时，消息才进入个人收件箱。
        </p>
        {sources.isPending && <p role="status">正在读取可用来源…</p>}
        {sources.data && (
          <>
            <form
              className="information-filters"
              onSubmit={(e) => {
                e.preventDefault();
                subscribe.mutate();
              }}
            >
              <label>
                订阅来源
                <select
                  aria-label="订阅来源"
                  value={source}
                  onChange={(e) => setSource(e.target.value)}
                >
                  {sources.data.available.map((s) => (
                    <option key={s} value={s}>
                      {s === 'wechat' ? '微信转入' : s}
                    </option>
                  ))}
                </select>
              </label>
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
              {source.startsWith('qq:') && <label className="qq-monitoring-toggle">
                <input
                  type="checkbox"
                  role="switch"
                  checked={selectedSubscription?.enabled === true}
                  disabled={!selectedSubscription || monitoring.isPending || subscribe.isPending}
                  onChange={(event) => monitoring.mutate(event.target.checked)}
                />
                监控此 QQ 群
              </label>}
              {!source.startsWith('qq:') && <button
                type="button"
                className="button button--secondary"
                disabled={
                  remove.isPending ||
                  !sources.data.subscriptions.some((s) => s.source === source)
                }
                onClick={() => remove.mutate()}
              >
                停止此来源提醒
              </button>}
            </form>
            {subscribe.isSuccess && <p role="status">订阅已保存。</p>}
            {source.startsWith('qq:') && !selectedSubscription && <p>先保存关键词，再开启群监控。</p>}
            {monitoring.isError && <p role="alert">群监控设置未能保存，请重试。</p>}
            {remove.isSuccess && (
              <p role="status">已停止未来匹配提醒，已有记录保留。</p>
            )}
            {!sources.data.qq_callback_configured && (
              <p className="information-muted">
                QQ回调配置未齐。需要管理员配置测试应用、获准群和HTTPS回调；本页不会自动申请或加入群。
              </p>
            )}
            {sources.data.available.length === 1 && (
              <p className="information-muted">
                当前账号尚无获准QQ来源；群授权需绑定本工作台账号。
              </p>
            )}
            <div className="information-import-forms">
              <form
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
              </form>
              <form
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
              </form>
            </div>
          </>
        )}
        {preview && (
          <div role="status">
            <p>
              {preview.provenance === 'article' ? '公众号文章直读' : '微信手工转入'} · 新增{preview.created}
              条提醒。未命中、未订阅或重复导入时不新增；不会自动重新处理旧内容。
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
      </details>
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
            <option value="message">微信与QQ</option>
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
      <p className="information-muted">
        院校更新最近50条，平台通知和知乎关注分别显示最近20条，微信QQ按20条分页。更多公告及平台通知可到官方公告页查看。
      </p>
      {(wechatInbox.isPending || alerts.isPending || following.isPending || platform.isPending || zhihu.isPending) && (
        <p role="status">正在读取消息…</p>
      )}
      {failure && (
        <p role="alert">
          部分消息暂时无法读取，可点击刷新。已显示的来源仍可查看。
        </p>
      )}
      {!failure &&
        !rows.length &&
        !wechatInbox.isPending &&
        !alerts.isPending &&
        !following.isPending &&
        !platform.isPending &&
        !zhihu.isPending && (
          <p>
            当前没有符合条件的消息。首次院校检查只建立基线；微信转入需先保存关键词订阅。
          </p>
        )}
      <div className="information-list">
        <ul>
          {rows.map((row) => (
            <li key={row.kind + row.id}>
              <p className="information-muted">
                {row.provenance === 'article' ? '公众号文章直读' : row.provenance === 'user_text' ? '微信手工转入' : row.label} · {row.kind === 'wechat-follow' && '新发现 · 发现时间 '}{date(row.at)} · {row.read ? '已读' : '未读'}
              </p>
              <h2>{row.title}</h2>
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
              上一页微信QQ
            </button>
            <span>微信QQ第{Math.floor(offset / 20) + 1}页</span>
            <button
              disabled={offset + 20 >= (alerts.data?.total || 0)}
              onClick={() => setOffset(offset + 20)}
            >
              下一页微信QQ
            </button>
          </div>
        )}
    </section>
  );
}
