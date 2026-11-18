import type { MaterialSummary } from './api';

export type ReviewFilter = 'all' | 'reviewed' | 'pending';

export function filterMaterials(records: MaterialSummary[], name: string, kind: string, review: string) {
  const term = name.trim().toLocaleLowerCase();
  return records.filter(record => (!term || record.title.toLocaleLowerCase().includes(term))
    && (!kind || record.kind === kind)
    && (review === 'reviewed' ? record.reviewed : review === 'pending' ? !record.reviewed : true));
}

/** An invalid/stale explicit selection must not silently generate from another profile. */
export function profileSelection(value: string | null, revisions: number[], latest: number | undefined) {
  if (!value) return latest;
  if (!/^[1-9]\d*$/.test(value)) return undefined;
  const revision = Number(value);
  return revisions.includes(revision) ? revision : undefined;
}
