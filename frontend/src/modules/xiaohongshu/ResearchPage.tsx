import type { ReactNode } from 'react';
import { PageHead } from '../../shared/PageHead';
import { Loading } from '../../shared/Loading';
import { Skeleton } from '../../shared/Skeleton';
import ExperienceSearch from '../information-search/ExperienceSearch';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, ArrowUpRight, BookOpen, Check, ChevronDown, Clock3, FileText, LoaderCircle, Plus, RefreshCw, Search, Square } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import { cancelTask, createTask, getLoginDemoQr, isActive, keys, retryTaskAfterLogin, statusLabels, taskTitle, useCapabilities, useTask, useTasks, type Source, type Task, type TaskRequest } from './api';
import { formatDate, safeExternalUrl } from '../../shared/format';
import { xhsNoteHref } from '../../shared/xhsNoteUrl';
import { sourceChoice, useFederatedSearch, type SourceChoice } from '../information-search/UnifiedSearchPage';
import { ApiError, errorMessage } from '../../shared/http';
import './research.css';
import CandidateClue, { xhsCandidateTitle } from './CandidateClue';
import CaptureButton from '../information-library/CaptureButton';
import '../information-library/library.css';

type Mode = 'collect' | 'research';
type ModelChoice = NonNullable<TaskRequest['model_choice']>;
const modelLabels: Record<ModelChoice, string> = {
  'deepseek-flash': 'DeepSeek Flash',
  'gpt-6.2-sol': 'GPT-6.2 Sol（试用）',
  configured: '工作台已配置模型',
};
type Draft = { keywords: string; question: string; maxNotes: number; summarize: boolean; submission?: { signature: string; key: string } };
const draftKey = 'baoyan.xhs-draft.v1';
const emptyDraft: Draft = { keywords: '', question: '', maxNotes: 5, summarize: false };
const examples = ['新闻传播 保研 面经', '法学 预推免 复盘', '社会学 保研 研究计划'];
const stages: Record<string, string> = {
  queued: '等待执行', preparing: '准备调研', connecting: '连接小红书', searching: '搜索相关资料',
  reading: '读取笔记正文', summarizing: '整理资料与出处', researching: '分析与补充资料', finalizing: '保存结果',
};
const issueMessages: Record<string, string> = {
  VERIFICATION_REQUIRED: '小红书要求账号本人完成安全验证。请在小红书处理后，回到这里确认恢复。',
  UPSTREAM_TIMEOUT: '小红书页面等待超时，本次查询未完成，不能视为没有相关笔记。请稍后再试；反复出现时联系管理员检查采集端。',
  UPSTREAM_RATE_LIMITED: '小红书提示访问频率限制，本次采集已停止。请稍后再试，暂勿继续批量提交。',

  TASK_LIMIT_REACHED: '个人采集器已达到服务并发上限，请稍后重试。',
  LOGIN_REQUIRED: '小红书采集账号需要登录。',
  XHS_PERSONAL_SESSION_REQUIRED: '当前小红书采集会话仅供已绑定账号使用。',
  LOGIN_CHECK_UNAVAILABLE: '未能确认小红书登录状态，部分资料可能无法读取。',
  MODEL_CONFIGURATION: '智能整理尚未启用，请联系工作台管理员启用模型，或先使用关键词采集。',
  NO_RESULTS: '这次搜索没有找到资料，可以缩短关键词或换一个说法。',
  NO_READABLE_EVIDENCE: '这次未能读到笔记正文，可以稍后重试或调整关键词。',
  TIME_LIMIT: '本次调研已达到时间上限，已取得的资料保留在下方。',
  WORKER_INTERRUPTED: '调研因服务重启或执行中断而停止。已保存的资料仍可查看，可新建调研继续查询。',
  CANCELLED: '调研已停止，已取得的资料仍可查看。',
  INVALID_CITATIONS: '部分总结无法对应已读取的出处，相关内容未纳入最终答案。',
  INVALID_ANSWER: '本次未取得有效总结，仍可直接阅读已获取的资料。',
  UNREADABLE_SOURCE: '部分笔记正文未能读取，来源中已标明。',
  NOTE_BUDGET_EXHAUSTED: '已达到本次读取篇数上限。',
  SEARCH_BUDGET_EXHAUSTED: '已达到本次搜索次数上限。',
  MODEL_BUDGET_EXHAUSTED: '本次整理已达到执行上限，已取得的资料保留在下方。',
  TOOL_BUDGET_EXHAUSTED: '本次调研已达到执行上限，已取得的资料保留在下方。',
  COMMENTS_UNSUPPORTED: '当前仅读取笔记正文，评论尚未纳入。',
};

