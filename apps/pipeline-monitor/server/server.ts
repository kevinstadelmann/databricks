import {
  analytics,
  createApp,
  createWorkspaceClient,
  getCurrentPrincipalKey,
  getExecutionContext,
  server,
  sql,
} from '@databricks/appkit';
import { summarizeTaskError, type TaskError } from './run-errors';

// All monitoring data comes from SQL files in config/queries (analytics plugin). They read
// Databricks system tables scoped to this workspace via the server-injected :workspaceId and
// run as the viewing user (*.obo.sql).
// Custom routes (no warehouse queries):
//   GET /api/config               workspace URL for deep links to jobs and runs
//   GET /api/runs/:runId/errors   error messages of a failed run's tasks (Jobs API, read-only).
//
// Databricks Apps can't call the Jobs API on behalf of the viewer (no `jobs` user API scope),
// so run output is read by the app's service principal, which needs CAN_VIEW on the jobs.
// To not show more than a viewer may see, the route first checks *as the viewer* that the
// run is visible to them in system.lakeflow.job_run_timeline (same data the dashboard shows).

let workspaceUrl: Promise<string> | null = null;

// Deployed apps get DATABRICKS_HOST; locally the host usually comes from a CLI profile.
async function resolveWorkspaceUrl(): Promise<string> {
  try {
    const host = await createWorkspaceClient({}).config.getHost();
    return host.origin;
  } catch {
    const raw = process.env.DATABRICKS_HOST ?? '';
    if (raw === '') return '';
    return (raw.startsWith('http') ? raw : `https://${raw}`).replace(/\/+$/, '');
  }
}

// Task result states (Jobs API) that mean the task itself failed. UPSTREAM_FAILED tasks are
// only a consequence, so they are left out.
const FAILED_TASK_STATES = new Set(['FAILED', 'TIMEDOUT']);

// Output of a finished run never changes: cache per run; visibility is cached per viewer.
const MAX_CACHED = 500;
const errorCache = new Map<string, Promise<TaskError[]>>();
const visibleCache = new Map<string, boolean>();

function remember<V>(cache: Map<string, V>, key: string, value: V): V {
  if (cache.size >= MAX_CACHED) cache.delete(cache.keys().next().value ?? '');
  cache.set(key, value);
  return value;
}

const RUN_VISIBLE_SQL = `
  select 1 as visible
  from system.lakeflow.job_run_timeline
  where workspace_id = :workspace_id and run_id = :run_id
  limit 1`;

/** Runs in the caller's (viewer's) scope. */
async function viewerCanSeeRun(
  query: (q: string, p: Record<string, ReturnType<typeof sql.string>>) => Promise<unknown>,
  runId: string
) {
  const key = `${getCurrentPrincipalKey()}:${runId}`;
  const cached = visibleCache.get(key);
  if (cached !== undefined) return cached;
  const workspaceId = await getExecutionContext().workspaceId;
  const result = await query(RUN_VISIBLE_SQL, {
    workspace_id: sql.string(workspaceId),
    run_id: sql.string(runId),
  });
  const rows = Array.isArray(result) ? result : (result as { data?: unknown[] } | null)?.data;
  return remember(visibleCache, key, Array.isArray(rows) && rows.length > 0);
}

/** Runs as the app's service principal (outside any caller scope). */
async function loadRunErrors(runId: number): Promise<TaskError[]> {
  const { client } = getExecutionContext();
  const run = await client.jobs.getRun({ run_id: runId });

  // Retried tasks appear once per attempt; only the latest attempt counts.
  const latest = new Map<string, NonNullable<typeof run.tasks>[number]>();
  for (const task of run.tasks ?? []) {
    const prev = latest.get(task.task_key);
    if (!prev || (task.attempt_number ?? 0) >= (prev.attempt_number ?? 0)) latest.set(task.task_key, task);
  }
  const failed = [...latest.values()].filter((t) => FAILED_TASK_STATES.has(t.state?.result_state ?? '')).slice(0, 5);

  if (failed.length === 0) {
    const message = run.state?.state_message ?? run.status?.termination_details?.message;
    return message ? [summarizeTaskError('run', {}, message)] : [];
  }
  return Promise.all(
    failed.map(async (task) => {
      const output = task.run_id ? await client.jobs.getRunOutput({ run_id: task.run_id }).catch(() => ({})) : {};
      return summarizeTaskError(task.task_key, output, task.state?.state_message);
    })
  );
}

createApp({
  plugins: [
    // System-table queries take 5-10 s each, and several run in parallel per page. On a small
    // warehouse they queue, so the default 18 s timeout would abort them and the client would
    // keep retrying.
    analytics({ timeout: 120_000 }),
    server(),
  ],
  onPluginsReady(appkit) {
    appkit.server.extend((app) => {
      app.get('/api/config', (_req, res) => {
        workspaceUrl ??= resolveWorkspaceUrl();
        void workspaceUrl.then((url) => res.json({ workspaceUrl: url }));
      });

      app.get('/api/runs/:runId/errors', (req, res) => {
        const runId = req.params.runId;
        if (!/^\d{1,20}$/.test(runId)) {
          res.status(400).json({ error: 'invalid run id' });
          return;
        }
        const viewer = appkit.asUser(req);
        viewer
          .run(() => viewerCanSeeRun((q, p) => viewer.analytics.query(q, p), runId))
          .then(async (visible) => {
            if (!visible) {
              res.status(404).json({ error: 'run not found' });
              return;
            }
            let errors = errorCache.get(runId);
            if (!errors) {
              errors = remember(errorCache, runId, loadRunErrors(Number(runId)));
              errors.catch(() => errorCache.delete(runId));
            }
            res.json({ errors: await errors });
          })
          .catch((err: unknown) => {
            const message = err instanceof Error ? err.message : String(err);
            // Typically: the app's service principal lacks CAN_VIEW on the job.
            const status = /permission|not authorized|forbidden|403|does not have/i.test(message) ? 403 : 502;
            console.error(`[run-errors] run ${runId}: ${message}`);
            res.status(status).json({ error: status === 403 ? 'forbidden' : 'failed' });
          });
      });
    });
  },
}).catch(console.error);
