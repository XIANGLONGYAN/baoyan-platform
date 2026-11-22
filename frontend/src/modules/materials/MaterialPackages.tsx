import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowDown, ArrowUp, Download, Package, Trash2 } from 'lucide-react';
import { useAuth } from '../accounts/AuthProvider';
import { formatDate } from '../../shared/format';
import * as api from './api';

type Picked = { item: api.PackageItem; title: string; reviewed: boolean | null };
type Draft = { request_id: string; title: string; target: string; picked: Picked[] };
const emptyDraft = (): Draft => ({ request_id: crypto.randomUUID(), title: '申请材料包', target: '', picked: [] });
function restore(key: string): Draft {
  try {
    const saved = JSON.parse(sessionStorage.getItem(key) || 'null');
    if (saved && typeof saved.request_id === 'string' && typeof saved.title === 'string' && saved.title.length <= 200
      && typeof saved.target === 'string' && saved.target.length <= 2000 && Array.isArray(saved.picked) && saved.picked.length <= 30
      && saved.picked.every((row: Picked) => row && typeof row.title === 'string' && row.item
        && ['document', 'file'].includes(row.item.source) && typeof row.item.id === 'string')) return saved;
  } catch { /* Private browser drafts are optional. */ }
  return emptyDraft();
}
const itemKey = (item: api.PackageItem) => `${item.source}:${item.id}:${item.revision || ''}:${item.source === 'document' ? item.format : ''}`;

