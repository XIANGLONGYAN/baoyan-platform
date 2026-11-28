import type { components } from '../api.generated';
import type { Content } from './model';

type Schemas = components['schemas'];
export type Change = Schemas['Change'];
export type Issue = Schemas['Issue'];
export type Dropped = Schemas['Dropped'];
export type Decision = 'adopted' | 'rejected';

/** A proposal from AI 修改 or AI 审阅, against the content the editor sent. */
export type Assist = {
  kind: 'revise' | 'review'; ask: string; base: Content; proposal: Content; changes: Change[];
  summary: string; dropped: Dropped[]; issues: Issue[]; decisions: Record<string, Decision>;
};

/**
 * Ids in order: base items unless their removal is adopted, proposal items whose addition is adopted.
 * Mirrors `merge` in backend/src/baoyan/modules/materials/resume/assist.py.
 */
export function merge(base: string[], proposal: string[], keepNew: (id: string) => boolean, dropOld: (id: string) => boolean, proposalOrder: boolean) {
  const inBase = new Set(base), inProposal = new Set(proposal);
  const kept = (id: string) => inBase.has(id) && !inProposal.has(id) ? !dropOld(id) : inBase.has(id) || keepNew(id);
  const [primary, other] = proposalOrder ? [proposal, base] : [base, proposal];
  const result = primary.filter(kept);
  other.forEach((id, index) => {
    if (result.includes(id) || !kept(id)) return;
    let previous: string | undefined;
    for (let k = index - 1; k >= 0; k--) if (result.includes(other[k])) { previous = other[k]; break; }
    result.splice(previous === undefined ? 0 : result.indexOf(previous) + 1, 0, id);
  });
  return result;
}

/** The base content with the adopted changes of a proposal applied. Mirrors `compose` on the server. */
export function compose(base: Content, proposal: Content, adopted: Set<string>): Content {
  const old = new Map(base.sections.map(s => [s.id, s])), next = new Map(proposal.sections.map(s => [s.id, s]));
  const section = (id: string) => adopted.has(`section:${id}`);
  const ids = merge(base.sections.map(s => s.id), proposal.sections.map(s => s.id), section, section, adopted.has('order'));
  return {
    basics: adopted.has('basics') ? proposal.basics : base.basics,
    sections: ids.map(id => {
      const before = old.get(id), after = next.get(id);
      if (!before || !after) return (after ?? before)!;
      const was = new Map(before.entries.map(e => [e.id, e])), now = new Map(after.entries.map(e => [e.id, e]));
      const entry = (eid: string) => adopted.has(`entry:${eid}`);
      const order = merge(before.entries.map(e => e.id), after.entries.map(e => e.id), entry, entry, adopted.has(`order:${id}`));
      return { ...before, title: section(id) ? after.title : before.title,
        entries: order.map(eid => now.has(eid) && (!was.has(eid) || entry(eid)) ? now.get(eid)! : was.get(eid)!) };
    }),
  };
}

export const undecided = (assist: Assist | null) => assist ? assist.changes.filter(c => !assist.decisions[c.id]) : [];
export const adoptedIds = (assist: Assist) => new Set(assist.changes.filter(c => assist.decisions[c.id] === 'adopted').map(c => c.id));

/** Content of the editor: only what the user adopted. */
export const adoptedContent = (assist: Assist) => compose(assist.base, assist.proposal, adoptedIds(assist));
/** Content of the preview: every change not rejected, so the proposal shows as it would look. */
export const previewContent = (assist: Assist) => compose(assist.base, assist.proposal,
  new Set(assist.changes.filter(c => assist.decisions[c.id] !== 'rejected').map(c => c.id)));

/** Block and entry ids that carry an undecided change, for the 待确认 marks in the content list. */
export function pendingTargets(assist: Assist | null) {
  const ids = new Set<string>();
  for (const change of undecided(assist)) {
    if (change.target === 'basics') ids.add('basics');
    else if (change.entry_id && change.op !== 'add') ids.add(change.entry_id);
    else if (change.section_id) ids.add(change.section_id);  // a new entry is not in the list yet: mark its section
  }
  return ids;
}
