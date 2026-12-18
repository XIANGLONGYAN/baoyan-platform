import type { Job } from './api';

type Project = NonNullable<Job['projects']>[number];

/** Stable identity of a selected project across re-extraction of the evidence list. */
export function projectSignature(project: Project): string {
  return JSON.stringify([project.title, project.period || '', project.evidence.source_id, project.evidence.quote]);
}

/** Rebind project indices to the same evidence after the list is reordered, replaced or shortened. */
export function remapProjectSelection(previous: Project[], next: Project[], selected: number[]): { project_ids: number[]; dropped: boolean } {
  const before = previous.map(projectSignature);
  const after = next.map(projectSignature);
  const used = new Set<number>();
  const project_ids: number[] = [];
  let dropped = false;
  for (const index of selected) {
    const key = before[index];
    if (key === undefined) { dropped = true; continue; }
    const target = after.findIndex((signature, i) => signature === key && !used.has(i));
    if (target < 0) { dropped = true; continue; }
    used.add(target);
    project_ids.push(target);
  }
  return { project_ids, dropped };
}
