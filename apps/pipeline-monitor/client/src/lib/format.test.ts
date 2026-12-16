import { describe, expect, test } from 'vitest';
import { toBool, formatAgo, formatCount, formatDuration, formatPercent, hoursSince, toNumber } from './format';

describe('toNumber', () => {
  test('parses numeric strings from the warehouse', () => {
    expect(toNumber('42')).toBe(42);
    expect(toNumber('0.9411764705882353')).toBeCloseTo(0.941);
  });
  test('treats empty / null / garbage as missing', () => {
    expect(toNumber('')).toBeNull();
    expect(toNumber(null)).toBeNull();
    expect(toNumber(undefined)).toBeNull();
    expect(toNumber('abc')).toBeNull();
  });
});

describe('formatters', () => {
  test('counts and percentages', () => {
    expect(formatCount('1234')).toBe((1234).toLocaleString());
    expect(formatCount(null)).toBe('–');
    expect(formatPercent('0.8')).toBe('80.0%');
    expect(formatPercent('')).toBe('–');
  });
  test('durations', () => {
    expect(formatDuration('33')).toBe('33s');
    expect(formatDuration(98)).toBe('1m 38s');
    expect(formatDuration(3 * 3600 + 15 * 60)).toBe('3h 15m');
    expect(formatDuration(null)).toBe('–');
  });
  test('relative times', () => {
    const now = new Date('2026-12-16T12:00:00Z');
    expect(formatAgo('2026-12-16T11:59:40Z', now)).toBe('just now');
    expect(formatAgo('2026-12-16T11:35:00Z', now)).toBe('25 min ago');
    expect(formatAgo('2026-12-16T06:00:00Z', now)).toBe('6 h ago');
    expect(formatAgo('2026-12-10T12:00:00Z', now)).toBe('6 days ago');
    expect(formatAgo('', now)).toBe('–');
    expect(hoursSince('2026-12-16T09:00:00Z', now)).toBe(3);
  });
});

describe('toBool', () => {
  test('handles booleans and their string form', () => {
    expect(toBool(true)).toBe(true);
    expect(toBool('true')).toBe(true);
    expect(toBool('false')).toBe(false);
    expect(toBool(false)).toBe(false);
    expect(toBool('')).toBe(false);
    expect(toBool(null)).toBe(false);
  });
});
