import { describe, expect, test } from 'vitest';
import { jobUrl, runUrl, tableUrl } from './workspace';

describe('workspace deep links', () => {
  const ws = 'https://example.cloud.databricks.com';
  test('build job, run and table URLs', () => {
    expect(jobUrl(ws, '123')).toBe(`${ws}/jobs/123`);
    expect(runUrl(ws, '123', '456')).toBe(`${ws}/jobs/123/runs/456`);
    expect(tableUrl(ws, 'serving.shop.dim_products')).toBe(`${ws}/explore/data/serving/shop/dim_products`);
  });
  test('return empty string when the workspace URL is unknown', () => {
    expect(jobUrl('', '123')).toBe('');
    expect(tableUrl('', 'a.b.c')).toBe('');
  });
});
