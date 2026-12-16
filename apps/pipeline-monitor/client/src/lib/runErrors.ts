import { useEffect, useState } from 'react';

export interface TaskError {
  taskKey: string;
  summary: string;
  detail: string;
}

export type RunErrorsState =
  | { status: 'loading' }
  | { status: 'loaded'; errors: TaskError[] }
  | { status: 'unavailable'; reason: string };

// Error messages come from the Jobs API via /api/runs/:runId/errors (one call per failed run,
// cached here for the session). At most 3 requests run at once so a long failure list
// doesn't flood the API.
const cache = new Map<string, Promise<RunErrorsState>>();
const MAX_PARALLEL = 3;
let active = 0;
const waiting: Array<() => void> = [];

async function limited<T>(fn: () => Promise<T>): Promise<T> {
  if (active >= MAX_PARALLEL) await new Promise<void>((resolve) => waiting.push(resolve));
  active++;
  try {
    return await fn();
  } finally {
    active--;
    waiting.shift()?.();
  }
}

const isTaskError = (v: unknown): v is TaskError =>
  typeof v === 'object' &&
  v !== null &&
  typeof (v as Record<string, unknown>).taskKey === 'string' &&
  typeof (v as Record<string, unknown>).summary === 'string' &&
  typeof (v as Record<string, unknown>).detail === 'string';

async function fetchRunErrors(runId: string): Promise<RunErrorsState> {
  const res = await fetch(`/api/runs/${encodeURIComponent(runId)}/errors`);
  const body: unknown = await res.json().catch(() => null);
  const record = typeof body === 'object' && body !== null ? (body as Record<string, unknown>) : {};
  if (!res.ok) {
    const reason =
      res.status === 403
        ? "Error message not available: the app's service principal needs CAN_VIEW on this job."
        : res.status === 404
          ? 'Run not found.'
          : 'Error message could not be loaded.';
    return { status: 'unavailable', reason };
  }
  const errors = Array.isArray(record.errors) ? record.errors.filter(isTaskError) : [];
  return { status: 'loaded', errors };
}

export function loadRunErrors(runId: string): Promise<RunErrorsState> {
  let entry = cache.get(runId);
  if (!entry) {
    entry = limited(() => fetchRunErrors(runId)).catch(
      (): RunErrorsState => ({ status: 'unavailable', reason: 'Error message could not be loaded.' })
    );
    cache.set(runId, entry);
  }
  return entry;
}

export function useRunErrors(runId: string): RunErrorsState {
  const [state, setState] = useState<{ runId: string; value: RunErrorsState }>({
    runId,
    value: { status: 'loading' },
  });
  useEffect(() => {
    let current = true;
    void loadRunErrors(runId).then((value) => {
      if (current) setState({ runId, value });
    });
    return () => {
      current = false;
    };
  }, [runId]);
  return state.runId === runId ? state.value : { status: 'loading' };
}
