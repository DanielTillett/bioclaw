export interface CountBucket {
  term: string;
  count: number;
}

export function countBuckets(results: unknown[] = []): CountBucket[] {
  return results.map(row => {
    if (row && typeof row === 'object' && 'term' in row && 'count' in row &&
        typeof row.term === 'string' && typeof row.count === 'number') {
      return { term: row.term, count: row.count };
    }
    throw new Error('Invalid openFDA count bucket');
  });
}

export function tally<T>(records: T[], key: (item: T) => string | undefined): Record<string, number> {
  const counts: Record<string, number> = Object.create(null);
  for (const record of records) {
    const name = key(record);
    if (name) counts[name] = (counts[name] ?? 0) + 1;
  }
  return counts;
}

export function ranked(counts: Record<string, number>) {
  return Object.entries(counts).sort(([, a], [, b]) => b - a);
}

export function total(buckets: CountBucket[]) {
  return buckets.reduce((sum, { count }) => sum + count, 0);
}
