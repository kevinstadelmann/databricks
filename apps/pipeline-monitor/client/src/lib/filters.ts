import { sql } from '@databricks/appkit-ui/js';
import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router';

// Filters live in the URL so a team can bookmark or share its own view, e.g.
//   /?window=168&name=etl&owner=jane@corp.com&tag=team=finance
export const WINDOWS = [
  { hours: 24, label: '24 h' },
  { hours: 168, label: '7 days' },
  { hours: 720, label: '30 days' },
] as const;

export const ALL_OWNERS = 'all';

export interface Filters {
  windowHours: number;
  name: string;
  owner: string;
  tag: string;
}

const DEFAULT_WINDOW = 24;

export function useFilters() {
  const [params, setParams] = useSearchParams();

  const filters: Filters = useMemo(() => {
    const w = Number(params.get('window'));
    return {
      windowHours: WINDOWS.some((x) => x.hours === w) ? w : DEFAULT_WINDOW,
      name: params.get('name') ?? '',
      owner: params.get('owner') ?? ALL_OWNERS,
      tag: params.get('tag') ?? '',
    };
  }, [params]);

  const setFilter = useCallback(
    (key: 'window' | 'name' | 'owner' | 'tag', value: string) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          const isDefault =
            value === '' ||
            (key === 'owner' && value === ALL_OWNERS) ||
            (key === 'window' && value === String(DEFAULT_WINDOW));
          if (isDefault) next.delete(key);
          else next.set(key, value);
          return next;
        },
        { replace: true }
      );
    },
    [setParams]
  );

  // Parameters shared by all overview queries (see config/QUERIES.md).
  const queryParams = useMemo(
    () => ({
      window_hours: sql.int(filters.windowHours),
      name_filter: sql.string(filters.name.trim()),
      owner: sql.string(filters.owner),
      tag: sql.string(filters.tag.trim()),
    }),
    [filters]
  );

  const windowLabel = WINDOWS.find((x) => x.hours === filters.windowHours)?.label ?? '';

  return { filters, setFilter, queryParams, windowLabel, search: params.toString() };
}
