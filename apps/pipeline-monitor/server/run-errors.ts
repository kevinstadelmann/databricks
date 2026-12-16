// Turn the Jobs API run output of a failed task into a short, readable error message.
//
// The system tables only carry result/termination codes. The actual message lives in the run
// output of each failed task: `error` (often generic, e.g. "Command 'dbt build' returned
// non-zero exit status 2"), `error_trace` (Python/notebook stack trace) and `logs` (dbt and
// other CLI tasks). We pick the most specific one.

export interface TaskRunOutput {
  error?: string;
  error_trace?: string;
  logs?: string;
}

export interface TaskError {
  taskKey: string;
  /** One or a few lines: what went wrong. */
  summary: string;
  /** Longer excerpt for the details view (bounded). */
  detail: string;
}

const MAX_SUMMARY = 400;
const MAX_DETAIL = 4000;

// ANSI color codes, with or without the ESC character (dbt logs often lose it).
// eslint-disable-next-line no-control-regex
const ANSI = /\u001b?\[[0-9;]*m/g;

export const cleanLog = (text: string): string =>
  text
    .replace(ANSI, '')
    .replace(/^\d{2}:\d{2}:\d{2}\s+/gm, '') // dbt timestamps "08:26:07  "
    .replace(/\r/g, '');

const nonEmpty = (lines: string[]) => lines.map((l) => l.trimEnd()).filter((l) => l.trim() !== '');

const clip = (text: string, max: number) => (text.length > max ? `${text.slice(0, max - 1)}…` : text);

/** Error lines from CLI logs (dbt and generic). Returns null if nothing recognizable. */
export function extractFromLogs(rawLogs: string): string | null {
  const lines = cleanLog(rawLogs).split('\n');

  // dbt: the run summary after "Completed with N error(s)" lists each failure with its message.
  const completed = lines.findIndex((l) => /Completed with \d+ errors?/i.test(l));
  if (completed >= 0) {
    const end = lines.findIndex((l, i) => i > completed && /^\s*Done\. PASS=/.test(l));
    const block = nonEmpty(lines.slice(completed + 1, end > 0 ? end : completed + 40));
    if (block.length) return block.join('\n');
  }

  // dbt: fatal errors before anything ran ("Encountered an error:" + type + message).
  const encountered = lines.findIndex((l) => /Encountered an error:?/i.test(l));
  if (encountered >= 0) {
    const block = nonEmpty(lines.slice(encountered + 1, encountered + 12)).filter((l) => !l.startsWith('+ '));
    if (block.length) return block.join('\n');
  }

  // Generic: first line that looks like an error, plus a few lines of context.
  const first = lines.findIndex((l) => !l.startsWith('+ ') && /\b(error|exception|traceback|fatal|failed)\b/i.test(l));
  if (first >= 0) return nonEmpty(lines.slice(first, first + 8)).join('\n');
  return null;
}

/** Last meaningful lines of a stack trace: the exception type and message. */
export function extractFromTrace(trace: string): string | null {
  const lines = nonEmpty(cleanLog(trace).split('\n'));
  if (!lines.length) return null;
  // Python: the exception is the last line; include preceding non-frame lines of a multi-line message.
  const tail: string[] = [];
  for (let i = lines.length - 1; i >= 0 && tail.length < 6; i--) {
    const l = lines[i];
    // stack frames and the source lines under them are indented; the exception is not
    if (/^\s|^-{5,}|^Traceback/.test(l)) break;
    tail.unshift(l.trim());
  }
  return tail.length ? tail.join('\n') : lines[lines.length - 1].trim();
}

const GENERIC_ERROR = /returned non-zero exit status|Workload failed, see run output/i;

export function summarizeTaskError(taskKey: string, output: TaskRunOutput, stateMessage?: string): TaskError {
  const fromLogs = output.logs ? extractFromLogs(output.logs) : null;
  const fromTrace = output.error_trace ? extractFromTrace(output.error_trace) : null;
  // The API's error text sometimes contains escaped newlines ("\\n").
  const error = output.error?.replace(/\\n/g, '\n').trim() ?? '';

  const candidates = [
    error && !GENERIC_ERROR.test(error) ? error : null,
    fromTrace,
    fromLogs,
    error || null,
    stateMessage?.trim() || null,
  ].filter((c): c is string => !!c);

  const summary = candidates[0] ?? 'No error message available for this task.';
  const detailParts = [fromLogs ?? fromTrace, error && error !== summary ? error : null].filter(
    (p): p is string => !!p && p !== summary
  );

  return {
    taskKey,
    summary: clip(summary, MAX_SUMMARY),
    detail: clip([summary, ...detailParts].join('\n\n'), MAX_DETAIL),
  };
}
