import {
  Input,
  Label,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  ToggleGroup,
  ToggleGroupItem,
  useAnalyticsQuery,
} from '@databricks/appkit-ui/react';
import { useEffect, useState } from 'react';
import { ALL_OWNERS, ALL_STATUSES, RUN_STATUSES, WINDOWS, useFilters } from '../lib/filters';

// Text inputs apply after a short pause so every keystroke doesn't fire four queries.
function useDebounced(value: string, onCommit: (v: string) => void, delayMs = 500) {
  const [draft, setDraft] = useState(value);
  // Follow external changes (back/forward, shared link) by adjusting state during render.
  const [synced, setSynced] = useState(value);
  if (value !== synced) {
    setSynced(value);
    setDraft(value);
  }
  useEffect(() => {
    if (draft === value) return;
    const t = setTimeout(() => onCommit(draft), delayMs);
    return () => clearTimeout(t);
  }, [draft, value, onCommit, delayMs]);
  return [draft, setDraft] as const;
}

export function FilterBar({ showWindow = true, showStatus = true }: { showWindow?: boolean; showStatus?: boolean }) {
  const { filters, setFilter } = useFilters();
  const owners = useAnalyticsQuery('owners', {});
  const [name, setName] = useDebounced(filters.name, (v) => setFilter('name', v));
  const [tag, setTag] = useDebounced(filters.tag, (v) => setFilter('tag', v));

  return (
    <div className="flex flex-wrap items-end gap-4" role="search" aria-label="Filter jobs">
      {showWindow && (
        <div className="space-y-1.5">
          <Label>Window</Label>
          <ToggleGroup
            type="single"
            variant="outline"
            value={String(filters.windowHours)}
            onValueChange={(v) => v && setFilter('window', v)}
          >
            {WINDOWS.map((w) => (
              <ToggleGroupItem key={w.hours} value={String(w.hours)} aria-label={`Last ${w.label}`}>
                {w.label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </div>
      )}
      <div className="space-y-1.5">
        <Label htmlFor="filter-name">Job name contains</Label>
        <Input
          id="filter-name"
          className="w-56"
          placeholder="e.g. etl, dbt"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="filter-owner">Owner</Label>
        <Select value={filters.owner} onValueChange={(v) => setFilter('owner', v)}>
          <SelectTrigger id="filter-owner" className="w-64">
            <SelectValue placeholder="All owners" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL_OWNERS}>All owners</SelectItem>
            {(owners.data ?? []).map((o) => (
              <SelectItem key={o.owner} value={o.owner}>
                {o.owner}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      {showStatus && (
        <div className="space-y-1.5">
          <Label htmlFor="filter-status">Run status</Label>
          <Select value={filters.status} onValueChange={(v) => setFilter('status', v)}>
            <SelectTrigger id="filter-status" className="w-44">
              <SelectValue placeholder="All statuses" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_STATUSES}>All statuses</SelectItem>
              {RUN_STATUSES.map((s) => (
                <SelectItem key={s.value} value={s.value}>
                  {s.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      )}
      <div className="space-y-1.5">
        <Label htmlFor="filter-tag">Job tag</Label>
        <Input
          id="filter-tag"
          className="w-56"
          placeholder="team or team=finance"
          value={tag}
          onChange={(e) => setTag(e.target.value)}
        />
      </div>
    </div>
  );
}
