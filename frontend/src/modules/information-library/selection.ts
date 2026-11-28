export type Picked = { id: string; snapshot_sha256: string; title: string };

const SHARED_PICKS_KEY = 'baoyan.information-picks';

type PickStore = {
  getItem(key: string): string | null;
  setItem?(key: string, value: string): void;
  removeItem?(key: string): void;
};

function parsePicks(raw: string | null): Picked[] {
  try {
    const rows = JSON.parse(raw || '[]');
    return Array.isArray(rows)
      ? rows
          .filter(
            (row): row is Picked =>
              !!row &&
              typeof row.id === 'string' &&
              typeof row.snapshot_sha256 === 'string' &&
              typeof row.title === 'string',
          )
          .slice(0, 2000)
      : [];
  } catch {
    return [];
  }
}

// Selection drafts stay in this tab, but each account has its own key.
// The old shared key is removed and never shown to whoever opens the folder next.
export function picksStorageKey(userId?: string | null): string | null {
  if (!userId) return null;
  return `${SHARED_PICKS_KEY}.${userId}`;
}

export function loadAccountPicks(storage: PickStore, userId?: string | null): Picked[] {
  const key = picksStorageKey(userId);
  if (!key) return [];
  try {
    const saved = parsePicks(storage.getItem(key));
    try {
      storage.removeItem?.(SHARED_PICKS_KEY);
    } catch {
      /* Dropping the shared draft is optional. */
    }
    return saved;
  } catch {
    return [];
  }
}

export function saveAccountPicks(
  storage: PickStore,
  userId: string | null | undefined,
  picks: Picked[],
): void {
  const key = picksStorageKey(userId);
  if (!key) return;
  storage.setItem?.(key, JSON.stringify(picks));
}

export function picksForAccount(
  previousUserId: string | null,
  nextUserId: string | null,
  current: Picked[],
  storage: PickStore,
): Picked[] {
  if (previousUserId === nextUserId) return current;
  return loadAccountPicks(storage, nextUserId);
}

// Only replace the selected snapshot the user just completed. Other selections
// keep their original hashes so concurrent changes still require confirmation.
export function afterBodyCompletion(
  selected: Picked[],
  updated: Pick<Picked, 'id' | 'snapshot_sha256'>,
): Picked[] {
  return selected.map((row) =>
    row.id === updated.id
      ? { ...row, snapshot_sha256: updated.snapshot_sha256 }
      : row,
  );
}
