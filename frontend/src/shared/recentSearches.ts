export function recentSearches(previous: unknown, value = ''): string[] {
  const items = Array.isArray(previous) ? previous.filter((x): x is string => typeof x === 'string' && !!x.trim()).map(x => x.trim()) : [];
  return [...new Set([value.trim(), ...items].filter(Boolean))].slice(0, 10);
}

