import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  useAnalyticsQuery,
} from '@databricks/appkit-ui/react';
import { Link } from 'react-router';
import { ExternalLink } from '../components/ExternalLink';
import { FilterBar } from '../components/FilterBar';
import { QueryState } from '../components/QueryState';
import { useFilters } from '../lib/filters';
import { formatAgo, formatCount, formatDateTime, toNumber } from '../lib/format';
import { runUrl, tableUrl, useWorkspaceUrl } from '../lib/workspace';

// Freshness bands for the "last written" column. Relative to each other only: a daily
// table written 20 h ago is fine, so this highlights, it doesn't alert.
const ageClass = (hours: number | null) =>
  hours === null ? '' : hours > 48 ? 'text-destructive' : hours > 26 ? 'text-warning' : 'text-foreground';

export function OutputsPage() {
  const { baseParams, windowLabel, search } = useFilters();
  const workspaceUrl = useWorkspaceUrl();
  const outputs = useAnalyticsQuery('table_outputs', baseParams);
  const detailSearch = search ? `?${search}` : '';

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6">
      <div className="space-y-1">
        <h2 className="text-2xl font-semibold text-foreground">Job outputs</h2>
        <p className="text-sm text-muted-foreground">
          Tables written by jobs in the last {windowLabel}, from Unity Catalog lineage (system.access.table_lineage).
          Jobs that only write files, such as raw data into volumes, are not listed.
        </p>
      </div>

      <FilterBar showStatus={false} />

      <Card>
        <CardHeader>
          <CardTitle>Tables written</CardTitle>
          <CardDescription>Most recently written first. Older than 26 h is amber, older than 48 h red.</CardDescription>
        </CardHeader>
        <CardContent>
          <QueryState
            {...outputs}
            emptyTitle="No table writes found"
            emptyDescription={`No job matching the filters wrote a Unity Catalog table in the last ${windowLabel}. Try a longer window.`}
            rows={8}
          >
            {(rows) => (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Table</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Last written</TableHead>
                    <TableHead>Written by</TableHead>
                    <TableHead className="text-right">Runs writing</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((t) => (
                    <TableRow key={t.table_name}>
                      <TableCell className="font-mono text-xs">
                        <ExternalLink href={tableUrl(workspaceUrl, t.table_name)}>{t.table_name}</ExternalLink>
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground">{t.table_type}</TableCell>
                      <TableCell className={`whitespace-nowrap ${ageClass(toNumber(t.hours_since_write))}`}>
                        <span title={formatDateTime(t.last_written_at)}>{formatAgo(t.last_written_at)}</span>
                        {t.last_run_id ? (
                          <span className="ml-2 text-xs">
                            <ExternalLink href={runUrl(workspaceUrl, t.job_id, t.last_run_id)}>run</ExternalLink>
                          </span>
                        ) : null}
                      </TableCell>
                      <TableCell>
                        <Link
                          to={`/jobs/${t.job_id}${detailSearch}`}
                          className="text-primary underline-offset-4 hover:underline"
                        >
                          {t.written_by_job}
                        </Link>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{formatCount(t.runs_writing)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </QueryState>
        </CardContent>
      </Card>
    </div>
  );
}
