import { Button, Skeleton } from '@databricks/appkit-ui/react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { useRunErrors } from '../lib/runErrors';

/** Short error message of a failed run (first lines of each failed task's error). */
export function RunErrorSummary({ runId }: { runId: string }) {
  const state = useRunErrors(runId);
  if (state.status === 'loading') return <Skeleton className="h-4 w-64" />;
  if (state.status === 'unavailable') return <span className="text-xs text-muted-foreground">{state.reason}</span>;
  if (state.errors.length === 0) return <span className="text-xs text-muted-foreground">No error message</span>;
  return (
    <div className="space-y-1">
      {state.errors.map((e) => (
        <p
          key={e.taskKey}
          className="line-clamp-2 whitespace-pre-line break-words font-mono text-xs text-destructive"
          title={e.summary}
        >
          {state.errors.length > 1 ? <span className="text-muted-foreground">{e.taskKey}: </span> : null}
          {firstLines(e.summary)}
        </p>
      ))}
    </div>
  );
}

/** Full excerpt per failed task, for the expanded row. */
export function RunErrorDetail({ runId }: { runId: string }) {
  const state = useRunErrors(runId);
  if (state.status !== 'loaded' || state.errors.length === 0) return null;
  return (
    <div className="space-y-3">
      {state.errors.map((e) => (
        <div key={e.taskKey} className="space-y-1">
          <p className="text-xs font-medium text-muted-foreground">Task {e.taskKey}</p>
          <pre className="max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-md bg-muted p-3 font-mono text-xs text-foreground">
            {e.detail}
          </pre>
        </div>
      ))}
    </div>
  );
}

export function DetailsToggle({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  const Icon = open ? ChevronDown : ChevronRight;
  return (
    <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={onToggle} aria-expanded={open}>
      <Icon className="mr-1 h-3 w-3" aria-hidden="true" />
      Details
    </Button>
  );
}

// The most telling part of a message is usually its first non-trivial lines.
const firstLines = (text: string) =>
  text
    .split('\n')
    .map((l) => l.trim())
    .filter((l) => l !== '')
    .slice(0, 3)
    .join('\n');
