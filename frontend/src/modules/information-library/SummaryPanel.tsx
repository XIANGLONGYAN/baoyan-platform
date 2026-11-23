import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { request } from '../../shared/http';
import { formatDate } from '../../shared/format';
import { SaveFolderNote } from './Organization';
import * as api from './api';

import type { Picked } from './selection';
const draftKey = 'baoyan.information-summary.v1';
const names: Record<api.Summary['status'], string> = {
  running: '正在整理',
  succeeded: '已完成',
  failed: '未完成',
  interrupted: '已中断',
};

export default function SummaryPanel({
  selected,
  clear,
}: {
  selected: Picked[];
  clear: () => void;
}) {
  const cache = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [title, setTitle] = useState('资料整理');
  const [question, setQuestion] = useState(
    '请整理这些资料的共同点、差异和需要核对的事项。',
  );
  const [submission, setSubmission] = useState<{
    signature: string;
    request_id: string;
  } | null>(() => {
    try {
      return JSON.parse(sessionStorage.getItem(draftKey) || 'null');
    } catch {
      return null;
    }
  });
  const capabilities = useQuery({
    queryKey: [...api.key, 'capabilities'],
    queryFn: ({ signal }) =>
      request<Record<string, boolean>>('/information-library/capabilities', {
        signal,
      }),
  });
  const summaries = useQuery({
    queryKey: [...api.key, 'summaries'],
    queryFn: ({ signal }) =>
      request<api.Summary[]>('/information-library/summaries', { signal }),
    refetchInterval: (q) =>
      q.state.data?.some((row) => row.status === 'running') ? 2500 : false,
  });
  const identifier = params.get('summary');
  const selectedRecord = useQuery({
    queryKey: [...api.key, 'summary', identifier],
    enabled: !!identifier,
    queryFn: ({ signal }) =>
      request<api.Summary>('/information-library/summaries/' + identifier, { signal }),
    refetchInterval: (query) => query.state.data?.status === 'running' ? 2500 : false,
  });
  const record = selectedRecord.data || summaries.data?.find((row) => row.id === identifier);
  const generate = useMutation({
    mutationFn: (payload: api.Summarize) =>
      request<api.Summary>('/information-library/summaries', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    onSuccess: (summary) => {
      void cache.invalidateQueries({ queryKey: [...api.key, 'summaries'] });
      const next = new URLSearchParams(params);
      next.set('summary', summary.id);
      setParams(next);
    },
  });
  const exported = useMutation({
    mutationFn: () =>
      request<{ id: string }>(
        `/information-library/summaries/${record!.id}/material`,
        { method: 'POST' },
      ),
    onSuccess: () => {
      void cache.invalidateQueries({ queryKey: [...api.key, 'summaries'] });
      void cache.invalidateQueries({ queryKey: ['materials'] });
    },
  });
  useEffect(() => {
    try {
      sessionStorage.setItem(draftKey, JSON.stringify(submission));
    } catch {
      /* Optional storage. */
    }
  }, [submission]);
  async function start() {
    const body = {
      title: title.trim(),
      question: question.trim(),
      items: selected.map(({ id, snapshot_sha256 }) => ({
        id,
        snapshot_sha256,
      })),
    };
    const signature = JSON.stringify(body);
    const request_id =
      submission?.signature === signature
        ? submission.request_id
        : crypto.randomUUID();
    setSubmission({ signature, request_id });
    generate.mutate({ ...body, request_id });
  }
  return (
    <section className="information-summary" aria-labelledby="summary-heading">
      <h2 id="summary-heading">整理所选资料</h2>
      {selected.length>0 && <p>
        最多选择12份收藏，正文合计不超过40000字。只使用收藏时的固定正文，图片和私人笔记不会自动加入。
      </p>}
      <p role="status">
        已选{selected.length}份
        {selected.length > 0
          ? '：' + selected.map((s) => s.title).join('、')
          : '；在“我的收藏”列表勾选资料。'}
      </p>
      {selected.length>12 && <p role="status">选中了 {selected.length} 份，可批量移动。单次整理最多 12 份，请取消勾选部分资料后再整理。</p>}
      {selected.length > 0 && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void start();
          }}
        >
          <label>
            整理标题
            <input
              maxLength={160}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              disabled={generate.isPending}
            />
          </label>
          <label>
            整理问题
            <textarea
              aria-label="整理问题"
              rows={2}
              maxLength={2000}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={generate.isPending}
            />
          </label>
          <div className="information-actions">
            <button
              className="button button--primary"
              disabled={
                generate.isPending ||
                !selected.length || selected.length>12 ||
                !title.trim() ||
                !question.trim() ||
                capabilities.data?.model_configured !== true
              }
            >
              {generate.isPending
                ? '正在整理，通常需稍候…'
                : '确认所选正文并生成整理'}
            </button>
            <button
              type="button"
              className="text-link"
              onClick={clear}
              disabled={generate.isPending || !selected.length}
            >
              清空选择
            </button>
          </div>
          {capabilities.data?.model_configured === false && (
            <p>智能整理尚未启用，收藏与检索可继续使用。</p>
          )}
          {capabilities.isError && (
            <p role="alert">
              无法确认模型配置。
              <button type="button" onClick={() => capabilities.refetch()}>
                重新检查
              </button>
            </p>
          )}
          {generate.isError && (
            <p role="alert">
              {api.message(generate.error)}{' '}
              同一需求可直接重试，或先刷新下方整理记录。
            </p>
          )}
        </form>
      )}
      <details open={!!identifier}>
        <summary>最近30份整理记录</summary>
        {summaries.isPending && <p role="status">正在读取整理记录…</p>}
        {summaries.isError && (
          <p role="alert">
            {api.message(summaries.error)}{' '}
            <button type="button" onClick={() => summaries.refetch()}>
              重试
            </button>
          </p>
        )}
        {summaries.data?.length === 0 && <p>还没有整理记录。</p>}
        <ul>
          {summaries.data?.map((row) => (
            <li key={row.id}>
              <button
                type="button"
                className="text-link"
                onClick={() => {
                  const next = new URLSearchParams(params);
                  next.set('summary', row.id);
                  setParams(next);
                  exported.reset();
                }}
              >
                {row.title} · {names[row.status]} · {formatDate(row.created_at)}
              </button>
            </li>
          ))}
        </ul>
        {record && (
          <article className="information-summary-result">
            <h3>{record.title}</h3>
            <p>{record.question}</p>
            <p role="status">
              {names[record.status]} · {record.sources.length}份固定来源 ·
              模型尝试{record.model_requests ?? 0}次 · 成功返回Token{' '}
              {record.total_tokens ?? 0}
            </p>
            {record.error && (
              <p role="alert">
                {api.message(record.error)} 错误编号：{record.error}
              </p>
            )}
            {(record.status === 'failed' ||
              record.status === 'interrupted') && (
              <button
                type="button"
                className="button button--secondary"
                onClick={() => {
                  setSubmission(null);
                  generate.reset();
                }}
              >
                准备新一次调用（下次生成会重新计费）
              </button>
            )}
            {(record.result?.paragraphs || []).map((p, i) => (
              <div key={i}>
                <p>{p.text}</p><Link to={'?item='+p.source_id+'&summary='+record.id}>查看引用资料</Link>
                <blockquote>{p.quote}</blockquote>
                <p className="information-muted">
                  来源：
                  {
                    record.sources[record.source_ids.indexOf(p.source_id)]
                      ?.title
                  }
                </p>
              </div>
            ))}
            {(record.result?.caveats || []).length > 0 && (
              <ul>
                {record.result?.caveats?.map((c, i) => (
                  <li key={i}>{c}</li>
                ))}
              </ul>
            )}
            <p className="information-muted">
              引用检查只证明原话存在，整理仍须本人核对。
            </p>
            <details>
              <summary>查看本次固定来源正文</summary>
              {record.sources.map((source, i) => (
                <section key={i}>
                  <h4>{source.title}</h4>
                  <p>
                    {source.url} · {formatDate(source.fetched_at)}
                  </p>
                  <pre className="information-source">{source.text}</pre>
                </section>
              ))}
            </details>
            {record.status === 'succeeded' && <SaveFolderNote key={record.id} id={record.id}/>}
            {record.status === 'succeeded' && (
              <button
                className="button button--secondary"
                disabled={exported.isPending}
                onClick={() => exported.mutate()}
              >
                {exported.isPending
                  ? '正在保存…'
                  : record.material_file_id
                    ? '核对已保存的材料'
                    : '保存到材料库'}
              </button>
            )}
            {exported.isError && (
              <p role="alert">{api.message(exported.error)}</p>
            )}
            {(exported.data?.id || record.material_file_id) && (
              <p role="status">
                已保存为独立TXT文件。<Link to="/materials">前往材料库</Link>
              </p>
            )}
          </article>
        )}
      </details>
    </section>
  );
}
