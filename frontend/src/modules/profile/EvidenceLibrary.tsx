import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router';
import { FileText, Upload } from 'lucide-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Dialog } from './ProfileDialog';
import { ApiError, request } from '../../shared/http';
import { Text, Choice } from './controls';
import { categories, filesKey, folders, foldersKey, getFolders, newRecord, type FileRecord, type Recognition, type ResumeRecord } from './portfolio';
import { fileHash, keepCurrentResume, markCurrentResume, resumeKey } from './resume';
import type { ProfileRecord } from './model';

export function portfolioError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.code === 'FOLDER_NAME_EXISTS') return '已有同名文件夹，请换一个名称。';
    if (error.code === 'FOLDER_NOT_FOUND') return '文件夹已不存在，请重新读取。';
    if (error.code === 'FILE_IN_USE') return '这份文件已关联履历，请先在履历中解除关联。';
    if (error.code === 'MODEL_NOT_CONFIGURED') return '证书识别尚未启用，可以手动填写履历。';
    if (error.code === 'MODEL_DAILY_LIMIT' || error.status === 429) return '今天的识别次数已用完，请稍后再试。';
    if (error.code === 'MODEL_REQUEST_RUNNING') return '正在识别，请稍后查看。';
    if (error.code.startsWith('MODEL_')) return '证书识别没有成功，请稍后重试。';
    if (error.status === 413) return '文件过大，请压缩后重试。';
    if (error.status === 422) return '请检查填写的格式和文件内容后重试。';
    if (error.status === 409) return '这份资料刚在别处更新，请重新读取后再保存。';
  }
  return '操作没有成功，请稍后重试。';
}

/** Shared by the evidence library and the unified materials file preview. */
export function CertificateRecognition({ file, owner, disabled = false }: { file: Pick<FileRecord, 'id'>; owner: string; disabled?: boolean }) {
  const cache = useQueryClient();
  const [open, setOpen] = useState(false), [consent, setConsent] = useState(false);
  const [pending, setPending] = useState(false), [error, setError] = useState('');
  const [count, setCount] = useState<number | null>(null);
  const alive = useRef(true), busy = useRef(false), requestId = useRef<string | null>(null);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  async function read(recognize: boolean) {
    if (busy.current || recognize && !consent) return;
    busy.current = true; setPending(true); setError('');
    try {
      let results: Recognition[];
      if (recognize) {
        requestId.current ??= crypto.randomUUID();
        results = [await request<Recognition>(`/materials/files/${file.id}/recognize`, {
          method: 'POST', expectedUser: owner,
          body: JSON.stringify({ request_id: requestId.current, image_consent: true }),
        })];
      } else results = await request<Recognition[]>(`/materials/files/${file.id}/recognitions`, { expectedUser: owner });
      if (!alive.current) return;
      setCount(results.reduce((total, result) => total + result.items.filter(item => !item.confirmed).length, 0));
      setOpen(false);
      if (recognize) {
        const queryKey = ['materials', owner, 'recognitions'];
        await cache.cancelQueries({ queryKey }); await cache.invalidateQueries({ queryKey });
      }
    } catch (problem) { if (alive.current) setError(portfolioError(problem)); }
    finally { busy.current = false; if (alive.current) setPending(false); }
  }
  return <div className="certificate-recognition">
    <div className="page-actions">
      <button className="text-button" disabled={disabled || pending} onClick={() => { setError(''); setConsent(false); setOpen(true); }}>识别证书</button>
      <button className="text-button" disabled={disabled || pending} onClick={() => void read(false)}>查看识别记录</button>
    </div>
    {count !== null && <p role="status" className="pb-library-notice">{count ? <>识别出 {count} 条新记录，<Link className="text-link" to="/profile">去个人画像确认</Link></> : '未识别出新记录。'}</p>}
    {pending && !open && <p role="status">正在读取证书记录…</p>}
    {error && !open && <p className="pb-error" role="alert">{error}</p>}
    <Dialog open={open} onClose={() => { if (!pending) setOpen(false); }} title="识别证书">
      <p>这张图片会发给 AI 识别。请先确认图片里没有身份证号、手机号等个人信息，或已遮挡。</p>
      <label className="certificate-consent"><input type="checkbox" checked={consent} disabled={pending} onChange={event => setConsent(event.target.checked)} /><span>我已确认图片中没有上述个人信息，或已遮挡。</span></label>
      {error && <p className="pb-error" role="alert">{error}</p>}
      <div className="page-actions">
        <button className="button button--primary" disabled={pending || !consent} onClick={() => void read(true)}>{pending ? '正在识别…' : '确认识别'}</button>
        <button className="button button--secondary" disabled={pending} onClick={() => setOpen(false)}>取消</button>
      </div>
    </Dialog>
  </div>;
}

