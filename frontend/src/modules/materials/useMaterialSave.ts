import { useEffect, useRef, useState } from 'react';
import { useBlocker } from 'react-router';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError, request } from '../../shared/http';
import { getIntake } from '../profile-intake/api';
import type { Material } from './api';
import { formError } from './forms/api';
import type { Plan } from './hubApi';

export type Draft = Pick<Material, 'title' | 'body' | 'content' | 'ppt_content' | 'template' | 'form'> & { plan: Plan | null };
export const equal = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
export const draftOf = (record: Material, plan: Plan | null = null): Draft => ({ title: record.title, body: record.body, content: record.content, ppt_content: record.ppt_content, template: record.template, form: record.form, plan });

function sameContent(a: Draft, b: Draft) {
  if (a.title.trim() !== b.title.trim()) return false;
  if (a.content || b.content) return a.template === b.template && equal(a.content, b.content);
  if (a.ppt_content || b.ppt_content) return a.template === b.template && equal(a.ppt_content, b.ppt_content);
  if (a.form || b.form) return !!a.form && !!b.form && a.form.photo_file_id === b.form.photo_file_id
    && equal(a.form.fields.map(f => [f.id, f.value, f.source]), b.form.fields.map(f => [f.id, f.value, f.source]));
  if (a.plan || b.plan) return !!a.plan && !!b.plan && equal(
    [a.plan.entries, a.plan.format, a.plan.requirements, a.plan.missing, a.plan.max_bytes, a.plan.application_id, a.plan.file_hashes],
    [b.plan.entries, b.plan.format, b.plan.requirements, b.plan.missing, b.plan.max_bytes, b.plan.application_id, b.plan.file_hashes]);
  return a.body === b.body;
}

