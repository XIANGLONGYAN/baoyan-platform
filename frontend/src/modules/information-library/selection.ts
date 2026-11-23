export type Picked = { id: string; snapshot_sha256: string; title: string };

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