export function FileThumbnail({ file, owner }: { file: FileRecord; owner: string }) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    if (!file.media_type.startsWith('image/')) return;
    let active = true, objectUrl = '';
    const controller = new AbortController();
    void request<Blob>(`/materials/files/${file.id}/thumbnail`, { responseType: 'blob', expectedUser: owner, signal: controller.signal }).then(blob => {
      if (active) { objectUrl = URL.createObjectURL(blob); setUrl(objectUrl); }
    }).catch(() => {});
    return () => { active = false; controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [file.id, file.media_type, owner]);
  return url ? <img src={url} alt={file.filename} loading="lazy" /> : <FileText size={36} aria-hidden="true" />;
}

export async function downloadEvidence(file: FileRecord, owner: string) {
  const blob = await request<Blob>(`/materials/files/${file.id}/download`, { responseType: 'blob', expectedUser: owner });
  const url = URL.createObjectURL(blob), anchor = document.createElement('a');
  anchor.href = url; anchor.download = file.filename; anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}

type Suggestion = { recognition: Recognition; index: number; record: ResumeRecord; checked: boolean };
export function EvidenceLibrary({ owner, files, revision, onConfirmed, mode = 'files', folder = null, renderHeader }: {
  folder?: string | null; renderHeader?: (controls: ReactNode) => ReactNode;
  mode?: 'files' | 'suggestions'; owner: string; files: FileRecord[]; revision: () => number; onConfirmed: (record: ProfileRecord) => void;
}) {
  const cache = useQueryClient();
  const folderList = useQuery({ queryKey: foldersKey(owner), queryFn: ({ signal }) => getFolders(signal, owner), enabled: mode === 'files' });
  const availableFolders = folderList.data ?? [];
  const folderName = (id: string) => availableFolders.find(item => item.id === id)?.name ?? '';
  const [uploadCategory, setUploadCategory] = useState('');
  const [pending, setPending] = useState(false), [error, setError] = useState(''), [notice, setNotice] = useState('');
  const [drag, setDrag] = useState(false), [suggestions, setSuggestions] = useState<Suggestion[]>([]), [confirming, setConfirming] = useState(false);
  const [rename, setRename] = useState<FileRecord | null>(null);
  const input = useRef<HTMLInputElement>(null), resumeInput = useRef<HTMLInputElement>(null);
  const alive = useRef(true), busy = useRef(false), known = useRef(new Map<string, string>());
  const requests = useRef(new Map<string, string>());
  const dialogRevision = useRef(0), dragDepth = useRef(0);
  useEffect(() => { setUploadCategory(folder ?? ''); }, [folder]);
  const savedSuggestions = useQuery({
    queryKey: ['materials', owner, 'recognitions', files.filter(file => file.media_type.startsWith('image/')).map(file => file.id)],
    enabled: mode === 'suggestions',
    queryFn: async ({ signal }) => (await Promise.all(files.filter(file => file.media_type.startsWith('image/')).map(file =>
      request<Recognition[]>(`/materials/files/${file.id}/recognitions`, { expectedUser: owner, signal })))).flat(),
  });
  const unconfirmed = (savedSuggestions.data ?? []).reduce((count, recognition) => count + recognition.items.filter(item => !item.confirmed).length, 0);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const idFor = (key: string) => { if (!requests.current.has(key)) requests.current.set(key, crypto.randomUUID()); return requests.current.get(key)!; };
  // A list request that started before this write may still be in flight (e.g. a drop right after the page opens).
  // Invalidating alone would reuse that stale request, so cancel it first and fetch again.
  const refresh = async () => {
    const keys = [filesKey(owner), foldersKey(owner), resumeKey(owner), ['materials', owner, 'recognitions']];
    await Promise.all(keys.map(queryKey => cache.cancelQueries({ queryKey })));
    await Promise.all(keys.map(queryKey => cache.invalidateQueries({ queryKey })));
  };
  const dropQueue = useRef(Promise.resolve());
  function queueDrop(work: () => Promise<void>) {
    const next = dropQueue.current.then(async () => { while (busy.current && alive.current) await new Promise(resolve => setTimeout(resolve, 50)); if (alive.current) await work(); });
    dropQueue.current = next.catch(() => {});
    return next;
  }
  async function run(work: () => Promise<void>) {
    if (busy.current) return;
    busy.current = true; setPending(true); setError('');
    try { await work(); } catch (problem) { if (alive.current) setError(portfolioError(problem)); }
    finally { busy.current = false; if (alive.current) setPending(false); }
  }
  function showSuggestions(results: Recognition[]) {
    const next = results.flatMap(recognition => recognition.items.flatMap((item, index) => item.confirmed ? [] : [{ recognition, index, checked: false,
      record: { ...newRecord('competition'), id: item.record_id, name: item.name, level: item.level, organization: item.organization,
        start_month: /^\d{4}-\d{2}/.test(item.time) ? item.time.slice(0, 7) : '', description: item.time ? [`颁发时间：${item.time}`] : [], file_ids: [recognition.file_id] },
    }]));
    dialogRevision.current = revision(); setSuggestions(next); setNotice(next.length ? `识别出 ${next.length} 条新记录，` : '未识别出新记录。');
  }
  async function upload(selected: FileList | File[], resume: boolean, category = uploadCategory) {
    const batch = Array.from(selected);
    if (!batch.length) return;
    await run(async () => {
      let hasImage = false;
      for (const file of batch) {
        let stored: FileRecord | null;
        if (resume) stored = await keepCurrentResume(file, owner, known.current, () => alive.current);
        else {
          const hash = await fileHash(file);
          if (!alive.current) return;
          const body = new FormData(); body.append('file', file); if (category) body.append('folder_id', category);
          body.append('request_id', idFor(`upload:${hash}:${file.name}:${category}`));
          stored = await request<FileRecord>('/materials/files', { method: 'POST', body, expectedUser: owner });
        }
        if (!alive.current || !stored) return;
        await refresh();
        if (!alive.current) return;
        hasImage ||= stored.media_type.startsWith('image/');
      }
      if (!alive.current) return;
      setSuggestions([]);
      setNotice(hasImage ? '已上传。可以识别证书里的获奖信息' : '已上传。');
    });
  }
  async function confirmSelected() {
    await run(async () => {
      let expected = dialogRevision.current;
      for (const suggestion of suggestions.filter(item => item.checked)) {
        if (!alive.current) return;
        const result = await request<ProfileRecord>(`/materials/files/${suggestion.recognition.file_id}/confirm-recognition`, {
          method: 'POST', expectedUser: owner, body: JSON.stringify({ expected_revision: expected,
            request_id: idFor(`confirm:${expected}:${JSON.stringify(suggestion.record)}`), recognition_id: suggestion.recognition.request_id,
            item_index: suggestion.index, confirmed: true, record: suggestion.record }),
        });
        if (!alive.current) return;
        expected = result.profile_revision; dialogRevision.current = expected; onConfirmed(result);
        setSuggestions(old => old.filter(item => item.record.id !== suggestion.record.id));
        const file = files.find(item => item.id === suggestion.recognition.file_id);
        const suggestedName = [suggestion.record.start_month || suggestion.recognition.items[suggestion.index].time, suggestion.record.name, suggestion.record.level].filter(Boolean).join('_').replace(/[\\/:*?"<>|]/g, '_').slice(0, 150) + '.jpg';
        if (file && file.filename !== suggestedName) {
          try { await request(`/materials/files/${file.id}`, { method: 'PATCH', expectedUser: owner,
            body: JSON.stringify({ filename: suggestedName }) }); }
          catch { if (alive.current) setError('履历已保存，文件重命名未成功，可以手动修改。'); }
        }
      }
      if (alive.current) { setConfirming(false); setNotice('已保存到个人画像。'); await refresh(); }
    });
  }

  const feedback = <>
    {notice && <p role="status" className="pb-library-notice">{mode === 'files' && suggestions.length > 0 ? '识别出 ' + suggestions.length + ' 条新记录，' : notice}{mode === 'files' && suggestions.length > 0 && <Link className="text-link" to="/profile">去个人画像确认</Link>}</p>}
    {error && <p className="pb-error" role="alert">{error}</p>}
  </>;
  // Listen on the whole document, including the navigation and the whitespace below folders.
  // A layout effect attaches the listeners in the same task as the first render, so a drop right after load is not lost.
  useLayoutEffect(() => {
    if (mode !== 'files') return;
    const isFile = (event: DragEvent) => Array.from(event.dataTransfer?.types ?? []).includes('Files');
    const enter = (event: DragEvent) => { if (isFile(event)) { event.preventDefault(); dragDepth.current++; setDrag(true); } };
    const over = (event: DragEvent) => { if (isFile(event)) { event.preventDefault(); if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy'; } };
    const leave = (event: DragEvent) => { if (isFile(event) && --dragDepth.current <= 0) { dragDepth.current = 0; setDrag(false); } };
    const drop = (event: DragEvent) => {
      if (!isFile(event)) return;
      event.preventDefault(); dragDepth.current = 0; setDrag(false);
      // A drop during another upload is queued instead of silently ignored.
      if (event.dataTransfer) { const dropped = Array.from(event.dataTransfer.files), category = folder ?? uploadCategory; void queueDrop(() => upload(dropped, false, category)); }
    };
    const clear = () => { dragDepth.current = 0; setDrag(false); };
    document.addEventListener('dragenter', enter); document.addEventListener('dragover', over);
    document.addEventListener('dragleave', leave); document.addEventListener('drop', drop); window.addEventListener('blur', clear);
    return () => {
      document.removeEventListener('dragenter', enter); document.removeEventListener('dragover', over);
      document.removeEventListener('dragleave', leave); document.removeEventListener('drop', drop); window.removeEventListener('blur', clear);
    };
  });
  const controls = <>
    <select aria-label="上传文件夹" value={uploadCategory} disabled={pending} onChange={e => setUploadCategory(e.target.value as typeof uploadCategory)}><option value="">自动分类</option>{availableFolders.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
    <button className="button button--primary" disabled={pending} onClick={() => input.current?.click()}><Upload size={16} aria-hidden="true" />{pending ? '处理中…' : '上传文件'}</button>
  </>;
  return <>
    {mode === 'files' && renderHeader?.(controls)}
    <section className="pb-library" aria-label="证明材料">
    {mode === 'suggestions' ? <>
      {feedback}
      {savedSuggestions.isPending && <p role="status">正在读取证书记录…</p>}
      {savedSuggestions.isError && <p role="alert" className="pb-error">证书记录暂时读不出来。<button className="text-button" onClick={() => void savedSuggestions.refetch()}>重新读取</button></p>}
      {unconfirmed > 0 && <p className="inline-notice pb-library-notice">有 {unconfirmed} 条来自证书的新记录待确认<button className="text-button" onClick={() => { showSuggestions(savedSuggestions.data ?? []); setConfirming(true); }}>逐条确认</button></p>}
    </> : <>
    <input ref={input} type="file" multiple className="sr-only" aria-label="上传证明文件" onChange={e => { if (e.target.files) void upload(e.target.files, false); e.target.value = ''; }} />
    <input ref={resumeInput} type="file" accept=".pdf,.docx,.txt" className="sr-only" aria-label="替换当前简历" onChange={e => { if (e.target.files) void upload(e.target.files, true); e.target.value = ''; }} />
    {feedback}
    {drag && <div className="files-drop-overlay" role="status"><Upload size={32} aria-hidden="true" /><strong>松开上传到{folder ? folderName(folder) : uploadCategory ? folderName(uploadCategory) : '文件夹'}</strong></div>}
    {availableFolders.filter(item => item.id === folder).map(({ id: category, name: title }) => <section key={category} className="page-section" aria-label={title}>
    {!files.some(file => file.folder_id === category) && <p className="muted">空</p>}
    <div className="pb-evidence-grid">{files.filter(file => file.folder_id === category).map(file => <article key={file.id} className={`pb-file${file.current_resume ? ' pb-resume' : ''}`} aria-label={file.filename}>
      <button className="pb-file-preview" aria-label={`下载${file.filename}`} onClick={() => void run(() => downloadEvidence(file, owner))}><FileThumbnail file={file} owner={owner} /></button>
      <h3>{file.filename}</h3><span className="pb-file-category">{folderName(file.folder_id ?? '') || folders[file.category]}</span>{file.current_resume && <span className="pb-current">当前简历</span>}
      <label className="pb-file-classify">移到<select aria-label={`移到${file.filename}`} value={file.folder_id ?? ''} disabled={pending} onChange={e => void run(async () => { await request(`/materials/files/${file.id}`, { method: 'PATCH', expectedUser: owner, body: JSON.stringify({ folder_id: e.target.value }) }); await refresh(); })}>{availableFolders.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <div className="pb-file-actions">
        {file.current_resume ? <button className="text-button" disabled={pending} onClick={() => resumeInput.current?.click()}>替换</button> : file.category === 'resume' && <button className="text-button" disabled={pending} onClick={() => void run(async () => { await markCurrentResume(file.id, owner); await refresh(); })}>设为当前简历</button>}
        {file.media_type.startsWith('image/') && <CertificateRecognition file={file} owner={owner} disabled={pending} />}
        <button className="text-button" disabled={pending} onClick={() => setRename(file)}>重命名</button>
        <button className="text-button" disabled={pending} onClick={() => { if (window.confirm('删除这份文件？')) void run(async () => { await request(`/materials/files/${file.id}`, { method: 'DELETE', expectedUser: owner }); await refresh(); }); }}>删除</button>
      </div>
    </article>)}</div></section>)}
    </>}
    <Dialog open={!!rename} onClose={() => setRename(null)} title="文件重命名" className="pb">
      {error && <p className="pb-error" role="alert">{error}</p>}
      {rename && <form onSubmit={e => { e.preventDefault(); const value = rename; void run(async () => { await request(`/materials/files/${value.id}`, { method: 'PATCH', expectedUser: owner, body: JSON.stringify({ filename: value.filename }) }); if (alive.current) setRename(null); await refresh(); }); }}>
        <Text label="文件名" required value={rename.filename} onChange={filename => setRename({ ...rename, filename })} /><button className="button button--primary" disabled={pending}>保存</button>
      </form>}
    </Dialog>
    <Dialog open={confirming} onClose={() => { if (!pending) setConfirming(false); }} title="确认识别记录" className="pb pb-recognition">
      {error && <p className="pb-error" role="alert">{error}</p>}
      {suggestions.map((suggestion, index) => {
        const item = suggestion.recognition.items[suggestion.index];
        const update = (change: Partial<ResumeRecord>) => setSuggestions(old => old.map((value, i) => i === index ? { ...value, record: { ...value.record, ...change } } : value));
        return <fieldset key={suggestion.record.id} className="pb-suggestion" disabled={pending}>
          <legend><label><input type="checkbox" checked={suggestion.checked} onChange={e => setSuggestions(old => old.map((value, i) => i === index ? { ...value, checked: e.target.checked } : value))} />写入第 {index + 1} 条</label></legend>
          <p>获奖人：{item.recipient || '未识别'}</p>{item.recipient_mismatch && <p className="pb-error">获奖人与姓名不一致，请核对。</p>}
          <div className="pb-form-grid">
            <Text label="名称" value={suggestion.record.name} onChange={name => update({ name })} />
            <Text label="等级或成绩" value={suggestion.record.level} onChange={level => update({ level })} />
            <Text label="颁发单位" value={suggestion.record.organization} onChange={organization => update({ organization })} />
            <Text label="时间" value={suggestion.record.start_month} type="month" onChange={start_month => update({ start_month, description: start_month ? [`颁发时间：${start_month}`] : [] })} />
            <Choice label="履历类别" value={suggestion.record.category} options={Object.keys(categories)} labels={categories} onChange={category => update({ category: category as ResumeRecord['category'] })} />
          </div>
        </fieldset>;
      })}
      <button className="button button--primary" disabled={pending || !suggestions.some(item => item.checked && item.record.name.trim()) || suggestions.some(item => item.checked && !item.record.name.trim())} onClick={() => void confirmSelected()}>{pending ? '正在保存…' : '确认选中记录'}</button>
    </Dialog>
  </section></>;
}
