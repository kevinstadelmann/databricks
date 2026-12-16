import {
  BarChart,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Skeleton,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  useAnalyticsQuery,
} from '@databricks/appkit-ui/react';
import { Fragment, useMemo, useState } from 'react';
import { Link } from 'react-router';
import { ExternalLink } from '../components/ExternalLink';
import { FilterBar } from '../components/FilterBar';
import { Kpi } from '../components/Kpi';
import { DetailsToggle, RunErrorDetail, RunErrorSummary } from '../components/RunError';
import { QueryError, QueryState } from '../components/QueryState';
import { StatusBadge } from '../components/StatusBadge';
import { useTokenColors } from '../lib/colors';
import { RUN_STATUSES, useFilters } from '../lib/filters';
import { formatAgo, formatCount, formatDateTime, formatDuration, formatPercent, toBool, toNumber } from '../lib/format';
import { runUrl, useWorkspaceUrl } from '../lib/workspace';

const OUTCOME_TOKENS = ['--success', '--destructive', '--muted-foreground'] as const;

export function OverviewPage() {
  const { filters, queryParams, windowLabel, search } = useFilters();
  const statusLabel = RUN_STATUSES.find((x) => x.value === filters.status)?.label;
  const workspaceUrl = useWorkspaceUrl();
  const outcomeColors = useTokenColors(OUTCOME_TOKENS);

  const timeline = useAnalyticsQuery('runs_timeline', queryParams);
  const jobs = useAnalyticsQuery('jobs_overview', queryParams);
  const failures = useAnalyticsQuery('recent_failures', queryParams);

  // Headline numbers are summed from the per-job rows: one warehouse query fewer.
  const k = useMemo(() => summarize(jobs.data), [jobs.data]);
  const kpiLoading = jobs.loading || jobs.data === null;
  const detailSearch = search ? `?${search}` : '';

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6">
      <div className="space-y-1">
        <h2 className="text-2xl font-semibold text-foreground">
          {kpiLoading || k.jobs === 0
            ? 'Workflow health'
            : k.failingNow > 0
              ? `${k.failingNow} job${k.failingNow === 1 ? '' : 's'} currently failing`
              : 'All jobs healthy on their latest run'}
        </h2>
        <p className="text-sm text-muted-foreground">
          Lakeflow jobs in this workspace, last {windowLabel}
          {statusLabel ? <> · only runs with status {statusLabel.toLowerCase()}</> : null}. Source: system.lakeflow
          {k.latestRunAt ? (
            <> · latest run seen {formatDateTime(k.latestRunAt)} (system tables lag a few minutes)</>
          ) : null}
        </p>
      </div>

      <FilterBar />

      {jobs.error ? (
        <QueryError message={jobs.error} />
      ) : (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Kpi
            title="Jobs failing now"
            value={formatCount(k.failingNow)}
            detail="Latest run failed"
            tone={k.failingNow > 0 ? 'bad' : 'good'}
            loading={kpiLoading}
          />
          <Kpi
            title="Success rate"
            value={formatPercent(k.successRate)}
            detail={`Finished runs, last ${windowLabel}`}
            tone={
              k.successRate === null ? 'default' : k.successRate < 0.9 ? 'bad' : k.successRate < 0.99 ? 'warn' : 'good'
            }
            loading={kpiLoading}
          />
          <Kpi
            title="Failed runs"
            value={formatCount(k.failed)}
            detail={`of ${formatCount(k.runs)} runs, last ${windowLabel}`}
            tone={k.failed > 0 ? 'bad' : 'default'}
            loading={kpiLoading}
          />
          <Kpi
            title="Jobs"
            value={formatCount(k.jobs)}
            detail={`${formatCount(k.running)} running now`}
            loading={kpiLoading}
          />
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Runs by outcome</CardTitle>
          <CardDescription>
            Run starts per {windowLabel === '24 h' ? 'hour' : 'day'}, last {windowLabel}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {timeline.error ? (
            <QueryError message={timeline.error} />
          ) : timeline.loading || timeline.data === null ? (
            <Skeleton className="h-[260px] w-full" />
          ) : timeline.data.length === 0 ? (
            <p className="py-12 text-center text-sm text-muted-foreground">No runs in this window.</p>
          ) : (
            <BarChart
              data={timeline.data}
              xKey="period_start"
              yKey={['succeeded', 'failed', 'other']}
              stacked
              colors={outcomeColors}
              height={260}
              ariaLabel="Job runs per period, stacked by outcome"
            />
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Jobs</CardTitle>
          <CardDescription>Failing jobs first. Click a job for its run history and output tables.</CardDescription>
        </CardHeader>
        <CardContent>
          <QueryState
            {...jobs}
            emptyTitle="No jobs match"
            emptyDescription="No Lakeflow jobs in this workspace match the filters. Clear the name, owner or tag filter."
            rows={6}
          >
            {(rows) => (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Job</TableHead>
                    <TableHead>Last run</TableHead>
                    <TableHead className="text-right">Runs</TableHead>
                    <TableHead className="text-right">Success</TableHead>
                    <TableHead className="text-right">Median duration</TableHead>
                    <TableHead>Schedule</TableHead>
                    <TableHead>Owner</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((j) => (
                    <TableRow key={j.job_id}>
                      <TableCell className="font-medium">
                        <Link
                          to={`/jobs/${j.job_id}${detailSearch}`}
                          className="text-primary underline-offset-4 hover:underline"
                        >
                          {j.job_name}
                        </Link>
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <StatusBadge status={j.last_status} />
                          {j.last_run_id ? (
                            <ExternalLink href={runUrl(workspaceUrl, j.job_id, j.last_run_id)}>
                              <span className="text-xs text-muted-foreground">{formatAgo(j.last_started_at)}</span>
                            </ExternalLink>
                          ) : null}
                        </div>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">
                        {formatCount(j.runs)}
                        {toNumber(j.failed) ? (
                          <span className="text-destructive"> ({formatCount(j.failed)} failed)</span>
                        ) : null}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{formatPercent(j.success_rate)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatDuration(j.median_duration_s)}</TableCell>
                      <TableCell className="text-xs">
                        <code>{j.schedule}</code>
                        {toBool(j.paused) ? <span className="ml-1 text-muted-foreground">(paused)</span> : null}
                      </TableCell>
                      <TableCell className="max-w-48 truncate text-xs text-muted-foreground" title={j.owner}>
                        {j.owner}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </QueryState>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Recent failures</CardTitle>
          <CardDescription>
            Failed runs in the last {windowLabel}, newest first (max. 100). Error messages come from the run output of
            the failed tasks.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <QueryState
            {...failures}
            emptyTitle="No failed runs"
            emptyDescription={`No job matching the filters failed in the last ${windowLabel}.`}
          >
            {(rows) => (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Started</TableHead>
                    <TableHead>Job</TableHead>
                    <TableHead>Result</TableHead>
                    <TableHead>Error</TableHead>
                    <TableHead className="text-right">Duration</TableHead>
                    <TableHead>Run</TableHead>
                    <TableHead>
                      <span className="sr-only">Details</span>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((f) => (
                    <FailureRow
                      key={f.run_id}
                      failure={f}
                      jobLink={`/jobs/${f.job_id}${detailSearch}`}
                      runLink={runUrl(workspaceUrl, f.job_id, f.run_id)}
                    />
                  ))}
                </TableBody>
              </Table>
            )}
          </QueryState>
        </CardContent>
      </Card>

      <p className="text-xs text-muted-foreground">
        Workspace links open the job in Databricks{workspaceUrl ? '' : ' (workspace URL unavailable)'}.{' '}
        <ExternalLink href={workspaceUrl ? `${workspaceUrl}/jobs` : ''}>All jobs</ExternalLink>
      </p>
    </div>
  );
}

interface JobRow {
  runs: number | string;
  succeeded: number | string;
  failed: number | string;
  running: number | string;
  last_status: string;
  last_started_at: string;
}

function summarize(rows: JobRow[] | null) {
  const all = rows ?? [];
  const sum = (key: 'runs' | 'succeeded' | 'failed' | 'running') =>
    all.reduce((acc, r) => acc + (toNumber(r[key]) ?? 0), 0);
  const succeeded = sum('succeeded');
  const failed = sum('failed');
  const latestRunAt = all
    .map((r) => r.last_started_at)
    .filter((t) => typeof t === 'string' && t !== '')
    .sort()
    .at(-1);
  return {
    jobs: all.length,
    runs: sum('runs'),
    failed,
    running: sum('running'),
    successRate: succeeded + failed > 0 ? succeeded / (succeeded + failed) : null,
    failingNow: all.filter((r) => r.last_status === 'failed').length,
    latestRunAt,
  };
}

interface Failure {
  started_at: string;
  job_name: string;
  run_id: string;
  result_state: string;
  termination_code: string;
  failed_tasks: string;
  duration_s: number | string;
}

function FailureRow({ failure: f, jobLink, runLink }: { failure: Failure; jobLink: string; runLink: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Fragment>
      <TableRow>
        <TableCell className="whitespace-nowrap align-top tabular-nums">{formatDateTime(f.started_at)}</TableCell>
        <TableCell className="align-top">
          <Link to={jobLink} className="text-primary underline-offset-4 hover:underline">
            {f.job_name}
          </Link>
          {f.failed_tasks ? (
            <div className="mt-1 text-xs text-muted-foreground">
              task <code>{f.failed_tasks}</code>
            </div>
          ) : null}
        </TableCell>
        <TableCell className="whitespace-nowrap align-top">
          <StatusBadge status={f.result_state} />
          {f.termination_code ? <div className="mt-1 text-xs text-muted-foreground">{f.termination_code}</div> : null}
        </TableCell>
        <TableCell className="max-w-xl align-top">
          <RunErrorSummary runId={f.run_id} />
        </TableCell>
        <TableCell className="text-right align-top tabular-nums">{formatDuration(f.duration_s)}</TableCell>
        <TableCell className="align-top">
          <ExternalLink href={runLink}>
            <span className="text-xs">{f.run_id}</span>
          </ExternalLink>
        </TableCell>
        <TableCell className="align-top">
          <DetailsToggle open={open} onToggle={() => setOpen((o) => !o)} />
        </TableCell>
      </TableRow>
      {open ? (
        <TableRow className="hover:bg-transparent">
          <TableCell colSpan={7}>
            <RunErrorDetail runId={f.run_id} />
          </TableCell>
        </TableRow>
      ) : null}
    </Fragment>
  );
}
