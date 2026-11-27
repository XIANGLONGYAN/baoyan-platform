import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { FileText, Upload } from 'lucide-react';
import { useAuth } from '../../accounts/AuthProvider';
import { getIntake } from '../../profile-intake/api';
import { getCurrentResume, keepCurrentResume, resumeAccept, resumeKey, uploadError, type ResumeFile } from '../../profile/resume';
import { ApiError } from '../../../shared/http';
import type { Material } from '../api';
import { materialError } from '../api';
import * as api from './api';
import { TemplateCards } from './TemplateCards';
import { ResumeOutline } from './ResumeOutline';
import { normalize, type Content, type TemplateId } from './model';

type Start = 'profile' | 'resume' | 'blank';
const actions: Record<Start, [string, string]> = { profile: ['生成简历', '正在生成…'], resume: ['读取简历', '正在读取简历…'], blank: ['新建简历', '正在新建…'] };
const retryable = (error: unknown) => !(error instanceof ApiError) || ['GENERATION_IN_PROGRESS', 'EXTRACTION_IN_PROGRESS', 'INTERNAL_ERROR', 'REQUEST_FAILED'].includes(error.code);

/** One request id per distinct request, kept across retries of the same request after a lost response. */
function useRequestId() {
  const current = useRef<{ fingerprint: string; id: string } | null>(null);
  return {
    take(fingerprint: string) {
      if (current.current?.fingerprint !== fingerprint) current.current = { fingerprint, id: crypto.randomUUID() };
      return current.current.id;
    },
    settle(error?: unknown) { if (!error || !retryable(error)) current.current = null; },
  };
}

