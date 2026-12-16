import { describe, expect, test } from 'vitest';
import { cleanLog, extractFromLogs, extractFromTrace, summarizeTaskError } from './run-errors';

// Shape of a real dbt_task failure (profile/target mismatch), incl. lost ESC chars.
const DBT_FATAL = `
+ dbt deps --target=dev
[0m08:26:04  Running with dbt=1.12.7
[0m08:26:05  Up to date!

+ dbt build --target=dev
[0m08:26:07  Running with dbt=1.12.7
[0m08:26:07  [[31mERROR[0m]: Encountered an error:
Runtime Error
  The profile 'shop_analytics' does not have a target named 'dev'. The valid target names for this profile are:
   - databricks_cluster
`;

const DBT_MODEL_FAILURE = `
08:30:01  1 of 3 START sql table model shop.orders ......... [RUN]
08:30:05  1 of 3 ERROR creating sql table model shop.orders  [ERROR in 4.1s]
08:30:06  Finished running 3 table models in 0 hours 0 minutes and 6.00 seconds (6.00s).
08:30:06
08:30:06  Completed with 1 error, 0 partial successes, and 0 warnings:
08:30:06
08:30:06    Database Error in model orders (models/orders.sql)
  [UNRESOLVED_COLUMN.WITH_SUGGESTION] A column with name \`amount\` cannot be resolved.
08:30:06
08:30:06  Done. PASS=2 WARN=0 ERROR=1 SKIP=0 TOTAL=3
`;

const PY_TRACE = `Traceback (most recent call last):
  File "/Workspace/src/crawlers/sharedmobility.py", line 120, in <module>
    main()
  File "/Workspace/src/crawlers/sharedmobility.py", line 99, in fetch
    raise RuntimeError(msg)
RuntimeError: free_bike_status returned 503 after 3 attempts`;

describe('cleanLog', () => {
  test('strips ANSI codes and dbt timestamps', () => {
    expect(cleanLog('[0m08:26:07  [[31mERROR[0m]: boom')).toBe('[ERROR]: boom');
  });
});

describe('extractFromLogs', () => {
  test('dbt fatal error', () => {
    const msg = extractFromLogs(DBT_FATAL);
    expect(msg).toContain('Runtime Error');
    expect(msg).toContain("does not have a target named 'dev'");
    expect(msg).not.toContain('+ dbt');
  });
  test('dbt model failure from the run summary', () => {
    const msg = extractFromLogs(DBT_MODEL_FAILURE);
    expect(msg).toContain('Database Error in model orders');
    expect(msg).toContain('cannot be resolved');
    expect(msg).not.toContain('PASS=');
  });
  test('nothing recognizable', () => {
    expect(extractFromLogs('all good\njust info')).toBeNull();
  });
});

describe('extractFromTrace', () => {
  test('python exception line', () => {
    expect(extractFromTrace(PY_TRACE)).toBe('RuntimeError: free_bike_status returned 503 after 3 attempts');
  });
});

describe('summarizeTaskError', () => {
  test('prefers the dbt log over the generic exit-status error', () => {
    const e = summarizeTaskError('dbt_build', {
      error: "Command 'dbt build' returned non-zero exit status 2.",
      logs: DBT_FATAL,
    });
    expect(e.summary).toContain("does not have a target named 'dev'");
    expect(e.detail).toContain('non-zero exit status');
  });
  test('unescapes literal \\n in the error text', () => {
    const e = summarizeTaskError('t', { error: 'line one\\nline two' });
    expect(e.summary).toBe('line one\nline two');
  });
  test('uses a specific error message as is', () => {
    const e = summarizeTaskError('crawl', { error: 'RuntimeError: feed returned 503', error_trace: PY_TRACE });
    expect(e.summary).toBe('RuntimeError: feed returned 503');
  });
  test('falls back to the task state message', () => {
    const e = summarizeTaskError('t', {}, 'Cluster terminated: spot instance lost');
    expect(e.summary).toBe('Cluster terminated: spot instance lost');
  });
});