/** Serial saves always use the revision returned by the previous write, even while the user keeps typing. */
export function useMaterialSave(record: Material, owner: string, plan: Plan | null) {
  const cache = useQueryClient();
  const [draft, setState] = useState(() => draftOf(record, plan));
  const latest = useRef(draft);
  const saved = useRef(record);
  const baseline = useRef(draft);
  const pending = useRef<Promise<Material> | null>(null);
  const alive = useRef(true);
  const conflictRef = useRef(false);
  const receipt = useRef<{ fingerprint: string; requestId: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState(false);
  const [savedRevision, setSavedRevision] = useState(record.revision);
  const [retry, setRetry] = useState(0);
  const draftKey = `baoyan.material-draft.${owner}.${record.id}`;
  const profile = useRef(0);
  useEffect(() => {
    try {
      const raw = sessionStorage.getItem(draftKey);
      if (!raw) return;
      const stored = JSON.parse(raw) as { revision: number; draft: Draft };
      if (typeof stored.draft?.title !== 'string' || typeof stored.draft?.body !== 'string' || !Number.isInteger(stored.revision)) return;
      if (sameContent(stored.draft, baseline.current)) { sessionStorage.removeItem(draftKey); return; }
      latest.current = stored.draft; setState(stored.draft);
      if (stored.revision !== record.revision) { conflictRef.current = true; setConflict(true); setError('这份材料已在其他页面更新，请读取最新版本。'); }
    } catch { /* A malformed optional draft never blocks opening the server document. */ }
  }, [draftKey]);
  useEffect(() => { void getIntake(undefined, owner).then(value => { profile.current = value.latest?.profile_revision || 0; }).catch(() => {}); }, [owner]);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const change = (next: Draft | ((value: Draft) => Draft)) => {
    const value = typeof next === 'function' ? next(latest.current) : next;
    latest.current = value; setState(value);
    try { sessionStorage.setItem(draftKey, JSON.stringify({ revision: saved.current.revision, draft: value })); } catch { /* Server autosave remains available. */ }
    if (!conflictRef.current) setError('');
  };
  const flush = async (keepalive = false): Promise<Material> => {
    if (pending.current) { await pending.current; return flush(keepalive); }
    if (conflictRef.current) throw new ApiError('DOCUMENT_REVISION_CONFLICT', 409);
    if (equal(latest.current, baseline.current) && !(record.form && !saved.current.form?.output_file_id)) return saved.current;
    const work = async () => {
      if (alive.current) { setSaving(true); setError(''); }
      try {
        // Drain edits made during a save before resolving a navigation or export.
        while (!equal(latest.current, baseline.current) || (record.form && !saved.current.form?.output_file_id)) {
          const snapshot = structuredClone(latest.current), previous = saved.current;
          if (!snapshot.title.trim()) throw new ApiError('TITLE_REQUIRED', 422);
          const fingerprint = JSON.stringify([previous.revision, snapshot]);
          if (receipt.current?.fingerprint !== fingerprint) receipt.current = { fingerprint, requestId: crypto.randomUUID() };
          const revision = previous.revision;
          let path = `documents/${record.id}`, method = 'PATCH';
          let body: unknown = { expected_revision: revision, title: snapshot.title, body: snapshot.body, reviewed: false };
          if (snapshot.content) { path = `resume/${record.id}`; method = 'PUT'; body = { expected_revision: revision, title: snapshot.title, template: snapshot.template, content: snapshot.content, reviewed: false }; }
          else if (snapshot.ppt_content) { path = `ppt/${record.id}`; method = 'PUT'; body = { expected_revision: revision, title: snapshot.title, template: snapshot.template, content: snapshot.ppt_content }; }
          else if (snapshot.form) {
            path = `forms/${record.id}`; method = 'PUT';
            if (!keepalive) { const status = await getIntake(undefined, owner); profile.current = status.latest?.profile_revision || 0; }
            body = { request_id: receipt.current.requestId, expected_revision: revision, expected_profile_revision: profile.current, title: snapshot.title, photo_file_id: snapshot.form.photo_file_id, ai_field_ids: snapshot.form.fields.filter(f => f.source === 'ai').map(f => f.id), values: snapshot.form.fields.map(f => ({ id: f.id, value: f.value || '' })) };
          } else if (snapshot.plan) {
            path = `submission/documents/${record.id}`; method = 'PUT';
            body = { request_id: receipt.current.requestId, expected_revision: revision, title: snapshot.title, plan_id: snapshot.plan.id, entries: snapshot.plan.entries, format: snapshot.plan.format };
          }
          const next = await request<Material>(`/materials/${path}`, { method, body: JSON.stringify(body), expectedUser: owner, keepalive: keepalive || new Blob([JSON.stringify(body)]).size < 60000 });
          saved.current = next; baseline.current = snapshot; receipt.current = null;
          if (alive.current) {
            try {
              if (equal(latest.current, snapshot)) sessionStorage.removeItem(draftKey);
              else sessionStorage.setItem(draftKey, JSON.stringify({ revision: next.revision, draft: latest.current }));
            } catch { /* Optional tab draft. */ }
          }
          if (alive.current) {
            setSavedRevision(next.revision);
            cache.setQueryData(['materials', owner, 'document', record.id], next);
            void cache.invalidateQueries({ queryKey: ['materials', owner, 'documents'] });
            void cache.invalidateQueries({ queryKey: ['applications'] });
            window.dispatchEvent(new Event('yanlu:material-saved'));
          }
        }
        return saved.current;
      } catch (value) {
        if (value instanceof ApiError && value.code === 'DOCUMENT_REVISION_CONFLICT') {
          // A reload or a lost response can observe our successful write before its receipt arrived.
          try {
            const next = await request<Material>(`/materials/documents/${record.id}`, { expectedUser: owner });
            const nextPlan = next.submission_plan_id ? await request<Plan>(`/materials/submission/plans/${next.submission_plan_id}`, { expectedUser: owner }) : null;
            if (sameContent(latest.current, draftOf(next, nextPlan))) {
              saved.current = next; baseline.current = latest.current; receipt.current = null;
              if (alive.current) {
                setSavedRevision(next.revision); setError(''); sessionStorage.removeItem(draftKey);
                cache.setQueryData(['materials', owner, 'document', record.id], next);
              }
              return next;
            }
          } catch { /* A genuinely conflicting or unreadable revision keeps the local draft. */ }
          conflictRef.current = true; if (alive.current) setConflict(true);
        }
        if (alive.current) setError(formError(value));
        throw value;
      } finally { if (alive.current) setSaving(false); }
    };
    const task = work(); pending.current = task;
    try { return await task; } finally { if (pending.current === task) pending.current = null; }
  };
  const flushRef = useRef(flush); flushRef.current = flush;
  const dirty = !equal(draft, baseline.current);
  useEffect(() => {
    if (!dirty || conflict) return;
    const timer = setTimeout(() => { void flushRef.current().catch(() => {}); }, 1500);
    return () => clearTimeout(timer);
  }, [draft, dirty, conflict, retry]);
  const blocker = useBlocker(({ currentLocation, nextLocation }) => (dirty || saving) && currentLocation.key !== nextLocation.key);
  useEffect(() => {
    if (blocker.state !== 'blocked') return;
    void flushRef.current().then(() => blocker.proceed()).catch(() => blocker.reset());
  }, [blocker]);
  useEffect(() => {
    const hide = () => { void flushRef.current(true).catch(() => {}); };
    const key = (event: KeyboardEvent) => { if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') { event.preventDefault(); void flushRef.current().catch(() => {}); } };
    window.addEventListener('pagehide', hide); window.addEventListener('keydown', key);
    return () => { window.removeEventListener('pagehide', hide); window.removeEventListener('keydown', key); };
  }, []);
  useEffect(() => {
    if (record.revision <= saved.current.revision) return;
    if (!equal(latest.current, baseline.current) || pending.current) {
      conflictRef.current = true; setConflict(true); setError('这份材料已在其他页面更新，请读取最新版本。');
    } else {
      saved.current = record; const next = draftOf(record, latest.current.plan); baseline.current = next; change(next); setSavedRevision(record.revision);
    }
  }, [record]);
  const reload = async () => {
    const next = await request<Material>(`/materials/documents/${record.id}`, { expectedUser: owner });
    const nextPlan = next.submission_plan_id ? await request<Plan>(`/materials/submission/plans/${next.submission_plan_id}`, { expectedUser: owner }) : null;
    saved.current = next; baseline.current = draftOf(next, nextPlan); latest.current = baseline.current;
    conflictRef.current = false; receipt.current = null; setConflict(false); setError(''); setState(baseline.current); setSavedRevision(next.revision);
    try { sessionStorage.removeItem(draftKey); } catch { /* Optional tab draft. */ }
    cache.setQueryData(['materials', owner, 'document', record.id], next);
  };
  return { draft, change, flush, reload, saving, conflict, error, dirty, savedRevision, retry: () => setRetry(n => n + 1) };
}
