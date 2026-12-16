import { Badge } from '@databricks/appkit-ui/react';

// Run outcome -> semantic token. Accepts both the grouped status from the queries
// (succeeded/failed/running/other) and raw result states (SUCCEEDED, TIMED_OUT, ...).
export function StatusBadge({ status }: { status: string | null | undefined }) {
  const s = (status ?? '').toLowerCase();

  if (s === 'succeeded' || s === 'success' || s === 'succeeded_with_failures') {
    return <Badge className="bg-success text-success-foreground">{label(s)}</Badge>;
  }
  if (s === 'failed' || s === 'error' || s === 'timed_out') {
    return <Badge variant="destructive">{label(s)}</Badge>;
  }
  if (s === 'running') {
    return <Badge className="bg-warning text-warning-foreground">running</Badge>;
  }
  if (s === 'no runs' || s === '') {
    return <Badge variant="outline">no runs</Badge>;
  }
  return <Badge variant="secondary">{label(s)}</Badge>;
}

const label = (s: string) => s.replaceAll('_', ' ');
