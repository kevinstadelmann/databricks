import { sql } from '@databricks/appkit-ui/js';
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
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  ToggleGroup,
  ToggleGroupItem,
  useAnalyticsQuery,
} from '@databricks/appkit-ui/react';
import { ArrowLeft } from 'lucide-react';
import { useMemo } from 'react';
import { Link, useParams } from 'react-router';
import { ExternalLink } from '../components/ExternalLink';
import { Kpi } from '../components/Kpi';
import { QueryError, QueryState } from '../components/QueryState';
import { StatusBadge } from '../components/StatusBadge';
import { useTokenColors } from '../lib/colors';
import { WINDOWS, useFilters } from '../lib/filters';
import { formatAgo, formatCount, formatDateTime, formatDuration, formatPercent, toBool, toNumber } from '../lib/format';
import { jobUrl, runUrl, tableUrl, useWorkspaceUrl } from '../lib/workspace';

const FAILED = new Set(['FAILED', 'ERROR', 'TIMED_OUT']);
const SUCCEEDED = new Set(['SUCCEEDED', 'SUCCEEDED_WITH_FAILURES']);
const DURATION_TOKENS = ['--chart-cat-1'] as const;

export function JobPage() {
  const { jobId = '' } = useParams();
  const { filters, setFilter, windowLabel, search } = useFilters();
  const workspaceUrl = useWorkspaceUrl();
  const durationColors = useTokenColors(DURATION_TOKENS);

  const jobParams = useMemo(() => ({ job_id: sql.string(jobId) }), [jobId]);
  const windowParams = useMemo(
    () => ({ job_id: sql.string(jobId), window_hours: sql.int(filters.windowHours) }),
    [jobId, filters.windowHours]
  );

  const info = useAnalyticsQuery('job_info', jobParams);
  const runs = useAnalyticsQuery('job_runs', windowParams);
  const lineage = useAnalyticsQuery('job_lineage', windowParams);

  const job = info.data?.[0];
  const runRows = runs.data ?? [];
  const finished = runRows.filter((r) => SUCCEEDED.has(r.result_state) || FAILED.has(r.result_state));
  const failedCount = finished.filter((r) => FAILED.has(r.result_state)).length;
  const successRate = finished.length ? (finished.length - failedCount) / finished.length : null;
  const durations = finished
    .map((r) => toNumber(r.duration_s))
    .filter((d): d is number => d !== null)
    .sort((a, b) => a - b);
  const median = durations.length ? durations[Math.floor(durations.length / 2)] : null;

  // Oldest -> newest for the duration chart.
  const durationSeries = useMemo(
    () =>
      [...(runs.data ?? [])]
        .reverse()
        .filter((r) => r.result_state !== 'RUNNING')
        .map((r) => ({ started: formatDateTime(r.started_at), duration_s: toNumber(r.duration_s) ?? 0 })),
    [runs.data]
  );

  const lineageCount = (n: number) => (lineage.data === null ? '' : ` (${n})`);
  const outputs = (lineage.data ?? []).filter((l) => l.direction === 'output');
  const inputs = (lineage.data ?? []).filter((l) => l.direction === 'input');

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6">
      <Link
        to={search ? `/?${search}` : '/'}
        className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" /> All jobs
      </Link>

      {info.error ? (
        <QueryError message={info.error} />
      ) : info.loading || info.data === null ? (
        <Skeleton className="h-16 w-full" />
      ) : !job ? (
        <p className="text-muted-foreground">Job {jobId} was not found in this workspace.</p>
      ) : (
        <div className="space-y-1">
          <h2 className="text-2xl font-semibold text-foreground">
            <ExternalLink href={jobUrl(workspaceUrl, job.job_id)}>{job.job_name}</ExternalLink>
          </h2>
          {job.description ? <p className="text-sm text-foreground">{job.description}</p> : null}
          <p className="text-sm text-muted-foreground">
            Owner {job.owner} · {job.cron ? <code>{job.cron}</code> : job.trigger_type || 'manual'}
            {job.timezone ? ` (${job.timezone})` : ''}
            {toBool(job.paused) ? ' · paused' : ''}
            {job.deployment_kind ? ` · deployed via ${job.deployment_kind.toLowerCase()}` : ''}
            {job.delete_time ? ' · deleted' : ''}
            {typeof job.tags === 'string' && job.tags !== '' ? (
              <>
                {' '}
                · tags <code>{job.tags}</code>
              </>
            ) : null}
          </p>
        </div>
      )}

      <ToggleGroup
        type="single"
        variant="outline"
        value={String(filters.windowHours)}
        onValueChange={(v) => v && setFilter('window', v)}
        aria-label="Time window"
      >
        {WINDOWS.map((w) => (
          <ToggleGroupItem key={w.hours} value={String(w.hours)}>
            {w.label}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>

      {runs.error ? (
        <QueryError message={runs.error} />
      ) : (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Kpi
            title="Last run"
            value={runRows[0] ? <StatusBadge status={runRows[0].result_state} /> : '–'}
            detail={runRows[0] ? formatAgo(runRows[0].started_at) : `No runs in the last ${windowLabel}`}
            loading={runs.loading}
          />
          <Kpi
            title="Success rate"
            value={formatPercent(successRate)}
            detail={`${finished.length} finished runs, last ${windowLabel}`}
            tone={successRate === null ? 'default' : successRate < 0.9 ? 'bad' : successRate < 0.99 ? 'warn' : 'good'}
            loading={runs.loading}
          />
          <Kpi
            title="Failed runs"
            value={formatCount(failedCount)}
            detail={`last ${windowLabel}`}
            tone={failedCount > 0 ? 'bad' : 'default'}
            loading={runs.loading}
          />
          <Kpi
            title="Median duration"
            value={formatDuration(median)}
            detail={`max ${formatDuration(durations.at(-1))}`}
            loading={runs.loading}
          />
        </div>
      )}

      <Tabs defaultValue="runs">
        <TabsList>
          <TabsTrigger value="runs">Runs</TabsTrigger>
          <TabsTrigger value="outputs">Output tables{lineageCount(outputs.length)}</TabsTrigger>
          <TabsTrigger value="inputs">Input tables{lineageCount(inputs.length)}</TabsTrigger>
        </TabsList>

        <TabsContent value="runs" className="space-y-4">
          {durationSeries.length > 1 ? (
            <Card>
              <CardHeader>
                <CardTitle>Run duration</CardTitle>
                <CardDescription>Seconds per finished run, oldest to newest</CardDescription>
              </CardHeader>
              <CardContent>
                <BarChart
                  data={durationSeries}
                  xKey="started"
                  yKey="duration_s"
                  colors={durationColors}
                  height={220}
                  showLegend={false}
                  ariaLabel="Run duration in seconds per run"
                />
              </CardContent>
            </Card>
          ) : null}
          <Card>
            <CardHeader>
              <CardTitle>Run history</CardTitle>
              <CardDescription>Newest first, last {windowLabel} (max. 500)</CardDescription>
            </CardHeader>
            <CardContent>
              <QueryState
                {...runs}
                emptyTitle="No runs"
                emptyDescription={`This job did not run in the last ${windowLabel}.`}
              >
                {(rows) => (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Started</TableHead>
                        <TableHead>Result</TableHead>
                        <TableHead>Trigger</TableHead>
                        <TableHead className="text-right">Duration</TableHead>
                        <TableHead>Run</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {rows.map((r) => (
                        <TableRow key={r.run_id}>
                          <TableCell className="whitespace-nowrap tabular-nums">
                            {formatDateTime(r.started_at)}
                          </TableCell>
                          <TableCell>
                            <StatusBadge status={r.result_state} />
                            {r.termination_code && r.termination_code !== 'SUCCESS' ? (
                              <span className="ml-2 text-xs text-muted-foreground">{r.termination_code}</span>
                            ) : null}
                          </TableCell>
                          <TableCell className="text-xs text-muted-foreground">{r.trigger_type}</TableCell>
                          <TableCell className="text-right tabular-nums">{formatDuration(r.duration_s)}</TableCell>
                          <TableCell>
                            <ExternalLink href={runUrl(workspaceUrl, jobId, r.run_id)}>
                              <span className="text-xs">{r.run_id}</span>
                            </ExternalLink>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </QueryState>
            </CardContent>
          </Card>
        </TabsContent>

        {(['outputs', 'inputs'] as const).map((tab) => (
          <TabsContent key={tab} value={tab}>
            <Card>
              <CardHeader>
                <CardTitle>{tab === 'outputs' ? 'Tables this job wrote' : 'Tables this job read'}</CardTitle>
                <CardDescription>
                  From Unity Catalog lineage, last {windowLabel}. File writes (e.g. to volumes) are not captured.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {lineage.error ? (
                  <QueryError message={lineage.error} />
                ) : (
                  <QueryState
                    data={lineage.data === null ? null : tab === 'outputs' ? outputs : inputs}
                    loading={lineage.loading}
                    error={null}
                    emptyTitle={tab === 'outputs' ? 'No table writes' : 'No table reads'}
                    emptyDescription={
                      tab === 'outputs'
                        ? 'This job wrote no Unity Catalog tables in this window. Crawlers that write files to volumes show no output here.'
                        : 'This job read no Unity Catalog tables in this window.'
                    }
                  >
                    {(rows) => (
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Table</TableHead>
                            <TableHead>Type</TableHead>
                            <TableHead>Last {tab === 'outputs' ? 'written' : 'read'}</TableHead>
                            <TableHead className="text-right">Runs</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {rows.map((l) => (
                            <TableRow key={l.table_name}>
                              <TableCell className="font-mono text-xs">
                                <ExternalLink href={tableUrl(workspaceUrl, l.table_name)}>{l.table_name}</ExternalLink>
                              </TableCell>
                              <TableCell className="text-xs text-muted-foreground">{l.table_type}</TableCell>
                              <TableCell className="whitespace-nowrap" title={formatDateTime(l.last_event_at)}>
                                {formatAgo(l.last_event_at)}
                              </TableCell>
                              <TableCell className="text-right tabular-nums">{formatCount(l.runs)}</TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    )}
                  </QueryState>
                )}
              </CardContent>
            </Card>
          </TabsContent>
        ))}
      </Tabs>
    </div>
  );
}
