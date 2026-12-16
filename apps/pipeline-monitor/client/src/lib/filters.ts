import { sql } from '@databricks/appkit-ui/js';
import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router';

// Filters live in the URL so a team can bookmark or share its own view, e.g.
//   /?window=168&name=etl&owner=jane@corp.com&tag=team=finance&status=FAILED
export const WINDOWS = [
  { hours: 24, label: '24 h' },
  { hours: 168, label: '7 days' },
  { hours: 720, label: '30 days' },
] as const;

export const ALL_OWNERS = 'all';
export const ALL_STATUSES = 'all';

// Job run result states as documented for system.lakeflow.job_run_timeline, plus RUNNING for
// runs that have not finished yet (result_state is NULL).
export const RUN_STATUSES = [
  { value: 'SUCCEEDED', label: 'Succeeded' },
  { value: 'FAILED', label: 'Failed' },
  { value: 'ERROR', label: 'Error' },
  { value: 'TIMED_OUT', label: 'Timed out' },
  { value: 'CANCELLED', label: 'Cancelled' },
  { value: 'SKIPPED', label: 'Skipped' },
  { value: 'BLOCKED', label: 'Blocked' },
  { value: 'RUNNING', label: 'Running' },
] as const;

export interface Filters {
  windowHours: number;
  name: string;
  owner: string;
  tag: string;
  status: string;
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
      status: RUN_STATUSES.some((x) => x.value === params.get('status'))
        ? (params.get('status') ?? ALL_STATUSES)
        : ALL_STATUSES,
    };
  }, [params]);

  const setFilter = useCallback(
    (key: 'window' | 'name' | 'owner' | 'tag' | 'status', value: string) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          const isDefault =
            value === '' ||
            (key === 'owner' && value === ALL_OWNERS) ||
            (key === 'status' && value === ALL_STATUSES) ||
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

  // Parameters shared by all overview queries (see config/QUERIES.md). The run-status filter
  // only applies to queries over runs, not to table_outputs (lineage).
  const baseParams = useMemo(
    () => ({
      window_hours: sql.int(filters.windowHours),
      name_filter: sql.string(filters.name.trim()),
      owner: sql.string(filters.owner),
      tag: sql.string(filters.tag.trim()),
    }),
    [filters]
  );
  const queryParams = useMemo(
    () => ({ ...baseParams, run_status: sql.string(filters.status) }),
    [baseParams, filters.status]
  );

  const windowLabel = WINDOWS.find((x) => x.hours === filters.windowHours)?.label ?? '';

  return { filters, setFilter, baseParams, queryParams, windowLabel, search: params.toString() };
}