export function MaterialPackages() {
  const { user } = useAuth();
  const cache = useQueryClient();
  const key = ['materials', user?.id];
  const draftKey = `baoyan.material-package-draft.${user?.id}`;
  const [draft, setDraft] = useState(() => restore(draftKey));
  const [confirmed, setConfirmed] = useState(false);
  const [candidate, setCandidate] = useState('');
  const [revision, setRevision] = useState('');
  const [format, setFormat] = useState<NonNullable<api.PackageItem['format']>>('pdf');
  const [fileCandidate, setFileCandidate] = useState('');
  const [message, setMessage] = useState('');
  const [actionError, setActionError] = useState('');
  const documents = useQuery({ queryKey: [...key, 'documents'], queryFn: api.materials });
  const files = useQuery({ queryKey: [...key, 'files'], queryFn: api.files });
  const history = useQuery({ queryKey: [...key, 'versions', candidate], queryFn: () => api.versions(candidate), enabled: !!candidate });
  const packages = useQuery({ queryKey: [...key, 'packages'], queryFn: api.packages });
  const versions = history.data || [];
  const chosenVersion = versions.find(row => String(row.revision) === (revision || String(versions[0]?.revision)));
  useEffect(() => { try { sessionStorage.setItem(draftKey, JSON.stringify(draft)); } catch { /* Optional storage. */ } }, [draft, draftKey]);
  const change = (next: Partial<Draft>) => { setDraft(before => ({ ...before, ...next, request_id: crypto.randomUUID() })); setConfirmed(false); setMessage(''); };
  const create = useMutation({ mutationFn: () => api.createPackage({ request_id: draft.request_id, title: draft.title,
    target: draft.target, items: draft.picked.map(row => row.item), confirmed: true }), retry: false,
    onSuccess: record => { setDraft(emptyDraft()); setConfirmed(false); setMessage(`已保存“${record.title}”，共${record.entries.length}项。可从下面下载固定版本 ZIP。`); void cache.invalidateQueries({ queryKey: [...key, 'packages'] }); } });
  const remove = useMutation({ mutationFn: api.removePackage, retry: false,
    onSuccess: () => { setMessage('材料包已删除，源材料和原件保留。'); void cache.invalidateQueries({ queryKey: [...key, 'packages'] }); } });
  const add = (row: Picked) => {
    if (draft.picked.length >= 30 || draft.picked.some(old => itemKey(old.item) === itemKey(row.item))) return;
    change({ picked: [...draft.picked, row] });
  };
  const move = (index: number, offset: number) => { const picked = [...draft.picked]; [picked[index], picked[index + offset]] = [picked[index + offset], picked[index]]; change({ picked }); };
  const download = async (record: api.MaterialPackage) => {
    try { setActionError(''); await api.download(`packages/${record.id}/download`, `${record.title}.zip`); }
    catch (error) { setActionError(api.materialError(error)); }
  };
  return <section className="material-packages" aria-labelledby="packages-title">
    <details><summary><span id="packages-title">附件清单与材料包</span><span className="muted">选版本、核对附件、下载 ZIP</span></summary>
      <p className="muted">选择已保存的材料版本和原文件，按顺序制作材料包。材料更新后，已保存的包保持原样。未保存的正文不会进入材料包。</p>
      <fieldset disabled={create.isPending} className="material-package-fields">
        <div className="material-input-row">
          <label>材料包标题<input maxLength={200} value={draft.title} onChange={event => change({ title: event.target.value })} /></label>
          <label>材料包目标<input maxLength={2000} value={draft.target} onChange={event => change({ target: event.target.value })} placeholder="院校、导师或申请项目，选填" /></label>
        </div>
        <div className="material-package-picker">
          <label>加入已保存材料<select value={candidate} onChange={event => { setCandidate(event.target.value); setRevision(''); }}><option value="">请选择材料</option>{documents.data?.map(row => <option value={row.id} key={row.id}>{row.title}</option>)}</select></label>
          <label>加入的材料版本<select value={revision} onChange={event => setRevision(event.target.value)} disabled={!candidate || history.isPending || history.isError}><option value="">最新保存版{versions[0] ? ` v${versions[0].revision}` : ''}</option>{versions.map(row => <option key={row.revision} value={row.revision}>v{row.revision} · {row.reviewed ? '本人已核对' : '待本人核对'}</option>)}</select></label>
          <label>包内格式<select value={format} onChange={event => setFormat(event.target.value as typeof format)}>{['pdf', 'docx', 'pptx', 'md', 'txt'].map(value => <option key={value} value={value}>{value.toUpperCase()}</option>)}</select></label>
          <button type="button" className="button button--secondary" disabled={!chosenVersion || history.isError || draft.picked.length >= 30 || draft.picked.some(row => itemKey(row.item) === itemKey({ source: 'document', id: candidate, revision: chosenVersion?.revision, format }))} onClick={() => { if (chosenVersion) add({ item: { source: 'document', id: candidate, revision: chosenVersion.revision, format }, title: chosenVersion.title, reviewed: chosenVersion.reviewed }); }}>加入材料清单</button>
        </div>
        {documents.isPending && <p role="status">正在读取材料…</p>}
        {documents.isError && <p role="alert">材料读取失败。<button type="button" onClick={() => documents.refetch()}>重试</button></p>}
        {candidate && history.isPending && <p role="status">正在读取保存版本…</p>}
        {history.isError && <p role="alert">版本读取失败。<button type="button" onClick={() => history.refetch()}>重新读取版本</button></p>}
        <div className="material-package-picker material-package-file">
          <label>加入原文件<select value={fileCandidate} onChange={event => setFileCandidate(event.target.value)}><option value="">请选择原文件</option>{files.data?.map(row => <option key={row.id} value={row.id}>{row.filename}</option>)}</select></label>
          <button type="button" className="button button--secondary" disabled={!files.data?.some(row => row.id === fileCandidate) || draft.picked.length >= 30 || draft.picked.some(row => row.item.source === 'file' && row.item.id === fileCandidate)} onClick={() => { const file = files.data?.find(row => row.id === fileCandidate); if (file) add({ item: { source: 'file', id: file.id, format: 'pdf', sha256: file.sha256 }, title: file.filename, reviewed: null }); }}>加入原件清单</button>
        </div>
        {files.isPending && <p role="status">正在读取原文件…</p>}
        {files.isError && <p role="alert">原文件读取失败。<button type="button" onClick={() => files.refetch()}>重试</button></p>}
        {!draft.picked.length ? <p className="muted">清单为空，先加入材料版本或原文件。最多30项，单包20MB。</p> : <ol className="material-package-items">{draft.picked.map((row, index) => <li key={itemKey(row.item)}>
          <div><strong>{row.title}</strong><p>{row.item.source === 'document' ? `v${row.item.revision} · ${row.item.format?.toUpperCase()} · ${row.reviewed ? '本人已核对' : '待本人核对'}` : '原文件 · 保留字节与校验值'}</p>
            {row.item.source === 'file' && files.data && !files.data.some(file => file.id === row.item.id) && <p className="material-error">原文件已不在库中，请移除此项或重新选择。</p>}
            {row.item.source === 'document' && documents.data && !documents.data.some(doc => doc.id === row.item.id) && <p className="material-error">源材料已不在库中，请移除此项或重新选择。</p>}
          </div>
          <div className="material-item-actions">
            <button className="icon-button" type="button" aria-label={`上移${row.title}`} disabled={index === 0} onClick={() => move(index, -1)}><ArrowUp size={16} aria-hidden="true" /></button>
            <button className="icon-button" type="button" aria-label={`下移${row.title}`} disabled={index === draft.picked.length - 1} onClick={() => move(index, 1)}><ArrowDown size={16} aria-hidden="true" /></button>
            <button className="icon-button" type="button" aria-label={`移除${row.title}`} onClick={() => change({ picked: draft.picked.filter((_, i) => index !== i) })}><Trash2 size={16} aria-hidden="true" /></button>
          </div>
        </li>)}</ol>}
        <label className="material-review-check"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />我已核对清单、版本、顺序和附件用途，确认制作本包</label>
        <p className="muted">包内含原件、导出文件及材料正文与来源快照。制作材料包不会标记已投递，不会改变个人档案或申请清单。待核对内容仍会在包内提示。</p>
        <div className="material-actions"><button className="button button--primary" type="button" disabled={!confirmed || !draft.title.trim() || !draft.picked.length} onClick={() => create.mutate()}><Package size={16} aria-hidden="true" />{create.isPending ? '正在制作…' : '保存固定版本材料包'}</button>{draft.picked.length > 0 && <button type="button" className="button button--secondary" onClick={() => { if (window.confirm('清空本次未制作的附件清单？已保存材料包不变。')) change({ picked: [] }); }}>清空清单</button>}</div>
      </fieldset>
      {create.isError && <p role="alert" className="material-error">{api.materialError(create.error)}</p>}
      {message && <p role="status" className="material-notice">{message}</p>}
      {remove.isError && <p role="alert" className="material-error">{api.materialError(remove.error)}</p>}
      {actionError && <p role="alert" className="material-error">{actionError}</p>}
      <h3>已保存材料包</h3>
      {packages.isPending ? <p role="status">正在读取材料包…</p> : packages.isError ? <p role="alert">材料包读取失败。<button type="button" onClick={() => packages.refetch()}>重试</button></p> : !packages.data?.length ? <p className="muted">尚无材料包，制作后可在这里查看并下载。</p> : <ul className="material-saved-packages">{packages.data.map(record => <li key={record.id}>
        <div><strong>{record.title}</strong><p className="muted">{record.target || '通用材料'} · {record.entries.length}项 · {formatDate(record.created_at)} · {Math.ceil(record.bytes / 1024)} KB</p></div>
        <details><summary>查看固定清单与待核对提示</summary><ol>{record.entries.map((entry, index) => <li key={index}>{entry.title}{entry.revision ? ` v${entry.revision}` : ' · 原件'}<p className="muted">{entry.path}</p></li>)}</ol>{record.warnings.length > 0 && <ul>{record.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>}<p className="muted material-hash">ZIP SHA-256：{record.sha256}</p></details>
        <div className="material-actions"><button type="button" className="button button--secondary" onClick={() => download(record)}><Download size={16} aria-hidden="true" />下载 ZIP</button><button className="button button--ghost" type="button" disabled={remove.isPending} onClick={() => { if (window.confirm('删除此材料包？原件、源材料及其历史版本保留。')) remove.mutate(record.id); }}>删除材料包</button></div>
      </li>)}</ul>}
    </details>
  </section>;
}
