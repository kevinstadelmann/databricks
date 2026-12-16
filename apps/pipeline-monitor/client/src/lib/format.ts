// SQL numbers can arrive as strings (BIGINT, DECIMAL, aggregates): always go through toNumber.
export const toNumber = (value: number | string | null | undefined): number | null => {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
};

// Booleans also arrive as strings ("true" / "false") in JSON results.
export const toBool = (value: boolean | string | null | undefined): boolean =>
  value === true || (typeof value === 'string' && value.toLowerCase() === 'true');

export const formatCount = (value: number | string | null | undefined): string => {
  const n = toNumber(value);
  return n === null ? '–' : n.toLocaleString();
};

export const formatPercent = (ratio: number | string | null | undefined): string => {
  const n = toNumber(ratio);
  return n === null ? '–' : `${(n * 100).toFixed(1)}%`;
};

export const formatDuration = (seconds: number | string | null | undefined): string => {
  const s = toNumber(seconds);
  if (s === null) return '–';
  if (s < 60) return `${Math.round(s)}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
  return `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m`;
};

const parseTimestamp = (value: string | null | undefined): Date | null => {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
};

export const formatDateTime = (value: string | null | undefined): string => {
  const d = parseTimestamp(value);
  return d === null ? '–' : d.toLocaleString(undefined, { dateStyle: 'short', timeStyle: 'short' });
};

export const formatAgo = (value: string | null | undefined, now: Date = new Date()): string => {
  const d = parseTimestamp(value);
  if (d === null) return '–';
  const minutes = Math.round((now.getTime() - d.getTime()) / 60000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
};

export const hoursSince = (value: string | null | undefined, now: Date = new Date()): number | null => {
  const d = parseTimestamp(value);
  return d === null ? null : (now.getTime() - d.getTime()) / 3_600_000;
};
