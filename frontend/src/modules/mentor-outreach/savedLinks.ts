import type { Intent } from '../mentor-intents/api';

export type VersionsState = 'pending' | 'error' | 'ready';

export function identityKey(item: Intent) {
  const saved = item.preferences.personal_info;
  return (['name', 'school', 'department'] as const).map(key => (saved?.[key] || item.target[key] || '').trim()).join('\u0000');
}

function noteKey(note: { id?: string; kind?: string; text?: string; source?: string; period?: string }) {
  const id = (note.id || '').trim();
  if (id) return JSON.stringify(['id', id]);
  return JSON.stringify(['legacy', note.kind || '', note.text || '', note.source || '', note.period || '']);
}

/** A note belongs to the identity it was first recorded under, even after a rename round trip. */
export function ownedNotes(versions: Intent[]) {
  const owners = new Map<string, string>();
  for (const version of [...versions].sort((a, b) => a.revision - b.revision)) {
    const identity = identityKey(version);
    for (const note of version.preferences.personal_info?.research_notes ?? []) {
      if (!owners.has(noteKey(note))) owners.set(noteKey(note), identity);
    }
  }
  return owners;
}

export const SAVED_LINK = /^https?:\/\/[^\s]+$/i;

function linkedNotes(item: Intent) {
  return (item.preferences.personal_info?.research_notes ?? []).filter(n => n.kind !== 'training' && SAVED_LINK.test(n.source));
}

/** Saved-note links recorded under another identity must leave the input once history loads. */
export function blockedSavedLinks(item: Intent, versions: Intent[]) {
  const current = identityKey(item);
  const owners = ownedNotes(versions);
  const linked = linkedNotes(item);
  // A URL shared by the current identity's own note stays available even when another identity also recorded it.
  const kept = new Set(linked.filter(n => (owners.get(noteKey(n)) ?? current) === current).map(n => n.source));
  return new Set(linked.filter(n => (owners.get(noteKey(n)) ?? current) !== current && !kept.has(n.source)).map(n => n.source));
}

/** Links may only be offered after version history confirms the current identity owns them. */
export function visibleSavedLinks(item: Intent, versions: Intent[] | undefined, state: VersionsState) {
  if (state !== 'ready' || !versions) return [];
  const current = identityKey(item);
  const owners = ownedNotes(versions);
  return linkedNotes(item).filter(n => (owners.get(noteKey(n)) ?? current) === current);
}
