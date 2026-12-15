import { useQueries } from '@tanstack/react-query';
import { Link } from 'react-router';
import { reviews } from './api';

type ComparisonSubject = {
  key: string | number;
  id?: string | null;
  version?: string | null;
  notes?: { kind: string; text: string; source: string; period?: string }[];
};

export function TrainingRow({ subjects }: { subjects: ComparisonSubject[] }) {
  const results = useQueries({ queries: subjects.map(({ id, version }) => ({
    queryKey: ['mentor-library-comparison-reviews', id, version],
    queryFn: () => reviews(id!, version!),
    enabled: !!id && !!version,
    retry: false,
  })) });
  const cells = subjects.map(({ id, version, notes }, index) => {
    const page = results[index].data;
    const publicReviews = page?.dataset_version === version ? page?.items.flatMap(row =>
      (!row.mentor_id || row.mentor_id === id) && row.data.display_permission === 'authenticated_display'
        && typeof row.data.text === 'string' && row.data.text.trim() ? [row.data.text.trim()] : []) : [];
    return {
      reviews: publicReviews ?? [],
      notes: notes?.filter(note => note.kind === 'training' && note.text.trim() && note.source.trim()) ?? [],
    };
  });
  if (!cells.some(cell => cell.reviews.length || cell.notes.length)) return null;
  return <tr>
    <th scope="row">培养体验<br /><small>个人评价</small></th>
    {subjects.map(({ id, key, version }, index) => {
      const cell = cells[index];
      return <td key={key}>
        {!!cell.reviews.length && <>
          <p>{cell.reviews[0]}</p>
          <Link to={`/mentor-library/mentors/${encodeURIComponent(id!)}?${new URLSearchParams({ dataset_version: version! })}`}>查看导师库评价</Link>
        </>}
        {cell.notes.map((note, i) => <p key={i}>{note.text}<br /><small>{[note.source, note.period].filter(Boolean).join(' · ')}</small></p>)}
        {!cell.reviews.length && !cell.notes.length && '—'}
      </td>;
    })}
  </tr>;
}