/** Choose a template and a starting point. A current resume is reused; it is never asked for twice. */
export function NewResume({ initialTemplate, onCreated, onError, busy, onBusy }: {
  initialTemplate: TemplateId; onCreated: (record: Material, missing?: string[]) => void; onError: (message: string) => void; busy?: boolean; onBusy?: (busy: boolean) => void;
}) {
  const { user } = useAuth();
  const cache = useQueryClient();
  const profile = useQuery({ queryKey: ['material-profile', user?.id], queryFn: () => getIntake() });
  const current = useQuery({ queryKey: resumeKey(user?.id), queryFn: ({ signal }) => getCurrentResume(signal, user?.id), refetchOnWindowFocus: false });
  const [template, setTemplate] = useState<TemplateId>(initialTemplate);
  const [chosen, setChosen] = useState<Start | null>(null);
  const [extracted, setExtracted] = useState<{ file: ResumeFile; content: Content; missing: string[] } | null>(null);
  const requests = useRequestId();
  const hasProfile = !!profile.data?.latest;
  const start: Start = chosen ?? (hasProfile ? 'profile' : current.data ? 'resume' : 'blank');

  // 替换 works like the 个人资料 page: bound to the account it started under, and a file already stored is
  // only marked current again instead of being uploaded twice.
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const signedIn = useRef(user?.id);
  signedIn.current = user?.id;
  const known = useRef(new Map<string, string>());
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const owner = user?.id;
      if (!owner) return null;
      const record = await keepCurrentResume(file, owner, known.current, () => alive.current && signedIn.current === owner);
      return record && { record, owner };
    },
    onSuccess: result => {
      if (!result || !alive.current || signedIn.current !== result.owner) return;
      cache.setQueryData(resumeKey(result.owner), result.record);
      void cache.invalidateQueries({ queryKey: ['materials', result.owner, 'files'] });
      setChosen('resume');
    },
    onError: error => { if (alive.current) onError(uploadError(error)); },
  });
  const run = useMutation({
    mutationFn: async (): Promise<void> => {
      if (start === 'profile') {
        const body = { template };
        const record = await api.fromProfile({ ...body, request_id: requests.take(JSON.stringify(['profile', body])) });
        onCreated(record, record.missing_information);
      } else if (start === 'resume') {
        const file = current.data!;
        const result = await api.extract({ file_id: file.id, request_id: requests.take(JSON.stringify(['extract', file.id, file.sha256])) });
        setExtracted({ file, content: normalize(result.content), missing: result.missing_information });
      } else {
        const body = { template };
        onCreated(await api.create({ ...body, request_id: requests.take(JSON.stringify(['blank', body])) }));
      }
    },
    onMutate: () => { onBusy?.(true); onError(''); },
    onSuccess: () => requests.settle(),
    onError: error => { requests.settle(error); onError(materialError(error)); },
    onSettled: () => onBusy?.(false),
  });
  const confirm = useMutation({
    mutationFn: () => {
      const { content, file } = extracted!;
      const body = { template, content, source_file_id: file.id, title: content.basics.name ? `${content.basics.name}简历` : '简历' };
      return api.create({ ...body, request_id: requests.take(JSON.stringify(['confirm', body])) });
    },
    onMutate: () => { onBusy?.(true); onError(''); },
    onSuccess: record => { requests.settle(); onCreated(record, extracted?.missing); },
    onError: error => { requests.settle(error); onError(materialError(error)); },
    onSettled: () => onBusy?.(false),
  });
  const working = busy || run.isPending || confirm.isPending || upload.isPending;
  const replace = (label: string, primary = false) => <label className={`button ${primary ? 'button--secondary' : 'button--ghost'} resume-file-button`}>
    <Upload size={15} aria-hidden="true" />{upload.isPending ? '上传中…' : label}
    <input type="file" accept={resumeAccept} aria-label={label === '替换' ? '替换当前简历' : '上传简历'} disabled={working}
      onChange={event => { const file = event.target.files?.[0]; if (file) upload.mutate(file); event.currentTarget.value = ''; }} />
  </label>;

  // Decide the default only once the two sources have loaded. Otherwise a visible blank
  // choice can turn into profile generation between checking its radio and clicking create.
  if (profile.isPending || current.isPending) return <p role="status">正在读取简历起点…</p>;

  if (extracted) return <section className="resume-confirm" aria-labelledby="extract-title">
    <div className="page-section-head"><h2 id="extract-title">确认简历内容</h2><span className="resume-confirm-file"><FileText size={16} aria-hidden="true" />{extracted.file.filename}</span></div>
    <ResumeOutline content={extracted.content} />
    {!!extracted.missing.length && <div className="resume-missing"><h3>待补充</h3><ul>{extracted.missing.map((item, index) => <li key={index}>{item}</li>)}</ul></div>}
    <div className="material-actions">
      <button className="button button--primary" type="button" disabled={working} onClick={() => confirm.mutate()}>{confirm.isPending ? '正在保存…' : '确认并编辑'}</button>
      <button className="button button--secondary" type="button" disabled={working} onClick={() => setExtracted(null)}>返回</button>
    </div>
  </section>;

  return <div className="resume-setup">
    <fieldset className="resume-setup-group"><legend>模板</legend>
      <TemplateCards value={template} onChoose={setTemplate} disabled={working} />
    </fieldset>
    <fieldset className="resume-setup-group"><legend>从哪里开始</legend>
      <ul className="resume-starts">
        <li>
          <label><input type="radio" name="resume-start" value="profile" checked={start === 'profile'} disabled={working || !hasProfile} onChange={() => setChosen('profile')} />从履历生成</label>
          {profile.isPending ? <p className="resume-start-note" role="status">正在读取个人资料…</p> : profile.isError ? <p className="resume-start-note" role="alert">个人资料读取失败。<button type="button" className="text-button" onClick={() => profile.refetch()}>重试</button></p> : !hasProfile && <p className="resume-start-note">先完善<Link to="/profile">个人资料</Link>。</p>}
        </li>
        <li>
          <label><input type="radio" name="resume-start" value="resume" checked={start === 'resume'} disabled={working || !current.data} onChange={() => setChosen('resume')} />基于已有简历修改</label>
          {current.isPending ? <p className="resume-start-note" role="status">正在读取当前简历…</p>
            : current.isError ? <p className="resume-start-note" role="alert">当前简历读取失败。<button type="button" className="text-button" onClick={() => current.refetch()}>重试</button></p>
            : current.data ? <div className="resume-current"><FileText size={16} aria-hidden="true" /><span className="resume-current-name">{current.data.filename}</span>{replace('替换')}</div>
            : <div className="resume-current">{replace('上传简历', true)}</div>}
        </li>
        <li><label><input type="radio" name="resume-start" value="blank" checked={start === 'blank'} disabled={working} onChange={() => setChosen('blank')} />从空白开始</label></li>
      </ul>
    </fieldset>
    <div className="material-actions">
      <button className="button button--primary" type="button" disabled={working || (start === 'resume' && !current.data) || (start === 'profile' && !hasProfile)} onClick={() => run.mutate()}>
        {run.isPending ? actions[start][1] : actions[start][0]}
      </button>
    </div>
  </div>;
}