function readDraft(key: string, initial: Draft): Draft {
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw || raw.length > 16000) return initial;
    const value = JSON.parse(raw);
    return {
      keywords: typeof value.keywords === 'string' ? value.keywords.slice(0, 602) : '',
      question: typeof value.question === 'string' ? value.question.slice(0, 4000) : '',
      maxNotes: [3, 5, 10].includes(value.maxNotes) ? value.maxNotes : 5,
      summarize: value.summarize === true,
      submission: typeof value.submission?.signature === 'string' && typeof value.submission?.key === 'string'
        && value.submission.key.length <= 100 ? value.submission : undefined,
    };
  } catch { return initial; }
}

function issueText(code: string) {
  if (issueMessages[code]) return issueMessages[code];
  if (['CONNECTION_FAILED', 'NOT_CONNECTED', 'CONNECTOR_FAILURE', 'UPSTREAM_ERROR', 'UPSTREAM_FAILURE'].includes(code)) {
    return '小红书采集暂时不可用，请稍后重试。';
  }
  return '部分内容未能完成。已取得的资料仍可查看，可以稍后新建调研重试。';
}

function RetryNotice({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  return <div className="inline-notice xhs-error" role="alert">
    <p>{errorMessage(error)}</p>
    <button type="button" className="button button--secondary" onClick={onRetry}><RefreshCw size={15} aria-hidden="true" />重新连接</button>
  </div>;
}

function ResearchForm({ storageKey, history }: { storageKey: string; history?: ReactNode }) {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const scoped = params.has('discovery') || params.has('candidate');
  const retiredSource = params.get('source') === 'qq';
  const source: SourceChoice = sourceChoice(params.get('source')) || (!retiredSource && !scoped && params.has('mode') ? 'xiaohongshu' : '');
  const requestedMode = params.get('mode');
  const canUseXhsControls = source === 'xiaohongshu' && !scoped;
  const legacyXhs = canUseXhsControls && (requestedMode === 'collect' || requestedMode === 'research');
  const [draft, setDraft] = useState<Draft>(() => {
    const query = params.get('q') || (scoped ? '查找近期招生信息和学生亲历评价' : '');
    return readDraft(storageKey, { ...emptyDraft, keywords: query.slice(0, 200), question: query.slice(0, 4000) });
  });
  const [validation, setValidation] = useState('');
  const [preferredModel, setPreferredModel] = useState<ModelChoice | ''>('');
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const submitRef = useRef(false);
  const mounted = useRef(true);
  const capability = useCapabilities();
  const collectionReady = capability.data?.collection_enabled === true;
  const collectionUnavailable = capability.data?.collection_enabled === false;
  const modelUnavailable = capability.data?.model_configured === false;
  const modelReady = capability.data?.model_configured === true;
  const mode: Mode = legacyXhs && (requestedMode === 'collect' || modelUnavailable) ? 'collect' : 'research';
  const federated = useFederatedSearch(params, draft.question, source);
  const modelOptions = capability.data?.model_options;
  const candidateModel = preferredModel || capability.data?.default_model;
  const selectedModel = candidateModel && modelOptions?.includes(candidateModel) ? candidateModel : '';
  const usesModel = mode === 'research' || (draft.summarize && modelReady);
  const canSubmitModel = modelReady && (modelOptions === undefined || Boolean(selectedModel));
  const queryClient = useQueryClient();
  const create = useMutation({ mutationFn: ({ body, key }: { body: TaskRequest; key: string }) => createTask(body, key) });

  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => {
    try { sessionStorage.setItem(storageKey, JSON.stringify(draft)); } catch { /* The form still works when storage is blocked. */ }
  }, [draft, storageKey]);

  function update(change: Partial<Draft>) {
    if (submitRef.current) return;
    setDraft(current => ({ ...current, ...change, submission: undefined }));
    setValidation('');
    create.reset();
  }
  function changeMode(next: Mode) {
    if (submitRef.current) return;
    const nextParams = new URLSearchParams(params);
    nextParams.set('mode', next);
    nextParams.set('source', 'xiaohongshu');
    setParams(nextParams, { replace: true });
    update({});
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitRef.current || federated.pending) return;
    if (retiredSource) {
      setValidation('此链接指定的检索来源已下线，请重新选择来源后搜索。');
      return;
    }
    if (!legacyXhs) {
      if (!draft.question.trim() || draft.question.trim().length > 1000) {
        setValidation('请填写 1 至 1000 个字符的问题。');
        inputRef.current?.focus();
        return;
      }
      federated.submit();
      return;
    }
    if (!collectionReady) return;
    const keywords = [...new Set(draft.keywords.split('\n').map(word => word.trim()).filter(Boolean))];
    const problem = mode === 'collect'
      ? (!keywords.length ? '请填写至少一组关键词。' : keywords.length > 3 ? '最多填写 3 组关键词，每行一组。' : keywords.some(word => word.length > 200) ? '每组关键词最多 200 个字符。' : '')
      : (!draft.question.trim() ? '请描述你想了解的问题。' : draft.question.trim().length > 4000 ? '问题最多 4000 个字符。' : '');
    if (problem) { setValidation(problem); inputRef.current?.focus(); return; }
    if (usesModel && !canSubmitModel) return;
    const body: TaskRequest = {
      mode, ...(mode === 'collect' ? { keywords } : { question: draft.question.trim() }),
      summarize: mode === 'collect' && draft.summarize && modelReady,
      model_choice: usesModel && selectedModel ? selectedModel : undefined,
      limits: { max_searches: mode === 'collect' ? keywords.length : 3, max_notes: draft.maxNotes, max_model_rounds: 6,
        max_tool_calls: Math.max(12, draft.maxNotes + (mode === 'collect' ? keywords.length : 3) + 2), timeout_seconds: 300 },
    };
    const signature = JSON.stringify(body);
    const key = draft.submission?.signature === signature ? draft.submission.key : crypto.randomUUID();
    setDraft(current => ({ ...current, submission: { signature, key } }));
    submitRef.current = true;
    try {
      const task = await create.mutateAsync({ body, key });
      if (!mounted.current) return;
      setDraft(current => ({ ...current, submission: undefined }));
      queryClient.setQueryData(keys.task(task.id), task);
      void queryClient.invalidateQueries({ queryKey: keys.tasks });
      if (mounted.current) navigate(`/research/${encodeURIComponent(task.id)}`);
    } catch { /* The mutation exposes the safe error below; keep the key for an ambiguous retry. */ }
    finally { submitRef.current = false; }
  }

  return <div className="xhs-compose"><aside className="xhs-compose-controls">
    <div className="xhs-intro">
      <span className="xhs-intro-icon"><Search size={25} strokeWidth={1.6} aria-hidden="true" /></span>
      <div><h2>从一个具体的问题开始</h2><p>按问题查找招生通知、导师信息与保研经验，结果附来源。</p></div>
    </div>
    {legacyXhs && collectionUnavailable && <div className="inline-notice" role="status">小红书采集服务尚未启用，暂时不能搜索或创建调研任务。接通后即可在这里使用。<button type="button" className="xhs-text-button" onClick={() => void capability.refetch()}>重新检查</button></div>}
    <form onSubmit={submit} noValidate aria-label="新建信息调研">
      <fieldset className="xhs-fields" disabled={create.isPending || federated.pending}>
      <legend className="sr-only">调研内容</legend>
      <label className="xhs-keyword-option"><input type="checkbox" checked={mode === 'collect'} disabled={scoped || (Boolean(source) && !canUseXhsControls) || (legacyXhs && modelUnavailable)}
        onChange={event => changeMode(event.target.checked ? 'collect' : 'research')} />自己指定关键词</label>
      <label className="field-label" htmlFor="research-input">{mode === 'collect' ? '想查找什么？' : '你想了解什么？'}</label>
      <p id="research-hint" className="xhs-field-hint">{mode === 'collect' ? '每行一组关键词，最多 3 组。加入学校、专业或年份，结果会更具体。' : '写下想了解的问题，可加导师、学校、专业或年份。结果会按主题整理，并附上来源。'}</p>
      <textarea id="research-input" name={mode === 'collect' ? 'keywords' : 'question'} ref={inputRef}
        className="xhs-textarea" rows={mode === 'collect' ? 5 : 6} value={mode === 'collect' ? draft.keywords : draft.question}
        maxLength={mode === 'collect' ? 602 : legacyXhs ? 4000 : 1000} spellCheck={false} autoComplete="off"
        aria-invalid={Boolean(validation)} aria-describedby={`research-hint${validation ? ' research-validation' : ''}`}
        placeholder={mode === 'collect' ? '例如：上海交通大学 新闻传播 保研 面经…' : '例如：帮我整理上海交通大学新闻传播专业的保研面试经验，关注专业问题和英语面试…'}
        onChange={event => update(mode === 'collect' ? { keywords: event.target.value } : { question: event.target.value })} />
      <div className="xhs-options"><div><label className="field-label" htmlFor="research-source">检索来源</label>
        <select id="research-source" value={retiredSource ? 'retired' : source} onChange={event => {
          const next = new URLSearchParams(params);
          next.delete('mode');
          if (event.target.value) next.set('source', event.target.value);
          else next.delete('source');
          setParams(next);
          setValidation('');
        }}>
          {retiredSource && <option value="retired" disabled>原来源已下线</option>}
          <option value="">按问题选择来源</option>
          <option value="public">跨来源搜索</option>
          <option value="official">学校 / 学院官网</option>
          <option value="wechat">微信公众号</option>
          <option value="xiaohongshu">小红书</option>
          <option value="zhihu">知乎</option>
        </select>
      </div></div>
      {validation && <p className="xhs-field-error" id="research-validation" role="alert">{validation}</p>}
      {mode === 'collect' && <div className="xhs-examples"><span>试试这些关键词</span><div>{examples.map(example => <button key={example} type="button" onClick={() => { const words = [...new Set([...draft.keywords.split('\n').map(word => word.trim()).filter(Boolean), example])]; if (words.length > 3) setValidation('最多填写 3 组关键词，可以先删去不需要的内容。'); else update({ keywords: words.join('\n') }); inputRef.current?.focus(); }}>{example}</button>)}</div></div>}
      <div className="xhs-options">
        {usesModel && Boolean(modelOptions?.length) && <div className="xhs-model-option">
          <label className="field-label" htmlFor="research-model">调研模型</label>
          <select id="research-model" value={selectedModel} disabled={!canUseXhsControls}
            onChange={event => {
              if (!legacyXhs) changeMode('research');
              setPreferredModel(event.target.value as ModelChoice);
            }}>
            {!selectedModel && <option value="">选择模型</option>}
            {modelOptions?.map(option => <option key={option} value={option}>{modelLabels[option]}</option>)}
          </select>
        </div>}
        <div><label className="field-label" htmlFor="max-notes">最多读取</label><select id="max-notes" name="maxNotes" value={draft.maxNotes} disabled={!canUseXhsControls} onChange={event => {
          if (!legacyXhs) changeMode('research');
          update({ maxNotes: Number(event.target.value) });
        }}>
          {[3, 5, 10].map(number => <option key={number} value={number}>{number} 篇笔记</option>)}
        </select></div>
        {mode === 'collect' && <div className="xhs-summary-option"><label><input type="checkbox" name="summarize" checked={draft.summarize && modelReady} disabled={!modelReady} onChange={event => update({ summarize: event.target.checked })} />采集后生成总结</label>
          {modelUnavailable && <span className="muted">模型尚未启用，可直接搜索原文。<button type="button" className="xhs-text-button" onClick={() => void capability.refetch()}>重新检查</button></span>}</div>}
      </div>
      {!legacyXhs && <p className="muted">调研模型和读取篇数用于小红书调研。</p>}
      {legacyXhs && capability.isError && <div className="inline-notice">暂时无法确认采集服务是否启用。<button type="button" className="xhs-text-button" onClick={() => void capability.refetch()}>重新检查</button></div>}
      {legacyXhs && capability.isPending && <p className="muted" role="status">正在读取功能状态…</p>}
      {create.isError && <div className="inline-notice xhs-error" role="alert"><p>{errorMessage(create.error)}</p><p>如果刚才连接中断，直接重试即可，同一份需求不会重复创建。</p></div>}
      <div className="xhs-form-footer"><p>{legacyXhs ? '资料将保存为调研记录。图片中的文字暂未识别。' : '可在结果中收藏资料。'}</p>
        <button type="submit" className="button button--primary" disabled={legacyXhs ? !collectionReady || create.isPending || (usesModel && !canSubmitModel) : !federated.ready || federated.pending}>
          {create.isPending ? <LoaderCircle className="xhs-spin" size={17} aria-hidden="true" /> : <Search size={17} aria-hidden="true" />}{create.isPending ? '正在创建…' : federated.pending ? '正在搜索…' : '开始搜索'}
        </button></div>
      </fieldset>
    </form>
    {history}</aside><div className="xhs-compose-results">{federated.output}</div>
  </div>;
}

