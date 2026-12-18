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

/** Whether the saved personal info edits the teacher identity away from the original target. */
export function identityChanged(item: Intent) {
  const saved = item.preferences.personal_info;
  return (['name', 'school', 'department'] as const).some(key => {
    const edited = saved?.[key];
    return !!edited && edited.trim() !== item.target[key].trim();
  });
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
const PAPER_DOMAINS = ['edu.cn', 'ac.cn', 'cas.cn', 'arxiv.org', 'doi.org', 'crossref.org', 'openalex.org',
  'semanticscholar.org', 'dblp.org', 'orcid.org', 'pubmed.ncbi.nlm.nih.gov', 'nature.com', 'science.org',
  'springer.com', 'sciencedirect.com', 'tandfonline.com', 'sagepub.com', 'wiley.com', 'ieee.org', 'acm.org', 'cnki.net'];

function canonicalPercent(value: string) {
  return value.replace(/%[0-9a-f]{2}/gi, escape => escape.toUpperCase());
}

/** Match the backend's saved-link normalization so both sides block the same URLs. */
export function normalizeSavedLink(value: string): string | null {
  try {
    const url = new URL(value);
    if ((url.protocol !== 'http:' && url.protocol !== 'https:') || url.username || url.password) return null;
    if (url.port && url.port !== '80' && url.port !== '443') return null;
    const host = url.hostname.toLowerCase();
    if (!PAPER_DOMAINS.some(domain => host === domain || host.endsWith('.' + domain))) return null;
    return `${url.protocol}//${url.host}${canonicalPercent(url.pathname || '/')}${canonicalPercent(url.search)}`;
  } catch { return null; }
}

function linkedNotes(item: Intent) {
  return (item.preferences.personal_info?.research_notes ?? [])
    .filter(n => n.kind !== 'training' && normalizeSavedLink(n.source) !== null);
}

/** Saved-note links recorded under another identity must leave the input once history loads. */
export function blockedSavedLinks(item: Intent, versions: Intent[]) {
  const current = identityKey(item);
  const owners = ownedNotes(versions);
  const kept = new Set<string>();
  const others = new Set<string>();
  // A changed identity also disowns the links of the original search snapshot.
  if (identityChanged(item)) {
    for (const source of item.sources ?? []) {
      const url = normalizeSavedLink(source.url);
      if (url) others.add(url);
    }
  }
  // History decides ownership, matching the backend: even a deleted note can still block a URL.
  for (const version of versions) {
    for (const note of linkedNotes(version)) {
      const url = normalizeSavedLink(note.source);
      if (!url) continue;
      if ((owners.get(noteKey(note)) ?? identityKey(version)) === current) kept.add(url);
      else others.add(url);
    }
  }
  return new Set([...others].filter(url => !kept.has(url)));
}

/** Links may only be offered after version history confirms the current identity owns them. */
export function visibleSavedLinks(item: Intent, versions: Intent[] | undefined, state: VersionsState) {
  if (state !== 'ready' || !versions) return [];
  const current = identityKey(item);
  const owners = ownedNotes(versions);
  return linkedNotes(item).filter(n => SAVED_LINK.test(n.source || '') && (owners.get(noteKey(n)) ?? current) === current);
}
