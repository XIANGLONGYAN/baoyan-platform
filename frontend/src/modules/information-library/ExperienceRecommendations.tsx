import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { request } from '../../shared/http';
import { safeExternalUrl } from '../../shared/format';
import { xhsNoteHref } from '../../shared/xhsNoteUrl';
import type { components } from '../information-search/api.generated';
import { LinkBookmark } from './Organization';

type Settings = components['schemas']['ExperiencePreferences'];
type Feed = components['schemas']['ExperienceRecommendations'];
type Feedback = components['schemas']['ExperienceFeedback']['preference'];
const platforms = {zhihu: '知乎', xiaohongshu: '小红书', wechat: '微信公众号', official: '高校官网'};
const fields = { schools: '目标院校', majors: '专业', stages: '申请阶段', interests: '感兴趣的话题' } as const;
const fieldNames = Object.keys(fields) as (keyof typeof fields)[];
const prefix = '/information-search/experience-';
const key = ['experience-recommendations'];
const settingsKey = ['experience-preferences'];

export function Preferences({ settings, className = 'experience-settings' }: { settings: Settings; className?: string }) {
  const cache = useQueryClient();
  const [editing, setEditing] = useState(!fieldNames.some(field => settings[field]?.length));
  const save = useMutation({
    mutationFn: (body: Settings) => request(prefix + 'preferences', {
      method: 'PATCH', body: JSON.stringify(body),
    }),
    onSuccess: async () => {
      await Promise.all([cache.invalidateQueries({ queryKey: settingsKey }), cache.invalidateQueries({ queryKey: key })]);
      setEditing(false);
    },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    save.mutate(Object.fromEntries(fieldNames.map(field => [
      field, String(data.get(field) || '').split(/[,，、]/).map(value => value.trim()).filter(Boolean),
    ])));
  }
  if (!editing) return <button type="button" className="button" onClick={() => setEditing(true)}>调整推荐偏好</button>;
  return <form className={className} onSubmit={submit}>
    {fieldNames.map(field => <label key={field}>{fields[field]}
      <input name={field} defaultValue={settings[field]?.join('、')} placeholder="多个选项用顿号分开" />
    </label>)}
    <button className="button" disabled={save.isPending}>保存偏好</button>
    {save.isError && <p role="alert">偏好保存失败，请重试。</p>}
  </form>;
}

export default function ExperienceRecommendations({ folderId }: { folderId: string | null }) {
  const cache = useQueryClient();
  const settings = useQuery({queryKey: settingsKey, queryFn: ({ signal }) => request<Settings>(prefix + 'preferences', { signal }), retry: false});
  const feed = useQuery({queryKey: [...key, folderId], queryFn: ({ signal }) => request<Feed>(prefix + 'recommendations', {
    signal, method: 'POST', body: JSON.stringify(folderId ? { folder_id: folderId } : {}),
  }), retry: false, staleTime: folderId ? 0 : 60_000, gcTime: folderId ? 0 : 300_000, refetchOnWindowFocus: false});
  async function removeSaved(id: string) {
    await cache.cancelQueries({queryKey: [...key, folderId], exact: true});
    cache.setQueriesData<Feed>({queryKey: key}, current => {
      if (!current?.items.some(item => item.id === id)) return current;
      return {...current, items: current.items.filter(item => item.id !== id)};
    });
  }
  const feedback = useMutation({
    mutationFn: ({id, preference}: {id: string; preference: Feedback}) =>
      request(prefix + 'feedback/' + encodeURIComponent(id), {method:'PUT', body: JSON.stringify({ preference })}),
    onSuccess: () => cache.invalidateQueries({queryKey: key}),
  });
  return <section aria-label={folderId ? '与文件夹相关的新经验' : '为你推荐的经验'}>
    <h2>{folderId ? '与文件夹相关的新经验' : '为你推荐的经验'}</h2>
    {settings.data && <Preferences settings={settings.data} />}
    {settings.isError && <p role="alert">推荐偏好暂时无法读取。<button onClick={() => void settings.refetch()}>重试读取偏好</button></p>}
    {feed.isPending && <p role="status">正在获取推荐…</p>}
    {feed.isError && <p role="alert">推荐暂时不可用。<button onClick={() => void feed.refetch()}>重试获取推荐</button></p>}
    {feed.data?.needs_preferences && <p>选择院校、专业或感兴趣的话题后，即可获取推荐。</p>}
    {!!feed.data?.blocked_sources?.length && <p role="status">暂时无法读取：{feed.data.blocked_sources.map(p => platforms[p]).join('、')}</p>}
    {!!feed.data?.busy_sources?.length && <p role="status">来源繁忙：{feed.data.busy_sources.map(p => platforms[p]).join('、')}</p>}
    {feed.data?.items.length === 0 && !feed.data.needs_preferences &&
      !feed.data.blocked_sources?.length && !feed.data.busy_sources?.length && <p>暂无匹配的经验，可以调整偏好或搜索新经验。</p>}
    {feed.data?.items.map(item => {
      const external = safeExternalUrl(item.url);
      const url = external ? xhsNoteHref(external) ?? external : undefined;
      if (!url) return null;
      return <article className="information-summary" key={item.id}>
        <h3><a href={url} target="_blank" rel="noreferrer">{item.title}</a></h3>
        <p>{platforms[item.platform]} · {item.evidence_level === 'full_text' ? '已读原文' : '搜索摘要'} · {item.category === 'official_notice' ? '官方公告' : '经验分享'}</p>
        <p>{item.excerpt}</p>
        <LinkBookmark url={url} title={item.title} excerpt={item.excerpt ?? ''}
          onSaved={() => void removeSaved(item.id)} />
        <div className="experience-feedback">{(['more','less'] as const).map(preference =>
          <button className="text-link" key={preference} disabled={feedback.isPending}
            onClick={() => feedback.mutate({id: item.id, preference})}>{preference === 'more' ? '多看这类' : '减少这类'}</button>
        )}</div>
      </article>;
    })}
    {feedback.isSuccess && feedback.variables.preference !== 'neutral' && <p role="status">
      已更新推荐偏好。<button type="button" className="text-link"
        onClick={() => feedback.mutate({id: feedback.variables.id, preference: 'neutral'})}>清除本条反馈</button>
    </p>}
    {feedback.isError && <p role="alert">反馈保存失败，请重试。</p>}
  </section>;
}