function SourceItem({ source, index, taskId }: { source: Source; index: number; taskId: string }) {
  const href = xhsNoteHref(source.source_url) ?? safeExternalUrl(source.source_url);
  const body = source.detail_read && source.text?.trim() ? source.text : '';
  const title = xhsCandidateTitle(source.title);
  return <li className="xhs-source" id={`source-${index + 1}`}>
    <div className="xhs-source-heading"><span className="xhs-source-index">{index + 1}</span><div>
      <h4>{title || '小红书候选链接'}</h4><p>{body && <>已读取正文<span aria-hidden="true"> / </span></>}{formatDate(source.fetched_at)} 采集</p>
    </div>{href && <a href={href} target="_blank" rel="noopener noreferrer" className="xhs-source-link" aria-label={`打开小红书原文：${title || '小红书候选链接'}（新窗口）`}><ArrowUpRight size={19} aria-hidden="true" /><span>原文</span></a>}</div>
    {!body && <CandidateClue title={title} />}
    <details className="xhs-source-detail"><summary><FileText size={15} aria-hidden="true" />查看采集内容<ChevronDown size={15} aria-hidden="true" /></summary>
      <div className="xhs-source-body">
        {body && <div className="xhs-note-text" role="region" aria-label="笔记正文" tabIndex={0}>{body}</div>}
        {body && <CaptureButton source={{kind:'xhs',task_id:taskId,note_id:source.note_id}}/>}
        {source.text_truncated && <p className="xhs-source-note">正文因长度限制已截断，可以打开原文继续阅读。</p>}
        {(source.image_urls?.length ?? 0) > 0 && <p className="xhs-source-note">{source.image_urls?.length} 张图片{source.images_read ? '' : '，原采集未识别图片文字'}。</p>}
        {source.detail_error && <p className="xhs-source-note">正文读取未完成，可以打开原文查看。</p>}
        {Boolean(source.queries?.length) && <p className="xhs-source-query">搜索词：{source.queries?.join('；')}</p>}
        {href && <a href={href} target="_blank" rel="noopener noreferrer" className="xhs-text-link">在小红书查看原文 <ArrowUpRight size={14} aria-hidden="true" /></a>}
      </div>
    </details>
  </li>;
}

