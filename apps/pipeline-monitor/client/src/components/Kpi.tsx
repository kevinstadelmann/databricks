import { Card, CardContent, CardHeader, CardTitle, Skeleton } from '@databricks/appkit-ui/react';
import type { ReactNode } from 'react';

type Tone = 'default' | 'good' | 'bad' | 'warn';

const toneClass: Record<Tone, string> = {
  default: 'text-foreground',
  good: 'text-success',
  bad: 'text-destructive',
  warn: 'text-warning',
};

// KPI tile: value + what it counts + the period/basis it refers to.
export function Kpi({
  title,
  value,
  detail,
  tone = 'default',
  loading,
}: {
  title: string;
  value: ReactNode;
  detail: ReactNode;
  tone?: Tone;
  loading: boolean;
}) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-medium text-muted-foreground">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="h-8 w-24" />
        ) : (
          <div className={`text-3xl font-semibold tabular-nums ${toneClass[tone]}`}>{value}</div>
        )}
        <p className="mt-1 text-xs text-muted-foreground">{detail}</p>
      </CardContent>
    </Card>
  );
}
