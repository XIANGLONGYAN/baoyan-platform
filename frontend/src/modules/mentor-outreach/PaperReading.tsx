import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import * as api from './api';
import * as materials from '../materials/api';

export function PaperReading({ jobId, paper, articleUrl, selected, useNote, onUse }: { jobId: string; paper: api.Paper; articleUrl: string; selected: boolean; useNote: boolean; onUse: (value: boolean) => void }) {
  const note = useQuery({ queryKey: ['paper-reading', jobId, paper.id], queryFn: () => api.reading(jobId, paper.id) });
  const [reflection, setReflection] = useState('');
  const [base, setBase] = useState(0);
  const [fileId, setFileId] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [notice, setNotice] = useState('');
  const loaded = useRef(false);
  useEffect(() => { if (note.data && !loaded.current) { loaded.current = true; setReflection(note.data.reflection); setBase(note.data.revision); } }, [note.data]);
  const save = useMutation({ mutationFn: () => api.saveReading(jobId, paper.id, { expected_revision: base, reflection }), onSuccess: result => { setBase(result.revision); void note.refetch(); setNotice('阅读体会已保存'); } });
  const upload = useMutation({ mutationFn: materials.upload, onSuccess: file => { setFileId(file.id); setConfirmed(false); setNotice(`已上传 ${file.filename}，请确认文件对应这篇论文后生成总结。`); } });
  const summarize = useMutation({ mutationFn: () => api.summarizeReading(jobId, paper.id, { request_id: crypto.randomUUID(), expected_revision: base, file_id: fileId, paper_confirmed: true }), onSuccess: result => { setBase(result.revision); void note.refetch(); setNotice('模型阅读参考已保存，请核对后再用于邮件。'); } });
  const busy = save.isPending || upload.isPending || summarize.isPending;
  return <section className="paper-reading" aria-label={`${paper.title}的阅读笔记`}>
    <div className="outreach-row">{paper.download_url && <a className="button button--secondary" href={paper.download_url} target="_blank" rel="noopener noreferrer" download>下载公开PDF</a>}{articleUrl && <a className="button button--secondary" href={articleUrl} target="_blank" rel="noopener noreferrer">论文链接 ↗</a>}</div>
    <p className="muted">下载或打开论文后，读一读并写下你的理解、疑问和想进一步讨论的问题。没有公开PDF时，可通过论文页面自行登录或查找下载入口。</p>
    <label>我的阅读体会<textarea rows={5} maxLength={10000} value={reflection} disabled={busy || !note.data} onChange={event => { setReflection(event.target.value); onUse(false); }} placeholder="论文解决了什么问题？哪些方法或结果值得关注？有哪些疑问？" /></label>
    <button type="button" className="button button--secondary" disabled={busy || !note.data} onClick={() => save.mutate()}>保存阅读体会</button>
    <label>上传这篇论文（PDF、DOCX或TXT）<input type="file" accept=".pdf,.docx,.txt" disabled={busy} onChange={event => { const file = event.target.files?.[0]; if (file) upload.mutate(file); event.target.value = ''; }} /></label>
    {fileId && <><label className="outreach-check"><input type="checkbox" checked={confirmed} disabled={busy} onChange={event => setConfirmed(event.target.checked)} />确认上传文件对应这篇论文</label><button type="button" className="button button--secondary" disabled={busy || !confirmed || !note.data} onClick={() => summarize.mutate()}>{summarize.isPending ? '正在阅读文件并生成总结…' : '让模型生成阅读参考'}</button></>}
    {note.data?.model_summary && <div><h4>模型阅读参考</h4><p style={{ whiteSpace: 'pre-wrap' }}>{note.data.model_summary}</p><p className="muted">基于上传文件提取的文字生成，请核对。{note.data.text_truncated && '文件较长，本次仅阅读前段提取文本。'}这不代表你已通读全文。</p></div>}
    <label className="outreach-check"><input type="checkbox" checked={useNote} disabled={busy || !selected || !(note.data?.reflection || note.data?.model_summary)} onChange={event => onUse(event.target.checked)} />写邮件时使用这篇论文已保存的体会／总结（先勾选论文）</label>
    {notice && <p role="status">{notice}</p>}{[note.error, save.error, upload.error, summarize.error].filter(Boolean).map((error, index) => <p role="alert" key={index}>{api.message(error)}</p>)}
    {(save.isError || summarize.isError) && <button type="button" className="text-link" onClick={async () => { const result = await note.refetch(); if (result.data) setBase(result.data.revision); }}>刷新笔记版本（保留当前输入）</button>}
  </section>;
}
