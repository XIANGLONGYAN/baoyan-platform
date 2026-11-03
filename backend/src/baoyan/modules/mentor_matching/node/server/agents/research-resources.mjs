import resources from '../../research-seeds/direction-resources.json' with { type: 'json' };

// Presentation supplement with its own sources; never rewrite the original recommendation.
export function supplementResearch(candidate, brief) {
  const entry = resources.mentors[candidate.url];
  if (!entry) return brief;
  return { ...brief, resource_checked_at: resources.checked_at, external_links: entry.links,
    personal_github: entry.personal_github,
    directions: brief.directions.map(direction => ({ ...direction, reading: entry.directions[direction.id] || null })) };
}