function DemoLogin({ id, disabled, onRecovered }: { id: string, disabled: boolean, onRecovered: (task: Task) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [expiredCode, setExpiredCode] = useState<string | null>(null);
  const [pollError, setPollError] = useState('');
  const lastQrId = useRef<string | undefined>(undefined);
  const qr = useMutation({
    mutationFn: (replaceQr: string | undefined) => getLoginDemoQr(id, replaceQr),
    onMutate: () => setPollError(''),
    onSuccess: data => { lastQrId.current = data.qr_id ?? undefined; },
  });
  const expiresAt = qr.data?.expires_at ?? 0;
  const expired = Boolean(qr.data?.qr_id && (expiredCode === qr.data.qr_id || Date.now() >= expiresAt * 1000));
  const openedInitially = useRef(false);
  const loadQr = qr.mutate;

  useEffect(() => {
    if (openedInitially.current || disabled) return;
    openedInitially.current = true;
    dialog.current?.showModal();
    setOpen(true);
    loadQr(undefined);
  }, [disabled, loadQr]);

  useEffect(() => {
    if (!open || !qr.isSuccess || disabled) return;
    let stopped = false;
    let probeTimer: number;
    const codeId = qr.data?.qr_id;
    const clock = codeId ? window.setTimeout(() => setExpiredCode(codeId), Math.max(0, expiresAt * 1000 - Date.now())) : undefined;
    async function probe() {
      try {
        const task = await retryTaskAfterLogin(id);
        if (!stopped) onRecovered(task);
      } catch (error) {
        if (stopped) return;
        if (error instanceof ApiError && ['LOGIN_NOT_READY', 'LOGIN_CHECK_UNAVAILABLE', 'LOGIN_PROBE_BUSY'].includes(error.code)) {
          if (Date.now() < expiresAt * 1000) probeTimer = window.setTimeout(probe, 8000);
        } else {
          setPollError(errorMessage(error));
        }
      }
    }
    probeTimer = window.setTimeout(probe, qr.data?.image ? 3000 : 0);
    return () => {
      stopped = true;
      window.clearTimeout(probeTimer);
      window.clearTimeout(clock);
    };
  }, [id, qr.isSuccess, qr.data?.image, qr.data?.qr_id, disabled, expiresAt, onRecovered, open]);

  function show() {
    dialog.current?.showModal();
    setOpen(true);
    if (!qr.isPending) qr.mutate(undefined);
  }

  return <>
    <button className="button button--primary" type="button" disabled={disabled} onClick={show}>在工作台扫码登录</button>
    <dialog className="xhs-login-dialog" ref={dialog} aria-label="小红书登录" onClose={() => setOpen(false)}>
    <h3>扫码登录小红书</h3>
    <p>请用你的小红书 App 扫码。登录成功后，这项任务会自动继续。</p>
    <button className="button button--secondary" type="button"
      disabled={disabled || qr.isPending}
      onClick={() => qr.mutate(lastQrId.current)}>{qr.isPending ? '正在获取登录二维码…' : '获取新二维码'}</button>
    {qr.isSuccess && qr.data?.image && !expired && <>
      <img width={224} height={224} style={{ display: 'block', maxWidth: '100%', objectFit: 'contain' }}
        src={`data:image/png;base64,${qr.data.image}`} alt="使用小红书 App 扫描的登录二维码" />
      <p>如果小红书提示二维码已过期，可立即获取新二维码。</p>
    </>}
    {qr.isSuccess && qr.data?.image && expired && <p>二维码已过期，可获取新二维码。</p>}
    {qr.isError && <p role="alert">{errorMessage(qr.error)}</p>}
    {pollError && <p role="alert">{pollError}</p>}
    <form method="dialog"><button className="button button--secondary">关闭</button></form>
    </dialog>
  </>;
}

function TaskDetail({ id, history }: { id: string; history?: ReactNode }) {
  const taskQuery = useTask(id);
  const queryClient = useQueryClient();
  const task = taskQuery.data;
  const [sourceQuery, setSourceQuery] = useState('');
  const [readOnly, setReadOnly] = useState(false);
  const updateTask = useCallback((updated: Task) => {
    queryClient.setQueryData<Task>(keys.task(id), current =>
      current && Date.parse(current.updated_at) > Date.parse(updated.updated_at) ? current : updated);
    void queryClient.invalidateQueries({ queryKey: keys.tasks });
  }, [queryClient, id]);
  const cancel = useMutation({ mutationFn: () => cancelTask(id), onSuccess: updated => {
    queryClient.setQueryData(keys.task(id), updated); void queryClient.invalidateQueries({ queryKey: keys.tasks });
  } });
  const recovery = useMutation({ mutationFn: () => retryTaskAfterLogin(id), onSuccess: updated => {
    queryClient.setQueryData(keys.task(id), updated); void queryClient.invalidateQueries({ queryKey: keys.tasks });
  } });
  useEffect(() => {
    if (task && !isActive(task)) void queryClient.invalidateQueries({ queryKey: keys.tasks });
  }, [task?.status, queryClient]);
  if (taskQuery.isPending) return <><Loading label="正在打开调研记录…" />{history}</>;
  if (!task) return <><Loading active={false} label="正在打开调研记录…" /><RetryNotice error={taskQuery.error} onRetry={() => void taskQuery.refetch()} /><Link className="button button--secondary" to="/research">新建调研</Link>{history}</>;
  const active = isActive(task);
  const result: NonNullable<typeof task.result> = task.result ?? { coverage: '' };
  const sources = result.sources ?? [];
  const filteredSources = sources.filter(source => (!readOnly || (source.detail_read && source.text?.trim())) && (source.title + '\n' + (source.detail_read ? source.text || '' : '')).toLocaleLowerCase().includes(sourceQuery.trim().toLocaleLowerCase()));
  const counts = result.counts;
  const status = task.cancel_requested && active ? '正在停止' : statusLabels[task.status];
  const hasSearchClues = sources.some(source => !source.detail_read && safeExternalUrl(source.source_url));
  const sourceAccessBlocked = task.error?.code === 'LOGIN_REQUIRED' || task.error?.code === 'VERIFICATION_REQUIRED';
  const taskNotice = task.error && (hasSearchClues && sourceAccessBlocked
    ? '已保留本次搜索的候选线索与原链接，正文暂未读取。' : issueText(task.error.code));
  const warnings = [...new Set((result.warnings ?? []).map(warning => issueText(warning.code)))].filter(message => message !== (task.error ? issueText(task.error.code) : ''));
  return <><Loading active={false} label="正在打开调研记录…" /><article className="xhs-task" aria-labelledby="task-title">
    <aside className="xhs-task-controls"><div className="xhs-task-topline"><span className="status-badge" data-status={task.status}>{active ? <LoaderCircle size={13} className="xhs-spin" aria-hidden="true" /> : task.status === 'succeeded' ? <Check size={13} aria-hidden="true" /> : null}{status}</span><span>{formatDate(task.created_at)} 创建</span></div>
    <h2 id="task-title">{taskTitle(task)}</h2>
    <p className="xhs-task-mode">{task.request.mode === 'research' ? '智能调研' : task.request.summarize ? '关键词采集与总结' : '关键词采集'}{task.request.model_choice && <> · {modelLabels[task.request.model_choice]}</>} · 最多读取 {task.request.limits?.max_notes ?? 5} 篇</p>
    <div className="xhs-task-progress">
      <div><p role="status">{active ? task.cancel_requested ? '正在结束当前操作，已取得的资料会保留。' : stages[task.stage] || '正在处理资料' : task.status === 'succeeded' ? '这次调研已完成' : '本次执行已结束'}</p><span>已搜索 {counts?.searches ?? 0} 次，已读取 {counts?.notes_read ?? 0} 篇正文</span></div>
      {active && <button type="button" className="button button--secondary" disabled={cancel.isPending || task.cancel_requested} onClick={() => cancel.mutate()}><Square size={13} aria-hidden="true" />{task.cancel_requested || cancel.isPending ? '正在停止…' : '停止调研'}</button>}
    </div>
    {taskQuery.isError && <RetryNotice error={taskQuery.error} onRetry={() => void taskQuery.refetch()} />}
    {cancel.isError && <div className="inline-notice xhs-error" role="alert">未能确认停止请求。<button className="xhs-text-button" type="button" onClick={() => cancel.mutate()}>重试停止</button></div>}
    {(task.error || task.login_retry_exhausted || task.login_demo_qr_available) && <div className="inline-notice xhs-task-notice" role="alert">{task.login_retry_exhausted ? "本任务已重试一次，仍需处理采集账号状态。已取得的资料可在下方查看。" : task.login_demo_qr_available ? "请扫码登录你的小红书账号，完成后将继续原任务。" : taskNotice}</div>}
    {task.login_retry_available && <div className="inline-notice">
      <p>采集账号处理完成后，可以用原来的调研设置再执行一次。</p>
      {task.login_demo_qr_available && <DemoLogin id={id} disabled={cancel.isPending || recovery.isPending} onRecovered={updateTask} />}
      <div className="information-actions">
        {!task.login_demo_qr_available && <button className="button button--primary" type="button" disabled={recovery.isPending || cancel.isPending}
          onClick={() => recovery.mutate()}>{recovery.isPending ? '正在检查登录…' : '确认恢复并重试'}</button>}
        <button className="button button--secondary" type="button" disabled={recovery.isPending || cancel.isPending}
          onClick={() => cancel.mutate()}>取消本次恢复</button>
      </div>
      {recovery.isError && <p role="alert">{errorMessage(recovery.error)}</p>}
    </div>}
    {warnings.length > 0 && <details className="xhs-warnings"><summary aria-live="polite">本次资料说明（{warnings.length} 项）</summary><ul>{warnings.map(warning => <li key={warning}>{warning}</li>)}</ul></details>}
    {history}</aside><div className="xhs-task-results">
    {result.answer && <section className="xhs-answer" aria-labelledby="answer-heading"><h3 id="answer-heading">调研整理</h3><div className="xhs-markdown"><ReactMarkdown skipHtml components={{
      img: () => null,
      h1: ({ children }) => <h4>{children}</h4>,
      h2: ({ children }) => <h4>{children}</h4>,
      h3: ({ children }) => <h4>{children}</h4>,
      a: ({ href, children }) => {
        const url = href ? safeExternalUrl(href) : undefined;
        const sourceIndex = url ? sources.findIndex(source => safeExternalUrl(source.source_url) === url) : -1;
        if (sourceIndex >= 0) return <a href={`#source-${sourceIndex + 1}`}>{children}</a>;
        return url ? <a href={url} target="_blank" rel="noopener noreferrer">{children}<span className="sr-only">（新窗口）</span></a> : <span>{children}</span>;
      },
    }}>{result.answer}</ReactMarkdown></div></section>}
    <section className="xhs-sources" aria-labelledby="sources-heading"><div className="xhs-section-heading"><h3 id="sources-heading">来源资料 <span>{sources.length}</span></h3><BookOpen size={20} strokeWidth={1.5} aria-hidden="true" /></div>
      {sources.length > 0 && <div className="information-filters"><label>筛选本次结果<input type="search" value={sourceQuery} onChange={e => setSourceQuery(e.target.value)} placeholder="搜索标题或已读正文"/></label><label><input type="checkbox" checked={readOnly} onChange={e => setReadOnly(e.target.checked)}/>只看已读正文</label><span role="status">显示{filteredSources.length}/{sources.length}条</span></div>}
      {sources.length ? filteredSources.length ? <ol>{filteredSources.map(source => <SourceItem key={source.note_id} source={source} index={sources.indexOf(source)} taskId={id} />)}</ol> : <p>当前筛选没有匹配资料，可以清除关键词或取消已读筛选。</p>
        : <div className="xhs-source-empty"><BookOpen size={28} strokeWidth={1.3} aria-hidden="true" /><p>{active ? '找到的资料会陆续显示在这里。' : '这次没有保存到来源资料。'}</p>{!active && <Link to="/research" className="xhs-text-link">换个关键词再试试</Link>}</div>}
    </section>
    <p className="xhs-coverage">{result.coverage || '仅展示本次搜索范围内的资料，不代表平台全部相关信息。'}</p></div>
  </article></>;
}

function History({ selectedId }: { selectedId?: string }) {
  const [showAll, setShowAll] = useState(false);
  const history = useTasks(20);
  const rows = history.data ?? [];
  return <details className="xhs-history">
    <summary><Clock3 size={15} aria-hidden="true" />调研记录</summary>
    {history.isPending && <div role="status"><p>正在读取记录…</p><Skeleton /><Skeleton /></div>}
    {history.isError && <RetryNotice error={history.error} onRetry={() => void history.refetch()} />}
    {history.data?.length === 0 && <p>暂无调研记录。</p>}
    {rows.length > 0 && <ul>{(showAll ? rows : rows.slice(0, 3)).map(task => <li key={task.id}>
      <Link to={`/research/${encodeURIComponent(task.id)}`} aria-current={task.id === selectedId ? 'page' : undefined}>
        <span className="xhs-history-title">{taskTitle(task)}</span>
        <span className="xhs-history-meta"><span className="xhs-status-dot" data-status={task.status} aria-hidden="true" />
          {task.cancel_requested && isActive(task) ? '正在停止' : statusLabels[task.status]}
          <time dateTime={task.created_at}>{formatDate(task.created_at)}</time>
        </span>
      </Link>
    </li>)}</ul>}
    {rows.length > 3 && <button type="button" className="xhs-text-button" aria-expanded={showAll}
      onClick={() => setShowAll(!showAll)}>{showAll ? '收起更多记录' : '查看更多记录'}</button>}
  </details>;
}

export default function ResearchPage() {
  const { taskId } = useParams();
  const [params] = useSearchParams();
  const context = ['q', 'discovery', 'candidate'].flatMap(name => params.getAll(name).map(value => [name, value]));
  const storageKey = context.length ? draftKey + JSON.stringify(context) : draftKey;
  return <section className="xhs-page">
    <div className="xhs-page-heading"><PageHead title={taskId ? "调研详情" : "经验搜集"} actions={taskId
      ? <Link to="/research" className="button button--primary"><Plus size={17} aria-hidden="true" />搜索资料</Link>
      : <Link className="xhs-back" to="/"><ArrowLeft size={14} aria-hidden="true" />返回首页</Link>} /></div>
    <div className="xhs-workspace"><div className="xhs-main">{taskId ? <TaskDetail key={taskId} id={taskId} history={<History selectedId={taskId} />} /> : params.has('discovery') || params.has('candidate') || params.has('mode') || params.has('source') ? <ResearchForm key={storageKey} storageKey={storageKey} history={<History />} /> : <ExperienceSearch history={<History />} />}</div></div>
  </section>;
}
