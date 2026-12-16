import {
  Alert,
  AlertDescription,
  AlertTitle,
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
  Skeleton,
} from '@databricks/appkit-ui/react';
import { CircleAlert } from 'lucide-react';
import type { ReactNode } from 'react';

interface QueryStateProps<T> {
  data: T[] | null;
  loading: boolean;
  error: string | null;
  emptyTitle: string;
  emptyDescription: ReactNode;
  rows?: number;
  children: (rows: T[]) => ReactNode;
}

// Loading -> skeleton, error -> inline alert (with the most likely fix), empty -> explanation.
export function QueryState<T>({
  data,
  loading,
  error,
  emptyTitle,
  emptyDescription,
  rows = 4,
  children,
}: QueryStateProps<T>) {
  if (error) return <QueryError message={error} />;
  if (loading || data === null) {
    return (
      <div className="space-y-2" aria-busy="true">
        {Array.from({ length: rows }, (_, i) => (
          <Skeleton key={i} className="h-8 w-full" />
        ))}
      </div>
    );
  }
  if (data.length === 0) {
    return (
      <Empty>
        <EmptyHeader>
          <EmptyTitle>{emptyTitle}</EmptyTitle>
          <EmptyDescription>{emptyDescription}</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  }
  return <>{children(data)}</>;
}

export function QueryError({ message }: { message: string }) {
  const permission = /permission|not authorized|PERMISSION_DENIED|INSUFFICIENT_PRIVILEGES|does not have/i.test(message);
  return (
    <Alert variant="destructive">
      <CircleAlert className="h-4 w-4" />
      <AlertTitle>{permission ? 'You have no access to system tables' : 'Query failed'}</AlertTitle>
      <AlertDescription>
        {permission
          ? 'The app shows data with your own permissions, and you cannot read the system tables ' +
            'system.lakeflow and system.access. Ask a metastore admin for SELECT on them ' +
            '(see scripts/grant_system_tables.sh in the app repository).'
          : message}
      </AlertDescription>
    </Alert>
  );
}
